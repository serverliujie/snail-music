# 蜗牛音乐发版清单

## 1. 修改版本号（两处同步）

| 文件 | 修改项 |
|---|---|
| `pubspec.yaml` | `version: X.Y.Z+N` |
| `lib/config/app_config.dart` | `appVersion = 'X.Y.Z'`、`appVersionCode = 'N'` |

`versionCode` 口径：`X*1000000 + Y*1000 + Z`。

## 2. 构建并真机验证

1. 配置 `android/key.properties`（不入库）指向正式 keystore。
2. 运行 `build_android51_x64.bat`，产出 `dist/snail-music-vX.Y.Z-skia-x64.apk`。
3. 在 Android 5.1 真机上用 `adb install` 安装，并用 `adb shell am start -n com.snail.ecells.music/.MainActivity` 启动验证播放。

## 3. 发布 GitHub Release

发布仓库：<https://github.com/serverliujie/snail-music>

应用内“检查更新”固定读取 `AppConfig.githubRepoOwner/githubRepoName`（即 `serverliujie/snail-music`）的 Releases，并优先匹配同时包含 `-skia` 与 `-x64` 的 APK 附件。

```bash
git tag vX.Y.Z
git push origin vX.Y.Z
gh release create vX.Y.Z dist/snail-music-vX.Y.Z-skia-x64.apk --title "蜗牛音乐 vX.Y.Z" --notes "更新说明"
```
