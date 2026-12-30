#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
为 ELF64 (little-endian) 共享库补齐传统 SysV DT_HASH 哈希表。
Android 5.1 (API 22) 的原生 linker 只支持 DT_HASH，不支持 DT_GNU_HASH。

原理：将构造好的 .dynamic 副本（含 DT_HASH 项）与 SysV hash 数据追加到
最后一个 PT_LOAD 段末尾（扩展该段 p_filesz/p_memsz），并更新 PT_DYNAMIC
的 p_offset/p_vaddr 指向新的 .dynamic。SysV hash 算法为 ELF 规范标准算法，
符号顺序任意，不影响查找正确性。若已存在 DT_HASH 则原样返回。
"""
import struct


def _elf_hash(name_bytes):
    h = 0
    for c in name_bytes:
        h = ((h << 4) & 0xFFFFFFFF) + c
        g = h & 0xF0000000
        if g:
            h ^= (g >> 24)
        h &= (~g) & 0xFFFFFFFF
    return h


def ensure_sysv_hash_elf64(data: bytes) -> bytes:
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("仅支持 ELF64 little-endian")

    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 58)

    phdrs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from(
            "<IIQQQQQQ", data, off
        )
        phdrs.append([p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align, off])

    def vaddr_to_off(vaddr):
        for p in phdrs:
            if p[0] == 1 and p[3] <= vaddr < p[3] + p[5]:
                return p[2] + (vaddr - p[3])
        raise ValueError(f"无法将 vaddr 0x{vaddr:x} 映射到文件偏移")

    dyn_ph = None
    for p in phdrs:
        if p[0] == 2:
            dyn_ph = p
            break
    if dyn_ph is None:
        raise ValueError("找不到 PT_DYNAMIC")

    dyn_off, dyn_size = dyn_ph[2], dyn_ph[5]
    tags = []
    strtab_v = None
    symtab_v = None
    has_hash = False
    for o in range(dyn_off, dyn_off + dyn_size, 16):
        d_tag, d_val = struct.unpack_from("<qQ", data, o)
        if d_tag == 0:
            break
        tags.append((d_tag, d_val))
        if d_tag == 4:
            has_hash = True
        elif d_tag == 5:
            strtab_v = d_val
        elif d_tag == 6:
            symtab_v = d_val
    if has_hash:
        return data
    if strtab_v is None or symtab_v is None:
        raise ValueError("缺少 DT_STRTAB 或 DT_SYMTAB")

    # 计算动态符号表项数 nsym：优先读 SHT_DYNSYM 节头
    nsym = None
    if e_shoff and e_shnum:
        for i in range(e_shnum):
            so = e_shoff + i * e_shentsize
            sh_type = struct.unpack_from("<I", data, so + 4)[0]
            if sh_type == 11:  # SHT_DYNSYM
                sh_size = struct.unpack_from("<Q", data, so + 32)[0]
                sh_entsize = struct.unpack_from("<Q", data, so + 56)[0]
                nsym = sh_size // sh_entsize
                break
    if nsym is None:
        # 从 DT_GNU_HASH 推算 nsym
        gnu_v = next(v for t, v in tags if t == 0x6FFFFEF5)
        go = vaddr_to_off(gnu_v)
        nbuckets, symoffset, bloom_size, _ = struct.unpack_from("<IIII", data, go)
        buckets_off = go + 16 + bloom_size * 8
        chain_off = buckets_off + nbuckets * 4
        max_idx = symoffset
        for b in range(nbuckets):
            bval = struct.unpack_from("<I", data, buckets_off + b * 4)[0]
            if bval < symoffset:
                continue
            idx = bval
            co = chain_off + (bval - symoffset) * 4
            while True:
                val = struct.unpack_from("<I", data, co)[0]
                co += 4
                if val & 1:
                    break
                idx += 1
            max_idx = max(max_idx, idx + 1)
        nsym = max_idx

    strtab_off = vaddr_to_off(strtab_v)
    symtab_off = vaddr_to_off(symtab_v)
    syment_size = 24  # sizeof(Elf64_Sym)

    nbucket = max(1, min(nsym, 997))
    bucket = [0] * nbucket
    chain = [0] * nsym
    for i in range(nsym):
        st_name = struct.unpack_from("<I", data, symtab_off + i * syment_size)[0]
        if st_name == 0:
            continue
        end = data.index(b"\x00", strtab_off + st_name)
        name_b = data[strtab_off + st_name:end]
        h = _elf_hash(name_b) % nbucket
        chain[i] = bucket[h]
        bucket[h] = i

    hash_bytes = struct.pack("<II", nbucket, nsym)
    for x in bucket:
        hash_bytes += struct.pack("<I", x)
    for x in chain:
        hash_bytes += struct.pack("<I", x)

    # 最后一个 PT_LOAD 段（按虚拟地址最大）
    last_load = max((p for p in phdrs if p[0] == 1), key=lambda p: p[3] + p[6])
    orig_p_align = last_load[7]
    # p_offset 与 p_vaddr 模 p_align 同余：扩展文件尾部不会改变同余性
    def align_up(v, a):
        return (v + a - 1) // a * a

    cur_off = align_up(len(data), 8)
    file_buf = bytearray(data)
    file_buf.extend(b"\x00" * (cur_off - len(data)))

    # 构造新 .dynamic（在最前面插入 DT_HASH，末尾保留 DT_NULL）
    dyn_entries = [(4, 0)] + [t for t in tags if t[0] != 4] + [(0, 0)]
    # 先算地址占位
    # hash_bytes 放在新 .dynamic 之后（8 字节对齐）
    dyn_size_new = len(dyn_entries) * 16
    dyn_off_new = cur_off
    hash_off_new = align_up(dyn_off_new + dyn_size_new, 8)
    total_end_off = hash_off_new + len(hash_bytes)

    load_p_offset, load_p_vaddr = last_load[2], last_load[3]
    hash_vaddr = load_p_vaddr + (hash_off_new - load_p_offset)
    # 写入真实的 DT_HASH 值
    dyn_entries[0] = (4, hash_vaddr)
    dyn_bytes = b"".join(struct.pack("<qQ", t, v) for t, v in dyn_entries)
    assert len(dyn_bytes) == dyn_size_new

    # 组装追加区
    appended = bytearray(dyn_bytes)
    while (dyn_off_new + len(appended)) < hash_off_new:
        appended.append(0)
    appended.extend(hash_bytes)
    assert dyn_off_new + len(appended) == total_end_off
    file_buf.extend(b"\x00" * (total_end_off - len(file_buf)))
    file_buf[dyn_off_new:total_end_off] = appended

    dyn_vaddr_new = load_p_vaddr + (dyn_off_new - load_p_offset)
    new_filesz = total_end_off - load_p_offset
    new_memsz = max(last_load[6], new_filesz)

    # 更新最后一个 PT_LOAD 的 p_filesz / p_memsz
    lo_off = last_load[8]
    struct.pack_into("<QQ", file_buf, lo_off + 32, new_filesz, new_memsz)

    # 更新 PT_DYNAMIC 的 p_offset / p_vaddr / p_paddr / p_filesz / p_memsz / p_align(<=8)
    do_off = dyn_ph[8]
    struct.pack_into("<I", file_buf, do_off + 0, 2)  # PT_DYNAMIC
    struct.pack_into("<IIQQQQQQ", file_buf, do_off,
                     2, dyn_ph[1], dyn_off_new, dyn_vaddr_new, dyn_vaddr_new,
                     len(dyn_bytes), len(dyn_bytes), min(dyn_ph[7], 8) or 8)

    return bytes(file_buf)
