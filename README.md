<div align="center">

<img src="lib/assets/logo.png" width="120" alt="蜗牛音乐" />

# 蜗牛音乐

**懂你的每一首热爱**

一款支持 Android 5.1（API 22）的音乐播放器（车机 / 平板 / 手机）

GitHub：<https://github.com/serverliujie/snail-music>

</div>

---

## 📥 下载与安装

前往 [Releases](https://github.com/serverliujie/snail-music/releases) 下载最新版本：

| 产物 | 适用设备 |
|------|----------|
| `snail-music-v*-skia-x64.apk` | Android 5.1+ x86_64 设备（如小米平板 2 等 Intel 平板） |

- **应用名称**：蜗牛音乐
- **应用包名**：`com.snail.ecells.music`
- **最低系统版本**：Android 5.1（API 22，`minSdk = 22`）
- 包名与旧版不同，可与旧应用共存安装，互不覆盖数据。

## ✨ 主要功能

- 🎵 **音乐播放**：在线试听、歌单管理、每日推荐、排行榜、电台
- 👥 **多账号**：本机保存多个账号一键切换，歌单 / 收藏 / VIP 状态隔离
- 📝 **歌词**：逐行/逐字歌词、桌面悬浮歌词、车载歌词广播
- 🗣️ **语音点歌**：系统助手/车机语音说出歌名即可点播
- ⬇️ **下载与缓存**：歌曲下载、播放缓存（LRU 自动清理）
- 🔊 **音效**：均衡器、重低音、环绕声、变速播放

## 🛡️ Android 5.1 兼容方案说明

本仓库不是简单修改 `minSdk` 参数，而是针对 Android 5.1（API 22）运行时与 bionic linker 的实际行为，在源码与依赖层完成了功能级重写和适配：

1. **原生 x86_64 路线**：Flutter 引擎与 Rust 音频引擎均编译为原生 `x86_64`，避开 Intel Houdini ARM 转译层导致的 Skia GL 渲染黑屏问题。
2. **ELF 链接器兼容（`android/android51-compat/`）**：
   - 使用新独立 `PT_LOAD` 段注入 SysV `DT_HASH`（API 22 bionic linker 强依赖），完全不改动原有 `PT_LOAD` 的 `filesz/memsz` 边界，确保 `.bss` 段仍由系统清零、避免全局互斥锁死锁；
   - 通过 `libapi22compat.so` 补齐 `getrandom`、`getifaddrs` 等 API 23+ bionic 符号，并由 `MainActivity` 在引擎加载前预加载。
3. **Media3 1.9.2 兼容补丁**：
   - 注入 `android.media.AudioTrack$Builder` 兼容 shim（内部回落到 API 9 传统构造器），修复 `AudioTrackAudioOutputProvider` 崩溃；
   - 用 ASM 为 `AudioTrackAudioOutput` 未受保护的 API 23+ 方法补齐版本分支；
   - 重写 `Util.getDisplaySize` 改用 `Display.getRealSize`，避免 `Display.getMode()` 的 `NoSuchMethodError`；
   - 适配 `WakeLockManager`、`WifiLockManager` 等类在 API 22 下的系统接口差异。
4. **androidx.core 1.18.0 兼容补丁**：修复通知构建中 `IconCompat.loadDrawable` 间接引用 `android.graphics.drawable.Icon` 导致 `NoClassDefFoundError`（该错误属于 `Error`，普通 `catch(Exception)` 捕获不到），改用 `getBitmap()` / `getResId()` 安全路径；同时适配 `AppOpsManagerCompat`。
5. **显式 `minSdk = 22` 与关闭 R8**：`build.gradle.kts` 直接固定 `minSdk = 22`（不依赖本机 `local.properties`），并在 `AndroidManifest.xml` 通过 `tools:overrideLibrary` 放行依赖库声明的更高 minSdk；release 关闭混淆与资源裁剪，避免反射类丢失。

## 🛠️ 从源码构建（Android 5.1 x86_64）

### 环境要求

- Flutter SDK 3.44.x（含 `android-x64` 引擎产物）、JDK 17
- Android SDK Platform 36、Android NDK `28.2.13676358`（或环境变量 `ANDROID_NDK_HOME` 指定版本）
- Rust 工具链：`cargo`、`cargo-ndk`、`rustup target add x86_64-linux-android`
- Python 3（运行兼容补丁脚本）

### 一键构建（Windows）

先配置好环境变量 `ANDROID_HOME`、`JAVA_HOME`（可选 `GRADLE_USER_HOME`、`CARGO_HOME`），然后执行：

```bat
build_android51_x64.bat
```

或手动分步执行：

```bash
git clone https://github.com/serverliujie/snail-music.git
cd snail-music
flutter pub get
python android/android51-compat/apply_patches.py
flutter build apk --release --flavor skia --target-platform android-x64 \
  --dart-define=APP_RENDERER=skia --dart-define=APP_ABI=x64
```

构建产物默认位于 `build/app/outputs/flutter-apk/app-skia-release.apk`；一键脚本还会输出副本到 `dist/snail-music-v<version>-skia-x64.apk`。

> 兼容补丁脚本 `apply_patches.py` 会备份并改写本机 Gradle/Flutter 缓存中的相关 AAR/JAR（`.orig22` 为原始备份），不影响其它工程源码。
>
> 正式签名：在 `android/key.properties` 中配置你自己的 `storeFile/storePassword/keyAlias/keyPassword` 即可用正式签名打包；未配置时回退 debug 签名。`key.properties` 与 `*.keystore` 均已在 `.gitignore` 中排除。

## 👤 项目与维护

- 维护者：**serverliujie**（<https://github.com/serverliujie>）
- 仓库：<https://github.com/serverliujie/snail-music>
- 本项目为开源音乐播放器二次开发版本，针对 Android 5.1（API 22）与 x86_64 平板做了深度兼容适配。

## 📄 声明

本项目仅供学习交流使用，请于下载后 24 小时内删除。音乐版权归属原作者及平台所有，请支持正版音乐。
