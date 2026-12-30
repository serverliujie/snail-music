#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
给 media3-exoplayer-1.9.2.aar 打 Android 5.1 (API 22) 音频输出兼容补丁：
1. 注入 android/media/AudioTrack$Builder.class 兼容 shim（build() 内部走 API 9 的
   AudioTrack(streamType, sampleRate, channelMask, encoding, bufferSize, mode, sessionId)
   传统构造器）。Android 5.1 BootClassLoader 没有该类，会回落到应用 ClassLoader 加载它。
2. ASM 修复 AudioTrackAudioOutput 中 4 个未做版本保护的 API 23+ 调用。
在当前 AAR（非 .orig22）基础上原地改写 classes.jar，保留已注入的其它补丁。
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

here = os.path.dirname(os.path.abspath(__file__))


def find_file(base, name):
    for dp, _, fs in os.walk(base):
        for f in fs:
            if f == name:
                return os.path.join(dp, f)
    return None


def find_m3e_aar(gradle_home):
    base = os.path.join(gradle_home, "caches", "modules-2", "files-2.1",
                        "androidx.media3", "media3-exoplayer", "1.9.2")
    return find_file(base, "media3-exoplayer-1.9.2.aar")


SHIM_OUTER_JAVA = r'''package android.media;

import android.content.Context;

public class AudioTrack {
    public AudioTrack(int streamType, int sampleRateInHz, int channelConfig, int audioFormat,
                      int bufferSizeInBytes, int mode, int sessionId) {
    }

    public static class Builder {
        private AudioAttributes attributes;
        private AudioFormat format;
        private int transferMode = 1; // MODE_STREAM
        private int bufferSizeInBytes = 0;
        private int sessionId = 0;
        private Context context;
        private boolean offloadedPlayback = false;

        public Builder setAudioAttributes(AudioAttributes attributes) {
            this.attributes = attributes;
            return this;
        }

        public Builder setAudioFormat(AudioFormat format) {
            this.format = format;
            return this;
        }

        public Builder setTransferMode(int transferMode) {
            this.transferMode = transferMode;
            return this;
        }

        public Builder setBufferSizeInBytes(int bufferSizeInBytes) {
            this.bufferSizeInBytes = bufferSizeInBytes;
            return this;
        }

        public Builder setSessionId(int sessionId) {
            this.sessionId = sessionId < 0 ? 0 : sessionId;
            return this;
        }

        public Builder setContext(Context context) {
            this.context = context;
            return this;
        }

        public Builder setOffloadedPlayback(boolean offloadedPlayback) {
            this.offloadedPlayback = offloadedPlayback;
            return this;
        }

        private static int usageToStreamType(int usage) {
            switch (usage) {
                case 0: // USAGE_UNKNOWN -> media
                case 1: // USAGE_MEDIA
                    return 3; // STREAM_MUSIC
                case 2: // USAGE_VOICE_COMMUNICATION
                    return 0; // STREAM_VOICE_CALL
                case 4: // USAGE_ALARM
                    return 4; // STREAM_ALARM
                case 5: // USAGE_NOTIFICATION
                    return 5; // STREAM_NOTIFICATION
                case 6: // USAGE_NOTIFICATION_RINGTONE
                    return 2; // STREAM_RING
                case 7: // USAGE_SYSTEM
                    return 1; // STREAM_SYSTEM
                default:
                    return 3;
            }
        }

        private int resolveChannelMask(int encoding) {
            if (format != null) {
                try {
                    java.lang.reflect.Method m = format.getClass().getMethod("getChannelMask");
                    Object v = m.invoke(format);
                    if (v instanceof Integer) {
                        int mask = (Integer) v;
                        if (mask != 0) return mask;
                    }
                } catch (Throwable ignored) {
                }
            }
            return 12; // CHANNEL_OUT_STEREO (0xC)
        }

        public AudioTrack build() {
            int sampleRate = format != null ? format.getSampleRate() : 44100;
            int encoding = format != null ? format.getEncoding() : 2;
            if (encoding == 0) encoding = 2; // ENCODING_PCM_16BIT
            int channelMask = resolveChannelMask(encoding);
            int streamType = attributes != null ? usageToStreamType(attributes.getUsage()) : 3;
            int buffer = bufferSizeInBytes > 0 ? bufferSizeInBytes : (sampleRate * 2);
            int mode = transferMode == 0 ? 0 : 1; // 兼容 API22 只支持 MODE_STREAM/MODE_STATIC
            if (offloadedPlayback && mode == 1) {
                // API 22 不支持 offload AudioTrack.Builder，回落普通流式输出
                mode = 1;
            }
            return new AudioTrack(streamType, sampleRate, channelMask, encoding, buffer, mode, sessionId);
        }
    }
}
'''


def main():
    gradle_home = os.environ.get("GRADLE_USER_HOME", os.path.expanduser("~/.gradle"))
    java_home = os.environ.get("JAVA_HOME")
    javac = (os.environ.get("JAVAC")
             or (os.path.join(java_home, "bin", "javac.exe" if os.name == "nt" else "javac") if java_home else None)
             or shutil.which("javac"))
    assert javac and os.path.exists(javac), "找不到 javac，请设置 JAVA_HOME 或 JAVAC"
    java_exe_name = "java.exe" if os.name == "nt" else "java"
    java = os.path.join(os.path.dirname(javac), java_exe_name)
    sdk = (os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
           or os.path.join(os.path.expanduser("~"), "AppData", "Local", "Android", "Sdk"))
    plat_root = os.path.join(sdk, "platforms")
    android_jar = os.environ.get("ANDROID_JAR") or os.path.join(plat_root, "android-36", "android.jar")
    if not os.path.exists(android_jar) and os.path.isdir(plat_root):
        plats = sorted(d for d in os.listdir(plat_root) if os.path.exists(os.path.join(plat_root, d, "android.jar")))
        assert plats, "未找到 platforms/android-*/android.jar"
        android_jar = os.path.join(plat_root, plats[-1], "android.jar")

    aar = find_m3e_aar(gradle_home)
    assert aar and os.path.exists(aar), "找不到 media3-exoplayer-1.9.2.aar"
    asm_jar = find_file(os.path.join(gradle_home, "caches", "modules-2", "files-2.1", "org.ow2.asm", "asm"), "asm-9.6.jar")
    asm_tree_jar = find_file(os.path.join(gradle_home, "caches", "modules-2", "files-2.1", "org.ow2.asm", "asm-tree"), "asm-tree-9.6.jar")
    assert asm_jar and asm_tree_jar, "找不到 asm / asm-tree jar"

    work = tempfile.mkdtemp(prefix="a51_at_patch_")
    # 1. ASM patch AudioTrackAudioOutput
    with zipfile.ZipFile(aar) as zf:
        classes_jar_bytes = zf.read("classes.jar")
    jar_in_path = os.path.join(work, "in_classes.jar")
    open(jar_in_path, "wb").write(classes_jar_bytes)
    out_class_path = os.path.join(work, "AudioTrackAudioOutput.class")

    # 从当前 classes.jar 抽出 AudioTrackAudioOutput.class
    with zipfile.ZipFile(io.BytesIO(classes_jar_bytes)) as zj:
        atao_bytes = zj.read("androidx/media3/exoplayer/audio/AudioTrackAudioOutput.class")
    atao_in = os.path.join(work, "AudioTrackAudioOutput_in.class")
    open(atao_in, "wb").write(atao_bytes)

    p_cls = os.path.join(work, "asm_cls")
    os.makedirs(p_cls, exist_ok=True)
    cp_asm = asm_jar + ";" + asm_tree_jar
    subprocess.run([javac, "-encoding", "UTF-8", "-cp", cp_asm, "-d", p_cls,
                    os.path.join(here, "PatchAudioTrackOutput.java")], check=True)
    subprocess.run([java, "-cp", p_cls + ";" + cp_asm, "PatchAudioTrackOutput", atao_in, out_class_path], check=True)

    # 2. compile AudioTrack$Builder shim
    shim_src_dir = os.path.join(work, "shim_src")
    pkg_dir = os.path.join(shim_src_dir, "android", "media")
    os.makedirs(pkg_dir, exist_ok=True)
    open(os.path.join(pkg_dir, "AudioTrack.java"), "w", encoding="utf-8").write(SHIM_OUTER_JAVA)
    shim_cls_dir = os.path.join(work, "shim_cls")
    os.makedirs(shim_cls_dir, exist_ok=True)
    subprocess.run([javac, "-encoding", "UTF-8", "-cp", android_jar, "-d", shim_cls_dir,
                    os.path.join(pkg_dir, "AudioTrack.java")], check=True)
    builder_cls_path = os.path.join(shim_cls_dir, "android", "media", "AudioTrack$Builder.class")
    assert os.path.exists(builder_cls_path), "未生成 AudioTrack$Builder.class"

    entries = {
        "android/media/AudioTrack$Builder.class": open(builder_cls_path, "rb").read(),
        "androidx/media3/exoplayer/audio/AudioTrackAudioOutput.class": open(out_class_path, "rb").read(),
    }
    sys.path.insert(0, here)
    from apply_patches import rebuild_jar_bytes
    new_jar = rebuild_jar_bytes(classes_jar_bytes, entries)
    tmp_aar = aar + ".tmp"
    with zipfile.ZipFile(aar) as zin, zipfile.ZipFile(tmp_aar, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "classes.jar":
                zout.writestr(item, new_jar)
            else:
                zout.writestr(item, zin.read(item.filename))
    os.replace(tmp_aar, aar)
    print("patched media3-exoplayer AAR: added AudioTrack$Builder shim + fixed AudioTrackAudioOutput API22 methods")


if __name__ == "__main__":
    main()
