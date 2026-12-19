# 上传到 GitHub 指南

本目录 `CodeTrace-github/` 是从原项目 `E:/Application/CodeTrace` 生成的**干净副本**，已剔除所有不应公开的内容，可直接上传。原项目未做任何改动。

## 已剔除的内容（不泄露信息、不臃肿）

| 内容                                                 | 原因                                                          |
| -------------------------------------------------- | ----------------------------------------------------------- |
| `data/`                                            | 运行期数据，含个人洛谷/Codeforces 提交记录、提交 ID、时间、判题结果                   |
| `android/app/src/main/assets/initial-data.zip`（原版） | 是 `data/` 的快照，含 190 条个人提交；已替换为**空骨架**（仅 `.git` 目录结构，703 字节） |
| `android/codetrace.jks` + `keystore.properties`    | 签名私钥与密码，严禁公开                                                |
| `android/toolchain/`                               | JDK/Gradle/SDK 约 1.4 GB 构建工具                                |
| `portable/`                                        | 便携版 Git 约 132 MB                                            |
| `dist/`、`build/`、`CodeTrace-*.exe`、`*.sha256`      | 构建产物                                                        |
| `codetrace-data.zip`、`pick`                        | 打包产物与误生成的垃圾文件                                               |

以上均已写入 `.gitignore`，后续也不会被 `git add` 误加。

## 新机 clone 后如何跑起来

### 后端（桌面版）

```bash
git clone <你的仓库地址>
cd CodeTrace
cd backend
python -m pip install -r requirements.txt
python -m app            # 打开 http://127.0.0.1:8787
```

需要 Python 3.10+ 与本机安装 Git。Windows 下也可直接双击 `run.bat`。

### Android APK

见 `android/README.md`。需要 JDK 17 + Gradle 8.7 + Android SDK（platform 35）。签名密钥需自建（`android/keystore.properties.example` 有说明）。首次安装 APK 后是空数据，可在 App 内同步 Codeforces 或导入 zip。

## 上传步骤（在 GitHub 网页或命令行）

### 方法一：命令行（推荐）

```bash
cd E:/Application/CodeTrace-github

git init
git add -A
git commit -m "init: CodeTrace local-first OJ retro workbench"

# 在 GitHub 网页新建一个空仓库（不要勾选 README/.gitignore/License），拿到地址后：
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git branch -M main
git push -u origin main
```

### 方法二：GitHub Desktop / 网页拖拽

1. 打开 github.com → New repository，仓库名例如 `CodeTrace`，可见性选 **Public**，不要勾选初始化文件。
2. 进入仓库页，把 `CodeTrace-github/` 里的文件**拖拽上传**（或用 "uploading an existing file"）。
3. 提交即可。

## 上传前最后自查清单

- [x] `git status` 里没有 `data/`、`portable/`、`toolchain/`、`.jks`、`keystore.properties`
- [x] `initial-data.zip` 是 703 字节的空骨架（不是 118 KB 的个人数据版）
- [x] 没有出现你的洛谷/CF 用户名、提交 ID、邮箱
- [x] 仓库可见性符合预期（Public / Private）
