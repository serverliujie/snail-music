#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
蜗牛音乐 Android 5.1 (API 22) / x86_64 一键构建脚本

流程：
1. 执行 android/android51-compat/apply_patches.py，向 Gradle/Flutter 缓存中的
   flutter_embedding / core / media3 / x86_64_release 原生库注入 API 22 兼容实现与
   SysV DT_HASH（每次从 .orig22 原始备份重建，幂等可重复执行）。
2. 停止 Gradle daemon，避免守护进程持有打补丁前的 AAR/JAR 缓存。
3. 以 skia flavor + android-x64 编译 release APK（原生 x86_64，不依赖 ARM 转译）。
4. 将产物复制到 dist/snail-music-v<version>-skia-x64.apk。

环境变量要求（也可在调用前自行 export/set）：
  ANDROID_HOME        Android SDK 根目录
  JAVA_HOME           JDK 17 根目录
  GRADLE_USER_HOME    Gradle 缓存目录（可选，默认 ~/.gradle）
  CARGO_HOME / Rust   cargo 已加入 PATH，且已安装 rustup target x86_64-linux-android
                      与 cargo-ndk（cargo install cargo-ndk）
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd, cwd=ROOT, env=None):
    cmd = [str(c) for c in cmd]
    if os.name == "nt" and cmd[0].lower().endswith((".bat", ".cmd")):
        cmd = [os.environ.get("COMSPEC", "cmd.exe"), "/c"] + cmd
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, env=env, check=True)


def read_version():
    text = open(os.path.join(ROOT, "pubspec.yaml"), "r", encoding="utf-8").read()
    m = re.search(r"^version:\s*([0-9]+\.[0-9]+\.[0-9]+)", text, re.M)
    return m.group(1) if m else "1.0.0"


def main():
    ap = argparse.ArgumentParser(description="构建蜗牛音乐 Android 5.1 x86_64 包")
    ap.add_argument("--skip-patch", action="store_true", help="跳过依赖缓存补丁注入")
    args, extra_flutter_args = ap.parse_known_args()

    env = os.environ.copy()
    sdk = env.get("ANDROID_HOME") or env.get("ANDROID_SDK_ROOT")
    if sdk and not env.get("ANDROID_HOME"):
        env["ANDROID_HOME"] = sdk

    if not args.skip_patch:
        run([sys.executable, os.path.join(ROOT, "android", "android51-compat", "apply_patches.py")], env=env)

    gradlew = os.path.join(ROOT, "android", "gradlew.bat" if os.name == "nt" else "gradlew")
    try:
        run([gradlew, "--stop"], cwd=os.path.join(ROOT, "android"), env=env)
    except Exception as exc:
        print("warning: gradlew --stop failed (ignored):", exc)

    flutter = shutil.which("flutter", path=env.get("PATH")) or "flutter"
    build_cmd = [
        flutter, "build", "apk", "--release",
        "--flavor", "skia",
        "--target-platform", "android-x64",
        "--dart-define=APP_RENDERER=skia",
        "--dart-define=APP_ABI=x64",
    ] + list(extra_flutter_args)
    run(build_cmd, env=env)

    src = os.path.join(ROOT, "build", "app", "outputs", "flutter-apk", "app-skia-release.apk")
    if not os.path.exists(src):
        raise SystemExit("未找到构建产物: " + src)
    dist_dir = os.path.join(ROOT, "dist")
    os.makedirs(dist_dir, exist_ok=True)
    dst = os.path.join(dist_dir, f"snail-music-v{read_version()}-skia-x64.apk")
    shutil.copy2(src, dst)
    print("\nAPK 输出:", dst)


if __name__ == "__main__":
    main()
