# 题迹 CodeTrace · 洛谷只读扩展

Chrome / Edge 浏览器扩展（Manifest V3）。作用：在洛谷题面页或提交记录页上，把**页面上真实可见**的数据通过一次主动点击，收录到本机 CodeTrace 工作台。

## 安装

1. 浏览器地址栏打开 `chrome://extensions`（Edge 为 `edge://extensions`）
2. 开启右上角「开发者模式」
3. 点「加载已解压的扩展程序」，选择本目录 `extension/`（即含 `manifest.json` 的文件夹）
4. 确认本机 CodeTrace 正在运行（默认 `http://127.0.0.1:8787`）

> 没有上架应用商店：这是本地开发工具，按上面的方式加载即可。更新代码后必须在扩展页点「重新加载」，否则旧的内容脚本仍会尝试直连本机地址并被浏览器拦截。

内容脚本只读取页面，本地请求由后台 Service Worker 发出，以规避 Chrome 对“公网页面 → 本机地址”的 Private Network Access 限制。

## 使用

- 打开洛谷题面（如 `/problem/P1001`）或某条提交记录（如 `/record/12345678`）
- 等页面内容加载完成，点页面右下角「收录到题迹」
- **严格按「先统计、后收藏」顺序执行**：
  1. 先采集并**记录当前界面的统计情况**（测试点判定分布如 `AC×1 / WA×19`、评测状态原文、评测分数、用时、内存、代码长度），在控制台留痕并随提交一起上报；
  2. 紧接着执行抓取与收藏（POST 归档）。
  统计快照作为提交的一部分按提交 ID 唯一落盘 Git，因此同一提交不会重复统计，也不会收藏了却漏统；按钮在整段流程中禁用，杜绝重复点击。
- 抓取成功后显示「已收录」及归档状态；失败则明确提示缺少哪个字段或为何连不上本机服务

扩展弹出页（点工具栏图标）可以检测本机服务是否在线、一键打开工作台。若提示“版本过旧”，说明 8787 端口上仍是旧版 EXE；关闭它并启动新版服务后再点“重新检测”。

## 采集的字段

优先 POST 到 `http://127.0.0.1:8787/api/extract`（一步归档并生成复盘分析）；连接旧版后端失败时回退到 `/api/import`。body 是一个 submission 对象：

| 字段 | 来源 | 必填 |
| --- | --- | --- |
| `platform` | 固定 `luogu` | 是 |
| `problem_id` | 题面 / 记录页题号 | 是 |
| `problem_name` | 页面标题 | 否 |
| `language` | 页面显示语言 | 否 |
| `source_code` | 记录页源码：优先读取页面内嵌 `#lentille-context`（或只读桥接捕获的当前记录）里的 `record.sourceCode`，其次才是已展开的「源代码」标签 DOM | 是 |
| `verdict` | 页面「评测状态」，归一化到 AC/WA/RE/CE/TLE/…；洛谷部分通过时状态为 `Unaccepted`，会按「测试点信息」中的 TLE/CE/WA/RE 等推断主导失败类型 | 否 |
| `raw_verdict` | 页面原始评测状态 + 测试点分布 + 分数（如 `Unaccepted · 测试点 TLE×3 · 分数 70`） | 否 |
| `submitted_at` | 记录页「提交时间」，按北京时间（UTC+8）转带时区 ISO 上传，避免时间偏移 | 否 |
| `tags` | 题面标签 | 否 |
| `submission_id` | 记录页 URL 中的记录 ID | 否 |
| `samples` | 题面样例输入/输出 `[{input, output}]` | 否 |
| `stats` | 收藏前采集的界面统计快照：`testpoints.total` / `testpoints.counts`（各判定数量）、`status_raw`、`score`、`time_used`、`memory`、`code_length`、`recorded_at` | 否 |

抓取不到必填字段（题号、源码）时**不发送任何请求**，直接在页面上报错。

## 合规边界（不可放宽）

洛谷明确禁止服务端爬取提交记录，因此本扩展坚持「只读」：

- **只读取**当前页面已渲染的 DOM 与页面内嵌数据，不注入任何写操作、不修改洛谷页面内容（仅新增一个浮动按钮）
- **不模拟提交**：不点击洛谷任何按钮、不构造提交请求
- **不发站外请求**：唯一出站请求是用户主动点击后发往 `http://127.0.0.1:8787` 的本地 POST；`manifest.json` 的 `host_permissions` 只写死本地地址
- **不猜数据**：抓不到就报错，不填占位内容、不上传错误数据；仓库里只留真实可见的内容
- 数据与源码只在本机流转，不经过任何第三方服务器

## 选择器维护说明

洛谷前端结构会变动，`content/luogu.js` 里的选择器是「多路回退、尽力而为」的实现：

- 题号、源码、verdict、语言、时间、标签各有多个候选选择器；
- 源码通过“代码特征打分”从多个候选容器里挑最像代码的一段；
- 某天结构变化导致抓不到时，脚本会明确提示缺哪个字段，而不是上传错误数据——这是设计上的安全退化，按新结构更新对应选择器即可。
- 洛谷新版记录详情页右侧是「标签 + 值」信息卡（所属题目 / 评测状态 / 评测分数 / 提交时间），扩展通过 `labelValue()` 按标签文字定位值，不依赖易变的 class 名。
- 洛谷新版记录页默认显示「评测信息」标签，**源码所在的「源代码」标签未点开时 `<pre><code>` 不存在于 DOM**。因此 `content/luogu.js` 按以下顺序取源码：
  1. 页面内嵌 `<script id="lentille-context" type="application/json">` 的 `data.record.sourceCode`（直接打开/刷新记录页时可用，并校验 `record.id` 与当前 URL 记录号一致）；
  2. `content/luogu-bridge.js`（MAIN world、`document_start`）旁路捕获页面自己请求 `/record/{id}` 的响应，经 `codetrace:record-data` 事件交给内容脚本（SPA 站内切换记录时可用）；
  3. 已展开「源代码」标签时的 DOM 代码块。
  两条内嵌路径都只读、不额外发请求、不点击页面按钮；三者都拿不到时明确报错且不提交。
- 修改 `content/luogu.js` / `content/luogu-bridge.js` 后务必在 `chrome://extensions` 点「重新加载」，并确认本机 CodeTrace 服务已启动新版 EXE。`manifest.json` 的 `world: "MAIN"` 需要 Chrome / Edge 111+。可运行 `node extension/test_luogu_dom.js` 做本地抓取自测。

## 权限说明

- `activeTab` / `scripting`：在洛谷页面注入只读内容脚本所需的常规权限
- `host_permissions`：仅 `http://127.0.0.1:8787/*` 与 `http://127.0.0.1:8787/ws/sync`，不含任何洛谷或其他远端域名
