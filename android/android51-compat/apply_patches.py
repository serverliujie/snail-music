#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Android 5.1 (API 22) 兼容补丁一键注入脚本

背景：本应用官方最低 minSdk=26，Flutter 3.44 官方 minSdk=24，且引入的
androidx.core 1.18.0、Media3 1.9.2 假设最低运行在 API 23 以上。
本脚本将 sources/ 下重写的 Java 类编译后注入本地依赖缓存，替换原类（含全部 $ 内部类）：

1. LocalizationPlugin (flutter_embedding_release / flutter.jar)
2. MouseCursorPlugin (flutter_embedding_release / flutter.jar)
3. AppOpsManagerCompat (androidx.core:core:1.18.0)
4. Android51CompatUtil + NotificationCompatBuilder ASM 补丁 (androidx.core:core:1.18.0)
5. WakeLockManager (含内部类，androidx.media3:media3-common:1.9.2)
6. WifiLockManager (含内部类，androidx.media3:media3-common:1.9.2)
7. AudioCapabilitiesReceiver (androidx.media3:media3-exoplayer:1.9.2)
8. DefaultSuitableOutputChecker (androidx.media3:media3-exoplayer:1.9.2)
"""
import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile


def compile_java(javac, out_dir, sources, cp):
    os.makedirs(out_dir, exist_ok=True)
    cmd = [javac, "-source", "8", "-target", "8", "-nowarn", "-encoding", "UTF-8",
           "-cp", ";".join(cp), "-d", out_dir] + sources
    subprocess.run(cmd, check=True)


def collect_classes(out_dir):
    result = {}
    for dp, _, fs in os.walk(out_dir):
        for f in fs:
            if f.endswith(".class"):
                full = os.path.join(dp, f)
                rel = os.path.relpath(full, out_dir).replace("\\", "/")
                result[rel] = open(full, "rb").read()
    return result


def rebuild_jar_bytes(jbytes, entries_map, drop_prefixes=()):
    jar_in = zipfile.ZipFile(io.BytesIO(jbytes), "r")
    buf = io.BytesIO()
    jar_out = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
    for item in jar_in.infolist():
        fn = item.filename
        if fn in entries_map or any(fn.startswith(p) for p in drop_prefixes):
            continue
        jar_out.writestr(item, jar_in.read(fn))
    for fn, data in entries_map.items():
        jar_out.writestr(fn, data)
    jar_out.close()
    jar_in.close()
    return buf.getvalue()


def rewrite_archive(archive_path, entries_map, inner_jar=None, drop_prefixes=()):
    bak = archive_path + ".orig22"
    src = bak if os.path.exists(bak) else archive_path
    if not os.path.exists(bak):
        shutil.copy2(archive_path, bak)

    tmp = archive_path + ".tmp"
    if inner_jar is None:
        jar_bytes = rebuild_jar_bytes(open(src, "rb").read(), entries_map, drop_prefixes)
        open(tmp, "wb").write(jar_bytes)
    else:
        zin = zipfile.ZipFile(src, "r")
        new_jar_bytes = rebuild_jar_bytes(zin.read(inner_jar), entries_map, drop_prefixes)
        zout = zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED)
        for item in zin.infolist():
            if item.filename == inner_jar:
                zout.writestr(item, new_jar_bytes)
            else:
                zout.writestr(item, zin.read(item.filename))
        zout.close()
        zin.close()
    os.replace(tmp, archive_path)
    print("patched:", archive_path)


def replace_aar_inner_class(aar_path, inner_jar, entry_name, class_bytes):
    """把指定 class 替换进已打补丁的 AAR 的 classes.jar 中。"""
    zin = zipfile.ZipFile(aar_path, "r")
    new_jar = rebuild_jar_bytes(zin.read(inner_jar), {entry_name: class_bytes})
    tmp = aar_path + ".tmp"
    zout = zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED)
    for item in zin.infolist():
        if item.filename == inner_jar:
            zout.writestr(item, new_jar)
        else:
            zout.writestr(item, zin.read(item.filename))
    zout.close()
    zin.close()
    os.replace(tmp, aar_path)


def find_named_jar(modules_cache, group_dir, artifact, version, filename):
    # 注意：Gradle files-2.1 目录名就是带点号的 group（如 io.flutter、androidx.core）
    base = os.path.join(modules_cache, group_dir, artifact, version)
    for dp, _, fs in os.walk(base):
        for f in fs:
            if f == filename:
                return os.path.join(dp, f)
    return None


def find_artifact_jar_fuzzy(modules_cache, group_dir, artifact, prefix):
    base = os.path.join(modules_cache, group_dir, artifact)
    if not os.path.isdir(base):
        return None
    for ver in sorted(os.listdir(base), reverse=True):
        vdir = os.path.join(base, ver)
        if not os.path.isdir(vdir):
            continue
        for dp, _, fs in os.walk(vdir):
            for f in sorted(fs):
                if f.startswith(prefix) and f.endswith(".jar"):
                    return os.path.join(dp, f)
    return None


def find_asm_jar(gradle_home, name_prefix):
    base = os.path.join(gradle_home, "caches", "modules-2", "files-2.1", "org.ow2.asm", name_prefix)
    for dp, _, fs in os.walk(base):
        for f in fs:
            if f.startswith(name_prefix + "-9.") and f.endswith(".jar"):
                return os.path.join(dp, f)
    return None


def verify_no_stale_inners(aar_path, inner_jar, prefixes):
    with zipfile.ZipFile(aar_path) as z:
        data = z.read(inner_jar) if inner_jar else open(aar_path, "rb").read()
    with zipfile.ZipFile(io.BytesIO(data)) as j:
        names = [n for n in j.namelist() if n.endswith(".class")]
        for p in prefixes:
            related = [n for n in names if n.startswith(p)]
            assert related, f"缺少类: {p}"
            print(f"  verify {p}*: {[n.split('/')[-1] for n in related]}")


def main():
    ap = argparse.ArgumentParser(description="Android 5.1 (API 22) 兼容补丁一键注入")
    ap.add_argument("--javac", default=os.environ.get("JAVAC"))
    ap.add_argument("--android-jar", default=os.environ.get("ANDROID_JAR"))
    ap.add_argument("--flutter-jar", default=os.environ.get("FLUTTER_JAR"))
    ap.add_argument("--gradle-home", default=os.environ.get("GRADLE_USER_HOME"))
    args = ap.parse_args()

    java_home = os.environ.get("JAVA_HOME")
    exe = ".exe" if os.name == "nt" else ""
    if not args.javac:
        args.javac = ((os.path.join(java_home, "bin", "javac" + exe)) if java_home else None) or shutil.which("javac")
    assert args.javac and os.path.exists(args.javac), "找不到 javac，请传 --javac 或设置 JAVA_HOME"
    sdk = (os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
           or os.path.join(os.path.expanduser("~"), "AppData", "Local", "Android", "Sdk"))
    if not args.android_jar:
        plat_root = os.path.join(sdk, "platforms")
        plats = sorted(d for d in os.listdir(plat_root) if os.path.exists(os.path.join(plat_root, d, "android.jar"))) if os.path.isdir(plat_root) else []
        assert plats, "未找到 platforms/android-*/android.jar，请传 --android-jar"
        args.android_jar = os.path.join(plat_root, plats[-1], "android.jar")
    if not args.gradle_home:
        args.gradle_home = os.path.expanduser("~/.gradle")
    if not args.flutter_jar:
        flutter_root = os.environ.get("FLUTTER_ROOT")
        if not flutter_root:
            fl = shutil.which("flutter")
            if fl:
                flutter_root = os.path.dirname(os.path.dirname(os.path.realpath(fl)))
        assert flutter_root, "找不到 Flutter SDK，请传 --flutter-jar 或设置 FLUTTER_ROOT"
        args.flutter_jar = os.path.join(flutter_root, "bin", "cache", "artifacts", "engine", "android-x64-release", "flutter.jar")

    here = os.path.dirname(os.path.abspath(__file__))
    src = os.path.join(here, "sources")
    modules_cache = os.path.join(args.gradle_home, "caches", "modules-2", "files-2.1")
    java_exe = os.path.join(os.path.dirname(args.javac), "java" + exe)
    if not os.path.exists(java_exe):
        java_exe = "java"

    emb_jar = find_named_jar(modules_cache, "io.flutter", "flutter_embedding_release",
                             "1.0.0-0cd610717bde95fd88343c64f81c11ba4e5c0010",
                             "flutter_embedding_release-1.0.0-0cd610717bde95fd88343c64f81c11ba4e5c0010.jar")
    if not emb_jar:
        emb_jar = find_artifact_jar_fuzzy(modules_cache, "io.flutter", "flutter_embedding_release", "flutter_embedding_release-")
    core_aar = find_named_jar(modules_cache, "androidx.core", "core", "1.18.0", "core-1.18.0.aar")
    m3_common_aar = find_named_jar(modules_cache, "androidx.media3", "media3-common", "1.9.2", "media3-common-1.9.2.aar")
    m3_exo_aar = find_named_jar(modules_cache, "androidx.media3", "media3-exoplayer", "1.9.2", "media3-exoplayer-1.9.2.aar")
    assert all([emb_jar, core_aar, m3_common_aar, m3_exo_aar]), \
        f"未找齐缓存依赖 JAR/AAR: {emb_jar}, {core_aar}, {m3_common_aar}, {m3_exo_aar}"

    # 使用全新临时目录编译，彻底杜绝旧 .class 残留混入
    out = tempfile.mkdtemp(prefix="a51_patch_")
    print("compile workdir:", out)

    def extract_inner(aar, name):
        z = zipfile.ZipFile(aar)
        p = os.path.join(out, "cp-" + name)
        open(p, "wb").write(z.read("classes.jar"))
        z.close()
        return p

    core_jar = extract_inner(core_aar, "core.jar")
    m3c_jar = extract_inner(m3_common_aar, "m3c.jar")
    m3e_jar = extract_inner(m3_exo_aar, "m3e.jar")
    anno_dir = os.path.join(modules_cache, "androidx.annotation", "annotation-jvm")
    anno_jar = None
    for dp, _, fs in os.walk(anno_dir):
        for f in sorted(fs, reverse=True):
            if f.startswith("annotation-jvm-") and f.endswith(".jar"):
                anno_jar = os.path.join(dp, f)
                break
        if anno_jar:
            break
    assert anno_jar, "未找到 annotation-jvm jar"
    print("annotation jar:", anno_jar)

    # 1. Flutter 引擎插件
    c_engine = os.path.join(out, "engine")
    compile_java(args.javac, c_engine,
                 [os.path.join(src, "LocalizationPlugin.java"),
                  os.path.join(src, "MouseCursorPlugin.java")],
                 [args.android_jar, emb_jar, core_jar, anno_jar])
    engine_map = collect_classes(c_engine)
    engine_drops = ("io/flutter/plugin/localization/LocalizationPlugin$",
                    "io/flutter/plugin/mouse/MouseCursorPlugin$")
    rewrite_archive(emb_jar, engine_map, drop_prefixes=engine_drops)
    if os.path.exists(args.flutter_jar):
        rewrite_archive(args.flutter_jar, engine_map, drop_prefixes=engine_drops)
        # 若目标 flutter.jar 内含 x86_64 预编译 libflutter.so（默认只有 DT_GNU_HASH），
        # 补齐 Android 5.1 原生 linker 必需的 SysV DT_HASH。
        from elf_sysv_hash import ensure_sysv_hash_elf64
        zf = zipfile.ZipFile(args.flutter_jar)
        so_entry = "lib/x86_64/libflutter.so"
        so_old = zf.read(so_entry) if so_entry in zf.namelist() else None
        zf.close()
        if so_old is not None:
            so_new = ensure_sysv_hash_elf64(so_old)
            if so_new != so_old:
                tmp_j = args.flutter_jar + ".tmp"
                with zipfile.ZipFile(args.flutter_jar, "r") as zin, \
                        zipfile.ZipFile(tmp_j, "w", zipfile.ZIP_DEFLATED) as zout:
                    for it in zin.infolist():
                        if it.filename == so_entry:
                            zout.writestr(it, so_new)
                        else:
                            zout.writestr(it, zin.read(it.filename))
                os.replace(tmp_j, args.flutter_jar)
                print("added SysV DT_HASH to lib/x86_64/libflutter.so")

    # 2. androidx.core: AppOpsManagerCompat + Android51CompatUtil + NCB ASM 补丁
    vp_aar = find_named_jar(modules_cache, "androidx.versionedparcelable", "versionedparcelable", "1.1.1", "versionedparcelable-1.1.1.aar")
    vp_jar = extract_inner(vp_aar, "vp.jar") if vp_aar else None
    c_core = os.path.join(out, "core")
    compile_java(args.javac, c_core,
                 [os.path.join(src, "AppOpsManagerCompat.java"),
                  os.path.join(src, "Android51CompatUtil.java")],
                 [args.android_jar, core_jar, anno_jar] + ([vp_jar] if vp_jar else []))
    core_map = collect_classes(c_core)
    rewrite_archive(core_aar, core_map, inner_jar="classes.jar",
                    drop_prefixes=("androidx/core/app/AppOpsManagerCompat$",
                                   "androidx/core/app/Android51CompatUtil$"))

    # 编译并运行 PatchNCB (ASM)
    asm_jar = find_asm_jar(args.gradle_home, "asm")
    asm_tree_jar = find_asm_jar(args.gradle_home, "asm-tree")
    assert asm_jar and asm_tree_jar, "未找到 asm / asm-tree jar"
    ncb_cls_dir = os.path.join(out, "ncb_cls")
    os.makedirs(ncb_cls_dir, exist_ok=True)
    subprocess.run([args.javac, "-cp", asm_jar + ";" + asm_tree_jar, "-d", ncb_cls_dir,
                    os.path.join(here, "PatchNCB.java")], check=True)
    ncb_jar_in = os.path.join(out, "core_orig_classes.jar")
    shutil.copy2(core_jar, ncb_jar_in)
    ncb_class_out = os.path.join(out, "NotificationCompatBuilder.class")
    subprocess.run([java_exe, "-cp", ncb_cls_dir + ";" + asm_jar + ";" + asm_tree_jar,
                    "PatchNCB", ncb_jar_in, ncb_class_out], check=True)
    replace_aar_inner_class(core_aar, "classes.jar",
                            "androidx/core/app/NotificationCompatBuilder.class",
                            open(ncb_class_out, "rb").read())
    print("patched NotificationCompatBuilder in core AAR")

    # 2b. androidx.core.view.ViewCompat：API 22 调用 View.getRootWindowInsets() 崩溃修复
    # （Flutter TextInputPlugin.clearTextInputClient 在收起/清空搜索框输入时触发）
    vc_cls_dir = os.path.join(out, "vc_asm")
    os.makedirs(vc_cls_dir, exist_ok=True)
    subprocess.run([args.javac, "-encoding", "UTF-8", "-cp", asm_jar + ";" + asm_tree_jar,
                    "-d", vc_cls_dir, os.path.join(here, "PatchViewCompat.java")], check=True)
    vc_in_jar = os.path.join(out, "core_for_vc_classes.jar")
    with zipfile.ZipFile(core_aar) as zf:
        open(vc_in_jar, "wb").write(zf.read("classes.jar"))
    vc_out_dir = os.path.join(vc_cls_dir, "out")
    os.makedirs(vc_out_dir, exist_ok=True)
    subprocess.run([java_exe, "-cp", vc_cls_dir + ";" + asm_jar + ";" + asm_tree_jar,
                    "PatchViewCompat", vc_in_jar, vc_out_dir], check=True)
    for rel in ("androidx/core/view/ViewCompat.class", "androidx/core/view/ViewCompat$Api23Impl.class"):
        p_cls = os.path.join(vc_out_dir, *rel.split("/"))
        assert os.path.exists(p_cls), "PatchViewCompat 未生成 " + rel
        replace_aar_inner_class(core_aar, "classes.jar", rel, open(p_cls, "rb").read())
    print("patched ViewCompat.getRootWindowInsets in core AAR (API<23 返回 null)")

    # 3. media3-common: WakeLockManager + WifiLockManager（含全部内部类）
    c_m3c = os.path.join(out, "m3c")
    compile_java(args.javac, c_m3c,
                 [os.path.join(src, "WakeLockManager.java"),
                  os.path.join(src, "WifiLockManager.java")],
                 [args.android_jar, m3c_jar])
    m3c_map = collect_classes(c_m3c)
    print("m3c compiled classes:", sorted(m3c_map.keys()))
    m3c_prefixes = ("androidx/media3/common/util/WakeLockManager$",
                    "androidx/media3/common/util/WifiLockManager$")
    rewrite_archive(m3_common_aar, m3c_map, inner_jar="classes.jar", drop_prefixes=m3c_prefixes)

    # 3b. media3-common: ASM 修复 Util.getDisplaySize 在 API 22 调用 Display.getMode() 导致播放选轨崩溃
    util_cls_dir = os.path.join(out, "util_asm")
    os.makedirs(util_cls_dir, exist_ok=True)
    subprocess.run([args.javac, "-encoding", "UTF-8", "-cp", asm_jar, "-d", util_cls_dir,
                    os.path.join(here, "PatchUtilDisplay.java")], check=True)
    m3c_inner_jar = os.path.join(out, "m3c_patched_classes.jar")
    with zipfile.ZipFile(m3_common_aar) as zf:
        open(m3c_inner_jar, "wb").write(zf.read("classes.jar"))
    util_cls_out = os.path.join(util_cls_dir, "Util.class")
    subprocess.run([java_exe, "-cp", util_cls_dir + ";" + asm_jar, "PatchUtilDisplay",
                    m3c_inner_jar, util_cls_out], check=True)
    replace_aar_inner_class(m3_common_aar, "classes.jar",
                            "androidx/media3/common/util/Util.class",
                            open(util_cls_out, "rb").read())
    print("patched Util.getDisplaySize in media3-common AAR (getRealSize instead of API23 getMode)")

    # 4. media3-exoplayer
    c_m3e = os.path.join(out, "m3e")
    compile_java(args.javac, c_m3e,
                 [os.path.join(src, "AudioCapabilitiesReceiver.java"),
                  os.path.join(src, "DefaultSuitableOutputChecker.java")],
                 [args.android_jar, m3c_jar, m3e_jar])
    m3e_map = collect_classes(c_m3e)
    m3e_prefixes = ("androidx/media3/exoplayer/audio/AudioCapabilitiesReceiver$",
                    "androidx/media3/exoplayer/DefaultSuitableOutputChecker$")
    rewrite_archive(m3_exo_aar, m3e_map, inner_jar="classes.jar", drop_prefixes=m3e_prefixes)

    # 4b. media3-exoplayer: 注入 AudioTrack$Builder 兼容类并修复 AudioTrackAudioOutput 的 API23+ 调用
    env_at = dict(os.environ)
    env_at["GRADLE_USER_HOME"] = args.gradle_home
    env_at["JAVAC"] = args.javac
    env_at["ANDROID_JAR"] = args.android_jar
    subprocess.run([sys.executable, os.path.join(here, "patch_audiotrack_api22.py")], env=env_at, check=True)

    # 5. 立即校验写入 AAR 的内部类确实为新版实现
    verify_no_stale_inners(m3_common_aar, "classes.jar",
                           ["androidx/media3/common/util/WakeLockManager",
                            "androidx/media3/common/util/WifiLockManager"])
    with zipfile.ZipFile(m3_common_aar) as z:
        cj = io.BytesIO(z.read("classes.jar"))
    with zipfile.ZipFile(cj) as j:
        for n in j.namelist():
            if (n.startswith("androidx/media3/common/util/WakeLockManager")
                    or n.startswith("androidx/media3/common/util/WifiLockManager")) and n.endswith(".class"):
                b = j.read(n)
                if b"updateWakeLock" in b and b"updateWakeLockSafe" not in b:
                    raise AssertionError("残留旧版 updateWakeLock: " + n)
                if b"updateWifiLock" in b and b"updateWifiLockSafe" not in b:
                    raise AssertionError("残留旧版 updateWifiLock: " + n)
    # 6. x86_64 原生引擎 Maven JAR（Gradle 打包 libflutter.so 的真实来源）补 SysV DT_HASH
    x64_native_jar = find_named_jar(modules_cache, "io.flutter", "x86_64_release",
                                    "1.0.0-0cd610717bde95fd88343c64f81c11ba4e5c0010",
                                    "x86_64_release-1.0.0-0cd610717bde95fd88343c64f81c11ba4e5c0010.jar")
    if not x64_native_jar:
        x64_native_jar = find_artifact_jar_fuzzy(modules_cache, "io.flutter", "x86_64_release", "x86_64_release-")
    if x64_native_jar and os.path.exists(x64_native_jar):
        from elf_needed_patch import patch_elf64_api22
        rewrite_archive(x64_native_jar, {}, drop_prefixes=())  # 确保存在 .orig22 备份
        with zipfile.ZipFile(x64_native_jar + ".orig22") as zf:
            so_orig = zf.read("lib/x86_64/libflutter.so")
        import subprocess as _sp
        _host = "windows-x86_64" if os.name == "nt" else ("darwin-x86_64" if sys.platform == "darwin" else "linux-x86_64")
        _ndk_dir = os.environ.get("ANDROID_NDK_HOME") or os.path.join(sdk, "ndk", "28.2.13676358")
        if not os.path.isdir(_ndk_dir):
            _nd = os.path.join(sdk, "ndk")
            _vers = sorted(d for d in os.listdir(_nd)) if os.path.isdir(_nd) else []
            _ndk_dir = os.path.join(_nd, _vers[-1])
        ndk_strip = os.path.join(_ndk_dir, "toolchains", "llvm", "prebuilt", _host, "bin", "llvm-strip" + exe)
        tf = tempfile.NamedTemporaryFile(suffix=".so", delete=False)
        tf.close()
        try:
            with open(tf.name, "wb") as f:
                f.write(so_orig)
            _sp.run([ndk_strip, tf.name], check=True)
            so_stripped = open(tf.name, "rb").read()
        finally:
            os.remove(tf.name)
        so_new = patch_elf64_api22(so_stripped, extra_needed=("libapi22compat.so",), ensure_sysv=True)
        tmp_j = x64_native_jar + ".tmp"
        with zipfile.ZipFile(x64_native_jar, "r") as zin, \
                zipfile.ZipFile(tmp_j, "w", zipfile.ZIP_DEFLATED) as zout:
            for it in zin.infolist():
                if it.filename == "lib/x86_64/libflutter.so":
                    zout.writestr(it, so_new)
                else:
                    zout.writestr(it, zin.read(it.filename))
        os.replace(tmp_j, x64_native_jar)
        print("patched x86_64_release Maven jar libflutter.so (SysV DT_HASH + libapi22compat.so NEEDED)")

    print("全部补丁注入与内部类校验完成。请执行 gradlew --stop 后重新 flutter build apk。")


if __name__ == "__main__":
    main()
