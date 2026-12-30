#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cargoBuildX8664 之后执行：对 Rust 新编译输出的 libkugou_engine.so
先 llvm-strip（去掉非分配调试节，保证 PT_LOAD/.bss 布局干净），再注入
SysV DT_HASH（如需）与 DT_NEEDED libapi22compat.so（补齐 getrandom）。
确保 jniLibs/x86_64 下 libapi22compat.so 已由 NDK 编译生成。
"""
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
from elf_needed_patch import patch_elf64_api22

app_dir = os.path.abspath(os.path.join(here, "..", "app"))
jni_dir = os.path.join(app_dir, "src", "main", "jniLibs", "x86_64")
shim_path = os.path.join(jni_dir, "libapi22compat.so")
def resolve_ndk_pre():
    env_ndk = os.environ.get("ANDROID_NDK_HOME")
    if env_ndk and os.path.isdir(env_ndk):
        ndk_dir = env_ndk
    else:
        sdk = (os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
               or os.path.join(os.path.expanduser("~"), "AppData", "Local", "Android", "Sdk"))
        ndk_root = os.path.join(sdk, "ndk")
        ndk_dir = os.path.join(ndk_root, "28.2.13676358")
        if not os.path.isdir(ndk_dir):
            vers = sorted(d for d in (os.listdir(ndk_root) if os.path.isdir(ndk_root) else [])
                          if os.path.isdir(os.path.join(ndk_root, d)))
            if not vers:
                raise SystemExit("未找到 Android NDK，请设置 ANDROID_NDK_HOME")
            ndk_dir = os.path.join(ndk_root, vers[-1])
    host = ("windows-x86_64" if os.name == "nt"
            else "darwin-x86_64" if sys.platform == "darwin" else "linux-x86_64")
    return os.path.join(ndk_dir, "toolchains", "llvm", "prebuilt", host)


ndk_pre = resolve_ndk_pre()
exe_sfx = ".exe" if os.name == "nt" else ""

if not os.path.exists(shim_path):
    os.makedirs(jni_dir, exist_ok=True)
subprocess.run([
    os.path.join(ndk_pre, "bin", "clang" + exe_sfx),
    "--target=x86_64-linux-android21",
    "--sysroot=" + os.path.join(ndk_pre, "sysroot"),
    "-fuse-ld=lld", "-shared", "-fPIC", "-O2", "-D_FORTIFY_SOURCE=0", "-fno-builtin",
    "-Wl,--hash-style=sysv", "-Wl,-soname,libapi22compat.so",
    "-o", shim_path, os.path.join(here, "api22compat.c"), "-llog",
], check=True)
print("compiled libapi22compat.so")

kugou_so = os.path.join(jni_dir, "libkugou_engine.so")
if os.path.exists(kugou_so):
    # cargo 每次输出的是全新未补丁库，先 strip 再补丁
    subprocess.run([os.path.join(ndk_pre, "bin", "llvm-strip" + exe_sfx), kugou_so], check=True)
    b = open(kugou_so, "rb").read()
    nb = patch_elf64_api22(b, extra_needed=("libapi22compat.so",), ensure_sysv=True)
    open(kugou_so, "wb").write(nb)
    print("stripped & patched libkugou_engine.so (clean PT_LOAD + SysV DT_HASH + libapi22compat.so)")
else:
    raise SystemExit("未找到 " + kugou_so)
