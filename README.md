# 题迹 CodeTrace

> Local-first OJ Retro Workbench · 本地优先、Git 驱动的 OJ 提交归档与复盘工作台

把散落在各个 OJ 的提交收进一个本地 Git 仓库：每一次提交都是一个 commit，元数据写在
commit message body 里，时间线来自 `git log`，代码差异来自 `git diff`；出问题的那一段
代码可以被定位、生成补丁、沙箱里跑一遍、再作为一个新 commit 落到仓库里。

**当前版本：M1–M5** —— 归档闭环、复盘与补丁、沙箱验证、洛谷只读扩展、复盘报告导出都已落地。

## 边界（这些事不做）

- 不篡改 OJ 上的提交记录
- 不绕过平台规则爬取数据（洛谷明确禁止爬取提交记录，服务端不会主动请求它，只接受扩展的单向推送）
- 不自动向 OJ 提交代码，AI 生成的补丁只落地到本地 Git，由你自己提交回平台

## 快速开始

**用发行版（普通用户）**：解压 `CodeTrace-<version>-win-x64.zip`，双击 `CodeTrace.exe`，浏览器会自动打开。
首次运行的数据目录在 `%LOCALAPPDATA%\CodeTrace\data`；`CodeTrace.exe --check` 可以先看一眼环境缺什么。

**从源码跑（开发者）**：

```bash
cd backend
python -m pip install -r requirements.txt
python -m app                 # 或 python -m app --port 8788 --no-browser
```

打开 <http://127.0.0.1:8787>。Windows 下也可以直接双击根目录的 `run.bat`。

运行测试（源码目录）：

```bash
cd CodeTrace
PYTHONPATH=backend python -m pytest -q tests
```

测试会临时指定 `CODETRACE_HOME`，不会污染真实数据目录；覆盖 Git 归档/重建索引、
unified diff / search-replace 校验、限速器，以及从示例数据到复盘、沙箱、应用补丁、报告导出的完整链路。

首次打开仓库是空的，两种填充方式：

1. **载入示例数据**（界面「同步与导入」页或时间线空状态）—— 15 条示例提交，走的是和真实同步完全相同的归档路径
2. **同步 Codeforces** —— 填 handle，建议先取消「同时抓取源码」快速跑一遍元数据

运行时数据都在 `data/`：

```
data/
  submissions-repo/          # 真正的仓库，git log / git diff 直接可用
  index/index.sqlite         # 只是查询索引，随时可从 Git 重建
  cache/                     # 接口响应缓存（user.status 5 分钟、contest.status 1 小时）
  testdata/                  # 每题的自定义样例（扩展抓来的用例存这里）
```

设置 `CODETRACE_HOME` 可以把 `data/` 挪到别处。

## 界面

| 页面 | 内容 |
| --- | --- |
| 提交时间线 | 按天分组的提交卡片，verdict 节点、第 n 次尝试、标签；点开进详情 |
| 提交详情 · 源码 | 行号 + 轻量语法高亮 |
| 提交详情 · 对比 | **与同一道题上一次提交的 diff**（跨文件名，直接比 blob） |
| 提交详情 · 复盘与修复 | verdict 链、标签压力、嫌疑区间、补丁 diff 审查、沙箱前后对照、应用为 commit |
| 提交详情 · 元数据 | 归档路径、commit、平台、耗时、原始 verdict 等；可校正提交时间 |
| 错误统计 | AC 率、攻克题目数、verdict 分布、月度提交量、标签失败率、还没攻克的题 |
| 同步与导入 | Codeforces 同步（WebSocket 实时日志）、手动/扩展导入、模型设置、从 Git 重建索引 |
| 回收站 | 已删除提交列表、勾选后**永久删除**或恢复 |
| 黑名单 | 按题目屏蔽，命中题目不出现在时间线与统计里，抓取也会跳过 |

深链接：`#/s/cf:268052014/diff`（对比）、`#/s/cf:268052014/analysis`（复盘）、`#/trash`（回收站）、`#/blacklist`（黑名单）。

## 删除：回收站与永久删除

时间线右上角「批量管理」进入选择模式：点卡片勾选、`全选当前列表`、`清除`，填可选备注后点「删除所选」或「加入黑名单」。

**第一级：移入回收站（可恢复）**

- 删除 = 追加一条 `delete:` tombstone commit（`.codetrace/tombstones/*.json`），不改写历史、不 `git rm`
- `POST /api/reindex` 会读取墓碑状态，被删条目不会"复活"
- 删除态下再同步/导入同一提交会被拦下并提示先恢复，避免反复删除又回来
- 恢复 = 追加一条 `restore:` commit，按最新提交重建索引行，源码与 diff 都完整回来

**第二级：永久删除（改写历史）**

粒度是「从回收站删除」，也允许直接对索引里的提交执行：

- 重写整个 Git 历史：被删提交的 commit、blob、关联 fix commit 与墓碑记录一并移除，其余提交按原消息与原时间重放
- 重写后分支指向新 head，并用 `reflog expire --expire=now --all` + `gc --prune=now` 让旧对象尽快不可达
- **因为历史里不留痕迹，之后重新同步或抓取同一条提交会作为新记录再次归档**，不再被墓碑挡住
- 其余仍在回收站的条目会自动合并成一条新墓碑保留，删除时间不丢
- 这是一次性不可逆操作，UI 会二次确认；单次上限 500 条
- 同时会把 `cf:` / `codeforces:` 两套命名空间统一，避免同一提交出现两份

## 黑名单

按 `(platform, problem_id)` 屏蔽整道题：

- 存为仓库内文件 `.codetrace/blacklist.json`，以 commit 记录变更，随 `data/` 一起迁移
- 索引层用 `NOT EXISTS` 过滤，时间线、统计、详情、按题目历史全部看不到
- 归档入口也会拦截：同步/导入/extract 命中黑名单直接 `skipped`，并说明原因
- 移除后原有提交立即回到时间线（数据从未被删，只是不可见）
- 加入方式：时间线「批量管理」勾选提交后「加入黑名单」，或在「黑名单」页按平台 + 题号手动添加

## 提交时间校正

时间线的一切都以**提交时间**为准，而不是抓取时刻：

- Codeforces 同步使用官方 `creationTime` / `finishedAtTime`；洛谷走扩展读取页面上的提交时间
- 归档文件名、commit 时间戳、按日分组、月度统计、第 n 次尝试，全部取自 `submitted_at`
- 详情 → 元数据 tab 可以改提交时间；修改会追加一条 `edit:` commit，文件名同步换成新时间
- 已存在的提交在重新同步时保持原时间（补齐源码时也保留），不会被抓取时间覆盖；`time_source` 会标明 `oj` / `manual` / `preserved`

## 打包与分发

```bash
cd codetrace
python packaging/build.py --publish              # onedir：exe + 依赖目录 + 扩展 + 解包副本
python packaging/build.py --target onefile       # 单文件：只要一个 CodeTrace.exe
python packaging/build.py --target both          # 两种形态都出
python packaging/build.py --skip-exe --wheel     # 只出 pip wheel（开发者通道）
```

产物（`dist/`）：

| 文件 | 说明 |
| --- | --- |
| `CodeTrace-<version>-win-x64.exe` | 单文件版，约 25 MB，拷一个文件就能跑；首次启动解压到临时目录，慢 3–10 秒 |
| `CodeTrace-<version>-win-x64.exe.sha256` | 单文件版的 SHA256，发布时一起给出便于校验 |
| `CodeTrace-<version>-win-x64.zip` | 绿色便携版，17 MB，解压双击即用，启动更快 |
| `CodeTrace-<version>/` | 解压后的运行目录（`--publish` 才会同步一份，方便本地试跑） |
| `codetrace-extension-<version>.zip` | 浏览器扩展包 |

两种 exe 都带 `packaging/codetrace.ico` 图标和 Windows 版本资源（右键属性可见版本号）；
图标由 `python packaging/generate_icon.py` 用标准库生成，不依赖 Pillow。

技术选型与取舍写在 [`packaging/PLAN.md`](packaging/PLAN.md)：onedir 与 onefile 的取舍、为什么主通道是绿色便携 zip、
签名与杀软风险、发布检查清单、版本与数据兼容承诺。

### 发行版与源码版的差异

| 项目 | 源码运行 | 发行版（frozen） |
| --- | --- | --- |
| 前端静态文件 | `backend/app/static` | 打进包内，从 `sys._MEIPASS/static` 读 |
| 数据目录 | 项目里的 `data/` | `%LOCALAPPDATA%\CodeTrace\data` |
| 沙箱 Python | 自己（`sys.executable`） | **必须另找解释器**，找不到就不支持 Python |
| 启动方式 | `python -m app` | 双击 exe，自动开浏览器、端口占用自动回退、已有实例直接复用 |
| 环境自检 | 无需 | `CodeTrace.exe --check`，界面「本机环境」卡片同步显示 |

### 运行依赖（发行版不自带）

- **Git**：必需，归档/回溯/diff 全走它
- Python / Node.js / g++：可选，只影响沙箱能验证哪些语言
- Docker：可选，有它才有完整隔离；没有就走本地降级通道（界面明确标注弱隔离）

### 跨设备使用：整个文件夹搬走

项目已整理成**自包含文件夹**，把整个 `CodeTrace/` 复制到另一台 Windows x64 电脑即可使用：

```
CodeTrace/
├─ CodeTrace-0.1.0-win-x64.exe    程序
├─ run.bat                        双击启动（优先用 exe）
├─ data/                          全部数据，跟着文件夹走
│  ├─ submissions-repo/           Git 真相源：提交历史、源码、墓碑、黑名单、时间校正
│  ├─ index/index.sqlite          索引，丢了会自动重建
│  └─ testdata/                   自定义样例
└─ portable/git/                  随附 PortableGit（新设备无需安装 Git）
```

- 程序**优先使用** `portable\git\cmd\git.exe`，不依赖系统 PATH；找不到时才回退到 PATH / Program Files / WorkBuddy PortableGit
- exe 同目录存在 `data/` 即自动进入便携模式，数据不会写进 `%LOCALAPPDATA%`
- `cache/` 有意不带：它只是 Codeforces 接口缓存，重新同步会重建，体积可达数百 MB
- 只归档元数据（`source_code=""`）的提交换设备后仍无法复盘；重新同步到源码时会自动补齐并保留原 commit

新设备操作：

1. 复制整个文件夹（U 盘 / 网盘均可）
2. 双击 `run.bat`（或直接双击 exe）
3. 浏览器打开 `http://127.0.0.1:8787/`
4. 浏览器扩展在 `chrome://extensions` 重载一次，端点仍是 `127.0.0.1:8787`

迁移后自检：

```bat
CodeTrace-0.1.0-win-x64.exe --check
```

`git.available` 应为 `true`，`data_dir` 应指向本文件夹的 `data`。打开工作台后 `/api/overview` 的 `repo_path` 也应指向这里的 `data\submissions-repo`。

仍可用其它目录方式（需要时）：`--data-dir D:\CodeTraceData`、环境变量 `CODETRACE_HOME`，优先级高于便携目录。

平台限制：当前发行版是 **Windows x64 exe**，换到 macOS、Linux 或 ARM Windows 不能直接用这个 exe，需要在目标平台用源码运行或重新打包；浏览器扩展是 MV3，Chrome / Edge 上可跨平台使用。

手机端见 [`android/README.md`](android/README.md)：`android/` 是可生成 APK 的完整工程，前端原样打包，默认手机本地模式（数据存在手机里），也可在设置里切换到「连接电脑」使用桌面端全部功能。首次安装为空数据，历史提交需自行同步 Codeforces 或在应用内导入数据 zip。

## 复盘与修复（M2 / M3）

选中一条非 AC 提交，进入「复盘与修复」tab，按顺序走四步：

1. **生成分析** —— 两道本地分析，不耗任何模型额度：
   - verdict 聚类：把同一道题的所有提交按时间串成链，给出第几次尝试、verdict 序列、相邻尝试间的转换说明
   - 静态嫌疑定位：按语言规则扫代码，命中常见错误模式（输出格式、边界条件、循环边界、整数溢出、递归缺记忆化等），
     每处带置信度和行区间；同时统计标签维度的历史失败压力
2. **生成补丁** —— 两种 provider：
   - `history`（默认，离线）：从同一道题的历次提交里找最接近 AC 的版本，生成本次提交到该版本的最小 diff
   - `openai`：走 `/api/settings` 里配置的模型，把嫌疑点、verdict 链、代码喂给模型产出 unified diff
   - 不论来源，补丁都会先经 `git apply --check` 预验证，并在临时目录里真应用一遍确认结果；不通过就如实报错，绝不把坏补丁交到下一步
3. **沙箱验证** —— 用样例跑一遍「修复前 / 修复后」对照（见下节）
4. **应用并提交** —— 通过校验的补丁写进仓库，生成一个独立的 `fix:` commit（body 里记录原提交、来源与备注），
   原提交文件保持不动，历史可回溯

## 复盘报告导出（M5）

复盘页右上角两个按钮，导出的是同一条链路的两种形态，内容都来自已有分析记录（只读，不触发模型调用或沙箱执行）：

| 按钮 | 产物 | 用途 |
| --- | --- | --- |
| 导出 Markdown | `codetrace-report-<平台>-<题号>-<时间>.md` 附件 | 进 Git、进笔记、贴题解，纯文本不丢结构 |
| 打印 / 存为 PDF | 无外部依赖的 HTML 打印页 | 浏览器「打印 → 另存为 PDF」即是 PDF 版，无需装任何 PDF 库 |

报告的结构固定为：概览 → 结论摘要 → 尝试链与标签压力 → 嫌疑区间 → 候选补丁（含 diff）→ 沙箱对照 → 原始代码 → 下一步建议。
摘要与建议是根据实际状态生成的，没有分析记录时会明说「还没复盘」，不会假装「扫过但没命中」。

`examples/report-sample.md` 是示例数据跑出来的真实产物，可以直接看格式。

## 沙箱：双通道（M3）

规格里是 Docker + 非 root + `--network=none` + setrlimit/seccomp。这台开发机没有 Docker，
所以做成了可插拔的 runner，两条通道共用同一套接口：

| 通道 | 条件 | 隔离强度 |
| --- | --- | --- |
| `docker` | 检测到 docker 可用 | 非 root、`--network=none`、内存/CPU/进程数限额、临时容器用完即删 |
| `local` | 无 Docker 时自动降级 | 临时目录 + 清空环境变量 + 超时强杀；**弱隔离，界面上明确标注** |

界面上会显示当前实际使用的 runner 和隔离说明，不会假装自己是安全沙箱。
样例来源：`data/testdata/<platform>/<problem_id>.json`，或扩展从页面上抓取后推送。

## 洛谷只读扩展（M4）

```
extension/      Chrome / Edge 均可加载（Manifest V3）
```

安装：浏览器打开 `chrome://extensions` → 开启开发者模式 → 「加载已解压的扩展程序」→ 选 `codetrace/extension`。

设计要求都是「只读」：

- 只读 DOM，不注入任何写操作，**不模拟提交**
- 不发任何站外请求；只能往 `127.0.0.1:8787` 的本地服务推送（`host_permissions` 里写死）
- 抓不到就什么都不做，报错给用户看，不猜测、不填充占位数据
- 源码与样例是用户主动点「收录」才发送，不是后台静默采集

## 归档约定

每次提交产生一个 commit，subject 是 `平台/题号: verdict · 题名`，body 里带结构化元数据：

```
codeforces/1920B: WA · Summation Game

---codetrace-meta---
{"language": "GNU C++17", "platform": "codeforces", "problem_id": "1920B", ...}
---/codetrace-meta---
```

- 文件路径：`<platform>/<problem_id>/<提交时间>_<提交ID>.<ext>`
- author/committer date 都用**原始提交时间**，所以 `git log` 的顺序就是真实的提交顺序
- 仓库内 `core.autocrlf=false` + `.gitattributes: * -text`，代码逐字节保持原样
- 索引随时可丢：`POST /api/reindex`（或重启服务）会从 Git 历史完整重建
- 复盘产生的补丁是**追加**的 commit（subject 以 `fix:` 开头，body 记录原提交与补丁来源），不覆盖原始提交
- 删除是**追加**：subject 为 `delete:` / `restore:` 的 tombstone commit，正文记录目标 id 与备注，被删数据始终留在历史里
- 永久删除与时间校正是两种不同取舍：前者允许**改写历史**（重放保留的 commit，彻底移除目标），后者只追加 `edit:` commit，原时间留在历史里可追溯

因为每次提交是独立文件，两次提交的文件名不同；对比时用 `git diff <commit>:<path> <commit>:<path>`
直接比 blob，所以「同一道题的两次提交」依然能逐行比对。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查 |
| GET | `/api/overview` | 仓库状态 + 统计聚合 |
| GET | `/api/submissions?verdict=&platform=&q=&limit=` | 提交列表 |
| GET | `/api/submissions/{id}` | 详情（含源码与 diff） |
| POST | `/api/sync` | 同步（返回汇总，阻塞式） |
| WS | `/ws/sync` | 同步（逐事件推送：progress / archived / done / error） |
| POST | `/api/import` | 手动或扩展导入，按源码摘要去重 |
| POST | `/api/extract` | 一步提取：校验 → 归档 → 自动生成分析；洛谷扩展优先走它 |
| POST | `/api/demo/seed` | 载入示例数据 |
| POST | `/api/reindex` | 从 Git 重建索引 |
| POST | `/api/submissions/delete` | 批量软删除（`{"ids":[...],"note":""}`，或 `{"all_matching":true,...,"verdict":"WA"}` 按筛选删除） |
| POST | `/api/submissions/{id}/time` | 校正提交时间（`{"submitted_at":"2024-05-01T12:30:00","note":""}`） |
| GET | `/api/trash` | 回收站列表（来自 tombstone commit） |
| POST | `/api/trash/restore` | 批量恢复（`{"ids":[...]}`） |
| POST | `/api/trash/purge` | **永久删除**：重写 Git 历史，之后可重新抓取收录（`{"ids":[...],"note":""}`） |
| GET | `/api/blacklist` | 黑名单题目列表 |
| POST | `/api/blacklist` | 加入黑名单（`{"platform":"codeforces","problem_id":"1920B"}` 或 `{"ids":[...]}`） |
| POST | `/api/blacklist/remove` | 移出黑名单（`{"items":[{"platform","problem_id"}]}` 或 `{"ids":[...]}`） |
| GET | `/api/review/{id}` | 复盘状态（代码、样例、已有分析、沙箱能力、模型设置） |
| POST | `/api/review/{id}/analyze` | 聚类 + 静态嫌疑定位 |
| POST | `/api/review/{id}/patch` | 生成补丁（`{"provider": "history"\|"openai"}`）并预验证 |
| POST | `/api/review/{id}/sandbox` | 跑修复前后对照 |
| POST | `/api/review/{id}/apply` | 应用补丁，追加一个 `fix:` commit |
| GET | `/api/review/{id}/report.md` | 复盘报告（Markdown 附件） |
| GET | `/api/review/{id}/report` | 复盘报告打印版（HTML，可另存为 PDF） |
| GET/POST | `/api/settings` | 模型 provider / base_url / model / api_key（密钥只回显掩码） |
| GET/POST | `/api/testdata/{platform}/{problem_id}` | 读取 / 写入自定义样例 |

## 代码结构

```
backend/
  launcher.py        PyInstaller 入口（显式导入、显式退出）
  pyproject.toml     pip 通道：包元数据 + 静态资源 + console script
  requirements.txt   运行依赖（含 WebSocket 库，缺了同步页会静默失效）
  app/
    config.py        运行期配置 + 源码/打包双路径（静态资源、数据目录、frozen 判断）
    cli.py           命令行入口：端口回退、实例复用、自动开浏览器、--check
    envcheck.py      环境自检：git / docker / python / node / g++ / WebSocket
    models.py        Submission 实体、verdict 归一化、语言→扩展名
    gitstore.py      Git 仓储：commit、日志解析、blob 对比、补丁 commit、墓碑、历史重写、黑名单文件
    db.py            SQLite 索引 + 黑名单表 + 统计聚合 + 从 Git 重建 + 分析记录
    service.py       编排：拉取 → 归档 → 索引 → 详情/diff；删除分级、黑名单、时间校正
    review.py        复盘编排：分析 → 补丁 → 沙箱 → 应用
    report.py        复盘报告：同一份数据出 Markdown 与打印版 HTML
    analysis/cluster.py    verdict 链聚类与标签压力
    analysis/suspect.py    静态嫌疑定位（分语言规则）
    analysis/providers.py  补丁来源（history / openai）
    analysis/patch.py      unified diff 生成 + git apply --check 预验证
    sandbox/base.py        Runner 抽象与结果结构
    sandbox/docker.py      Docker 通道（非 root / 断网 / 限额）
    sandbox/local.py       本地降级通道
    sandbox/service.py     runner 选择与语言运行器
    adapters/base.py       OJAdapter 抽象 + 限速器
    adapters/codeforces.py 官方 API 客户端（串行限速 + 缓存 + 源码逐场抓取）
    demo.py            离线示例数据
    main.py            FastAPI 路由 + WebSocket + 静态托管
    static/            前端（原生 JS，无构建步骤；放在包内以便随 wheel / exe 一起走）
packaging/
  build.py           一键构建：PyInstaller → 发布目录 → zip；顺带打扩展包
  codetrace.spec     PyInstaller 配置（onedir）
  PLAN.md            发行方案：通道对比、发布清单、风险与对策
extension/           洛谷只读扩展（Manifest V3）
examples/            示例产物（含一份真跑出来的复盘报告）
```

## 与规格的几处偏差

1. **没有引入 `codeforcespy`**：直接用 `httpx` + 自建令牌桶。少一层依赖，限速和缓存
   的责任留在适配器内部，而不是交给库。
2. **源码抓取是逐场比赛进行的**：`user.status` 不返回源码，只能按 `contestId` 调
   `contest.status`。默认只回溯最近 8 场，每场缓存 1 小时；抓不到源码的提交**直接跳过**，
   不往仓库里写占位代码（仓库里只有真实内容）。
3. **手动导入用源码摘要做去重键**：扩展通道拿不到稳定提交 ID，同一份代码重复导入不会
   产生第二个 commit；扩展能拿到页面上的提交 ID 时，传 `submission_id` 更精确。
4. **沙箱有降级通道**：本机无 Docker，为保证链路可验证，Docker 之外补了一条本地子进程
   通道，界面明确标注隔离强度。有 Docker 的机器上会优先走完整隔离。
5. **洛谷不走服务端抓取**：改为扩展单向推送，符合「不爬取提交记录」的边界。
6. **删除分级，只有"永久删除"会改写历史**：默认仍是追加墓碑（可恢复、可审计）；只有用户
   在回收站明确执行永久删除时才重放历史。这样既满足"删干净后还能重新抓取"，又不让日常
   删除变成不可逆操作。

## 下一步（M5 之后）

- 补丁多候选：一次生成 2–3 个候选补丁，按沙箱结果择优
- 整题报告：把同一道题的多次尝试串成一份长报告（现在是按单次提交导出）
- 更多平台的只读适配器（AtCoder、CodeChef）
