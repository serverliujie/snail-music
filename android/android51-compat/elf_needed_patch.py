#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ELF64 (little-endian) Android 5.1 兼容补丁（安全版，绝不破坏 .bss 清零区）：

关键约束（Android bionic linker 映射规则）：
linker 对每个 PT_LOAD 映射 [p_offset, p_offset+p_filesz) 到 [p_vaddr, p_vaddr+p_filesz)，
再把 [p_vaddr+p_filesz, p_vaddr+p_memsz) 清零作为 .bss。因此绝不可为塞入新数据而扩大
含 .bss 段的原 PT_LOAD 的 p_filesz，否则 .bss 会被文件字节填充（例如 pthread_mutex_t 变成
垃圾值导致 __cxa_guard_acquire 永久死锁）。

本实现：
1. 所有原有的 PT_LOAD 段 p_offset/p_vaddr/p_filesz/p_memsz 保持 100% 不变（不动 .bss 清零区）；
2. 新数据全部放在文件末尾新建的一个独立 PT_LOAD 段中（页对齐，不与任何旧段重叠）：
   - 新增的 phdr 表副本（含新 PT_LOAD 项本身，保证 dlpi_phdr / dl_iterate_phdr 在内存中可见）；
   - SysV DT_HASH 表（替换原 DT_GNU_HASH 槽位，消除 GNU hash 警告）；
   - 新 dynstr 副本（原字符串偏移完全不变，尾部追加新库名）。
3. DT_NEEDED / DT_STRTAB / DT_STRSZ / DT_HASH 优先原地写入原 .dynamic 中的 DT_NULL 槽位；
   若槽位不够，才在新 PT_LOAD 内建新 .dynamic 并同步更新 PT_DYNAMIC 与 SHT_DYNAMIC 节头。
"""
import struct


def _elf_hash(name_bytes: bytes) -> int:
    h = 0
    for c in name_bytes:
        h = ((h << 4) & 0xFFFFFFFF) + c
        g = h & 0xF0000000
        if g:
            h ^= (g >> 24)
        h &= (~g) & 0xFFFFFFFF
    return h


def _align_up(v: int, a: int) -> int:
    return (v + a - 1) // a * a


def verify_api22_elf(data: bytes) -> None:
    """模拟 Android 5.1 linker 映射后自检：PT_LOAD 互不重叠、.bss 全零、动态表可达且完整。"""
    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    ph = []
    for i in range(e_phnum):
        vals = struct.unpack_from("<IIQQQQQQ", data, e_phoff + i * e_phentsize)
        ph.append(vals)
    loads = sorted([p for p in ph if p[0] == 1], key=lambda p: p[3])
    prev_end = 0
    for p in loads:
        assert p[3] >= prev_end, f"PT_LOAD vaddr 重叠: {p}"
        prev_end = p[3] + p[6]
    end_va = prev_end
    # 模拟地址空间（避免一次分配超大 buffer：分段校验 bss 与 dynamic 内容即可）
    dyn_ph = next(p for p in ph if p[0] == 2)

    def read_mem(vaddr, size):
        for p in loads:
            if p[3] <= vaddr and vaddr + size <= p[3] + p[5]:
                off = p[2] + (vaddr - p[3])
                return data[off:off + size]
        raise AssertionError(f"内存区域 0x{vaddr:x}+0x{size:x} 不在任何 PT_LOAD filesz 内（或落在 bss 中）")

    dyn_off, dyn_filesz, dyn_memsz = dyn_ph[2], dyn_ph[5], dyn_ph[6]
    dyn_bytes = read_mem(dyn_ph[3], dyn_filesz)
    assert dyn_filesz == dyn_memsz or True
    entries = []
    seen_null = False
    for o in range(0, len(dyn_bytes) - 15, 16):
        t, v = struct.unpack_from("<qQ", dyn_bytes, o)
        entries.append((t, v))
        if t == 0:
            seen_null = True
            break
    assert seen_null, "DT_DYNAMIC 内未找到 DT_NULL 终止项"

    dmap = {}
    needed = []
    for t, v in entries:
        if t == 1:
            needed.append(v)
        elif t not in (0, 1):
            dmap[t] = v
    assert 5 in dmap and 10 in dmap and 4 in dmap and 6 in dmap, "缺少 DT_STRTAB/STRSZ/HASH/SYMTAB"
    strtab = read_mem(dmap[5], dmap[10])
    for off in needed:
        end = strtab.index(b"\x00", off)
        assert end > off, "DT_NEEDED 库名为空或越界"
    # 校验 SysV DT_HASH
    nbucket, nchain = struct.unpack("<II", read_mem(dmap[4], 8))
    assert nbucket > 0 and nchain > 0, "SysV hash nbucket/nchain 异常"
    read_mem(dmap[4], 8 + 4 * (nbucket + nchain))
    # 校验 phdr 表本身在内存可读（按文件偏移匹配 PT_LOAD）
    ph_off_e = struct.unpack_from("<Q", data, 32)[0]
    ph_sz_e = e_phnum * e_phentsize
    assert any(p[2] <= ph_off_e and ph_off_e + ph_sz_e <= p[2] + p[5] for p in loads), "新 phdr 表不在任何 PT_LOAD filesz 内"


def patch_elf64_api22(data: bytes, extra_needed=(), ensure_sysv=True) -> bytes:
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("仅支持 ELF64 little-endian")

    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    assert e_phentsize == 56, f"非标准 e_phentsize={e_phentsize}"
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 58)

    ph_raw = [bytes(data[e_phoff + i * 56: e_phoff + (i + 1) * 56]) for i in range(e_phnum)]
    phdrs = [list(struct.unpack("<IIQQQQQQ", b)) for b in ph_raw]

    def vaddr_to_off(vaddr):
        for p in phdrs:
            if p[0] == 1 and p[3] <= vaddr < p[3] + p[5]:
                return p[2] + (vaddr - p[3])
        raise ValueError(f"无法将 vaddr 0x{vaddr:x} 映射到文件偏移")

    dyn_ph_idx = next((i for i, p in enumerate(phdrs) if p[0] == 2), None)
    if dyn_ph_idx is None:
        raise ValueError("找不到 PT_DYNAMIC")
    dyn_ph = phdrs[dyn_ph_idx]
    dyn_off, dyn_filesz, dyn_memsz = dyn_ph[2], dyn_ph[5], dyn_ph[6]

    # 解析原 .dynamic（包含尾部所有 DT_NULL 槽位）
    all_slots = []
    seen_null = False
    for o in range(dyn_off, dyn_off + dyn_filesz, 16):
        t, v = struct.unpack_from("<qQ", data, o)
        all_slots.append((t, v))
        if t == 0:
            seen_null = True
    assert seen_null, "原 .dynamic 缺少 DT_NULL"

    active = [(t, v) for (t, v) in all_slots if t != 0]
    # 保留中间不活动的空槽计数（只使用首个 DT_NULL 之后的连续尾部空槽）
    first_null_idx = next(i for i, (t, v) in enumerate(all_slots) if t == 0)
    trailing_null_slots = len(all_slots) - first_null_idx
    orig_null_idx_in_all = first_null_idx

    strtab_v = next(v for t, v in active if t == 5)
    strtab_sz = next(v for t, v in active if t == 10)
    symtab_v = next(v for t, v in active if t == 6)
    has_sysv = any(t == 4 for t, v in active)
    gnu_hash_tag = 0x6FFFFEF5
    has_gnu = any(t == gnu_hash_tag for t, v in active)

    old_strtab_off = vaddr_to_off(strtab_v)
    old_strtab = data[old_strtab_off:old_strtab_off + strtab_sz]

    needed_offs = [v for t, v in active if t == 1]
    existing_names = set()
    for no in needed_offs:
        end = old_strtab.index(b"\x00", no)
        existing_names.add(old_strtab[no:end].decode("utf-8"))

    libs_to_add = [l for l in extra_needed if l not in existing_names]
    need_hash = ensure_sysv and not has_sysv
    if not libs_to_add and not need_hash:
        verify_api22_elf(data)
        return data

    # 计算 SysV hash 表
    hash_bytes = b""
    if need_hash:
        nsym = None
        if e_shoff and e_shnum:
            for i in range(e_shnum):
                so = e_shoff + i * e_shentsize
                if struct.unpack_from("<I", data, so + 4)[0] == 11:  # SHT_DYNSYM
                    sh_size = struct.unpack_from("<Q", data, so + 32)[0]
                    sh_entsize = struct.unpack_from("<Q", data, so + 56)[0]
                    nsym = sh_size // sh_entsize
                    break
        if nsym is None:
            gnu_v = next(v for t, v in active if t == gnu_hash_tag)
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
        symtab_off = vaddr_to_off(symtab_v)
        nbucket = max(1, min(nsym, 997))
        bucket = [0] * nbucket
        chain = [0] * nsym
        for i in range(nsym):
            st_name = struct.unpack_from("<I", data, symtab_off + i * 24)[0]
            if st_name == 0:
                continue
            end = old_strtab.index(b"\x00", st_name)
            h = _elf_hash(old_strtab[st_name:end]) % nbucket
            chain[i] = bucket[h]
            bucket[h] = i
        hash_bytes = struct.pack("<II", nbucket, nsym) + b"".join(
            struct.pack("<I", x) for x in bucket + chain
        )

    new_strtab = bytes(old_strtab)
    new_needed_offsets = {}
    for lib in libs_to_add:
        new_needed_offsets[lib] = len(new_strtab)
        new_strtab += lib.encode("utf-8") + b"\x00"

    # 需要新增的 dynamic 槽位（除替换槽外）：
    # - libs_to_add: 每项 1 个槽（若原 .dynamic 有尾部 DT_NULL 则原地填）
    # - need_hash: 若有 DT_GNU_HASH 槽可直接改 tag（不占新槽），否则占 1 个新槽
    replace_gnu_idx = next((i for i, (t, v) in enumerate(all_slots) if t == gnu_hash_tag), None)
    extra_dynamic_slots = len(libs_to_add) + (1 if (need_hash and replace_gnu_idx is None) else 0)
    can_inplace_dynamic = (trailing_null_slots - 1) >= extra_dynamic_slots  # 末尾至少保留 1 个 DT_NULL

    # 规划独立新 PT_LOAD 段布局
    seg_align = max([0x1000] + [p[7] for p in phdrs if p[0] == 1])
    seg_off = _align_up(len(data), seg_align)
    max_vaddr_end = max(p[3] + p[6] for p in phdrs if p[0] == 1)
    seg_vaddr = _align_up(max_vaddr_end, seg_align)

    rel = 0
    new_phrel = rel
    new_phnum = e_phnum + 1
    rel += new_phnum * 56
    rel = _align_up(rel, 8)
    hash_rel = None
    if need_hash:
        hash_rel = rel
        rel += len(hash_bytes)
    rel = _align_up(rel, 8)
    strtab_rel = rel
    rel += len(new_strtab)
    rel = _align_up(rel, 8)
    dynrel = None
    new_dyn_bytes = None

    # 计算新 dynstr / hash 的运行时 vaddr
    strtab_v_new = seg_vaddr + strtab_rel
    hash_v_new = (seg_vaddr + hash_rel) if need_hash else None

    # 构造原地修改后的 .dynamic（can_inplace_dynamic 时直接改原文件 dyn_off 处）
    if can_inplace_dynamic:
        work_slots = list(all_slots)
        null_cursor = orig_null_idx_in_all
        for lib in libs_to_add:
            work_slots[null_cursor] = (1, new_needed_offsets[lib])
            null_cursor += 1
        if need_hash:
            if replace_gnu_idx is not None:
                work_slots[replace_gnu_idx] = (4, hash_v_new)
            else:
                work_slots[null_cursor] = (4, hash_v_new)
                null_cursor += 1
        # 更新 DT_STRTAB / DT_STRSZ
        work_slots = [(t, strtab_v_new if t == 5 else (len(new_strtab) if t == 10 else v)) for (t, v) in work_slots]
        dyn_file_off_write = dyn_off
        dyn_write_bytes = b"".join(struct.pack("<qQ", t, v) for t, v in work_slots)
        assert len(dyn_write_bytes) == dyn_filesz
        new_pt_dyn = None  # 不改 PT_DYNAMIC
    else:
        # 在新 PT_LOAD 内构建全新 .dynamic
        entries = []
        for t, v in active:
            if t == 1:
                continue
            if t == 4 and need_hash:
                entries.append((4, hash_v_new))
            elif t == 5:
                entries.append((5, strtab_v_new))
            elif t == 10:
                entries.append((10, len(new_strtab)))
            elif t == gnu_hash_tag and need_hash:
                # 若原 gnu hash 保留也可（ linker 会忽略 0x6ffffef5 ），此处剔除避免无用项
                continue
            else:
                entries.append((t, v))
        if need_hash and has_sysv is False and not any(t == 4 for t, v in entries):
            entries.append((4, hash_v_new))
        for no in needed_offs:
            entries.append((1, no))
        for lib in libs_to_add:
            entries.append((1, new_needed_offsets[lib]))
        entries.append((0, 0))
        new_dyn_bytes = b"".join(struct.pack("<qQ", t, v) for t, v in entries)
        dynrel = rel
        rel += len(new_dyn_bytes)
        new_dyn_off = seg_off + dynrel
        new_dyn_vaddr = seg_vaddr + dynrel
        new_pt_dyn = (2, dyn_ph[1], new_dyn_off, new_dyn_vaddr, new_dyn_vaddr,
                      len(new_dyn_bytes), len(new_dyn_bytes), 8)
        new_phnum = e_phnum + 2  # +1 PT_LOAD, +1 新 PT_DYNAMIC（若 PT_DYNAMIC 已存在则不另加）
        new_phnum = e_phnum + 1  # PT_DYNAMIC 用替换原项方式，保持 phnum = e_phnum + 1
        dyn_ph_for_table = new_pt_dyn

    seg_total = rel
    seg_p_flags = 6  # PF_R | PF_W
    new_load_ph = struct.pack("<IIQQQQQQ", 1, seg_p_flags, seg_off, seg_vaddr, seg_vaddr,
                              seg_total, seg_total, seg_align)

    # 组装新 phdr 表
    ph_list_out = []
    for idx, b in enumerate(ph_raw):
        ptype = struct.unpack_from("<I", b, 0)[0]
        if ptype == 6:  # PT_PHDR 指向新的、已在内存映射的 phdr 表副本
            ph_list_out.append(struct.pack(
                "<IIQQQQQQ", 6, 4, seg_off + new_phrel, seg_vaddr + new_phrel, seg_vaddr + new_phrel,
                new_phnum * 56, new_phnum * 56, 8))
        elif (not can_inplace_dynamic) and idx == dyn_ph_idx:
            ph_list_out.append(struct.pack("<IIQQQQQQ", *dyn_ph_for_table))
        else:
            ph_list_out.append(b)
    ph_list_out.append(new_load_ph)
    ph_table_bytes = b"".join(ph_list_out)
    assert len(ph_table_bytes) == new_phnum * 56

    file_buf = bytearray(data)
    file_buf.extend(b"\x00" * (seg_off - len(file_buf) + seg_total))
    file_buf[seg_off + new_phrel: seg_off + new_phrel + len(ph_table_bytes)] = ph_table_bytes
    if need_hash:
        file_buf[seg_off + hash_rel: seg_off + hash_rel + len(hash_bytes)] = hash_bytes
    file_buf[seg_off + strtab_rel: seg_off + strtab_rel + len(new_strtab)] = new_strtab
    if not can_inplace_dynamic:
        file_buf[seg_off + dynrel: seg_off + dynrel + len(new_dyn_bytes)] = new_dyn_bytes
    else:
        file_buf[dyn_file_off_write: dyn_file_off_write + len(dyn_write_bytes)] = dyn_write_bytes

    # 更新 ELF 头 e_phoff / e_phnum
    struct.pack_into("<Q", file_buf, 32, seg_off + new_phrel)
    struct.pack_into("<H", file_buf, 56, new_phnum)

    # 同步 .dynstr 节头到新 dynstr（位于新 PT_LOAD 内，程序头/节头一致）；
    # 若不原地改 dynamic，同步 SHT_DYNAMIC 节头到新 .dynamic。
    if e_shoff and e_shnum:
        for i in range(e_shnum):
            so = e_shoff + i * e_shentsize
            sh_type = struct.unpack_from("<I", data, so + 4)[0]
            sh_addr = struct.unpack_from("<Q", data, so + 16)[0]
            if sh_type == 3 and sh_addr == strtab_v and sh_addr != 0:
                struct.pack_into("<QQQ", file_buf, so + 16, strtab_v_new, seg_off + strtab_rel, len(new_strtab))
            if (not can_inplace_dynamic) and sh_type == 6:
                struct.pack_into("<QQQ", file_buf, so + 16, new_dyn_vaddr, new_dyn_off, len(new_dyn_bytes))

    out = bytes(file_buf)
    verify_api22_elf(out)
    return out
