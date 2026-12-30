import java.io.FileInputStream
import java.util.Properties

plugins {
    id("com.android.application")
    //id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

val keystorePropertiesFile = rootProject.file("key.properties")
val keystoreProperties = Properties()
if (keystorePropertiesFile.exists()) {
    // 用 UTF-8 读取，避免 Windows 非 ASCII 路径（如中文目录）被 Java 默认 ISO-8859-1 读成乱码
    keystorePropertiesFile.inputStream().reader(Charsets.UTF_8).use { keystoreProperties.load(it) }
}

// 按 flutter 传入的 target-platform（-Ptarget-platform=android-arm,android-arm64）
// 决定本机库（Rust 引擎）与 APK abiFilters：token 精确匹配——
// "android-arm" 是 32 位，"android-arm64" 含 "android-arm" 前缀，不能用 contains。
val flutterTargetPlatformTokens: List<String> =
    (project.findProperty("target-platform") as? String)
        ?.split(",")
        ?.map { it.trim() }
        ?.filter { it.isNotEmpty() }
        ?: listOf("android-arm64")
val rustAbis: List<String> = buildList {
    if (flutterTargetPlatformTokens.contains("android-arm")) add("armeabi-v7a")
    if (flutterTargetPlatformTokens.contains("android-arm64")) add("arm64-v8a")
    if (flutterTargetPlatformTokens.contains("android-x64")) add("x86_64")
    if (isEmpty()) add("arm64-v8a")
}

android {
    namespace = "com.snail.ecells.music"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
        // Android 5.1 (API 22) 兼容构建：开启核心库脱糖，把 Map.getOrDefault、
        // List.sort 等 Java 8 默认方法重写到 j$ 兼容实现，避免 NoSuchMethodError。
        isCoreLibraryDesugaringEnabled = true
    }


    defaultConfig {
        // 蜗牛音乐沿用 1.x 的包名（原 Vue+GeckoView 版本同包名，因签名
        // 不同，覆盖安装需先卸载旧版）。
        applicationId = "com.snail.ecells.music"
        // You may update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        // Android 5.1 (API 22) 兼容构建：强制 minSdk 22，依赖库的 minSdk 声明由
        // AndroidManifest.xml 的 tools:overrideLibrary 覆写。
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        // Flutter 3.35+ Gradle 插件会在 build.gradle 处理前自动把
        // abiFilters 设为 armeabi-v7a,arm64-v8a,x86_64(防止 x86 误判),
        // 导致原来的 `+= listOf("arm64-v8a")` 失效、APK 塞进 3 套架构。
        // 必须先 clear() 清掉注入值,再按 flutter 传入的 target-platform
        // 精确设置（--target-platform android-arm → 仅 armeabi-v7a，
        // 老车机 32 位包；默认/ android-arm64 → 仅 arm64-v8a）。
        // 参考: https://docs.flutter.dev/release/breaking-changes/default-abi-filters-android
        ndk {
            abiFilters.clear()
            abiFilters.addAll(rustAbis)
            // Android 5.1 兼容补丁在 .so 文件尾部追加/重定位了 PT_DYNAMIC 与 SysV hash，
            // 禁止 AGP 再用 llvm-strip 重排（否则 strip 按旧节头重写会损坏补丁后的动态表）。
            debugSymbolLevel = "NONE"
        }
    }

    packagingOptions {
        // 已按 Android 5.1 补丁重排 PT_DYNAMIC 的库禁止 llvm-strip 再重排节
        doNotStrip("**/libflutter.so")
        doNotStrip("**/libkugou_engine.so")
    }

    signingConfigs {
        create("release") {
            if (keystorePropertiesFile.exists()) {
                storeFile = file(keystoreProperties.getProperty("storeFile"))
                storePassword = keystoreProperties.getProperty("storePassword")
                keyAlias = keystoreProperties.getProperty("keyAlias")
                keyPassword = keystoreProperties.getProperty("keyPassword")
            }
        }
    }

    // 渲染引擎双变体：skia（老 GPU 稳定）/ impeller（默认，Vulkan）。
    // 仅控制 Manifest 的 io.flutter.embedding.android.EnableImpeller 开关；
    // 包名、签名、versionCode 两变体完全一致，同版本跨变体可直接覆盖安装、
    // 数据保留。构建必须带 --flavor（CI / build_apk.bat 已处理）。
    flavorDimensions += "renderer"
    productFlavors {
        create("skia") {
            dimension = "renderer"
            manifestPlaceholders["enableImpeller"] = "false"
        }
        create("impeller") {
            dimension = "renderer"
            manifestPlaceholders["enableImpeller"] = "true"
        }
    }

    buildTypes {
        release {
            signingConfig = if (keystorePropertiesFile.exists()) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
            // Android 5.1 (API 22) 兼容构建：关闭 R8 混淆/裁剪，避免清单与反射
            // 加载的类（FileProvider、插件类等）被移除导致 ClassNotFoundException。
            isMinifyEnabled = false
            isShrinkResources = false
        }
    }

    lint {
        checkReleaseBuilds = false
        abortOnError = false
    }

    sourceSets {
        getByName("main") {
            jniLibs.srcDirs("src/main/jniLibs")
        }
    }
}
kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}


// JitPack 懒构建不缓存失败结果，避免首次 404 被永久缓存
configurations.all {
    resolutionStrategy {
        cacheChangingModulesFor(0, "seconds")
    }
}

dependencies {
    // SuperLyricApi 3.4 via JitPack，车载歌词广播（Xposed）
    implementation("com.github.HChenX:SuperLyricApi:3.4") {
        isChanging = true
    }
    // Android 12+ 系统启动屏 + API 26-31 兼容层（蜗牛音乐同款启动画面：
    // 彩色背景 + 应用图标，样式见 res/values/styles.xml 的 LaunchTheme）。
    // 用 1.0.1：1.2.0 的 installSplashScreen 改成了 @JvmName 门面静态，
    // 仅适配 Java 调用方，Kotlin 侧无法解析；两者启动屏属性完全一致。
    implementation("androidx.core:core-splashscreen:1.0.1")
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.5")
}

flutter {
    source = "../.."
}

tasks.register<Exec>("cargoBuildArm64") {
    workingDir = file("${project.projectDir}/../../rust")
    commandLine(
        "cargo", "ndk",
        "-t", "arm64-v8a",
        "-o", "../android/app/src/main/jniLibs",
        "build", "--release"
    )
}

tasks.register<Exec>("cargoBuildArm32") {
    workingDir = file("${project.projectDir}/../../rust")
    commandLine(
        "cargo", "ndk",
        "-t", "armeabi-v7a",
        "-o", "../android/app/src/main/jniLibs",
        "build", "--release"
    )
}

tasks.register<Exec>("cargoBuildX8664") {
    workingDir = file("${project.projectDir}/../../rust")
    commandLine(
        "cargo", "ndk",
        "-t", "x86_64",
        "-o", "../android/app/src/main/jniLibs",
        "build", "--release"
    )
    // Android 5.1 (API 22) 兼容：cargo 输出后立即注入 libapi22compat.so 依赖
    doLast {
        project.exec {
            commandLine("python", file("../android51-compat/patch_x64_jnilibs.py").absolutePath)
        }
    }
}

tasks.configureEach {
    if (name.startsWith("merge") && name.endsWith("JniLibFolders")) {
        if (rustAbis.contains("arm64-v8a")) dependsOn("cargoBuildArm64")
        if (rustAbis.contains("armeabi-v7a")) dependsOn("cargoBuildArm32")
        if (rustAbis.contains("x86_64")) dependsOn("cargoBuildX8664")
    }
}
