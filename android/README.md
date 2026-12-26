# 题迹 CodeTrace · Android 版

把桌面版前端原样打包进 WebView，并内置一个本地 HTTP 服务承载 API。前端代码、页面结构、视觉风格和交互逻辑与桌面版一致，只增加了移动端触控与窄屏适配。布局为**仪表盘首页 + 提交详情页**，支持**手机本地模式**和**连接电脑模式**两种工作方式。

## 本次确认的需求

| 项目 | 确认结果 |
| --- | --- |
| 应用功能 | CodeTrace 手机伴侣：查看提交时间线、统计、详情与复盘 |
| 页面布局 | 仪表盘首页 + 提交详情页（WebView 承载现有前端） |
| 权限 | INTERNET + ACCESS_NETWORK_STATE；本地存储使用应用私有目录，Android 9 及以下保留旧存储权限声明 |
| 兼容范围 | Android 5.0（API 21）及以上，纯 Java/Kotlin 字节码，不依赖特定 CPU 架构 |

应用标识：`com.codetrace.mobile`；版本名：`1.0.2`；版本号：`3`。

## 生成 APK

> 说明：GitHub 仓库**不含** `android/toolchain/`（JDK/Gradle/SDK 约 1.4 GB，未纳入版本库）与签名密钥。
> 新机器按下面步骤准备环境后即可构建；国内网络已通过阿里云 Maven + 腾讯云 Gradle 镜像加速。

**环境要求：** JDK 17、Gradle 8.7、Android SDK（platform 35 + build-tools 35.0.0）。

**签名：** 首次构建前先准备密钥库（未入库，需自建）：

```bash
cd android
keytool -genkeypair -v -keystore codetrace.jks -keyalg RSA -keysize 2048 \
        -validity 10000 -alias codetrace \
        -storepass your-password -keypass your-password \
        -dname "CN=CodeTrace Mobile, OU=Personal, O=CodeTrace, L=Beijing, ST=Beijing, C=CN"
cp keystore.properties.example keystore.properties   # 然后填入上面的密码
cp local.properties.example local.properties          # 改成你的 sdk.dir
```

**构建：**

```bash
# 方式一：用系统 Gradle
cd android
gradle assembleRelease

# 方式二：Android Studio 直接打开 android/ 目录，Build → Generate Signed APK
```

**APK 输出路径：** `android/app/build/outputs/apk/release/app-release.apk`

> 用 Android Studio 签名时选 Build 菜单里的 Generate Signed APK，密钥库填上面生成的 `codetrace.jks`。

## 签名信息

- 密钥库：`android/codetrace.jks`
- 别名：`codetrace`
- 有效期：10000 天，RSA 2048，SHA256withRSA
- 配置：`android/keystore.properties`（含本机密码，仅用于本地构建，勿提交到公开仓库）
- 签名方式：Gradle `signingConfigs.release`，`assembleRelease` 输出即为已签名 APK

验证签名：

```bash
export JAVA_HOME="$PWD/toolchain/jdk/jdk-17.0.2"
export PATH="$JAVA_HOME/bin:$PATH"
toolchain/sdk/build-tools/35.0.0/apksigner.bat verify --verbose --print-certs \
  app/build/outputs/apk/release/app-release.apk
```

输出应包含 `Verifies` 与证书指纹，且 `v1/v2/v3 scheme` 中至少 v2 为 true。

## 验证要点

1. `apksigner verify` 通过，`keytool -list -v -keystore codetrace.jks` 能看到别名 `codetrace`
2. 用 `aapt dump badging app-release.apk` 检查 `package: name='com.codetrace.mobile'`、`versionCode='3'`、`versionName='1.0.2'`、`sdkVersion:'21'`
3. 安装：`adb install -r app-release.apk`（或在手机文件管理器中点击 APK，允许安装未知来源）
4. 首次打开为空数据（不含任何预置提交记录）；若时间线空白属正常，可在应用内同步 Codeforces 或导入数据 zip
5. 切到「连接与数据」测试连接电脑：电脑需启动 CodeTrace，手机与电脑在同一局域网；端点形如 `http://192.168.x.x:8787`
6. 断网后重开应用，应能显示本地缓存数据

## 两种运行模式

点右下角「连接与数据」切换：

| 模式 | 数据位置 | 是否依赖电脑 | 功能 |
| --- | --- | --- | --- |
| 手机本地（默认） | 手机应用私有目录 `files/codetrace/data` | 否 | 归档、时间线、统计、详情/diff、删除/回收站/永久删除、黑名单、时间校正、设置、样例、离线复盘分析、基础 Codeforces 同步 |
| 连接电脑 | 电脑上的 `data/` | 是，同一局域网且电脑已启动 CodeTrace | 原桌面版全部功能：AI 补丁、Docker/本地沙箱、完整复盘报告、WebSocket 实时同步日志 |

切换后页面会自动重载；WebView 始终访问 `http://127.0.0.1:8787/`，由应用内服务决定是本地处理还是转发到电脑。

## 数据与跨设备

- APK 只内置空的仓库骨架（`initial-data.zip` 不含任何提交记录），首次安装后时间线为空；历史提交需自行同步或导入数据 zip
- 从 1.0.0 升级时，若手机里的仓库仍是旧安装包误带的原封快照，会自动清理为空，不会保留那几条预置记录
- 「连接与数据」里可导出/导入 zip，内容与桌面项目 `data/` 一致：`submissions-repo/`、`index/`、`testdata/`
- 手机导出的 zip 可直接解压覆盖电脑项目里的 `data/`，电脑改完的数据也可打包导回手机
- 本地 Git 实现只处理松散对象；桌面仓库没有 packfile，因此两边格式互通
- 255 MB 的 Codeforces 缓存不带入 APK；需要时在桌面端重新同步即可

### 「从 zip 导入数据」导入的是哪种 zip？在哪？

导入的 zip 是一个 **CodeTrace 数据归档包**，导入时会校验压缩包内必须存在 `submissions-repo/.git`（否则报「不是 CodeTrace 数据」）。合法的 zip 有两个来源：

1. **电脑端一键生成**：在桌面项目根目录 `E:\Application\CodeTrace` 下双击 `make-data-zip.bat`，会把 `data/` 打包成 `codetrace-data.zip`（含 `submissions-repo/`、`index/`、`testdata/`）。这就是最直接的「可导入 zip」。
2. **手机端导出/快捷生成**：在「连接与数据」里：
   - 「导出数据为 zip」→ 走系统文件选择器，存到你想放的位置；
   - 「快捷生成 zip（一键打包并分享）」→ 直接把手机当前数据打成 `codetrace-data.zip` 并弹出系统分享面板，无需手动选路径，可保存到文件或发送到电脑。

把上面任一种 zip 传到手机，再点「从 zip 导入数据」选择它即可完成迁移。

## 移动端适配

- `viewport` + 窄屏媒体查询：导航横向滚动、筛选与表单单列、卡片与表格可横向滚动
- 全面屏/打孔屏安全区：适配 Android 15 强制 edge-to-edge，显式处理状态栏、挖孔（displayCutout）、导航栏与输入法内边距，横竖屏切换自动重算
- 触控目标最小 40px、复选框放大、去掉点击高亮闪烁
- 首屏分页量由前端自己控制，长列表不会一次渲染过多
- 同步页的 WebSocket 在 WebView 中映射为 `POST /api/sync`，事件形状不变

## 目录结构

```
android/
├─ toolchain/                   随附 JDK / Gradle / Android SDK / build-tools
├─ codetrace.jks + keystore.properties  自签名密钥与签名配置
├─ local.properties             SDK 路径
├─ settings.gradle / build.gradle / gradle.properties
├─ gradle/wrapper/gradle-wrapper.properties  指向腾讯云 Gradle 镜像
└─ app/
   ├─ build.gradle / proguard-rules.pro
   └─ src/main/
      ├─ AndroidManifest.xml    权限、明文流量、启动入口
      ├─ res/                   主题与各密度 PNG 图标
      ├─ assets/www/            原前端三件套 + mobile-shim.js
      ├─ assets/initial-data.zip 空仓库骨架（不含提交记录）
      └─ java/com/codetrace/mobile/
         ├─ MainActivity.kt      WebView 容器 + 首次解包
         ├─ LocalServer.kt       127.0.0.1:8787 本地服务 / 远程代理
         ├─ LocalApi.kt          本地模式 API 实现
         ├─ GitRepo.kt           Git 松散对象兼容层
         ├─ IndexDb.kt           SQLite 索引
         ├─ Bridge.kt            JS 桥
         └─ SettingsActivity.kt  模式切换与数据导入导出
```

## 已知限制

- 本地模式不运行代码沙箱，复盘补丁只做历史版本静态对照；需要沙箱/AI 时切到连接电脑模式
- 本地模式不支持 `git apply --check` 预验证，也不可自动应用补丁
- 本地模式同步 Codeforces 只拉 `user.status`，不抓源码；完整源码同步请用桌面端
- WebSocket 在 WebView 里由 POST 模拟，实时进度粒度较粗
- 自签名证书不会被 Google Play 信任；侧载安装需在手机上允许「安装未知来源应用」
