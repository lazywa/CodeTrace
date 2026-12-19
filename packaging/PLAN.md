# CodeTrace 发行方案（packaging/PLAN.md）

本文记录打包通道的取舍、风险与发布纪律。构建脚本见 `build.py`，PyInstaller 配置见 `codetrace.spec`。

## 1. 两种形态的取舍

| 维度 | onedir（绿色便携 zip） | onefile（单文件 exe） |
| --- | --- | --- |
| 产物 | `CodeTrace-<version>-win-x64.zip`，解压双击即用 | `CodeTrace-<version>-win-x64.exe`，拷一个文件就能跑 |
| 启动速度 | 快（无需解压到临时目录） | 慢 3–10 秒（每次启动自解压到 `%TEMP%`） |
| 体积 | 约 17 MB（压缩后） | 约 25 MB（自解压壳 + 引导） |
| 依赖可见性 | 依赖目录直接可读，排障方便 | 全塞进一个文件，出问题只能靠日志 |
| 杀软误报面 | 中等（大量 DLL + 启动器） | 较高（自解压 + 释放可执行，是典型木马行为特征） |
| 升级/回滚 | 解压覆盖即可，目录可并存 | 单文件覆盖，旧版需自行备份 |
| 适用场景 | **主发布通道**：本地工作台、可校验、易排障 | 图省事的“发一个 exe 给别人”场景 |

**结论：主通道是 onedir 绿色 zip。** 本项目是开发者/进阶用户工具的定位，用户能解压、能看目录、能核对 `.sha256`；onefile 只是补充通道，不作为默认。

`--target` 默认 `onedir`；`--target both` 一次性出两种形态，便于对照发布。

## 2. 构建流程

```
python packaging/build.py                       # 默认 onedir：PyInstaller -> dist/CodeTrace/ -> zip + sha256
python packaging/build.py --target onefile      # 单文件 exe + sha256
python packaging/build.py --target both         # 两种都出
python packaging/build.py --skip-exe --wheel    # 只打 pip wheel（开发者通道，--no-deps 不联网）
python packaging/build.py --publish             # onedir 之上：同步 dist/CodeTrace-<version>/ 运行目录 + 扩展包
```

- PyInstaller 缺失时不崩溃：给出 `python -m pip install pyinstaller` 的提示并跳过 exe 构建，wheel / publish 仍可继续。
- 图标 `codetrace.ico` 不存在时，`build.py` 会调用 `generate_icon.py`（纯标准库）自动生成。
- Windows 版本资源由 `file_version.txt` 注入，右键属性可见版本号。
- 所有产物都写 `.sha256` 旁路文件（`hex  filename` 格式），发布时随包给出。
- 打包只用标准库：`zipfile`、`shutil`、`hashlib`、`subprocess`、`argparse`；不引入额外 Python 依赖。

## 3. 签名与杀软风险

未签名是现实：`pyinstaller` 产出的 exe 通常没有代码签名证书，Windows SmartScreen 会警告“未知发布者”，部分杀软会误报。对策：

1. **发布包附带 SHA256**：用户可自行核对，至少能证明文件在传输中未被篡改。
2. **优先分发 zip**：解压后的 exe 是原始文件，部分杀软对“目录内启动”比对“单文件自解压”误报更少。
3. **如实描述**：README 和发布说明里明确“未签名的本地工具，首次运行可能被 SmartScreen/杀软拦截”，不要让用户以为是中毒。
4. **签名（可选，未启用）**：若有 EV/OV 代码签名证书，可在 `build.py` 产物后用 `signtool sign /fd SHA256` 对 exe 签名，再重新计算 `.sha256`。签名能显著降低误报，但需要证书成本，当前项目不做。
5. **不要为了让杀软闭嘴而加壳/混淆**：那只会加重“恶意软件”特征，且违背本地优先、可审计的定位。

## 4. 发布检查清单

- [ ] `backend/app/config.py` 的 `APP_VERSION` 与 `build.py` 读到的版本一致（默认回退 `0.1.0`）
- [ ] `python packaging/build.py --target both --publish` 成功，无 ERROR
- [ ] `dist/` 下存在：`.exe`、`.zip`、`.exe.sha256`、`.zip.sha256`、`CodeTrace-<version>/`、`codetrace-extension-<version>.zip`
- [ ] 校验：`certutil -hashfile <file> SHA256`（Windows）或 `sha256sum -c`，与 `.sha256` 一致
- [ ] 绿色版解压后双击 `CodeTrace.exe`，浏览器自动打开 `127.0.0.1:8787`
- [ ] `CodeTrace.exe --check` 输出环境报告，缺依赖时提示清晰
- [ ] 前端静态资源确实打进包内（从 `sys._MEIPASS/static` 读取），页面正常显示
- [ ] 示例数据载入 → 复盘 → 补丁 → 沙箱 → 报告导出，主链路跑通
- [ ] 扩展加载成功；洛谷页面点收录，抓不到字段时明确报错而非上传错误数据
- [ ] 抓包确认扩展只 POST 到 `127.0.0.1:8787/api/import`，无任何站外请求
- [ ] README 的安装说明、产物表格与实际文件名对得上
- [ ] Git 工作区干净，`dist/`、`build/`、`*.spec` 之外的临时文件已清理

## 5. 版本与数据兼容承诺

- **版本号语义**：`MAJOR.MINOR.PATCH`。MAJOR 变更多表示数据格式不兼容；MINOR 增加功能；PATCH 修 bug。
- **仓库即真相**：`data/submissions-repo/` 是真正的 Git 仓库；`data/index/index.sqlite` 只是查询索引。任何版本都可以用 `POST /api/reindex` 从 Git 历史完整重建索引。
- **向后兼容**：新版本必须能读取旧版本写下的 commit message body（结构化元数据），不删除、不重写历史提交。
- **向前兼容**：新增元数据字段只能是“可选、有默认值”；旧版本遇到新字段应忽略而非崩溃。
- **数据目录可迁移**：设置 `CODETRACE_HOME` 可整体挪走 `data/`；升级不会静默改动用户数据。
- **失败可回滚**：若某次升级导致索引不兼容，用户可删除索引并从 Git 重建，原始提交与源码不丢。
- **沙箱样例**：`data/testdata/` 的 JSON 格式保持稳定；扩展推送的 `samples` 字段沿用 `[{input, output}]`。

## 6. 已知限制

- 发行版不自带 Git / Python / Node / g++ / Docker；这些是运行期依赖，由 `envcheck` 检测并在界面显示。
- 无 Docker 时沙箱降级为本地子进程通道（弱隔离），界面会明确标注，不假装安全沙箱。
- 洛谷不做服务端抓取：只接受扩展单向推送，符合平台规则。
- onefile 每次启动自解压到临时目录，杀软实时防护开启时首次启动会更慢。
