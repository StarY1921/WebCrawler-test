# 开发日志

记录每个工作会话的目标、决定与验证，供**上下文被压缩、换新会话、发版或交接**时快速接手。
平时的小改动不用翻；每轮结束时追加一条，旧条目原则上不改，纠错时在条目末尾注明。

与 `CHANGELOG.md` 的分工：

- `CHANGELOG.md`：给使用者看的结果，按版本写「新增 / 变更 / 修复 / 验证」。
- 本文件：给开发者看的过程，写「为什么这么做、放弃了什么、下一步从哪进」。

## 0. 怎么用

- **开始**：先读 §1 当前基线，再读最近 1–2 条会话记录；需要细节时再查对应版本的 CHANGELOG。
- **结束**：追加一条会话记录，至少写清目标、决定、验证、未决。
- **发版**：把会话记录归纳进 CHANGELOG，按 §2 规则给出建议版本号；**最终由项目负责人敲定**，更新三处版本文件。
- **不要**：凭记忆改配置格式或落盘格式；先确认 §2 和当前基线里的约束；不要自行升版本号。

## 1. 当前基线（2026-12-21，本机；公开版本由负责人决定）

- 当前为星 STARRY 1.38.5，本机入口 WebCrawler/Glass/STARRY.exe。源码检查 1,232 项通过。单窗口版本仅使用 WebView2，后文历史版本的 Tk 入口不再适用。

- 研究专题已接入本机日常入口，产品版本 1.38.5。源码 1,217/1,217，另有冻结模块专题验证 11/11（有重叠）。下面各条为历史基线。

- 本机新增独立试用：`寻据试用/WebCrawler-Glass.exe`，源码 1,191/1,191，冻结模块 419/419；试用入口未替换正式版。详见文末「采集结果直读」。下一行为前一版基线。

- Windows 日常入口：`WebCrawler/00 启动寻据（最新版）.lnk` → `Glass/WebCrawler-Glass.exe`，默认资料工作台（帮助页 2026.12.15），本机源码 1,150/1,150，独立冻结模块 310/310。详见文末「资料工作台与 A/B 对读」。勿用旧 `build_exe.ps1` 原地重打包；新隔离构建工具是 `tools/build_navigator.py`。

- 版本：`1.38.5`（2026-11-22），补齐 Sitemap 站点省略 `start_urls` 时的界面、选择器检查、登录态与失败重跑流程。
- 入口：`launcher_gui.py`（统一入口：默认图形界面，`--cli` 命令行）；成品在 `WebCrawler/`。
- 内核：`crawler/config.py` → `fetcher.py` → `parser.py` → `spider.py` → `pipeline.py` / `storage.py` / `storage_mysql.py`；界面在 `crawler/ui/`，只调用内核 API。
- B 站：`crawler/bilibili.py` 负责匿名 buvid 获取与风控识别，`Fetcher` 在首次请求
  `api.bilibili.com` 前注入 Cookie，412 / 风控码时刷新并退避重试一次；
  搜索走 `/x/web-interface/search/type`（匿名可用），不使用需要 WBI 签名的接口。
- 浏览器：`crawler/cdp.py` 直接启动系统 Edge / Chrome，用 DevTools 协议完成
  `render: true` 的 JS 渲染与点选；浏览器按需启动，`WEBCRAWLER_BROWSER` 可指定路径。
  不再安装 Playwright，也没有 `picker_deps`。
- 页面动作：`crawler/actions.py` 解析一行式 DSL（`click` / `hover` / `type` /
  `press` / `scroll` / `wait`，尾部 `xN` 重复与 `wait 秒` 等待）；
  `CDPBrowser.navigate(actions=...)` 在渲染完成、取 HTML 之前执行。
  列表页用 `actions`，详情页用 `detail_actions`（走 `Fetcher.get_detail`）。
  找不到元素只记警告并跳过剩余重复，不中断整页；按键走 CDP `Input.dispatchKeyEvent`。
- 登录接管：`crawler/account_login.takeover_login` 打开可见浏览器，靠
  成功标记 / 离开登录页 / 手动「已完成」/ 取消 Event 结束，再把 Cookie 与
  localStorage 写进该账号的 storage_state；界面 `crawler/ui/login_takeover.py`，
  CLI 用 `accounts login --takeover`。不识别、不绕过验证码。
- 可观测：`crawler/history.py` 写 `data/run-history.jsonl`（CLI / GUI / 计划任务 /
  API 都记）；`crawler/task_health.py` 把任务描述与最近运行拼成健康表，
  界面 `crawler/ui/health_dialog.py` 与 CLI `tasks` / API `/tasks` 共用。
  界面运行历史窗口是 `crawler/ui/history_dialog.py`，近 7 天汇总来自
  `history.summarize_history`。
- 告警：`crawler/alerts.py` 除运行结果告警外，新增 `send_text_alert`（纯文本，
  飞书 / 企业微信 / 自定义端点）；任务健康告警条件在 `task_health.should_alert_tasks`，
  CLI `tasks --webhook --alert-on` 使用。
- 本地 API：`crawler/api.py` 只用标准库 `ThreadingHTTPServer`，Bearer 令牌在
  `data/api-token.txt`；抓取以子进程执行，任务记录在 `data/api-jobs.json`；
  内嵌启动用 `start_embedded_api` / `stop_embedded_api`（设置面板控制）。
- 变更历史：`crawler/snapshot.py` 每轮追加 `.changes.history.jsonl`（保留 100 轮），
  界面变更窗口左侧时间线读取。
- 配置迁移：`crawler/config_io.py` 导出 / 导入 `defaults + sites`，
  `--keep-existing` / `--replace` 两种策略，写回前用临时目录跑 `load_config` 验证。
- 接口识别：`crawler/har.py` 负责「JSON 响应 → 站点配置」的结构推断
  （条目数组 / 点路径字段 / 分页参数 / 请求头过滤 / `$` 根容器），
  HAR 与 probe 共用；`crawler/cdp.py` 的 `navigate(capture=True)` 记录
  XHR / fetch 响应并通过 `Network.getResponseBody` 取正文。
  CLI 是 `har` / `probe`，界面入口在站点编辑器「识别接口（XHR）」。
- 抓取增强：`crawler/parser.py` 的 `xpath:` 前缀（字段 / 容器 / next，
  lxml 解析，与 CSS 可混用）；`crawler/cdp.py` 的 `include_frames` /
  `include_shadow` 把 iframe 与 Shadow DOM 内容拼进主文档；
  `crawler/download.py` 负责附件下载与命名；`Fetcher` 支持
  `header_preset`、`strict_delay` 与 `get_bytes`；`Spider` 的
  `max_consecutive_errors` 触发熔断（`CrawlAborted`）。
- 模板市场：`crawler/templates.py` 定义模板格式（id / 名称 / 分类 / 标签 /
  requires / site）与加载 / 过滤 / 安装 / 导入导出；内置模板在
  `assets/templates/*.yaml`，用户模板在 `data/templates/`（同名覆盖）；
  界面 `crawler/ui/template_market.py`，入口在站点库头部「模板市场」。
- 附件下载：`crawler/download.py` 的 `Downloader(concurrency=1..4)` 用线程池
  并行下载，路径预订 + 唯一后缀避免同名覆盖；`Fetcher.download_to` 写 `.part`
  并按 `Range` 续传（206 追加 / 200 重写），摘要里 `download_resumed` 记录续传数。
- 任务巡检：`scheduler.TASK_KINDS` 多了 `health`（`tasks --create-task --webhook`，
  界面任务类型同名），巡检任务没有站点，跑的是 `tasks --check-system --webhook`；
  告警条件在 `HEALTH_ALERT_MODES`，不要和抓取任务的 `alert_on` 混用。
- CI：`.github/workflows/ci.yml`（ruff + 644 测试 + 模板校验）与
  `release.yml`（`v*` tag 打 exe 发 Release）；工作流结构有测试兜底
  （`tests/test_patrol_download.py`）。
- 一句话建任务：`crawler/task_intent.py` 用本地规则解析频率 / 时间 / 站点 / 关键词 / 告警，
  `crawler/ui/task_confirm.py` 负责预填确认；创建仍走 `crawler/scheduler.py`，不调用大模型。
- 一键抓：`crawler/ui/quick_crawl.py` 负责 URL 输入、自动识别与候选选择；识别逻辑复用
  `crawler/autodetect.py`，临时站点只进内存，勾选「保存为站点」才写 `sites.yaml`。
- 详情并发：`Spider(concurrency=1..4)` 按批提交详情请求、按列表顺序合并；`Fetcher` 同实例多线程安全
  （线程独立 Session、缓存/代理/robots 加锁、robots Crawl-delay 全局时间槽），`render: true` 强制串行。
  界面在详细模式参数行与定时任务面板，CLI 用 `--concurrency`。
- 定时与告警：`crawler/scheduler.py` 用 PowerShell `ScheduledTasks` 注册 / 注销任务，
  打包版执行 `WebCrawler.exe --cli run ...`，源码执行 `python -m crawler run ...`，并写入工作目录；
  `crawler/alerts.py` 负责告警判定与消息格式，CLI 与计划任务共用。界面面板在 `crawler/ui/schedule_dialog.py`。
- 数据源：`source: html`（CSS 选择器）与 `source: json`（点路径）；两者都支持
  `start_urls` 里的 `{keyword}` / `{page}` 占位符，JSON 源暂不支持详情页。
  JSON 接口返回 `code` 且不是 `0/200`、又没取到条目时按失败处理（日志 / 诊断条带 code 与 message）。
- 关键词搜索：`start_urls` 写 `{keyword}` 即视为搜索类站点，界面显示关键词输入行、
  CLI 用 `--keyword`；字段规则的 `template` 可派生标准网址。内置 `bilibili_search` 预设
  （关键词 → BV 号 → `https://www.bilibili.com/video/{bvid}`）。
- 智能搜索：站点配置可写 `aliases`；简单模式「智能搜索」用 `crawler/smart_search.py`
  本地规则识别站点、剥掉口语并填关键词，回车直接开始。规则没把握且用户在设置里
  启用了 DeepSeek 时，才调用 `crawler/llm.py` 兜底；只发一句话与站点名称/别名，
  Key 用 DPAPI 加密存本机，默认关闭。
- 省流量：`Fetcher` 默认开启条件缓存（`<输出前缀>.cache.sqlite`），发
  `If-None-Match` / `If-Modified-Since`，304 时复用本地正文；`--no-cache` 可关闭。
  上游不返回验证器时自动退化为普通抓取。
- 落盘：CSV（UTF-8 BOM）、JSONL、SQLite、MySQL；CSV / JSONL 每次运行重写，跨次去重只在 SQLite / MySQL。
- MySQL：本机服务 `MySQL80`（8.0.46），库 `webcrawler`，表 `crawler_items`；连接信息存本机 `settings.json`，不随包发布。
- 网络：可选代理池（设置面板一行一个，按请求轮换）与 UA 池随机切换；默认关闭，不改变 robots / 限速。
  CLI `run` / `check` 也支持可重复的 `--proxy-pool` / `--ua-pool`。
- 界面：左侧索引栏「原理」打开内置代码导读（7 章：HTML → 数据、请求链路、配置、解析、
  调度、落盘、常见改动）；内容在 `crawler/ui/guide_content.py`，不联网、不改抓取逻辑。
- 已验证：292 个离线测试通过、ruff 全绿；`WebCrawler.exe --smoke` 退出码 0、
  `WebCrawler.exe --cli --version` 输出 `1.15.3`；MySQL 实写与跨次去重通过（含打包版命令行）。
- 实测：B 站匿名评论 3 条热评 + 1 条置顶；无 `buvid3/buvid4` 返回 `-352`；`sort=0` 返回 0 条；
  B 站关键词搜索 `猫` 抓 2 页得 39 条（40 条中 1 条重复），无需 Jina / Playwright。
- 体积：图形 + 命令行合并后 `WebCrawler\` 约 22.30 MB（单 exe 21.06 MB），
  无 `picker_deps`；点选 / 渲染改用系统 Edge / Chrome 的 CDP，不再打包 Node。
- 环境：Windows 11 + Python 3.12；本机未安装 git，版本标签暂不落地。

## 2. 版本号规则（SemVer 2.0.0）

参考 [Semantic Versioning](https://semver.org/lang/zh-CN/) 与 Keep a Changelog 的常见做法：

| 位 | 何时加 | 例子 |
| --- | --- | --- |
| MAJOR | 不兼容变更：`sites.yaml` 结构改动、旧配置必须手工迁移、落盘格式不兼容 | `2.0.0` |
| MINOR | 向后兼容的新能力：新数据源、新命令、新字段规则、新站点示例 | `1.8.0` |
| PATCH | 向后兼容的修复：解析 / 翻页 / 落盘 bug、性能、文档、构建脚本 | `1.7.1` |

补充约定：

- 送审 / 预发布用后缀：`1.8.0-rc.1`；同一版本不同构建用 `1.7.1+build.20261102`。
- 版本号唯一来源是 [crawler/__init__.py](file:///d:/ForUse/use/code/web-crawler/crawler/__init__.py) 的 `__version__`；改版时必须同步：
  `version_gui.txt`、`installer.iss`、`CHANGELOG.md`。
- **版本号由项目负责人最终敲定**；开发过程中只给出建议，不自行升版。
- 不跳号、不重用已发布过的版本号；`1.8.0` 已发布，后续修复从 `1.8.1` 起。
- 安装 git 后按 `v1.8.0` 打标签，标签与 CHANGELOG 的版本标题一一对应。
- 新增功能前先判断是否破坏旧配置；会破坏就进 MAJOR，不要藏在 MINOR 里。

## 3. 会话记录

### 2026-11-02 · 交付打包与工程收口

- **目标**：把程序、源码、日志与问题清单整理成一个包，交给老师审阅和后续修改。
- **做了什么**：
  - 版本对齐 `1.7.0`：`crawler/__init__.py`、两个版本资源文件、`installer.iss`。
  - `CHANGELOG.md` 改为交付版，补第 18 轮（B 站实测）与第 19 轮（暂停更新、整理交付）。
  - 生成 `docs/配置化网页爬虫-技术说明.docx`（一页技术说明）与 `docs/待解决问题清单.docx`（现状、10 个问题、5 个待拍板项）。
  - 重新构建 `WebCrawler/`，组装 `01-程序 / 02-源代码 / 03-文档`，写 `先看这里.md`，打成单个 zip。
- **关键决定**：
  - 程序保留 `picker_deps`（106 MB），换取老师可直接试点选与 JS 渲染；zip 因此约 74.8 MB。
  - 包内不放 `design/`（11.5 MB 设计原图）与个人 `data/`、`settings.json`；素材脚本单独跑会缺输入，但不影响运行与构建。
  - 问题清单按「问题 / 影响 / 建议方向」列 10 项，不写成待办清单，方便老师判断方向。
- **排掉的坑**：交付目录由本机工具创建时带了 Low 完整性级别，单文件 exe 无法向 Medium 的 TEMP 解压，报
  `Could not create temporary directory`；用 `icacls /setintegritylevel Medium /T` 修正后，副本与解压后的 exe 均正常启动。
- **验证**：158 个离线测试通过；zip 408 文件、CRC 通过；解压后 CLI 与 GUI `--smoke` 退出码 0；
  `02-源代码` 与工作区源码逐文件比对，缺失 0。
- **未决 / 下次入口**：
  - 等老师反馈方向：通用框架（多数据源、多站点）还是单站点深度（B 站全量）。
  - 已知问题见 `docs/待解决问题清单.docx`；优先候选：弹幕 XML 源、JSON 分页 / 游标、CSV 增量追加。
  - 恢复开发时先读本文件 §1；版本号从 `1.8.0` 起，只有确实新增功能才升 `1.9.0`。

### 2026-11-02 · MySQL 输出接入（1.7.1，版本号由用户敲定）

- **目标**：抓取结果直接写进本机 MySQL，作为文件落盘之外的长期存储。
- **做了什么**：
  - 新增 `crawler/storage_mysql.py`：固定表 `id / site / unique_key / data(JSON) / fetched_at`，
    `(site, unique_key)` 唯一索引跨次去重；自动建库建表，错误翻成可读中文。
  - `pipeline.py` 新增 `mysql` 格式与 `mysql` 连接参数；CLI 新增 `--mysql-*` 参数与
    `CRAWLER_MYSQL_*` 环境变量；GUI 格式下拉与设置面板新增「MySQL 输出」+「测试连接」。
  - `requirements.txt` 加 `PyMySQL>=1.1,<2`；版本号按用户决定记为 `1.7.1`。
  - 收尾修复：关闭输出时读累计条数失败不再覆盖原始错误；`CRAWLER_MYSQL_PORT`
    非数字回退默认端口；首次运行没有 `settings.json` 时用内置默认连接参数；
    补 3 个 CLI 测试。
- **关键决定 / 放弃的方案**：
  - 版本号由用户敲定：MySQL 属于新能力，SemVer 建议 `1.8.0`，但用户决定按 `1.7.1` 发布；
    今后开发中不自行升版，只给建议。
  - 不按站点建表：固定窄表 + JSON 列，新增站点不改表结构，代价是不能直接按字段建索引。
  - `unique_key` 保持可读；超过 512 字符时改存 `sha256:` 摘要，避免唯一索引超长。
  - 没有 `unique_by` 时 `unique_key` 为 NULL，MySQL 唯一索引允许多行，和 SQLite 语义一致。
  - 密码存本机 `settings.json`，不写进源码与交付包；共享环境建议单独建受限账号，不用 root。
- **验证**：
  - 本机 MySQL 8.0.46：`quotes` 写入 3 条，`SELECT data->>'$.author'` 可取字段；
    再次运行跳过 3 条重复，表内按预期增长。
  - 错误密码返回「用户名或密码不正确（错误码 1045）」；170 个离线测试通过；
    `launcher_gui.py --smoke` 退出码 0；设置窗口可构建。
  - 最终重建（21:05）：`crawler-cli.exe 1.7.1` 实跑 `run quotes -f mysql --limit 1` 成功，
    写入 1 条、跳过 7 条重复、库内累计 8 条，确认 PyMySQL 已打进 exe；
    `WebCrawler.exe --smoke` 退出码 0，Windows 版本资源显示 `1.7.1`。
- **未决 / 下次入口**：
  - 「测试连接」按钮只验证了构建与后台线程路径，未在界面上实拍点击；下次开界面时补一张。
  - 批量写入仍是一条一提交，大流量站点可能偏慢；需要时改成 `executemany` 分批提交。
  - 交付 zip 仍是 1.7.0，未包含 MySQL 代码；用户要求暂不重打。

### 2026-11-02 · 备用网络选项（代理池 / UA 轮换，版本待定）

- **目标**：把代理池轮换、随机 UA / 常用请求头作为**可选备用方法**接入，
  默认关闭，仍受 robots.txt 与限速约束。
- **做了什么**：
  - `Settings` 新增 `proxies`（最多 10 个），设置面板「网络覆盖」改为代理池多行输入；
    首行同时写回旧的 `proxy` 字段，旧 `settings.json` 无需迁移。
  - `Fetcher` 新增 `proxies` 参数：requests 模式按请求轮换代理；UA 池配多个时
    每次请求随机 UA + `Accept-Language`；显式单个 `user_agent` 时保持固定。
  - 选择器检查与正式抓取共用同一套覆盖；日志显示池大小。
- **关键决定 / 放弃的方案**：
  - 不做高频重试压接口、TLS 指纹伪造；这些与 robots、限速和站点条款冲突。
  - `render: true` 的浏览器上下文只创建一次，代理池固定用第一个，不每页重启浏览器。
  - 版本号不动，仍为 `1.7.1`；最终版本由用户敲定。
- **验证**：176 个离线测试通过（新增 4 个 Fetcher、2 个 Settings 用例）；
  `launcher_gui.py --smoke` 退出码 0；设置面板可构建；代理轮换顺序与 UA 切换有单元测试。
- **未决 / 下次入口**：
  - 命令行暂未暴露代理池参数，目前只在 GUI 设置里配置；需要时再加 `--proxy-pool`。
  - 代理失败不会自动换下一个（下一次请求才轮换）；如需失败重试可再加。
  - 成品已重建（21:26，版本仍 `1.7.1`）；`WebCrawler.exe --smoke` 退出码 0。

### 2026-11-02 · B 站反爬复查与 JSON 业务码收尾

- **目标**：复查 B 站配置里的反爬 / 频率控制，并把“风控返回 0 条却算成功”的静默失败补掉。
- **复查结论**：
  - 生效参数：`delay 1.0` + `jitter 0.3`、`timeout 20`、`retries 2`、`max_pages 1`；
    站点显式 `respect_robots: false`，Cookie 里用 `buvid3/buvid4` 过匿名风控。
  - 频率控制按 host 生效；429/5xx 重试在 urllib3 adapter 内部，不经过 `_throttle`，
    但尊重 `Retry-After`。
  - UA 池 / 代理池默认关闭；B 站实测可用（UA 池真实请求 1 次，代理池用两个本地
    CONNECT 代理各命中 1 次，均返回 code 0、3 条评论）。
- **做了什么**：
  - `parser.json_status` 读取接口 `code` / `message`；`spider` 在 JSON 源 0 条且
    code 不是 `0/200` 时计入 `errors`、上报失败诊断并停止本页。
  - `selector_check` 同步识别业务错误，`check` 显示「失败」并给出 code/message；
    有错误时不再用通用提示覆盖已生成的提示。
  - `Fetcher` 在 robots 关闭时统一打 warning，移除 CLI `check` 里的重复提示。
  - 新增 fixtures `reply_error.json` / `reply_empty.json` 与 4 个测试。
- **关键决定 / 放弃的方案**：
  - 只在“0 条命中”时读 `code`，正常有数据时不做额外约束，避免把 `code: 200` 的
    接口误判为错误。
  - 成功码按 `0` / `200` 两种常见约定处理，不新增配置项。
  - 不改重试结构：手动重试才能让每次重试也走 `_throttle`，但会牵动核心请求路径，
    收益低于风险，先记录。
- **验证**：180 个离线测试通过；B 站 `check` / `run` 仍正常（code 0、3 条评论）；
  成品已重建（22:32），`WebCrawler.exe --smoke` 退出码 0，`crawler-cli.exe --version` 输出 `1.7.1`。
- **未决 / 下次入口**：
  - 重试仍绕过 `_throttle`（仅靠 `Retry-After` 兜底）。——已于同日下一节修复。
  - Cookie 仍明文在 `config/sites.yaml`，会随交付包发布；失效时靠新的业务码提示排查。
  - CLI 仍未暴露代理池 / UA 池参数，只在设置面板配置。——已于同日下一节补上。

### 2026-11-02 · 重试限速化与 CLI 网络池

- **目标**：补掉“重试绕过 `_throttle`”的缺口，并让命令行也能用代理池 / UA 池。
- **做了什么**：
  - `Fetcher` 移除 urllib3 `Retry`；`_get_static` 内手动重试，每次重试前重新
    `_throttle`、重新 `_next_proxy`。`Retry-After` 优先，最长 60 秒；否则
    `0.8 × 2^(n-1)` 退避。连接 / 读取错误也走同一套重试。
  - CLI `run` / `check` 新增可重复的 `--ua-pool` / `--proxy-pool`；
    单个 `--user-agent` 仍然优先。
  - 新增 5 个测试：重试恢复且每次尝试都过 `_throttle`、`Retry-After` 实测 ≥1 秒、
    重试耗尽抛 `FetchError`、CLI 参数解析与默认值。
- **关键决定 / 放弃的方案**：
  - 不在 adapter 里保留重试，避免两套重试逻辑并存。
  - SSL 证书错误不重试：通常是系统证书或企业代理问题，重试没有意义。
  - `Retry-After` 上限 60 秒，避免服务端给出超长等待把一次抓取卡死。
- **验证**：185 个离线测试通过；B 站 `check --ua-pool` 实跑 code 0、3 条评论；
  成品已重建（23:13），`WebCrawler.exe --smoke` 退出码 0，`crawler-cli.exe run --help`
  已列出 `--ua-pool` / `--proxy-pool`。
- **未决 / 下次入口**：
  - Cookie 仍明文在 `config/sites.yaml`。
  - JSON 业务成功码只认 `0/200`，遇到用其它成功码的接口需要再调。
  - 命令行池参数只覆盖 `run` / `check`，界面仍走设置面板。

### 2026-11-04 · 内置「原理 · 代码导读」（7 章）

- **目标**：不熟代码时，能在软件里直接看到最基础的代码在做什么，而不是翻外部文档。
- **做了什么**：
  - 左栏新增 `guide` 导航项（书本图标），打开独立 Toplevel：左章节索引、右滚动正文。
  - `guide_content.py` 放章节数据，共 7 章、约 17 段代码：
    ① HTML → 数据；② `Fetcher.get` / `_get_static` / `_throttle`；
    ③ `load_config` / `FieldRule` / YAML 简写；④ `extract_items` / `_value` / `find_next_url`；
    ⑤ `run` / `_crawl` / `_fetch_detail`；⑥ `add` / `_key` / CSV 打开；⑦ 常见改动的 YAML 片段。
  - 代码块用只读 `tk.Text`，注释置灰、可选中复制；每段标题右侧「复制」按钮；
    超宽时自动出现横向滚动条，窄窗口下不会被裁切。
  - 章节底部「用内置示例跑一遍」复用 `_quick_demo`；源码环境可「打开源码」定位文件；
    新增「上一章 / 下一章」按钮与 `Ctrl+↑` / `Ctrl+↓` 快捷键。
  - 左侧索引改为短标题（`Chapter.nav_title`），200px 栏宽下不再折行拥挤。
  - Ctrl+K 命令面板与 `?` 快捷键窗口加入口；新增 `tests/test_guide.py`。
- **关键决定 / 放弃的方案**：
  - 不把导读做成第五个主视图，避免改动现有四视图的 grid 与最小尺寸逻辑；
    独立窗口更宽，也方便边看边跑。
  - 讲解代码用「节选 + 中文注释」，不是逐字复制整文件；用 symbol + anchor
    做源码同步测试，改函数名或关键行会直接失败，避免文档悄悄过期。
  - 打包版没有 `.py` 源码，「打开源码」改为提示去交付包 / 源码目录查看。
  - 章节内容全部写成不依赖 Tkinter 的 dataclass，测试可以只校验数据、不开窗口。
- **验证**：187 个离线测试通过（含导读结构与源码同步 2 个用例）；
  窗口在 940×680 与 780×560 下实拍检查（7 章导航、换行、横向滚动条、复制与
  上一章 / 下一章均正常）。
- **未决 / 下次入口**：导读内容仍是「教学向节选」，不覆盖 MySQL / 浏览器渲染细节；
  若后续新增输出格式或站点字段，记得同步补一条 `test_guide` 的锚点断言。

### 2026-11-04 · 导读易用性收尾 + 全量检查，归档到 1.7.1

- **目标**：7 章内容完成后做最后一轮易用性优化，跑一遍全量检查，把积累的改动归档进 `1.7.1`。
- **做了什么**：
  - 导读状态栏常驻「第 n / 7 章 · 章节标题」；复制成功 / 失败等临时提示 2.5 秒后自动退回。
  - 点「复制」后按钮短暂变成「已复制」（1.5 秒），并捕获剪贴板被其它程序占用时的 `TclError`。
  - `test_guide` 新增索引短标题长度断言（≤ 10 字），防止以后加章又出现两行挤压。
  - `CHANGELOG` 把原「未发布」合并进 `[1.7.1] - 2026-11-04`，同时保留 MySQL、网络池、重试、导读条目。
  - `DEVLOG` 基线与 `README` 功能描述同步为 7 章与新增交互。
- **关键决定 / 放弃的方案**：
  - 不再加搜索框 / 章节收藏：7 章规模用左侧索引 + `Ctrl+↑` / `Ctrl+↓` 已够，避免把导读做成文档系统。
  - 版本号保持 `1.7.1`，不升 `1.7.2`：这轮是归档已完成改动，不是新增能力。
- **验证**：187 个离线测试通过；`compileall` 退出码 0；`launcher_gui.py --smoke` 退出码 0；
  导读运行时检查（状态栏、复制反馈、第 7 章 / 上一章切换、780×560 横向滚动条）全部正常；
  成品重建后 `WebCrawler.exe --smoke` 退出码 0、`crawler-cli.exe --version` 输出 `1.7.1`。
- **未决 / 下次入口**：导读仍不覆盖 MySQL / 浏览器渲染细节；
  日常迭代以 `WebCrawler\` 成品为准，不再维护交付压缩包。

### 2026-11-04 · 通用关键词搜索（热门网站方向）

- **目标**：不再为单个网站写死脚本，让「选一个站点 + 输入关键词」就能抓搜索结果的
  通用能力落地；B 站搜索作为第一个预设验证。
- **做了什么**：
  - `spider.py`：`start_urls` 支持 `{keyword}`（`quote_plus` 编码）与 `{page}`
    （按 `max_pages` 从 1 递增）；HTML / JSON 两条分支都按模板续页。
  - `config.py`：新增 `SiteConfig.needs_keyword / paged_by_template`；JSON 源翻页
    校验放宽为「有 `{page}` 即可」；`FieldRule` 新增 `template`，允许只写模板不写选择器。
  - `parser.py`：新增 `_apply_templates` 派生字段；JSON 字符串做 `html.unescape`。
  - `sites.yaml`：新增 `bilibili_search` 预设（B 站搜索接口 → `bvid/title/author/play/url`）。
  - `cli.py`：`run --keyword`，缺关键词退出码 2；`list` 标注「· 关键词」。
  - `ui/app.py`：关键词输入行按站点显隐，开始前校验，预览 URL 与蜘蛛同样编码；
    批量队列跳过缺关键词的站点；`guide_content.py` 第 5 章同步 `run` 的源码节选。
- **关键决定 / 放弃的方案**：
  - 不引入 Jina / Playwright / Selenium：B 站搜索接口匿名可直接请求，现有 `requests`
    链路足够；浏览器渲染只在页面真的动态加载时才需要。
  - 不做「站点市场 / 在线订阅」：先把通用占位符 + `template` 做好，热门站点继续以
    YAML 预设形式逐个验证后加入。
  - 关键词编码放在内核（`Spider._fill_keyword`），界面预览复用同一规则，
    避免「界面显示中文、实际请求编码」的错位。
- **验证**：189 个离线测试通过（新增关键词翻页 + 派生网址、缺关键词两个用例）；
  `compileall` 0；UI 临时脚本确认关键词行显隐 / 空值拦截 / 预览编码；
  `run bilibili_search --keyword 猫 --max-pages 2` 实测 2 页 39 条、耗时 1.6s。
- **未决 / 下次入口**：
  - 用户已确定随 `1.8.0` 发布。
  - 更多「热门网站」需要逐个确认接口/选择器后再加进 `sites.yaml`；
    `quote_plus` 只适合查询参数，路径型关键词若出现要另加编码策略。

### 2026-11-04 · 简单 / 详细双模式（1.8.0）

- **目标**：把日常操作压到「选站点 → 输关键词 → 开始」，同时保留原有全部参数与诊断
  能力，不拆成两套界面。
- **做了什么**：
  - `ui/settings.py`：新增 `simple_mode`（默认 `True`，随 `settings.json` 持久化）。
  - `ui/app.py`：任务卡右上角常驻「详细模式 / 简单模式」切换；简单模式收起参数框、
    阶段轨、站点 chip、检查 / 新建 / 编辑站点与批量 / 示例入口，只留站点、关键词、开始。
  - 简单模式开始时不读隐藏参数：页数取站点配置、间隔取站点配置、条数不限、格式固定
    CSV+JSONL；预算行与阶段说明同步按这套默认值显示。
  - 运行中禁用模式按钮；运行结束按当前模式恢复控件，避免简单模式被重新撑开。
  - 历史参数载入、站点切换在简单模式下跳过参数校验，避免隐藏输入框冒出红字。
- **关键决定 / 放弃的方案**：
  - 默认简单模式：新用户第一眼就只剩三个动作；老用户点右上角一次即可回到详细模式。
  - 不隐藏左侧视图索引与右侧「本次运行」：站点库 / 导读 / 历史仍需要入口，指标面板
    本身不增加操作步骤。
  - 不做「一键自动猜测站点」：避免在用户没确认前发起网络请求。
- **验证**：191 个离线测试通过（新增 `simple_mode` 往返、`max_items` 提前停止用例）；
  UI 截图确认默认隐藏、切换恢复、关键词行、预算与页数一致。
- **自主测试发现的修复**：
  - `--limit` 会多抓一条详情页 → `Spider.max_items` 在 `_handle_item` 之前停止；
  - 简单模式预览 / 空闲 / 失败文案仍提隐藏入口 → 统一按模式生成；
  - 详细模式页数被旧默认值 1 覆盖 → `settings.max_pages` 改为 0 表示跟随站点；
  - CLI `list` 中文表格错位 → 按显示宽度补齐。
- **未决 / 下次入口**：
  - 简单模式固定 `both`，如需 MySQL 仍要切详细模式；后续可考虑在简单模式增加一个
    「保存到 MySQL」开关。
  - 更成熟产品普遍具备的「本地定时 + 失败告警 + 预设库 + XLSX/Webhook」尚未实现，
    见本轮对标结论。
  - 更多热门站点继续按 `sites.yaml` 预设扩展。

### 2026-11-05 · 更快 / 省流量 / 一句话搜索（1.8.1）

- **目标**：在不牺牲礼貌抓取的前提下，让重复抓取更省流量、更快；把「选站点 → 输关键词」
  进一步压成一句话输入。
- **做了什么**：
  - 新增 `crawler/http_cache.py`：SQLite 按 URL 存 `ETag` / `Last-Modified` / 编码 / 正文，
    路径为 `<输出前缀>.cache.sqlite`；读坏或打不开自动降级。
  - `Fetcher` 接入条件请求：有验证器就带 `If-None-Match` / `If-Modified-Since`，
    304 时复用本地正文并累计 `cache_hits`；只缓存 200 且带验证器的响应。
  - CLI `run` 默认开启缓存并新增 `--no-cache`；摘要显示缓存命中页数。
  - 站点配置新增 `aliases`，内置站点补齐常用叫法。
  - 新增 `crawler/smart_search.py`：NFKC 归一化、别名最长匹配、口语前后缀剥离。
  - 简单模式新增「智能搜索」行，回车自动选站点 / 填关键词 / 开始。
- **关键决定 / 放弃的方案**：
  - 不做完整页面缓存或短 TTL 缓存：内容是否变化交给服务器裁决，避免抓到旧数据。
  - 不做模型语义解析：本地规则零延迟、离线可用，也不会把用户输入发到外部。
  - 没认出站点时不擅自换站点：沿用当前站点填关键词，避免意外跑到别的网站。
- **验证**：204 个离线测试通过（缓存 4 个、智能搜索 7 个）；`compileall` 0；
  CLI 连续两次 `run quotes` 正常，缓存文件按预期生成（上游无 ETag 时退化为普通抓取）；
  GUI 截图确认智能搜索行只出现在简单模式。
- **未决 / 下次入口**：
  - 上游不提供 `ETag` / `Last-Modified` 时缓存不会命中；可评估按站点配置
    `cache_ttl`，但需先确认「新鲜度 vs 省流量」的取舍。
  - 智能搜索目前只覆盖站点识别与关键词清洗；同义词扩展、拼写纠错留给后续。

### 2026-11-06 · 图形 / 命令行合并为单 exe（1.8.2）

- **目标**：在保留浏览器点选功能的前提下减少成品文件数量与体积；命令行继续可用。
- **做了什么**：
  - `launcher_gui.py` 变为统一入口：检测到 `--cli` 时去掉该参数并把剩余参数交给
    `crawler.cli.main`；未指定 `-c/--config` 时自动使用 exe 旁的 `config/sites.yaml`。
  - 打包从“图形 windowed + 命令行 console 两个 exe”改为“单个 console exe +
    `--hide-console hide-early`”：双击时 bootloader 只隐藏自己新开的控制台，
    从命令行调用时保留父控制台，stdout 与退出码正常。
  - 删除 `launcher_cli.py`、`version_cli.txt`；安装包与 README 同步改为 `WebCrawler.exe --cli`。
  - `list` 的用法提示按是否打包显示 `WebCrawler.exe --cli` 或 `python -m crawler`。
- **关键决定 / 放弃的方案**：
  - 不用 windowed exe + `AttachConsole`：GUI 子系统 exe 从 PowerShell 调用时父 shell 不等待，
    退出码也不可靠，脚本化使用会出问题。
  - 不用 `--hide-console hide-early` 之外的自定义隐藏逻辑：PyInstaller 会判断控制台是否
    由自己创建，避免误隐藏用户的命令行窗口。
  - 点选组件（106 MB）保持原样，不压缩、不拆分，功能优先。
- **验证**：208 个测试通过（新增 4 个启动分流用例）；打包版 `--cli --version` 为 `1.8.2`，
  `--cli list` 正常，缺关键词退出码 2，`--cli run quotes --limit 3` 落盘成功；
  模拟双击启动后主窗口出现且无可视控制台窗口；成品合计 127.8 MB，比合并前少 16.9 MB。
- **未决 / 下次入口**：DeepSeek 兜底解析仍待接入；点选组件压缩 + 按需解压可作为后续
  减小分发体积的方案，但需先确认是否需要保持“双击即用点选”。

### 2026-11-06 · DeepSeek 兜底解析（1.9.0）

- **目标**：让一句话搜索覆盖规则认不出的长尾表达，同时不让云端调用变成默认依赖。
- **做了什么**：
  - 新增 `crawler/llm.py`：OpenAI 兼容 `/chat/completions`，10 秒超时、`temperature=0`、
    `max_tokens=200`、只接受 JSON；站点必须存在，关键词超长截断，异常统一抛 LlmError。
  - 简单模式改为「规则优先」：本地规则能确定站点 / 关键词时不联网；只有站点缺失或
    关键词缺失才调用 DeepSeek；失败自动退回规则，不阻断抓取。
  - 首次调用弹一次确认，讲清发送内容；发送前对手机号、邮箱、身份证号脱敏，输入截断 500 字。
  - 设置面板新增启用开关、API Key、接口地址、模型；默认关闭，Key 留空不调用；
    每次启动最多 200 次。
  - 新增 `crawler/secret_store.py`：Windows DPAPI 加密 Key 后写入 `settings.json`；
    换用户 / 换机器解不开时按空 Key 处理。
- **关键决定 / 放弃的方案**：
  - 不把 LLM 放在每一次搜索前：规则命中时不产生费用，也不会把普通输入发出去。
  - 不让 LLM 读网页：只发一句话 + 站点名称/别名，避免评论、用户名等个人信息出境。
  - 不做自动重试与长时间等待：失败就退回规则，界面不卡；异步线程 + 队列回主线程。
  - 不把 Key 放配置模板或代码里：只存在用户自己的 settings.json，且加密。
- **验证**：224 个测试通过（新增 10 个 LLM mock、4 个密钥存储、2 个设置）；
  DPAPI 往返与文件不含明文通过；GUI 用 mock 验证规则失败后调用一次 LLM 并正确落站点/关键词；
  设置面板截图确认字段完整。**真实 DeepSeek Key 尚未实测**，填入后即可验证。
- **未决 / 下次入口**：真实服务商返回的模型名 / 限流需实测；可考虑加「测试连接」按钮；
  按日预算与失败告警仍属于后续「无人值守」方向。

### 2026-11-06 · 详情页预检查（1.9.1）

- **目标**：重复运行同一站点时，不再为已经抓过的条目重新请求详情页。
- **做了什么**：
  - `SqliteStore.exists()` / `MysqlStore.exists()` / `Pipeline.contains()`：只读查唯一键；
    CSV / JSONL 用本次已见集合做同样判断。
  - `Spider` 新增 `should_skip`：列表行字段齐全且唯一键已存在时，直接跳过详情抓取，
    计为重复并累计 `skipped_details`；命令行摘要与日志会显示跳过条数。
  - CLI / GUI 创建 `Spider` 时传入 `pipeline.contains`，默认格式也能享受本次内去重。
  - 唯一键若包含详情字段，禁用预检查，避免详情补值改变去重结果。
- **关键决定 / 放弃的方案**：
  - 不做详情页并发：Fetcher 的 Session / 限速状态不是线程安全的；若共享限速，
    并发也主要被请求间隔限制，收益有限，却增加被封与调试风险。
  - 不把 CSV / JSONL 的 flush 改成批量：项目刻意选择逐条 flush，保证 Ctrl+C 不丢数据。
- **验证**：226 个测试通过；本地夹具第二次运行详情页 0 次、跳过 4 条；
  唯一键来自详情页的站点仍正常抓详情。
- **未决 / 下次入口**：默认简单模式仍是 CSV+JSONL，跨次预检查只在 SQLite / MySQL
  格式下生效；是否让简单模式默认再写一份 SQLite，留给后续决定。

### 2026-11-06 · 热门站点预设与 check 关键词（1.10.0）

- **目标**：让简单模式能直接选几个真实、公开、无需登录的热门接口，不用自己写 YAML。
- **做了什么**：
  - 新增 `bilibili_ranking`（B站热门榜）、`github_search`、`stackoverflow_search` 三个 JSON 预设，
    都配了 `aliases`，简单模式可直接说「B站热门」「GitHub python」。
  - `check` 新增 `--keyword`，并修复 `{keyword}` / `{page}` 占位符：检查时关键词替换、
    页码固定 1；以前关键词站点检查会把占位符原样发出去。
  - GUI「检查选择器」同样带当前关键词，关键词站点未填时先提示。
- **关键决定 / 放弃的方案**：
  - 只选公开、无需登录的 API；知乎/微博/小红书需要登录或强反爬，不硬塞。
  - 不新增站点配置能力，三个预设都用现有的 JSON 点路径 + `template`。
  - 去掉 `gh` / `so` 这类过短别名，避免在英文句子里误命中。
- **验证**：232 个测试通过；真实接口实测 B站排行 100 条、GitHub 2 页 21 条、
  Stack Overflow 2 页 21 条，字段填充率均 100%，check/run 均正常。
- **未决 / 下次入口**：GitHub 匿名搜索 10 次/分钟、Stack Overflow 约 300 次/天，
  页数调大前需确认额度；需要登录的站点仍由用户自己配 Cookie。

### 2026-11-06 · 自动去重开关（1.11.0）

- **目标**：让简单模式默认享受跨次去重，不必先切到 SQLite / MySQL 格式。
- **做了什么**：
  - `Settings` 新增 `auto_dedupe`，默认开启；设置面板新增复选框，旧设置文件缺字段按开启处理。
  - `crawler/pipeline.py` 新增 `with_auto_dedupe()`：有 `unique_by` 且没选 sqlite/mysql/all 时，
    给格式列表补一个 `sqlite`；无唯一键的站点不加。
  - 简单模式与详细模式都走同一套判定；预算行与阶段轨显示「CSV+JSONL+SQLite 去重」。
  - 关闭开关后回到原来的 CSV+JSONL，仅保留本次运行内去重。
- **关键决定 / 放弃的方案**：
  - 不默认把详细模式格式改成 `all`：`all` 会写三种格式，语义太重；只按需要补 SQLite。
  - 不对没有 `unique_by` 的站点写 SQLite：没有唯一键时库只会变大，不会去重。
  - 不新增 CLI 参数：命令行已经可以用 `-f all` / `-f sqlite` 明确选择；GUI 才需要“少一步”。
- **验证**：236 个测试通过；UI 接线检查开启时 `["both", "sqlite"]`、关闭时 `["both"]`；
  预算行正确显示；设置面板开关状态正确。
- **未决 / 下次入口**：简单模式现在会多一个 `.sqlite3` 文件；如果后续觉得目录太杂，
  可以把它收进 `data/.meta/` 隐藏目录。定时运行 + 失败告警仍是下一步的大块。

### 2026-11-07 · 定时运行与失败告警（1.12.0）

- **目标**：关闭程序后仍能按计划抓取；失败或没有新数据时不用一直盯着界面。
- **做了什么**：
  - `Settings` 新增 `scheduled_tasks`（最多 20 条），保存任务描述、频率、时间、星期、
    Webhook 与告警条件；旧设置文件缺字段时按空列表处理。
  - 新增 `crawler/scheduler.py`：把任务拼成 CLI 参数，用 PowerShell `ScheduledTasks`
    注册 / 注销计划任务；打包版执行 `WebCrawler.exe --cli run ...`，源码执行
    `python -m crawler run ...`，并显式写入工作目录，相对输出路径与界面一致。
  - 新增 `crawler/alerts.py`：`fail` / `error` / `empty` / `always` / `never` 五种条件，
    按 Webhook 主机名自动生成飞书 / 企业微信 / 自定义 JSON；只发统计，不发条目内容。
  - CLI `run` 新增 `--webhook`、`--alert-on`、`--auto-dedupe`，告警判定与界面共用。
  - 新增 `crawler/ui/schedule_dialog.py`，详细模式任务卡与命令面板均可打开；
    「保存并创建」注册系统任务，「仅保存」只写设置，删除时同步注销。
- **关键决定 / 放弃的方案**：
  - 不做常驻调度线程：交给 Windows 计划任务，程序关掉也能跑；默认要求当前用户已登录。
  - 中文任务名不直接交给 `schtasks`：任务名限制为 `WebCrawler_` + 白名单字符，
    PowerShell 脚本用 UTF-16LE `-EncodedCommand`，避免中文参数被命令行截断。
  - 告警只发统计与输出文件，不发抓取内容：Webhook 常在群聊里，避免把数据带出去。
  - 「全是重复」不算失败：自动去重默认开启后，否则每天都会误报。
  - 保存与创建分离：允许用户先攒任务、稍后统一注册；创建失败时面板显示 PowerShell 错误尾部。
  - 不新增依赖：告警用已有的 `requests`，计划任务用系统 PowerShell。
- **验证**：254 个测试通过；真实计划任务创建 / 触发 / 输出 / 删除全部通过（源码与打包版各一轮，
  输出 3184 字节）；本地 mock Webhook 收到 CLI payload；面板截图布局正常；
  打包版 `--cli --version` 为 `1.12.0`、`--smoke` 退出码 0。
- **未决 / 下次入口**：
  - 计划任务默认要求当前用户已登录；机器未登录时不执行，暂不做「不管用户是否登录」的凭据存储。
  - 告警失败只记 warning，没有重试队列；需要可靠送达时可在下一步加重试与本地待发队列。
  - 面板还没有读取系统任务的「上次运行时间 / 结果」，后续可用 `Get-ScheduledTaskInfo` 补上。

### 2026-11-07 · 详情页并发（1.13.0）

- **目标**：详情页是耗时大头，在不破坏列表顺序、robots 与限速的前提下把等待重叠起来。
- **做了什么**：
  - `Spider` 新增 `concurrency=1..4`：只对详情页生效，按批提交、按列表顺序收集；
    同一批重复地址共用 future，详情结果只统计一次；条数上限与停止指令在批边界检查。
  - `Fetcher` 从“线程不安全”改为同实例多线程可用：
    - 线程独立 `requests.Session`，复制站点 headers / Cookie / 代理；
    - 每个线程各自维护基础 `delay`，并发只重叠网络等待；
    - robots 的 `Crawl-delay` 用 `_crawl_next` 全局预约时间槽，多线程也不能突破；
    - `HttpCache` 加锁并允许连接跨线程；代理轮换、robots 缓存、304 计数加锁；
    - `render: true` 在 `Spider` 里强制回到 1，`Fetcher` 的渲染路径再加一把串行锁。
  - CLI `--concurrency`、详细模式「并发」输入、定时任务面板「详情并发」三处接线；
    `settings.json` 与 `scheduled_tasks` 都保存该值，旧文件缺字段按 1 处理。
  - 原理导读里 `_throttle` 的代码节选同步改为线程化版本。
- **关键决定 / 放弃的方案**：
  - 不给列表页开并发：翻页依赖上一页结果，且顺序请求最容易解释；收益主要在详情页。
  - `delay` 按线程计算，而不是全局限速：用户显式选择并发时才提高同域频率；
    默认 1 保持原来的串行行为。robots 的 Crawl-delay 始终全局限速，不随并发放宽。
  - 分批而不是整页提交：避免一次把整页详情塞进线程池，内存与请求突增都更可控。
  - 不以“输出乱序”换吞吐：按列表顺序收集，CSV / JSONL 行序与串行完全一致。
  - 不在工作线程更新 `Stats` / 回调 / 详情缓存：统计与写盘全部回主线程，避免 Tk 回调跨线程。
- **验证**：268 个测试通过；`quotes` 实测 8 个详情页串行 23.3s、并发 4 为 15.1s，
  写入 10 条与详情 8 条完全一致；打包版 5 条输出顺序与页面顺序一致；
  详细模式与定时任务面板截图检查通过。
- **未决 / 下次入口**：
  - 并发只重叠网络等待；如果站点响应很快、`delay` 又大，提升有限。要更快需要用户主动调小间隔。
  - 每批等待最慢的请求，单个超时会把该批拖到超时上限；后续可改成有序滑动窗口。
  - 目前上限固定 1–4；若后续要 8 路以上，需要重新评估同域礼貌策略与内存占用。

### 2026-11-08 · 网址一键抓（1.14.0）

- **目标**：把“第一次用一个新网站”从填站点表单降到粘贴一个地址；不建站点也能先抓一页看看。
- **做了什么**：
  - 新增 `crawler/ui/quick_crawl.py`：URL + 页数 + 保存开关 + JS 渲染开关；
    读取一次页面后复用 `AutoDetectDialog` 展示候选，选中即回调应用层。
  - 简单模式「智能搜索」右侧加「粘贴网址」，详细模式站点行与 `Ctrl+K` 命令面板也加入口。
  - 不保存时把识别结果做成内存里的临时 `SiteConfig`，直接走现有抓取流程；
    勾选保存才 `upsert_site` 写入 `sites.yaml`。key 由域名生成（`quick_<host>`），冲突自动加序号。
  - 识别结果自动挑 `link` 或 `title` 作为 `unique_by`，配合默认自动去重。
  - `AutoDetectDialog` 支持自定义标题 / 说明 / 主按钮文案，一键抓复用同一套候选卡片。
  - 修复自动识别漏掉“列表项直接挂在 `<body>` 下”的问题：父节点遍历不再跳过 `body`。
- **关键决定 / 放弃的方案**：
  - 复用现有 `autodetect`，不另写识别逻辑：候选质量、排序与站点向导保持一致。
  - 默认不写 `sites.yaml`：一键抓是探索行为，显式勾选才污染配置。
  - 默认只抓 1 页、顺序并发：先拿到结果；要翻页/并发可保存为站点后在详细模式调。
  - 默认遵守 robots，不在这个入口提供关闭开关；需要关闭时走站点表单。
  - 识别是同步的一次请求（带 watch 光标），与新建站点的自动识别行为一致；
    后续若嫌卡顿再改成后台线程。
- **验证**：274 个测试通过；本地演示页识别出 1 个候选（`div.quote`，5 条），
  临时站点抓取落盘 5 条（JSONL 309 字节）；勾选保存后 YAML 正确新增；
  简单模式入口、一键抓面板、候选窗口截图检查通过。
- **未决 / 下次入口**：
  - 识别时主窗口会短暂无响应（最多一个请求超时）；可改成后台线程 + 进度。
  - 一键抓暂不识别详情页字段；需要详情字段时保存为站点后用站点编辑器补。
  - 临时站点只活到本次会话；关闭前没勾选保存就消失，考虑在结果区提示“保存为站点”。

### 2026-11-08 · 一句话建任务（1.15.0）

- **目标**：把创建定时任务从「打开面板、填站点/关键词/页数/时间/告警」降成说一句话。
- **做了什么**：
  - 新增 `crawler/task_intent.py`：纯本地规则解析每天 / 每周几 / 工作日 / 周末、
    `9点` / `早上8点` / `晚上8点` / `9:30` / `9点半`，并复用 `smart_search` 识别站点与关键词。
  - 新增 `crawler/ui/task_confirm.py`：预填站点、关键词、页数、频率、星期、时间、
    Webhook 与告警条件；支持「创建定时任务」和「现在抓一次」。
  - 简单模式智能搜索先判断定时意图；没有频率词时保持原来的立即搜索行为。
  - 句子里的飞书 / 企业微信 Webhook 地址会抽出来；没有地址时确认卡里可粘贴。
  - 创建成功后写 `settings.json`；失败保留确认卡并显示 PowerShell 错误尾部。
- **关键决定 / 放弃的方案**：
  - 只用本地规则，不把「每天几点」交给大模型：调度参数错一次的代价比关键词错一次高。
  - 必须出现频率词才视为定时意图，避免把「每天」当普通关键词时误弹任务卡。
  - 一定先确认再创建：自然语言有歧义，自动注册系统任务风险太高。
  - 告警必须落到具体 Webhook 地址；只说「发飞书」而没有地址时，确认卡提示先粘贴。
  - 不支持的「每月 / 每小时」不静默降级成每天，仍按普通搜索处理。
- **修复的隐藏问题**：`CrawlerApp._collect_settings()` 之前重建 `Settings` 时没有复制
  `scheduled_tasks` 与 `llm_*` 字段，任何一次设置保存都会把已保存的定时任务和 DeepSeek 配置清空；
  已改为从上一份设置原样保留，并用真实任务创建 + settings 落盘验证。
- **验证**：284 个测试通过（含设置保存回归用例）；本地确认卡解析
  「每周一和周四晚上8点抓B站猫，抓完发飞书 + 地址」得到
  `weekly / 20:00 / MON+THU / Webhook / fail`；真实 Windows 任务创建 → settings 写入 →
  删除 → 不存在；一句话入口与确认卡截图检查通过。
- **未决 / 下次入口**：
  - 只支持每天 / 每周；「每月」「每小时」需要先扩展 scheduler 的频率模型。
  - 只说「发飞书」但没有地址时仍需手动粘贴；后续可加一个默认 Webhook 设置。
  - 一句话里只有裸网址时还不能直接建任务；需要先用「网址一键抓」保存成站点。

### 2026-11-08 · 全量检查与小优化（1.15.1）

- **目标**：把最近几轮功能整体过一遍，修掉明显的状态丢失与解析浪费，不引入新功能。
- **做了什么**：
  - 对照 `Settings` 字段清单检查 `_collect_settings()`，发现 `auto_dedupe` 也未被复制：
    用户在设置面板关闭自动去重后，下一次任何保存都会把它重新打开；已补上。
  - 设置保存回归用例扩展到 `auto_dedupe`，避免以后新增字段再次漏复制。
  - `Parser.extract` 的单值回退改为找到第一个非空就停，不再为后面的节点逐个取值。
  - 一句话任务的时间解析先剥离 URL，避免端口数字被误判成时间。
  - 计划任务创建成功后若 settings 写入失败，撤销刚注册的系统任务，避免孤儿任务。
  - 清理未使用的导入；原理导读的解析器节选同步到新实现，避免 test_guide 失败。
- **关键决定 / 放弃的方案**：
  - 不改 CSV / JSONL 的逐条 flush：实测 1000 条 CSV+JSONL+SQLite 写入约 0.06 秒，
    落盘不是瓶颈，保留“中断最多丢一条”的语义。
  - 不把 SQLite 改成批量 commit：唯一键冲突需要 rollback，批量提交会让回滚范围变大，
    当前吞吐已经足够。
  - 不做大范围 UI 重构；这轮只做低风险、可验证的小修。
- **验证**：285 个测试通过（新增 URL 端口用例）；`compileall` 通过；
  落盘基准 1000 条约 0.06 秒；1.15.1 打包后 `--cli --version` 与 `--smoke` 均正常。
- **未决 / 下次入口**：
  - 「网址一键抓」的自动识别仍是同步请求，慢站会短暂冻结界面；可改后台线程。
  - 定时任务列表上限 20 条只在读取时截断，新增时未提示；后续可在创建时提示清理。
  - 需要更系统的静态检查；本机没有 ruff / pyflakes，暂靠 compileall + 测试。

### 2026-11-08 · 后台识别、任务上限与静态检查（1.15.2）

- **目标**：收掉上一轮列出的三个尾巴，同时用静态检查再扫一遍真实缺陷。
- **做了什么**：
  - 网址一键抓的 `detect_from_url` 移到后台线程，结果经 `queue.Queue` 回到 Tk 主线程；
    识别期间禁用按钮，完成后恢复；窗口关闭后自动停止轮询。
  - 定时任务上限提取为 `MAX_SCHEDULED_TASKS`；一句话建任务和定时任务面板在新增前检查，
    满 20 条时直接提示先删除，避免先创建系统任务再被设置截断。
  - 新增 `ruff.toml`、`requirements-dev.txt`、`tools/check.ps1`，ruff 只保留高信号规则
    （E4 / E7 / E9 / F），检查脚本依次跑 compileall、ruff、unittest。
  - 跑 ruff 发现 `launcher_gui._show_console()` 使用未导入的 `ctypes`，异常被兜底吞掉，
    导致打包版从资源管理器启动 `--cli` 时控制台不显示；已补上 `import ctypes`。
  - 清理 4 处未使用导入 / 空 f-string 与 1 处测试无用变量。
- **关键决定 / 放弃的方案**：
  - 用 `queue.Queue + after(100)` 而不是 `root.after` 调度后台任务，避免在子线程碰 Tk。
  - 静态检查只选 F/E9 类高信号规则，不启用会制造大量风格噪音的规则集。
  - 任务上限在“创建前”检查，而不是保存后截断：系统任务与 settings 必须一致。
- **验证**：286 个测试通过、ruff 全绿；后台识别实测 `_detect()` 11ms 返回，
  随后拿到 1 个候选；1.15.2 打包后版本与冒烟正常。
- **未决 / 下次入口**：
  - `check.ps1` 依赖 `.venv` 路径，CI 或别的机器需要先建虚拟环境。
  - 任务满 20 条时还没有“批量清理”入口；后续可在面板加多选删除。
  - ruff 目前只查高信号规则，若想统一风格再逐步启用 E501 / I / UP 等。

### 2026-11-08 · 用 CDP 替换 Playwright，成品 128 MB → 22 MB（1.15.3）

- **目标**：在不删点选 / JS 渲染的前提下把成品体积降下来，并把“为什么这么打包、怎么用浏览器”的说明补详细。
- **做了什么**：
  - 排查体积：`picker_deps` 106 MB，其中 `playwright\driver\node.exe` 约 90 MB，
    Playwright 自带的 driver package 约 13 MB；只删 `.map/.md/.ts` 最多省 2 MB，无法解决。
  - 新增 `crawler/cdp.py`：启动系统 Edge / Chrome 的 `--remote-debugging-port=0`，
    用 `websocket-client` 连接页面调试端口；实现导航、`domcontentloaded/load/networkidle` 等待、
    `wait_selector`、取 HTML、HTTP 状态、cookies / localStorage 登录态与点选 binding。
  - `crawler/fetcher.py` 的 `render: true` 路径改走 `CDPBrowser.navigate()`；
    `crawler/ui/picker.py` 改走 CDP，PICKER_JS 的回调改为传 JSON 字符串。
  - `build_exe.ps1` 删除 Playwright 安装与 `picker_deps` 复制；`installer.iss` 同步移除该目录；
    `requirements.txt` 增加 `websocket-client`；`launcher_gui.py` 删除 `picker_deps` 挂载。
- **关键决定**：
  - 不把 `picker_deps` 改成“可选下载包”：用户明确要求保留功能，缺目录时点选 / 渲染会不可用，
    体验不完整。直接控制系统浏览器既保功能又真正减小体积。
  - 不自己实现 WebSocket，也不引入 Selenium / msedgedriver：`websocket-client` 纯 Python、
    体积约 0.2 MB，Edge / Chrome 都支持同一套 CDP，不需要版本匹配的 driver。
  - `render: true` 仍强制串行；浏览器实例一个页面，Fetcher 已有的渲染锁继续生效。
- **排掉的坑**：
  - `Runtime.addBinding` 的回调参数按 JSON 字符串传，PICKER_JS 里先 `JSON.stringify`，
    否则对象会变成 `[object Object]`。
  - CDP 的 `Page.navigate` 对 HTTP 404 不抛错，必须读 `Network.responseReceived(Document)` 的
    status 再判断；已在 fetcher 层保留 `status >= 400` 的失败处理。
  - `networkidle` 的 `Page.loadEventFired` 可能先于等待调用到达，事件必须先入队；
    `CDPSession` 用按方法名的事件缓冲，等待时先查缓冲再收新消息。
  - 关闭浏览器用 `taskkill /F /T` 杀掉页面与子进程，再删临时 `user-data-dir`，
    避免残留 Edge 进程占用临时目录。
- **验证**：
  - 292 个离线测试通过；ruff 全绿；`compileall` 通过。
  - 本地 HTTP 实测：200 页面取到 JS 渲染后的 HTML；302 跟随到最终地址；404 按失败处理。
  - 点选实测：headed Edge + 自动点击列表项，收到 `div.item`（命中 2 处），关闭后进程退出。
  - 打包：`WebCrawler\` 22.30 MB（exe 21.06 MB），`--cli --version` 与 `--smoke` 均正常。
- **未决 / 下次入口**：
  - 企业环境若禁用浏览器远程调试，点选 / 渲染会失败，已在 README 排错表写明；
    需要时可增加 `--remote-debugging-pipe` 的备用通道（当前未实现）。
  - 下一轮可继续看：包体已不再是瓶颈，优先补使用说明、测试或功能。

### 2026-11-09 · 定时任务扩展与 app.py 拆分（1.16.0）

- **目标**：按顺序收掉三件事——清理旧交付包与文档顺序、补定时任务的频率/批量/默认
  Webhook、把 4.2k 行的 `ui/app.py` 拆开，同时保持行为不变。
- **做了什么**：
  - 删除根目录 `网页爬虫-交付版-1.7.0.zip`（78 MB，11/02 的旧交付物）。
  - 把 DEVLOG 里误插在会话记录开头的 1.15.3 条目挪回末尾，恢复按时间追加的顺序。
  - `scheduler.py`：新增 `monthly`（`days_of_month` 1–31，可多选）与 `hourly`
    （`interval_hours` 1–23，`time` 作为起始锚点），补充 `describe_frequency`、
    `normalize_days_of_month`、`normalize_interval_hours` 与 `delete_tasks` 批量注销。
  - `task_intent.py`：识别「每月 1 号和 15 号」「每 2 小时 / 每隔 3 小时」，
    频率优先级 每小时 > 每月 > 每周 > 每天；解析时间前先摘掉频率短语，避免「2 小时」被当成 02:00。
  - `schedule_dialog.py`：频率下拉扩到四项，按频率显示星期 / 每月几号 / 间隔行；
    列表改多选（Ctrl / Shift / Delete），「删除选中」一次注销多条，单条失败只提示不中断；
    新建任务预填默认 Webhook；列表行改用 `describe_frequency` 显示；
    底部新增「立即运行」，用当前参数先跑一次（不创建计划任务）。
  - `task_confirm.py`：确认卡同步支持每月 / 每小时，预填默认 Webhook，摘要用统一频率描述。
  - `settings.py`：新增 `default_webhook`；`scheduled_tasks` 增加 `days_of_month` /
    `interval_hours`，旧任务缺字段时按每天兼容；`settings_dialog.py` 新增默认 Webhook 输入。
  - `ui/app.py` 拆分：卡片构建、抓取流程、站点视图、运行历史、设置持久化、仪表盘
    六块移到 `ui/panels/`，`CrawlerApp` 改为六个 mixin 组合；`clip_url` / 数字解析 /
    `open_path` 移到 `ui/common.py`，app 与面板共用。主文件 4.2k → 2.6k 行。
- **关键决定 / 放弃的方案**：
  - 面板用 mixin 而不是独立 Widget 组件：这些面板大量读写窗口状态（变量、队列、指标），
    改成独立组件要传几十个回调，风险远大于收益；mixin 只搬家不改逻辑，调用方零改动。
  - 每小时不建 24 条每日触发器，而是 `-Once` + `RepetitionInterval`；重复时长用 10 年
    而不是无限，避免 Task Scheduler 不收 `TimeSpan.MaxValue`。
  - 每月不自动把 29–31 号补成月末：跨月行为交给系统，文档写明，避免自作主张。
  - 批量删除串行调用 `Unregister-ScheduledTask`，单条失败继续处理其余，最后统一提示。
- **验证**：
  - 315 个离线测试通过（新增 19 个：每月/每小时校验与触发器、批量删除、频率描述、
    一句话解析、设置往返与默认 Webhook、面板「立即运行」）；ruff 全绿；`--smoke` 退出码 0。
  - 拆分后用离线示例跑通一轮：状态「完成：5 条」、历史 1 条、吞吐 40 条/s、错误率 0%，
    站点字段表 4 行；确认历史 / 仪表盘 / 站点视图三个 mixin 正常。
  - 定时任务面板实拍：切到每月显示「每月几号 1,15」，每小时显示「间隔 3 小时」；
    批量删除 2 条后剩 1 条且保存成功。
- **未决 / 下次入口**：
  - 已按项目负责人确认发 `1.16.0`；发版时一并修正 `version_gui.txt` 里 filevers 停留在
    `1.12.0`、与字符串版本不一致的问题。
  - `app.py` 仍有约 2.6k 行（队列轮询 / 诊断条 / 响应式等），下一轮可继续拆
    「队列轮询」与「诊断条」。
  - 每月 29–31 号的短月行为、每小时任务 10 年后到期，暂由文档说明，未做自动续期。

### 2026-11-09 · B 站匿名访问与风控处理（1.17.0 前半）

- **目标**：让 B 站预设更好用、更抗风控：不再依赖写死的 Cookie，搜索能真正返回数据，
  并补上热门 / 视频详情 / 相关推荐这类公开接口。
- **做了什么**：
  - 新增 `crawler/bilibili.py`：`finger/spi` 匿名 buvid 获取、Cookie 头合并 / 覆盖、
    风控识别（HTTP 412、`code=-352/-403/-412/-799`、只返回 `v_voucher` 占位）与分级提示。
  - `Fetcher`：首次请求 B 站前自动注入 buvid（用户自带 Cookie 优先保留）；识别到风控时
    刷新 Cookie、退避 1–5 秒重试一次；需要签名的 `v_voucher` 不重试，直接给出换接口提示。
  - `parser.extract_items_json` 支持 `container` 指向单个对象，视频详情接口可直接当站点。
  - 预设：`bilibili_search` 改用 `/x/web-interface/search/type`；新增 `bilibili_popular`、
    `bilibili_video`、`bilibili_related`；`bilibili_comments` 去掉写死的过期 Cookie。
  - README 新增「B 站公开接口怎么用」，写清 6 个预设、限速建议与不做的边界。
- **关键决定 / 放弃的方案**：
  - **不实现 WBI 签名**：它是 B 站对接口的访问控制；缺签名时改用匿名可用的旧版搜索接口，
    而不是自己算签名去绕过。同理不做登录、验证码与 Cookie 池。
  - 不把 buvid 写进 `sites.yaml` 或设置文件：每次运行现取，避免过期后整站 `-352`。
  - 风控只退避重试一次：高频重试会加重风控，一次不成就把原因和建议交给用户。
  - 不新增 CLI 参数：B 站支持放在 Fetcher 内部自动完成，配置与命令保持通用。
- **验证**：
  - 335 个离线测试通过（新增 20 个）；ruff 全绿。
  - 真实接口实测（`--limit 3`）：搜索 20 条/页、综合热门 20、视频详情 1、相关推荐 40、
    评论 20；`check bilibili_search --keyword 猫` 正常。
  - 打包版 `--cli run bilibili_search --keyword 猫 --limit 2`：日志出现
    「已自动获取匿名 Cookie」，写入 2 条、字段完整；`--smoke` 退出码 0。
- **未决 / 下次入口**：
  - 搜索接口是旧版公开接口，B 站若下线需改用其他公开来源；不要用 WBI 签名兜底。
  - 评论只取第一页（`pn=1`）；要做多页评论可把 `pn` 改成 `{page}` 并自行确认授权与频率。
  - 版本号待负责人敲定；建议 `1.17.0`（新增预设与匿名访问能力）。

### 2026-11-09 · 评论楼中楼、风控观测与失败重跑（1.17.0）

- **目标**：把「全部」四项一次做完：评论多页 + 楼中楼、风控观测、失败重跑，并发布 1.17.0。
- **做了什么**：
  - `bilibili_comments` 改用 `pn={page}` 翻页、默认 2 页，补 `rpid` / `rcount` 字段；
    新增 `bilibili_comment_replies`（关键词填主评论 rpid）抓楼中楼。
  - `Fetcher` 增加风控计数：`risk_hits` / `cookie_refreshes` / `risk_notes` 与
    `risk_summary()`；命令行摘要新增「风控 : N 次（刷新 Cookie M 次）」，
    界面写日志并弹 Toast。
  - 新增 `crawler/failures.py`：失败清单 SQLite（站点/阶段/URL/原因/列表行快照/attempts），
    同一 URL 反复失败累加次数。
  - 新增 `crawler/retry.py`：只补跑详情页失败，成功即标记 resolved；CSV / JSONL 按
    `unique_by` 重写（不产生重复行），SQLite 用 upsert；`storage.SqliteStore.upsert` 同步补上。
  - `Spider.on_page_error` 详情失败时多传列表行快照（四参数），旧三参数回调自动兼容。
  - CLI 新增 `retry <站点>`；`run` 结束打印待重跑条数；GUI 诊断条新增
    「重跑失败项（N）」，后台线程补跑并回写，完成后刷新计数与提示。
  - 版本升到 `1.17.0`：`__init__.py`、`version_gui.txt`、`installer.iss`、CHANGELOG 同步。
- **关键决定 / 放弃的方案**：
  - 只重跑详情页失败；列表页失败需要整轮重跑（补列表页会重新翻页，语义不同）。
  - CSV / JSONL 用"重写"而不是"追加"：追加会产生同一行的第二份，重写才能保证结果干净；
    SQLite 用 upsert 原地更新。
  - MySQL 暂不参与重跑回写：连接信息在设置里，命令行/面板不总能拿到，不做猜测。
  - 失败清单单独一个 SQLite 文件，不混进 CSV / JSONL，避免污染结果。
- **验证**：
  - 348 个离线测试通过（新增 11 个失败清单 / 重跑用例、2 个 SQLite upsert 用例）；ruff 全绿。
  - 真实接口：评论 2 页、楼中楼 20 条、搜索 / 热门 / 详情 / 相关均正常。
  - 失败重跑端到端（CLI）：详情页先 500 → 2 条入清单；`retry` 后 2 条补齐，
    CSV / JSONL 各 2 行且 `born` 已填。
  - 界面链路：跑一轮失败 → 诊断条计数 1 → 点「重跑失败项」→ 补全、计数归零。
- **未决 / 下次入口**：
  - 列表页失败的重跑、MySQL 回写、失败清单的清理入口还没做。
  - 评论 / 楼中楼的 `oid` 是预设里写死的视频，换视频需要手动改 URL。
  - 打包版需在发版时重新构建并做一次 CLI 冒烟。

### 2026-11-09 · 站点变量：评论 oid 变成参数（1.18.0）

- **目标**：评论接口的 `oid` 不再写死在 URL 里，换视频只改输入。
- **做了什么**：
  - `SiteConfig.variables`：站点可声明自定义占位符（如 `oid`），`start_urls` 写 `{oid}`；
    `Spider` 在填 `{keyword}` 后按同样规则编码替换变量，界面 / `--var` 覆盖默认值。
  - 配置解析新增校验：未定义占位符、保留名（keyword / page）、非法变量名直接报错。
  - `bilibili_comments`：`oid={keyword}`，关键词填 BV 号或 aid（实测 BV 可直接用）。
  - `bilibili_comment_replies`：`oid={oid}` + `root={keyword}`，视频号放进 variables，
    界面自动出现「变量 oid」输入行，命令行 `--var oid=...`。
  - `selector_check.fill_check_url` 与 CLI `check` 同步支持变量。
  - 后续优化：占位符替换收敛到 `crawler/urlfill.py`（Spider / check / 界面预览共用）；
    已有 `buvid3` Cookie 时跳过 `finger/spi`；界面在会话内记住各站点的变量输入；
    `check` 对未知名变量给提示；评论默认页数从 2 改回 1，少发一次空请求。
  - README / 配置示例 / 原理导读节选同步。
- **关键决定 / 放弃的方案**：
  - 不做 B 站专用参数，而是做成通用的站点变量：`{oid}` 只是占位符，其他站点也能用。
  - 变量值按 `quote_plus` 编码，和 `{keyword}` 一致；空值不覆盖配置默认值。
  - 楼中楼必须同时有视频号和 root，所以一个做关键词、一个做变量；不把两个 ID 拼成一个字符串
    （拆分规则会把配置复杂度转嫁给用户）。
  - 不把变量写进定时任务描述：定时任务用配置里的默认值，需要别的值就改配置或新增任务预设。
- **验证**：
  - 368 个离线测试通过（新增 12 个：变量解析、占位符校验、URL 替换、check 替换、
    `--var`、Cookie 检测 / 跳过 buvid、界面变量记忆）。
  - 真实接口：`bilibili_comments --keyword BV1GJ411x7h7` 2 条；
    `bilibili_comment_replies --keyword 318675704769 --var oid=...` 2 条。
  - 界面实拍：楼中楼显示「变量 oid」行，切到评论后自动隐藏；变量值随站点重置为默认。
- **未决 / 下次入口**：
  - 定时任务 / 一句话建任务目前不带变量值，只能用配置默认值；要支持需扩展任务结构。
  - 变量名冲突（不同站点同名）不是问题，但调度时只认当前站点。
  - 版本号待负责人敲定；建议 `1.18.0`（新增通用能力）。

### 2026-11-09 · 界面密度与矮窗口布局（1.18.1）

- **目标**：把 820 / 900 高窗口里“结果预览完全看不见”的问题修掉，
  同时收紧任务卡、给右栏补内容。
- **做了什么**：
  - 根因：任务卡 332px + 日志自然高度 178px 超过工作区，预览行被挤成 1px。
  - 任务卡：简单模式隐藏参数分隔线；输入框 ttk padding 7→5；关键词 / 变量 /
    智能搜索行留白 6→4；任务卡高度 332→285。
  - 日志与预览：两行都参与分配（1:2），预览保底 90px；日志头 / 工具栏 / 文本
    内边距各收 2–4px，矮窗口也能看到两行日志。
  - `_fit_vertical` 改用根窗口高度推算工作区，避免拖动时用到上一帧的 left 高度。
  - 右侧新增「最近运行」卡片：最近 3 轮时间 / 站点 / 条数 / 耗时 + 打开输出；
    运行结束自动刷新。
  - 最小窗口、默认窗口、简单 / 详细模式都实拍确认；`docs/gui.png` 更新。
- **验证**：
  - 369 个离线测试通过（新增 1 个最近运行卡片渲染）。
  - 1280x820 / 1440x900 / 1280x940 三档截图：预览均可见，日志至少两行，
    任务卡无控件重叠；简单 / 详细模式切换正常。
  - ruff 全绿，`--smoke` 退出码 0。
- **未决**：
  - 右栏在 1440x1000 以上仍会留白，后续可放“站点健康度”或输出体积趋势。
  - 日志工具栏仍占一行，若还想多两行日志，可改成可折叠。

### 2026-11-12 · 登录助手：人过验证码，程序复用会话（1.19.0）

- **目标**：回答“登录 / 验证码怎么办”，给出可落地的方案，而不是绕过。
- **做了什么**：
  - 新增 `crawler/login.py`：`login_site()` 打开可见 Edge / Chrome，等用户
    完成登录 / 验证码后读取 Cookie 与 localStorage，写成 Playwright
    `storage_state`（默认 `data/<站点>.storage.json`）。
  - CDP 增加 `cookies()` / `current_url()` / `local_storage()`，复用现有浏览器驱动。
  - `Fetcher` 新增 `storage_state` 参数：HTTP 请求注入 Cookie（按域名过滤），
    `render: true` 时整份交给 CDP；`run_selector_check` 同步支持。
  - CLI 新增 `login` 子命令与 `--storage-state`；`run` / `check` / `retry`
    自动找默认登录态。
  - GUI：详细模式任务卡「登录」、`Ctrl+K` 命令面板入口；后台线程开窗，
    主线程弹提示，用户点确定后导出 Cookie。
  - README 新增「登录 / 验证码怎么办」，列三种方式与边界。
- **关键决定 / 放弃的方案**：
  - 不做自动打码、不接打码平台：验证码是给人过的，工具只复用登录结果。
  - 用可见浏览器而不是内置登录表单：扫码 / 短信 / 滑块都能覆盖，也不接触密码。
  - 默认路径 + 自动读取，避免每次都写 `--storage-state`；文件名含站点 key，互不干扰。
  - Cookie 按目标站点域名过滤，避免把第三方 Cookie 带给无关请求。
  - 显式 `Cookie` 头优先于登录态：用户手填的值更可能是当前调试结果。
- **验证**：
  - 376 个离线测试通过（新增 7 个登录态用例）；ruff 全绿，`--smoke` 退出码 0。
  - 本地端到端：登录页设置 Cookie → 导出 storage_state → run 复用成功；
    无 Cookie 时 403，带登录态 1 条数据。
  - 真实浏览器窗口能打开并导出 Cookie（本地服务）；未对真实账号登录测试。
- **未决 / 下次入口**：
  - 登录态过期检测（401 / 跳登录页自动提示重新登录）还没做。
  - 不支持自动点击“登录”按钮；需要用户手动完成。
  - 版本号待负责人敲定；建议 `1.19.0`（新增能力）。

### 2026-11-12 · 登录态自动续期与 refresh（1.20.0）

- **目标**：回答“能不能全自动”，把能自动的部分做掉：登录后的抓取与会话续期。
- **做了什么**：
  - `Fetcher.close()` 在加载登录态时，把本轮 `session.cookies` 的新增 / 更新项合并回
    storage_state（保留原 Cookie 与 origins，过期项剔除）；同一轮只写一次。
  - 新增 `crawler refresh <站点>`：访问一次站点（默认第一个 start_urls，可 `--url`），
    触发服务端续期并回写；可挂计划任务做保活。
  - README 增加「能全自动吗？」表格：抓取全自动、会话自动续期、验证码必须人一次、
    打码平台不内置。
- **关键决定 / 放弃的方案**：
  - 不内置账号密码托管 / 自动填表：密码是敏感信息，且多数站点仍有验证码 / 2FA，
    收益低、风险高。
  - 不接第三方打码服务：费用、合规、稳定性都不可控，也不符合项目边界。
  - 续期只在 `close()` 写一次，避免并发详情线程频繁写文件；失败只告警不中断抓取。
- **验证**：
  - 379 个离线测试通过（新增 1 个 Set-Cookie 回写用例）；ruff 全绿，`--smoke` 0。
  - 本地服务验证：载入 state → 访问设置新 Cookie 的页面 → 关闭后新旧 Cookie 都在。
- **未决**：
  - 登录态彻底过期（服务端不再续期）仍需人重新 `login`；当前只提示，不自动打码。
  - `refresh` 还没放进图形界面的计划任务面板，需要用命令行或系统计划任务。

### 2026-11-12 · 原理导读第 08 章：登录与自动续期（1.20.1）

- **目标**：把登录助手、storage_state、自动续期讲清楚，能对着源码看。
- **做了什么**：
  - `guide_content.py` 新增第 08 章「登录、验证码与自动续期」，5 段讲解 +
    4 段代码：`login_site()` 可见浏览器、storage_state JSON 结构、
    `Fetcher.close()` 回写、`refresh` 保活命令。
  - 代码块带 `source_file` / `symbol` / `anchor`，`test_guide` 会校验它们
    还能在真实源码里找到，防止讲解过期。
  - README 更新章节数 7 → 8，并放第 08 章截图 `docs/guide-login.png`。
- **关键决定**：
  - 第 08 章放在“想改东西改哪里”之后，作为最后一个专题：先会改，再理解登录边界。
  - 只讲“人能过一次验证、程序复用会话”，明确不自动打码、不托管密码。
- **验证**：
  - 379 个离线测试通过（guide 结构 + 锚点校验）；导读窗口实拍第 08 章正常。
  - ruff 全绿，`--smoke` = 0。
- **未决**：
  - 导读里的登录示例仍是本地/命令行流程，后续可加“点一下打开登录助手”的按钮。

### 2026-11-12 · 定时任务变量与列表页补跑（1.21.0）

- **目标**：补齐“全自动”的两块短板——计划任务丢变量/登录态、列表页失败只能整轮重跑。
- **做了什么**：
  - 定时任务 extra：SchedulerDialog / TaskConfirmDialog 接收 `task_extras`，
    保存时把站点 `variables` 与 `storage_state` 写进任务；`build_cli_arguments`
    生成 `--var` / `--storage-state`。
  - 编辑同一站点的任务时保留任务里已存的变量/登录态，不被当前界面覆盖。
  - 新增 `retry_list_failures()`：把失败页当作单页站点，用 Spider 重新抓列表和
    详情，只把新键追加进输出；`retry_all_failures()` 串起详情 + 列表。
  - `merge_outputs(only_new=True)` 与空值保护：列表补抓不覆盖已有详情字段。
  - 失败清单不再依赖 `detail`，纯列表站点的失败页也会记录。
- **关键决定**：
  - 列表补跑只追加新键，不更新已有行：列表字段不完整，覆盖会把详情字段抹掉。
  - 任务保存的是“快照值”，不是运行时再读配置；这样计划任务可复现，换配置不影响旧任务。
  - 立即运行（on_run_now）也会把任务里的变量写回界面，再走正常抓取。
- **验证**：
  - 385 个离线测试通过（新增 6 个）；列表页端到端：500 → retry → 新增 2 条、清单归零。
  - ruff 全绿，`--smoke` 0；打包版待构建验证。
- **未决**：
  - 列表页补跑依赖 `unique_by`；没有唯一键的站点仍只能整轮重跑。
  - MySQL 仍不参与回写。

### 2026-11-12 · Excel 导出（1.22.0）

- **目标**：给非技术用户一个能直接双击打开的 `.xlsx`，且不增加打包体积。
- **做了什么**：
  - 新增 `crawler/xlsx.py`：zipfile + 手写 OOXML，表头加粗、冻结首行、
    自动筛选、列宽估算；数字写成数字，其余内联字符串，避免 ID 变科学计数法。
  - `Pipeline` 新增 `xlsx` 格式，`all` 变成 CSV+JSONL+SQLite+Excel；
    CLI / 格式下拉 / 定时任务格式同步。
  - 预览「导出」默认 Excel，也可选 CSV；只导出当前筛选/排序后的行。
  - `merge_outputs` 支持重写 Excel；只有 Excel 输出时用 `read_workbook()` 读回再更新。
- **关键决定**：
  - 不引入 openpyxl：单 exe 体积敏感，且只需要“能打开、能筛选”的单表；
    标准库实现约 250 行，可控。
  - 所有值尽量按文本写，只有数值保持数值：ID、BV 号、电话号码不会丢精度。
  - 导出当前预览而不是全量：预览本来只保留最近 500 条；全量请用 `-f xlsx`。
- **验证**：
  - 391 个离线测试通过（新增 6 个 xlsx 用例）；用本机 Excel 实际打开，
    UsedRange 3×6、无修复提示。
  - CLI `-f all` 生成四类文件；`retry` 能重写 Excel；ruff 全绿，`--smoke` 0。
- **未决**：
  - 单工作表、无公式/图表/多 sheet；超大数据仍是全量内存后一次性写出。

### 2026-11-12 · 系统体检与启动路径修复（1.22.1）

- **目标**：把“单测全绿”推进到“系统级敢长期挂着跑”。
- **做了什么**：
  - 新增 `tools/health_check.py`：打包版版本 / smoke、干净目录首次启动、
    11 个预设小样本、登录助手 → run 复用 → refresh、Excel 读回；
    `--scheduler` 还会真实创建 → 启动 → 检查输出 → 删除一个 Windows 计划任务。
  - 体检报告 `docs/health-check.md`，21/21 通过。
  - 修复：打包版 `--cli` 在干净目录首次运行时，launcher 直接拼不存在的
    `config/sites.yaml`，没有走 `resolve_config`，不会自动复制内置配置。
  - 修复：计划任务的工作目录里有 config 时，launcher 仍然用 exe 旁的配置，
    导致自定义配置的任务找不到站点；现在优先 cwd/config，再退回 exe 目录。
  - README 补系统体检章节，并补齐多个测试文件说明（原先列表停在 1.20 之前）。
- **关键决定**：
  - 体检工具只读项目、临时文件放 `.tmp/health-check`；计划任务用独立名字并在
    finally 里删除，不留垃圾。
  - 干净目录测试在 DSH 下需要把复制出来的 exe 完整性级别设为 Medium，
    否则 onefile 无法创建临时目录；这只是测试环境处理，不进入产品逻辑。
- **验证**：
  - 21/21：版本、smoke、干净目录、11 预设、登录、refresh、Excel、计划任务。
  - 计划任务实际执行输出 `{"text": "scheduled"}`（同时验证了 `--var` 与
    `--storage-state` 被带进系统任务）。
  - 391 个离线测试通过，ruff 全绿。
- **未决**：
  - 体检依赖网络与当前登录用户；CI 里只能跑离线部分。
  - 计划任务测试需要创建系统任务，默认不跑，必须显式 `--scheduler`。

### 2026-11-12 · JSON 游标翻页（1.23.0）

- **目标**：补上 JSON 接口的第二种翻页方式，覆盖 B站 reply/main 这类游标接口。
- **做了什么**：
  - `CursorRule`：`path`（响应里的游标点路径）、`start`（第一页游标，默认 0）、
    `end_path`（可选 is_end 点路径）。
  - Spider `_crawl`：首屏填 `cursor.start`；每页解析 `path`，填回 `{cursor}`；
    空 / 0 / false / is_end / 不前进 / max_pages 时停止。
  - 配置校验：cursor 仅 JSON 源、必须出现 `{cursor}`、不能和 `{page}` 同时用。
  - `check` 与界面预览使用 start 游标，避免把 `{cursor}` 原样发出去。
  - README / 原理导读补游标说明。
- **关键决定**：
  - 用独立 `cursor` 规则而不是复用 `next`：HTML 的 next 是选择器，JSON 的是响应点路径，
    语义不同，分开更不容易配错。
  - 游标值统一 `quote_plus` 编码，和 `{keyword}` 一致。
  - 不推进 / 回到相同游标就停，防止服务端返回固定游标导致死循环。
- **验证**：
  - 401 个离线测试通过（新增 10 个，含本地游标接口 3 页、max_pages 截断、\n    编辑器保留 cursor）。
  - 系统体检 22/22；ruff 全绿，`--smoke` 0。
- **未决**：
  - 游标是“字符串/数字”模型；需要 POST body 游标的接口还不支持。
  - 没有把某个 B站游标接口做成预设，先用配置示例说明。

### 2026-11-12 · B站游标预设（1.24.0）

- **目标**：把 cursor 能力落到真实 B 站接口上，同时把匿名限制讲清楚。
- **做了什么**：
  - `config/sites.yaml` 新增 `bilibili_reply_main`：`/x/v2/reply/main`、
    `next={cursor}`、`cursor.path=data.cursor.next`、`end_path=data.cursor.is_end`。
  - `oid` 用站点变量，默认 BV1GJ411x7h7；界面出现「变量 oid」，CLI 用 `--var`。
  - 字段 rpid / user / comment / likes / rcount / ctime，`unique_by: [rpid]`。
  - README B 站章节 7 → 8 个预设，注明匿名 3 条 / is_end 与登录态限制。
  - 健康检查预设矩阵加入该预设；干净目录检查改为 12 个站点。
- **关键决定**：
  - 不把它包装成“能抓全部评论”：匿名实测第一页就 is_end=true，只有 3 条；
    如实写进名称、注释与文档，避免用户误判。
  - 不合并 top_replies：单 container 只能选一个数组，置顶评论另配预设更清楚。
- **验证**：
  - 真实接口 `--var oid=BV1GJ411x7h7`：1 页、3 条、0 失败，
    日志出现「游标翻页结束（data.cursor.is_end）」。
  - 402 个离线测试通过；健康检查 23/23；ruff 全绿。
- **未决**：
  - 登录态下能否翻更多页未实测（没有真实 B 站账号登录态）。
  - 若要抓置顶评论，需要另加一个 container 或扩展多容器。

### 2026-11-13 · 登录态加密与看板（1.25.0）

- **目标**：解决「Cookie 明文躺在 exe 旁边」这个真实安全债。
- **做了什么**：
  - `save_storage_state` 改为 DPAPI 加密 envelope，文件里不再有明文 Cookie；
    保存后 `icacls` 尽力收成仅当前用户可读写。
  - `_read_state` 兼容旧明文；`read_state_data()` / `state_summary()` 提供解密与看板数据。
  - 右侧新增「登录态」卡片：Cookie 数、是否加密、最早过期时间 + 登录 / 刷新 / 清除；
    `Ctrl+K` 也有刷新 / 清除命令。
  - 刷新登录态：用当前 state 访问一次站点，Fetcher close 自动回写加密文件。
  - CDP 新增 `storage_state_data`，render 直接使用解密后的内存数据，不生成明文临时文件。
  - 体检新增「登录态加密落盘」。
- **关键决定**：
  - 用 DPAPI 而不是自建密码：绑定 Windows 用户，换机/换用户解不开，符合“本机工具”定位。
  - 保留旧明文读取，避免升级后用户突然全部要重新登录；写入时自动迁移。
  - 看板读取失败（换用户/损坏）显示“登录态不可用”，不覆盖原文件。
  - ACL 是尽力而为；真正防线是 DPAPI，ACL 只减少同机其他账户读取密文的机会。
- **验证**：
  - 406 个离线测试通过（新增加密往返、旧明文、损坏密文、看板、CDP 注入）。
  - 系统体检 24/24；登录态文件无明文 Cookie；真实计划任务、Excel、游标仍通过。
  - ruff 全绿，`--smoke` 0。
- **未决**：
  - 非 Windows 环境 `secret_store` 退化为 base64，不是真加密（仅测试用）。
  - 看板暂不展示每个 Cookie 的名称 / 域名明细。

### 2026-11-13 · Cookie 明细：看得见才敢复用（1.26.0）

- **目标**：1.25.0 把 Cookie 加密了，但“里面有什么、哪个快过期”仍看不见；
  排障时只能重新登录或手动解 JSON。
- **做了什么**：
  - `login.state_cookies()`：解密 / 读取后过滤无名称项，按域 + 名称排序，
    同时返回 origins；CLI 与 GUI 共用。
  - CLI `crawler cookies <站点>`：表格输出名称 / 域 / 路径 / 过期 / 属性，
    默认 `***cdef` 打码；`--show-values` 明文 + stderr 警告；`--json` 结构化，
    localStorage 值也走同一套打码，避免“Cookie 打码了、token 却裸奔”。
  - `CookieDialog`：只读 Treeview，显示值可切换，复制 Cookie 头，Esc 关闭。
  - 登录态卡片加「明细」链接，命令面板加「查看登录态 Cookie」，教程第 08 章补一行。
  - 体检加「登录态 Cookie 明细」，跑真实 exe 的 `cookies --json`。
- **关键决定**：
  - 默认打码 + 显式开关：明细是给排障用的，不是给随手截图用的。
  - 复制 Cookie 头保留明文（否则复制没意义），但在状态栏提示“勿外发”。
  - 不做编辑 / 删除单条 Cookie：登录态由浏览器与服务端共同维护，
    手改容易和 `Set-Cookie` 回写打架；要改就重新 `login`。
- **验证**：
  - 423 个离线测试通过（CLI 三种输出、坏密文退出码、窗口打码 / 切换 / 复制）。
  - 系统体检 25/25；ruff 全绿，`--smoke` 0。
- **未决**：
  - 明细窗口暂不显示 localStorage 的具体键值，只显示 origin 与条数。
  - 单条 Cookie 的“即将过期”高亮还没做；目前只在看板汇总最早过期时间。

### 2026-11-16 · 抓取覆盖与自动化补齐（1.27.0）

- **目标**：把「还能升级」里列出的 A（多容器 + POST）、B（任务类型 + 变更告警）、
  C（配置体检 + 质量报告）一次做完，同时补上 MySQL 回写这个旧缺口。
- **做了什么**：
  - `ListRule.containers` / `all_containers`：HTML 按节点 id、JSON 按整行内容去重；
    B站 `bilibili_reply_main` 预设加入 `data.top_replies`。
  - `RequestRule`：`request.method` + `json` / `form`；请求体占位符与 URL 分开填充
    （URL 用 quote_plus，请求体原样）；页码 / 游标只在请求体里时用 `track_url`
    绕开"同一网址"判重；302 退化 GET、307/308 保留 POST。
  - `snapshot.py` + `quality.py`：快照取并集、只报新增 / 变化、空跑不写；
    质量报告只统计写入成功的条目。
  - 计划任务 `kind`：refresh / retry 不拼关键词、页数、Webhook；界面加类型下拉，
    列表显示「名称 · 类型 · 频率」。
  - `MysqlStore.upsert()` + `retry --mysql`，解决 `retry.py` 里"不碰 MySQL"的旧注释。
  - `check-config`：只做静态检查，配置解析错误仍由 `load_config` 直接失败。
- **关键决定**：
  - 变更检测只报"新增 / 内容变化"，不报"消失"：增量翻页本来就看不清全量，
    报删除会天天误报。
  - 快照只是旁路文件，写入失败静默忽略；质量报告同样不能影响抓取退出码。
  - POST 与 render 互斥（浏览器只负责 GET 渲染），在配置解析阶段直接拦下。
  - 多容器共用一套 `fields`；结构差异大时仍建议拆站点，不引入字段映射语法。
  - 配置体检的警告默认不改退出码，`--strict` 才让警告失败，避免日常运行被噪声卡住。
- **验证**：
  - 458 个离线测试通过；新增 `test_multi_post.py` / `test_quality_snapshot.py` /
    `test_config_check.py` / `test_scheduler_kinds.py`，并补 MySQL upsert。
  - 系统体检 28 项：27 通过、1 项跳过（quotes 预设在当前网络无法解析域名）；
    多容器、POST、check-config、计划任务均通过。体检对外部限流会重试一次，
    DNS 失败标记为跳过而不是产品失败。
  - ruff 全绿，`--smoke` 0。
- **未决**：
  - 多容器暂不支持"每段不同 fields"，也不支持 POST 表单里的嵌套结构。
  - 变更快照按输出前缀存一份；多任务共用同一输出前缀时会互相覆盖。
  - GUI 的失败重跑面板暂不自动回写 MySQL，走命令行或定时任务补跑更稳。

### 2026-11-17 · 界面现代化：保留配色，换掉工业外形（1.28.0）

- **目标**：让 Tkinter 界面更接近网页仪表盘，同时保留已经定稿的石墨酸柠 /
  冷钢灰配色（项目负责人明确「原来那个颜色就好」）。
- **做了什么**：
  - `theme.py` 增加 `FLAT_UI` / `RADIUS`：所有主题共用现代面板与圆角，
    颜色仍走 `_STEEL` / 默认两套，不新增浅色方案。
  - `widgets.card()` 在卡片四角放 10×10 Canvas，用四分之一的 pieslice 裁出圆角；
    内容创建后 `raise` 角块，保证不被内层 Frame 盖住。
  - `widgets.rounded_rect()` 用 10° 步进的圆弧点集画圆角矩形，按钮的填充、
    描边、悬停环、点击涟漪、焦点框全部改用它。
  - 字体改 Microsoft YaHei UI / Segoe UI / Segoe UI Variable Display；
    卡片底色与描边略微提亮，间距从 24/16/12 提到 28/20/16。
  - 日志区从裸背景改成独立卡片，与预览、任务卡一致。
  - 导航选中态从整块反白改成浅底 + 竖条 + 亮色图标。
- **关键决定**：
  - 不引入 Pillow 生成圆角图片：运行依赖里没有 Pillow，Canvas 圆弧足够；
    也避免打包体积继续增长。
  - 浅色 paper 主题试做后删除：用户明确保留原配色，不值得多维护一套。
  - 圆角只做到 10px 左右，避免 Tk 的圆弧锯齿在小尺寸下显得脏。
  - 动效、分区、信息结构都不动，只换外壳，降低回归风险。
- **验证**：
  - 459 个离线测试通过；ruff 全绿；`--smoke` 0。
  - `tools/capture_ui.py` 重拍主界面，卡片圆角/按钮胶囊/日志卡片均可见。
  - 系统体检 28/28，功能链路未受影响。
- **未决**：
  - ttk 输入框仍无法圆角，只能靠描边和间距弱化；
  - hero 大横幅保持直角，作为整页的「全幅 banner」处理。

### 2026-11-17 · 账号导入与保底（1.29.0）

- **目标**：把「账号」从单一登录态升级为可导入、可排序、可兜底的账号库；
  负责人明确要求支持账号密码导入，并选择「无验证码时自动登录」。
- **做了什么**：
  - `accounts.py`：`data/accounts/<site>/` 下每个账号一个 DPAPI 加密的
    `.account.json`（用户名 / 密码 / 备注），登录态复用 `.storage.json`；
    `index.json` 只存主账号与顺序，不含密钥。
  - 导入：Cookie 头、storage_state、Netscape cookies.txt、CSV / JSON 批量；
    账号名做文件名清洗，密码不回显、不写日志。
  - `config.LoginRule`：`url / username / password / submit / success / captcha`
    选择器；`account_login.auto_login()` 用 CDP 填表提交，检测到验证码 /
    2FA 立即抛 `LoginNeedsHuman`，不做任何绕过。
  - `account_flow.prepare_account_states()`：运行前按主账号→备用顺序检查
    登录态，过期/缺失且有密码时自动登录；全部失败返回空，调用方回退匿名。
  - `Fetcher(fallback_states=...)`：401 / 403 / 跳登录页时切换下一个登录态
    并重试当前请求，每个请求最多换一次；切号后登录态回写跟着走。
  - CLI `accounts` 五个动作，run/check/retry/refresh 加 `--account` /
    `--no-auto-login` / `--no-accounts`；GUI 登录态卡片加「账号」窗口。
- **关键决定**：
  - 密码和 Cookie 分文件：登录态可以单独导出/删除，密码只在自动登录时读取；
  - 自动登录只做普通表单，不做验证码识别；遇到挑战就停，避免刷号与锁定；
  - 中途切号只重试当前请求一次，不重新翻页，避免分页/去重语义混乱；
  - 没有账号时行为保持原样：`--storage-state` / 默认登录态 / 匿名。
- **验证**：
  - 478 个离线测试；新增账号加密、导入、排序、自动登录、验证码停止、
    401/登录跳转切换、无备用报错。
  - 系统体检 30 项：29 通过、1 项跳过（quotes 域名解析失败）；
    新增本地账号导入与保底切换检查。
  - ruff 全绿，`--smoke` 0。
- **未决**：
  - 自动登录依赖站点稳定的选择器；改版后需要更新 `login` 配置；
  - 批量 CSV 导入时明文密码会短暂落盘，导入后需自行删除；
  - 切号没有冷却时间，频繁失效的账号会连续尝试，后续可加账号健康度。

### 2026-11-17 · 选择器自愈与变更差异（1.30.0）

- **目标**：按 GitHub 对标结论，先补「站点改版就 0 条」和「变更告警只有数量」
  两个最痛的可靠性缺口。
- **做了什么**：
  - `FieldRule.alternates`：HTML 单选/多选、JSON 路径都支持候选回退；
    主选择器为空才试备用，不改变原有取值语义。
  - 快照 v2：`items` 从指纹字符串升级为 `{digest, values}`，比较时输出
    字段级 old/new；兼容 v1 纯指纹，首次升级按值重算。
  - `<输出前缀>.changes.json` 保存最近一次差异；CLI 摘要打印前 3 条，
    告警 note 带 2 条；GUI「最近运行 → 变更」打开差异窗口。
- **关键决定**：
  - 只报新增/字段变化，不报消失（增量翻页看不到全量）；
  - 值截断 300 字符，避免长正文撑爆快照；最多保留 200 条差异明细；
  - 选择器回退不做模糊匹配，避免"看起来有值但取错内容"。
- **验证**：
  - 483 个离线测试通过；ruff 全绿；`--smoke` 0。
  - 系统体检 30 项（外部 DNS 失败时跳过）。
- **未决**：
  - GUI 站点字段表还没有备用选择器编辑列，暂时手写 YAML；
  - 差异窗口只看最近一轮，没有历史时间线。

### 2026-11-18 · 虚拟环境瘦身与离线打包

- **目标**：本地仓库从 631 MB 降到百兆级，同时不破坏测试、打包和系统体检。
- **做了什么**：
  - 重建 `.venv`（Python 3.12.14），只装 `requirements.txt` / `requirements-dev.txt`
    真正用到的包：requests、beautifulsoup4、lxml、PyYAML、PyMySQL、websocket-client，
    加 ruff / pillow / pyinstaller；`site-packages` 从 502 MB 降到 81.7 MB。
  - 清掉历史残留：Playwright、PyMuPDF、onnxruntime、numpy、imageio-ffmpeg、networkx 等。
    代码只用系统 Edge / Chrome 的 CDP（`crawler/cdp.py`），运行时不需要浏览器依赖。
  - `build_exe.ps1` 增加 `-ForceDeps`：依赖能 import 就跳过联网安装，代理或镜像卡住时
    也能打包；依赖缺失时才回落到原来的 `pip install`。
  - 新增 `tools/fetch_wheels.ps1`：走本地代理从 PyPI 解析并下载 wheel，再
    `pip install --no-index --no-deps` 离线安装，绕开 pip 在本机长时间卡死的问题。
  - `.gitignore` 补 `.venv.old/`、`.tmp_pip/`、`pip-*/`（pip 中断留下的临时目录）、
    `.venv-freeze-old.txt`。
- **关键决定**：
  - 只动 `.venv` 和构建脚本，不碰 `design/`、`.screenshots/`、`WebCrawler/`、`data/`；
  - 删旧环境前先跑全量测试、ruff、冒烟、重新打包、体检，确认新环境完整；
  - 打包脚本依赖齐全时不再联网，避免构建被网络问题卡死。
- **验证（2026-11-18）**：
  - 483 个离线测试通过；ruff 全绿；`python launcher_gui.py --smoke` 退出码 0。
  - 用新环境重新打包 `WebCrawler/WebCrawler.exe`（21.3 MB，原 22.7 MB）；
    `--cli --version` 输出 1.30.0，`--cli list`、`--cli check-config` 正常。
  - `tools/health_check.py --scheduler` 30/30 通过（本次外网正常，无跳过）；
    `docs/health-check.md` 已同步。
  - 项目目录 631 MB → 143 MB（保留 `design/` 11.5 MB 与成品 `WebCrawler/` 22.7 MB）。
- **未决 / 下次入口**：
  - 新机器重建环境建议先跑 `tools/fetch_wheels.ps1`，直接 `pip install` 在本机会卡；
  - 安装包未构建：本机没装 Inno Setup 6（ISCC），需要时再装并跑 `build_exe.ps1`。

### 2026-11-18 · 页面动作与登录接管（1.31.0）

- **目标**：补掉两个「抓不全 / 卡住」的缺口。一是懒加载列表必须先点一下、
  滚到底、在站内搜索框里打字才出内容；二是自动登录撞上验证码后只能整轮停下，
  之前还得手动跑 `crawler login` 再导入 Cookie。
- **做了什么**：
  - 新增 `crawler/actions.py`：一行一条的动作 DSL + 映射写法，支持
    `click` / `hover` / `type` / `press` / `scroll` / `wait`，尾部可加
    `xN` 与 `wait 秒`；单页最多 20 条、重复最多 20 次、总预算 90 秒。
  - `CDPBrowser.navigate(actions=...)`：渲染完成、取 HTML 之前执行动作；
    新增 `press_key`，用 CDP `Input.dispatchKeyEvent`（`keyDown` 而不是
    `rawKeyDown`，Enter 才能真正提交表单 / 触发表单默认行为）。
  - `SiteConfig.actions` / `detail_actions`；列表页与详情页分开，
    `Fetcher.get_detail` 只跑详情页动作，`Spider` 有 `get_detail` 时优先用。
  - 配置校验：动作必须配 `render: true`；JSON 接口源、没有 `detail` 的
    `detail_actions` 直接报错；界面编辑器填了动作自动勾上渲染。
  - `takeover_login`：可见浏览器 + `done_event` / `cancel_event`，
    成功判定用 `login.success`、离开登录页且多了 Cookie，或用户点「已完成」；
    成功后走原有的 DPAPI 加密 `save_storage_state`，写进账号的目标文件。
  - 界面新增 `crawler/ui/login_takeover.py`：账号窗口「人工接管」按钮，
    自动登录报 `LoginNeedsHuman` 时直接询问是否接管；CLI 是
    `accounts login <站点> <账号> --takeover`（终端按 Enter 表示完成）。
  - 体检新增「页面动作点击加载更多」：本地服务 1 条 → 点一次变 3 条。
- **关键决定**：
  - 不做任意 JS 执行，也不内置验证码识别 / 滑块；接管只是「开窗 + 等 + 存 Cookie」，
    与 1.29.0 的安全边界一致；
  - 动作失败只警告不抛错：`click .more x5` 在内容加载完后按钮消失是正常现象，
    抛错会把已经抓到的页面一起废掉；
  - 选择器带空格必须加引号（`click "div.card > a"`），避免驼峰式模糊解析；
  - 动作不写进 defaults：这是站点页面结构决定的，不适合全局共享。
- **验证**：
  - 518 个离线测试通过（新增 35 个：DSL 解析 / 回环 / 执行 / 预算 / 配置校验 /
    编辑器往返 / 接管成功 / 取消 / 无登录页 / CLI 分支）；
  - 本地端到端：`render: true` + `click "#more"` 抓 1 → 3 条；CDP 探针验证
    Enter 可提交表单；
  - 打包版重建后 `--cli --version` 1.31.0、`--cli list`、`--cli check-config` 正常；
  - 系统体检 31 项：新增「页面动作点击加载更多」通过；本次 29 项通过、
    2 个外网预设（quotes / books）因本地 DNS 跳过。
- **未决 / 下次入口**：
  - 动作仍然只覆盖「能点出来」的页面；滚动触发的无限流需要配合 `max_pages`
    或 `--limit`，没有做「滚到不出新内容为止」的自动判定；
  - 接管登录只在账号窗口和 CLI 里有入口，定时任务失败后不会自动弹窗（无人值守时
    也没人能点），后续可加「登录态即将过期」提醒；
  - 详情页动作目前不支持「等某个元素出现再点」，需要的话下一版补 `waitfor 选择器`。

### 2026-11-19 · 可观测、本地 API 与配置迁移（1.32.0）

- **目标**：负责人一句话「全部动工」，把路线图剩余项一次做完：本地 API、
  任务健康面板、变更历史、配置导入导出，外加之前列的三个边界
  （`waitfor` 动作、滚动到底自动判定、登录态过期提醒）。
- **做了什么**：
  - `history.py`：运行历史 JSONL，`record_run` / `read_history` /
    `last_by_task`，超过 650 行重写保留 500 条；所有失败静默，不影响抓取。
  - CLI 记录历史：`run` / `retry` / `refresh` 结束写一条；计划任务命令追加
    `--run-source scheduled --task-name`，界面与 API 分别记 `gui` / `api`。
  - `task_health.py`：状态机（missing / never / fail / warn / stale / ok），
    按频率 2.5 倍判断超期；CLI `tasks`、API `/tasks`、界面面板共用。
  - `api.py`：标准库 HTTP 服务 + Bearer 令牌；`/run` 起子进程抓取并记录
    `items / errors / log_tail`；令牌与任务都落在 `data/`。
  - GUI：设置面板新增「本地 API」（启停、端口、复制令牌、随程序启动）和
    「站点配置迁移」（导出 / 导入 + 立即刷新站点）；定时任务面板新增
    「任务健康」；变更窗口新增左侧时间线；登录卡片 3 天内到期加提醒。
  - `actions.py`：`waitfor`（轮询元素，`timeout` 默认 10s）与
    `scroll stable`（滚到底后比较 `scrollHeight`，不再增长就停）。
  - `config_io.py`：导出带注释头的 YAML；导入先在临时目录 `load_config`
    验证再写回，支持 keep-existing / replace。
- **关键决定**：
  - API 只监听回环地址、所有端点都要令牌；不提供改配置 / 删数据接口，
    避免把本地抓取能力变成远程可写口子；
  - 抓取用子进程而不是线程内调用：与 CLI 行为完全一致，API 进程不会被
    一次抓取拖垮或污染状态；
  - 任务健康不读 Windows 事件日志，用自建运行历史；`--check-system` /
    面板后台才调一次 PowerShell 核对任务是否还在；
  - 配置导入导出只搬 `defaults + sites`：账号 / 登录态是 DPAPI 本机加密，
    抓取结果属于用户数据，都不适合随配置走；
  - 变更历史与运行历史都用 JSONL 追加 + 定期裁剪，不引入数据库。
- **验证**：
  - 557 个离线测试通过（新增 39 个：历史 / 健康 / API 鉴权与端点 /
    配置导入导出 / CLI 管理命令 / waitfor / 稳定滚动）。
  - GUI 探针：设置面板、任务健康面板、变更历史窗口都能构建并刷新；
    源码 `--smoke` 与打包版 `--smoke` 退出码 0。
  - 系统体检 35 项：新增「任务健康命令」「站点配置导出」「本地 API 令牌」
    「质量报告与变更历史」；本次 33 项通过、2 个外网预设（quotes / books）
    因本地 DNS 跳过。
- **未决 / 下次入口**：
  - API 没有鉴权刷新 / 限流，本机脚本高频调用时要自己控制节奏；
  - 任务健康只在打开面板 / 跑 `tasks` 时算，没有常驻告警（可后续接
    Webhook 或托盘提醒）；
  - 变更历史把每轮差异截断到 20 条，需要全量时仍看单轮 `.changes.json`；
  - 配置导入导出不带账号，换机后账号仍需重新导入（DPAPI 不能跨用户解密）。

### 2026-11-19 · 观测面板与告警闭环（1.33.0）

- **目标**：负责人说「继续」，接着 1.32.0 把可观测数据接到界面上，并补上
  无人值守时能报警的闭环。
- **做了什么**：
  - `history.summarize_history`：近 N 天轮数 / 条数 / 失败 / 按天分布。
  - 界面运行结束也写 `data/run-history.jsonl`（`source=gui`），历史窗口
    `crawler/ui/history_dialog.py` 列出全部来源；「最近运行」卡片加「全部」
    入口和一行近 7 天汇总。
  - 任务健康告警：`alerts.send_text_alert` + `task_health.should_alert_tasks` /
    `build_task_alert`；CLI `tasks --webhook URL --alert-on ...` 命中才发。
  - API 监控页：`GET /dashboard?token=` 返回内嵌 HTML，页面用 Bearer 调
    `/health` `/tasks` `/history`，30 秒刷新；不新增写接口。
  - 测试基础设施：`tests/__init__.py` 在每个测试结束 `gc.collect()` 并在退出前
    销毁残留 Tk 根，修掉多线程测试里 `Tcl_AsyncDelete` 的偶发硬崩溃。
- **关键决定**：
  - 运行历史把 GUI 也纳入（之前只有设置里的 12 条快照），否则任务健康在
    纯界面使用时永远是“未运行”；
  - 任务健康告警用纯文本，不复用抓取统计的载荷格式，消息更短、更适合巡检；
  - 监控页只接受 `?token=`，且只对 `/` 与 `/dashboard` 放开这一入口，
    其余接口继续要求 Authorization 头；页面不提供任何修改操作。
- **验证**：
  - 571 个离线测试通过（新增 14 个：汇总、告警条件、文本告警、
    `tasks --webhook`、监控页鉴权与内容）。
  - 全量测试曾在进入多线程 fetcher 用例时因 Tk 对象跨线程析构硬崩，
    加入按测试回收后连续两次全绿；GUI 探针验证历史窗口与近 7 天汇总。
  - 系统体检 35 项保持通过（33/33 + 2 个外网预设 DNS 跳过）；
    ruff 全绿，源码与打包版 `--smoke` 退出码 0。
- **未决 / 下次入口**：
  - 监控页只读，没有“手动触发抓取”按钮（避免把令牌带进 GET URL 的写操作）；
  - 任务健康告警需要用户自己把 `tasks --webhook` 注册成计划任务，
    界面里还没有“建巡检任务”的快捷入口；
  - 近 7 天汇总是简单累加，没有按站点/来源拆分图表。

### 2026-11-19 · 接口识别（1.34.0）

- **目标**：负责人问「能不能加强爬的能力」，选了 A「接口增强」：把 JS 页面
  里的 JSON 接口直接变成站点配置，少走整页渲染。
- **做了什么**：
  - `crawler/har.py`：解析 HAR / 单条响应，推断条目数组（优先元素多、字段全）、
    字段点路径（嵌套对象展开一层，最多 15 个）、分页参数、请求头、POST 体；
    生成 `source: json` 站点，写回前用 `config_io.import_config` 校验。
  - `crawler/cdp.py`：`navigate(capture=True)` 记录 XHR / fetch JSON 响应，
    用 `Network.getResponseBody` 取正文；`captured_json()` 交给调用方分析。
  - CLI `har` / `probe`：候选表 + `--json`，`--write` 合并进配置，
    `--out` 先导出 YAML，`--filter` / `--index` / `--pages` / `--secrets`。
  - 界面：站点编辑器「识别接口（XHR）」按钮 + `ApiPickDialog` 候选列表，
    选中后回填数据源 / 容器 / 字段 / 输出，并把 request / headers 留在
    `_base_site` 里，保存时一并写入。
  - `parser.json_path` 支持 `$`（根数组 / 根对象），否则根数组接口没法配置。
- **关键决定**：
  - 不逆向签名（WBI 等）：只复现浏览器已成功发出的请求，`--secrets` 才带
    Cookie / Authorization，默认不把明文凭证写进 YAML；
  - HAR 与 probe 共用同一套分析代码，避免两套推断逻辑飘移；
  - 分页只认常见参数名且值是数字，不猜 offset / limit 语义，避免生成错误翻页；
  - 页面需要点击才发请求时，建议 HAR（浏览器里点完再导出），probe 只等不点。
- **验证**：
  - 594 个离线测试通过（新增 23 个）；GUI 探针验证候选窗口与表单回填
    （request / headers 未丢）。
  - 体检新增「接口捕获生成配置」「HAR 导入识别接口」，在本地服务上
    probe 生成配置后真跑一次（3 条），HAR 导入校验容器与条数；
    本次 35 项通过、2 个外网预设因 DNS 跳过。
  - ruff 全绿，源码与打包版 `--smoke` 退出码 0。
- **未决 / 下次入口**：
  - 带签名 / 一次性 token 的接口仍需要人工处理，工具只做复现；
  - probe 不会替人点击，需要交互的页面仍要 HAR 或先配 render + actions；
  - 界面回填后 JSON 源的页数仍被固定为 1（编辑器既有行为），多页请在 CLI
    用 `--pages` 生成，或手改 YAML 的 `max_pages`。

### 2026-11-19 · 解析 / 下载 / 抗封禁三件套（1.35.0）

- **目标**：负责人说「全部」，把剩余三个方向（B 解析、C 下载、D 抗封禁）一次做完。
- **做了什么**：
  - XPath：`parser` 支持 `xpath:` 前缀的字段 / 容器 / `next`；lxml 树按需构建，
    CSS 与 XPath 可混用，结果支持元素、`text()`、属性；配置加载时用 lxml 编译校验。
  - iframe / Shadow DOM：`CDPBrowser.navigate(include_frames/include_shadow)` 注入
    一段 JS，把同源 iframe 与 shadowRoot 内容塞进隐藏容器再取 outerHTML，
    原 class 选择器照常命中；跨域 iframe 静默跳过。
  - 附件下载：`config.DownloadRule` + `crawler/download.py`；`Fetcher.get_bytes`
    流式读取并限制大小；`Spider` 在条目写入后下载，统计下载数 / 失败 / 字节，
    CLI 摘要与 GUI 日志展示。
  - 抗封禁：`header_preset` 三套常见请求头（chrome / api / mobile）；
    `strict_delay` 用全局 host 时间槽替代按线程节流；`max_consecutive_errors`
    在 `_report_page_error` 累计，达到阈值抛 `CrawlAborted`，`run()` 捕获后
    标记 `stats.aborted` 并返回，CLI 退出码 1、历史备注熔断原因。
  - GUI 编辑器新增对应字段（请求头预设下拉、三个开关、熔断阈值、下载五项），
    与 YAML 双向往返。
- **关键决定**：
  - XPath 与 CSS 混用时按"每条数据一个 lxml 子树"处理，不做全页 DOM 转换，
    避免大页面双份解析；CSS 容器命中仍走 BeautifulSoup，保持原路径不变。
  - iframe / Shadow 合并只做同源、只做一层容器，不递归展开跨域内容，
    也不改变原始页面结构（隐藏 div 追加，不替换原节点）。
  - 下载只做"下载 + 落盘 + 去重"，不做断点续传；大小上限默认 20 MB，
    防止把视频当附件误下。
  - 熔断只统计页面级失败，不把"某条详情 404"当成站点故障的唯一定论；
    阈值默认 8，给的余量比 5 大，避免正常站点偶发失败被误熔断。
  - `download` 写在站点级而不是命令行，保证定时任务与界面行为一致。
- **验证**：
  - 614 个离线测试通过（新增 20 个）；GUI 探针验证新字段回填与 `_collect`。
  - 体检新增「XPath 选择器」「附件下载」「连续失败熔断」本地端到端检查，
    本次 38/38 通过、2 个外网预设 DNS 跳过（共 40 项）。
  - ruff 全绿，源码与打包版 `--smoke` 退出码 0。
- **未决 / 下次入口**：
  - 附件下载没有断点续传与并发下载，几十个 PDF 的站点会按条目顺序慢慢下；
  - XPath 只支持单文档，不处理命名空间前缀（svg 等需要 `local-name()`）；
  - Shadow DOM 合并只展开一层 shadowRoot，不递归到 slot 投影后的内容；
  - 请求头预设不包含 Cookie / 签名，反爬更强的站点仍需登录态或人工复现请求。

### 2026-11-19 · 站点模板市场（1.36.0）

- **目标**：负责人说「站点模板市场」，把常用站点配置沉淀成可浏览、可复用、
  可导入导出的模板。
- **做了什么**：
  - `crawler/templates.py`：模板 YAML 格式（id / 名称 / 分类 / 说明 / 标签 /
    requires / site）；加载内置目录（exe 旁 assets → onefile 临时目录 → 源码目录）
    与 `data/templates`，用户模板同名覆盖内置；坏模板只跳过并报错。
  - 内置 8 个模板（`assets/templates/`）：quotes / books / github_search /
    stackoverflow_search / hn_algolia / bilibili_search / bilibili_popular /
    quotes_xpath（演示 XPath）。
  - CLI `templates list/show/add/import/export`；添加走 `config_io.import_config`
    校验，输出前缀自动改成 `data/<key>`；导入支持本地文件与 URL（≤512KB）。
  - 界面 `crawler/ui/template_market.py`：搜索 + 分类过滤、YAML 预览、
    一键添加、导入文件、打开模板目录；站点库头部加入口，添加后主界面
    自动重载并选中新站点。
  - 打包：模板随 `assets/` 一起复制到成品目录，打包版实测能列出 8 个模板。
- **关键决定**：
  - 模板只搬 `site` 配置，不含账号 / 登录态 / 抓取结果，也不执行脚本；
  - 用户模板覆盖内置而不是合并，避免两个版本混在一起难以排查；
  - 添加时改 `output` 为 `data/<key>`，防止不同 key 写同一个输出文件；
  - 导入先落 `data/templates` 再重载，导入失败不影响现有模板。
- **验证**：
  - 632 个离线测试通过（新增 18 个）；GUI 探针验证窗口、过滤、添加回调、
    站点库入口都正常。
  - 体检新增「内置模板可加载」「模板添加到站点」，本次 40/40 通过、
    2 个外网预设 DNS 跳过（共 42 项）。
  - ruff 全绿，源码与打包版 `--smoke` 退出码 0，打包版 `templates list` 正常。
- **未决 / 下次入口**：
  - 没有在线模板仓库 / 版本号与更新检查，分享靠文件或 URL；
  - 模板不能参数化默认关键词（`requires` 只是提示，运行时仍要填）；
  - 界面只能一个个添加，没有批量选择多个模板。

### 2026-11-19 · 下载并发 / 任务巡检 / CI（1.37.0）

- **目标**：负责人说「继续优化」。挑三件对无人值守最有用的：附件大时下载慢、
  定时任务出问题没人知道、仓库缺自动化。
- **做了什么**：
  - `crawler/download.py` 重写为并发下载器：`Downloader(concurrency=1..4)`，
    线程池拉附件，`_reserve_path` / `_release_path` 预订目标路径，同名冲突换
    `-2`、`-3` 后缀（预订在锁内做，避免两个线程算出同一后缀）；
    `_maybe_fix_ext` 按 `Content-Type` 补后缀，也走同一把锁 + 唯一后缀循环。
  - `Fetcher.download_to`：先写 `<目标>.part`，已有 part 就带 `Range` 续传，
    206 追加、200 重写；仍受 robots / 限速 / 请求头约束。
  - `Stats` 增加 `downloads / download_errors / download_bytes /
    download_resumed`，`run()` 结束时关掉下载器并汇总，
    界面在 `_on_done` 打一行「附件下载 N 个（X MB）· 续传 M · 失败 K」。
  - `scheduler.TASK_KINDS` 加 `health`（中文「任务巡检」）：`build_cli_arguments`
    生成 `tasks --check-system [--webhook ... --alert-on ...]`，
    `validate_task` 单分支校验（要 webhook、不要站点），`with_source` 照常
    带 `--run-source scheduled --task-name`；CLI `tasks --create-task`
    （`--task-time` 默认 09:00、`--task-title` 默认「任务巡检」）。
    界面 `schedule_dialog` 任务类型下拉多一项，选到巡检就隐藏站点 /
    关键词那些与它无关的字段。
  - `.github/workflows/ci.yml`（windows-latest / py3.12：compileall、ruff、
    全量测试、`templates list --json`、上传 artifact）与 `release.yml`
    （`v*` tag → `build_exe.ps1` → `softprops/action-gh-release` 传 exe）。
  - 测试 `tests/test_patrol_download.py`：并发不串名、续传计数、巡检任务的
    创建 / 校验 / 命令拼装、两个工作流 YAML 结构；`test_advanced._FakeFetcher`
    补 `download_to`。
- **关键决定**：
  - 并发上限仍是 4，且沿用手动参数而不是自动探测——站点限速与并发是两套约束，
    盲目自动加并发容易触发风控。
  - 续传用 `.part` + `Range`，不引入断点目录或数据库：失败重跑天然续上，
    也不需要额外清理状态。
  - `health` 任务复用 `tasks --check-system`，不新写一套巡检逻辑，
    CLI / 界面 / 计划任务三条路径共用同一个出口。
  - CI 只跑离线测试，外部站点一律进体检脚本（`tools/health_check.py`），
    避免 CI 因上游抖动红掉。
- **验证**：
  - 644 个离线测试通过（新增 12 个）；ruff 全绿；源码与打包版 `--smoke` 为 0。
  - 打包版 `--cli --version` 输出 `1.37.0`；`tasks --create-task --webhook ...`
    在真实 Windows 计划任务里注册成功并删除干净。
  - 体检 42 项：40 通过、2 个外网预设 DNS 跳过；新增「附件并发下载」检查
    实际下载两个文件；模板相关检查仍通过。
  - 附件实测：`sample.pdf` / `sample2.pdf` 并发落盘，中断后重跑摘要出现「续传 1」。
- **未决 / 下次入口**：
  - 没有在线模板仓库、数据看板与质量趋势图；
  - 巡检只报异常，没有「连续 N 天异常才升级」的抑制；
  - Release 工作流还没配代码签名，SmartScreen 仍会提示未知发布者。

### 2026-11-19 · 存档打包与转移说明

- **目标**：负责人说「打个包，整个存档，加上说明，我准备保存转移」——要一份能整包
  带走、换机器还能跑的东西，而不是只有源码的 zip。
- **做了什么**：
  - `tools/make_archive.py`：扫仓库 → 过滤 → 写 zip，同时生成包内
    `ARCHIVE-README.md`（怎么用 / 目录里有什么 / 故意没带什么 / 换机要重做什么 /
    校验与常见问题）和同级 `<包名>.sha256.txt`；包名带版本、提交短号与日期。
  - 默认带上 `WebCrawler/`（可直接双击的成品）、`.git`（完整历史）、
    `design/` 与 `.screenshots/`（平时不进仓库，但存档要原样保存）。
  - 固定排除：`.venv`、`data/`（含 `WebCrawler/data/`）、`settings.json`、
    `__pycache__`/`.ruff_cache`/`.tmp`、`*.log`、上一次打出来的 zip。
  - README 增加「存档与转移」小节，目录树补上 tools 的说明。
- **关键决定**：
  - 说明写进包里、打包时生成，而不是仓库里放一份固定文档：版本 / 提交 / 文件数 /
    exe 哈希都是当场填的，不会过期；重新打包自动更新。
  - 排除 `settings.json` 与 `data/`：前者有 MySQL 密码、Webhook、API 令牌，后者有
    运行历史与本机产出；跟着包走既没用（DPAPI 换机解不开）也不安全。
  - 保留 `.git`：3.5 MB 换完整历史，解压即可 `git log` / 继续提交；不要时
    `--no-git` 一条命令就够。
  - 包内说明用 ASCII 文件名 `ARCHIVE-README.md`，避免个别解压工具把中文名弄乱。
- **验证**：
  - 673 个条目、解压后 43.3 MB、zip 41.2 MB；`zipfile.testzip()` 无损坏；必需文件
    全部命中，敏感项（settings.json / data / pycache / venv）零命中。
  - 解压到临时目录后用包内 exe 实跑：`--cli --version` → `1.37.0`、`--smoke` 退出码 0、
    `--cli templates list` 列出 8 个模板、`--cli check-config` 12 个站点 0 错误 0 警告。
  - 修正：说明初稿把冒烟写成 `--cli --smoke`，实测会报「需要 command」；正确形式是
    `WebCrawler.exe --smoke`。
- **未决 / 下次入口**：
  - zip 未加密，需要保密的交付再套 `7z -p` 或放加密盘；
  - 没有自动清理旧包，跨版本多次打包后要自己删；
  - 只在 Windows 上验证（未处理符号链接与权限位，仓库里也没有这类文件）。

### 2026-11-19 · 存档说明同时输出到包外

- **目标**：负责人说「那你一起打包说明」——说明不要只藏在压缩包里，要能单独看、单独发。
- **做了什么**：`tools/make_archive.py` 除了把 `ARCHIVE-README.md` 写进包内，再在压缩包旁边
  写一份同内容的 `<包名>-说明.md`；README 的「存档与转移」一并说明。
- **关键决定**：
  - 包内留一份（解压即见），包外再放一份（不解压就能看 / 一起发出去）；两份来自同一个
    字符串，避免出现两个版本不一致。
  - 包外说明用中文名 `-说明.md`，和 zip 并排一眼能认；包内仍用 ASCII 名
    `ARCHIVE-README.md`，避免个别解压工具弄乱中文名。
  - 校验值继续单独放 `.sha256.txt`，不塞进说明里（说明要能提前打开看，不该被哈希污染）。
- **验证**：重新打包后包内外两份说明逐字节一致（比 SHA256）；包外说明不进包，包内条目
  只会随提交对象增长；`testzip` 无损坏；解压后 exe `--cli --version` 为 `1.37.0`、
  `--smoke` 退出码 0、`templates list` 正常、`git status` 干净。

### 2026-11-19 · GitHub 连通性排查与 CI 加固

- **目标**：负责人问「看看 github 能不能用」，然后说「你看着搞」——先确认网络，再决定
  CI 这条线怎么收。
- **排查结果**：
  - 直连 `github.com:443` 仍超时（DNS 正常），但 `api.github.com:443` 直连可用；
  - 本机 7897 代理恢复后，`github.com` 200、`git ls-remote` / `fetch` / `push` 全通；
  - 两个待推提交（`2279fcc`、`0e61a7f`）已推送，`main...origin/main` 同步。
- **做了什么**：
  - 用 `git ls-remote` 核对四个 action 引用确实存在：`actions/checkout@v4`、
    `actions/setup-python@v5`、`actions/upload-artifact@v4`、`softprops/action-gh-release@v2`；
  - 把 CI 的每一步在本地原样跑了一遍：compileall 0、ruff 全绿、
    `templates list --json` 写出 8 个模板；
  - `ci.yml` 加 `workflow_dispatch`（可手动触发，不用为验证 CI 专门提交）、
    `concurrency`（同分支新推送取消上一轮，省额度）、`timeout-minutes: 20`；
    `release.yml` 加 `timeout-minutes: 45`；测试日志去掉 `-v`，避免几万行。
- **关键决定**：
  - 不去碰凭据：本机没有 `gh`，GCM 也不会把 token 交给脚本；为了看一眼 CI 状态去扒
    Windows 凭据管理器不值得。能用命令行验证的都验证了（action 引用、每步命令、YAML 结构）。
  - 保留两个工作流：`ci.yml` 在 push / PR / 手动触发时跑，`release.yml` 只在 `v*` tag 时跑，
    不增加日常动作。
  - `tools/check.ps1` 就是 CI 的本地等价物（compileall + ruff + 全量测试），断网也能复现。
- **验证**：
  - `tests/test_patrol_download.py` 12 个用例通过（含工作流 YAML 结构）；
  - 本地三步与 CI 一致且全绿；`git push` 后 `git status` 无 ahead/behind。
- **未决 / 下次入口**：
  - **Actions 实际运行结果仍未确认**：私有仓库的 run 需要 token 才能查，本机没有；
    要么在浏览器 Actions 页看一眼，要么给只读 token / 装 `gh` 登录，我就能直接读结论。
  - 若 Actions 页显示未启用，需要手动点一次「Enable workflow」。

### 2026-11-19 · 存档说明补「升级」与「后续」两章

- **目标**：负责人说「不用了，把怎么升级以及后续也写进去」——不再折腾 Actions 查询，
  把存档说明补成一份能直接交接的文档。
- **做了什么**：`tools/make_archive.py` 的说明模板新增两章（原「授权」顺延到第 12 章）：
  - §10 怎么升级：成品 exe 的「新目录 + 拷 settings.json / data」路径、源码的
    `git merge --ff-only` 路径、SemVer 兼容承诺、内置「检查更新」的清单格式与开关；
  - §11 后续计划：8 条待做按高/中/低排序列表现状、4 条明确不做的边界、
    版本号走法与每版要同步的六处、接手建议（check.ps1 / health_check.py / make_archive.py）。
- **关键决定**：
  - 升级写成「先解压到新目录再拷两样东西」，而不是覆盖安装：exe 运行时文件被占用，
    覆盖会半途失败，`data/` 也容易新旧混杂；旧目录天然是回滚点。
  - 兼容性直接给承诺：`1.x` 内 `sites.yaml` 只加键不改结构，缺的走默认值；
    只有 `2.0.0` 需要手工迁移，届时写进 DEVLOG。
  - 「后续」按优先级写现状，而不是空喊方向；「不做」也写明理由（合规成本），
    避免后来者重开验证码 / 签名逆向这类坑。
- **验证**：模板渲染后 12 章、212 行，路径反斜杠与代码块正常；`ruff` 全绿；
  重新打包后包内外说明仍逐字节一致，`testzip` 无损坏，解压后 exe `--cli --version` /
  `--smoke` 正常、`git status` 干净。
- **未决 / 下次入口**：说明里的「后续」需要随版本推进同步；发版时更新这张表和 §11.3 的
  测试数（现在写的是 644），否则会过时。

### 2026-11-20 · 1.37.1：交付收尾（存档工具 + 说明书 + CI 加固）

- **目标**：负责人要「打个包、整个存档、加上说明，准备保存转移」，随后要求说明里补
  「怎么升级」和「后续计划」；确认「一切都搞好了？」之后决定发 1.37.1，把这些收进版本号。
- **做了什么**：四件事
  1. `tools/make_archive.py`：扫仓库 → 过滤 → 写 zip，并生成包内 `ARCHIVE-README.md`、
     包外同内容 `-说明.md`、`.sha256.txt`；包名带版本 / 提交短号 / 日期；默认带上
     `WebCrawler/`、`.git`、`design/`、`.screenshots/`。
  2. 说明书 12 章：使用、目录、没带什么、换机三件事、校验、常见问题、继续开发、
     **怎么升级**（成品 / 源码两条路径、SemVer 兼容承诺、检查更新清单）、
     **后续计划**（待做 / 明确不做 / 发版节奏 / 接手建议）、授权。
  3. CI 加固：`workflow_dispatch`、`concurrency`、`timeout-minutes`、测试日志去掉 `-v`。
  4. README「存档与转移」小节；`.gitignore` 忽略包内说明，保证解压后 `git status` 干净。
- **关键决定**：
  - 说明写进包里、打包时生成（版本 / 提交 / 文件数 / exe 哈希当场填），不在仓库里放
    会过期的固定文档；包内用 ASCII 名 `ARCHIVE-README.md`，包外用 `-说明.md`。
  - 排除 `settings.json` 与 `data/`：前者有 MySQL 密码 / Webhook，后者是本机运行数据；
    DPAPI 加密的登录态换机本来也用不了。
  - 保留 `.git`（14 个提交，约 3.5 MB）换完整历史，解压即可 `git log` / 接着提交。
  - 不去扒 Windows 凭据管理器取 token 查 Actions：命令行能验证的（action 引用、每步命令、
    YAML 结构、本地全量测试）都验了，剩下的交给网页看一眼。
- **验证**：644 个离线测试、ruff、compileall 全过；打包版 `--cli --version` → 1.37.1、
  `--smoke` 0、`check-config` 12 站 0 错；体检 42 项（40 通过 / 2 DNS 跳过）；
  存档 `testzip` 无损坏、敏感项零命中、包内外说明逐字节一致、解压后 exe 可跑且
  `git status` 干净；`git fsck` 无损坏；本地与远端 refs 一致。
- **未决 / 下次入口**：
  - 私有仓库的 Actions 运行状态仍需网页确认（本机没有 `gh`，GCM 也不给脚本 token）；
  - 没有 git tag，`release.yml` 要 `v*` tag 才会跑；发正式包时打 `v1.37.1`；
  - 说明里的「后续」表与测试数（644）会随版本过时，发版时同步 `tools/make_archive.py` 模板。

### 2026-11-20 · 实验功能三件套（1.38.0）

- **目标**：负责人说「你全权搞，顺便升级。然后上 github 找方向与功能，看看能不能做点实验性功能」。
- **调研方向**（GitHub / 文档）：
  - Crawlee：page lifecycle hooks、非 href 链接入队、可靠的浏览器池；
  - Scrapy `SitemapSpider`：`sitemap_urls` / `sitemap_follow` / `sitemap_rules`、gzip 与
    sitemapindex 递归；
  - Firecrawl / Trafilatura / thecrawler：正文抽取 + Markdown（给 LLM 用）、
    JSON-LD / 微数据 / OpenGraph 结构化字段、结构化错误类型。
- **做了什么**：
  - `crawler/parser.py`：字段选择器新增 `jsonld:` / `meta:` / `microdata:` 三种源，
    `extract(..., page=...)` 让容器里的字段也能读整页数据；相对地址补全、坏 JSON-LD 跳过；
  - `crawler/sitemap.py`（新）：解析 urlset / sitemapindex、`.xml.gz`、GBK，include / exclude
    过滤、`max_urls` 截断；抓取仍走 `Fetcher`（robots / 限速 / 登录态都复用）；
  - `crawler/readable.py`（新）：去噪声 → 按「文本量 + 标点密度 - 链接密度」选正文容器 →
    输出纯文本与 Markdown（标题 / 列表 / 链接 / 图片 / 代码 / 表格）；
  - `crawler/spider.py`：`sitemap` 模式下逐页抽取（`max_pages` 不参与），`extract` 打开时
    给条目补 `_text` / `_markdown`（详情页优先），并发详情同样适用；
  - `crawler/config.py`：`SitemapRule` / `ExtractRule` 与校验（结构化选择器前缀、sitemap
    必须 http(s)、JSON 源不能配这两项、sitemap 站点可省略 start_urls）；
    `field_names` 按 extract 开关追加两列；
  - CLI：`run --sitemap URL`、`run --extract`；体检新增两项实验检查（共 44 项）。
- **关键决定**：
  - 三个功能都放在「显式开关」后面，默认关闭：实验能力不该改变既有站点的输出列；
  - sitemap 不写成独立命令，而是当作「页面列表来源」接进 Spider：robots / 限速 / 登录态 /
    失败清单 / 并发全部自动复用，只多一层 URL 来源；
  - 正文提取不引入 trafilatura 依赖（会多 10+ MB 与一堆语言包），手写轻量评分即可；
    代价是没有 trafilatura 那么强的多语言召回，先按实验验证；
  - Markdown 用 `_markdown` 列而不是新输出格式：CSV / JSONL / SQLite / MySQL / xlsx 全部
    立刻可用，也不必改 Pipeline 契约；
  - 界面不急于加输入框：先用 YAML 验证需求，避免为一个未定型的配置改表单与往返测试。
- **验证**：668 个离线测试通过（新增 24 个）；`ruff` 全绿；打包版 `--cli --version` 1.38.0、
  `--smoke` 0；体检 44 项（42 通过 / 2 DNS 跳过），新增两项实跑 sitemap + 正文列。
- **未决 / 下次入口**：
  - 正文提取还没有跟 trafilatura 的对照评测（可真站抽样比召回与长度）；
  - 结构化字段只读 `<meta>` / JSON-LD / itemprop，尚未解析 `itemscope` 嵌套的完整条目；
  - sitemap 模式没有 lastmod 增量（重复运行会重抓全部页面），下一步可加
    `since: 7d` 或读取 `<输出前缀>.sitemap.json` 记录上次 lastmod；
  - 界面编辑器补 `sitemap` / `extract` 表单与模板示例，是 1.38.x 的候选。

### 2026-11-20 · API 余额工具（1.38.1）

- **目标**：负责人问「token 还有多少」，纠正为「我说 api」——要看 API 额度，不是上下文。
- **做了什么**：
  - `tools/api_balance.py`：只读 `GET https://api.deepseek.com/user/balance`，
    表格 / `--json` / `--proxy` 三种用法；Key 查找顺序 `--key` → `DEEPSEEK_API_KEY`
    → DSH 凭据 `refs.DEEPSEEK_API_KEY` → 项目 `settings.json` 的 `llm_api_key`（DPAPI 解密）；
    输出只露 Key 头尾；退出码 0 / 1 / 2 区分成功、请求失败、没找到 Key。
  - 体检新增「API 余额」（共 45 项）：没 Key 或网络不通标跳过，不把外部服务抖动
    算成产品失败——和 DNS 跳过同一套口径。
  - README 补「查 API 余额」小节；目录树与体检说明同步。
- **关键决定**：
  - 只读、不碰充值 / 删 Key 等写接口；
  - 用 `--json` 让体检与外部脚本共用同一份输出，不必在体检里再写一遍 HTTP 逻辑；
  - Key 来源优先 DSH 凭据，因为那才是这台机器上实际在用的 Key；项目自带 Key 留作兜底。
- **验证**：余额实测 `sk-d4e…4d56`、CNY 29.82（充值 29.82 / 赠送 0.00）、
  `is_available: true`；671 测试、ruff、打包版 `--version` / `--smoke`、体检 45 项（43 通过 / 2 跳过）。
- **未决 / 下次入口**：
  - 余额接口只给「还剩多少」，没有消费明细；要按日统计得自己记余额快照做差；
  - 智谱（GLM）那把 Key 没有公开余额接口，只能去控制台看；
  - 可以把 `api_balance.py` 挂成定时任务，余额低于阈值时用现有 Webhook 告警（下一步）。

### 2026-11-20 · 存档支持完整快照（`--full`）

- **目标**：负责人说「那能不能给我一个完整的压缩包，包含全部的」——常规存档按设计排除了
  `.venv` / `data` / `settings.json`，现在需要一份连环境与运行数据都在的整包。
- **做了什么**：
  - `tools/make_archive.py` 新增 `--full`：跳过 `.ruff_cache` / `.pytest_cache` / `.tmp` /
    `__pycache__`（可再生缓存）与压缩包本身，其余（`.venv`、`data`、`settings.json`）全部带上；
    包名加 `-full` 后缀；
  - 完整快照的说明里插入「第 0 节 完整快照」：说明多带了什么、**含明文密钥**、`.venv` 换机不可直接用；
    第 5 节前加一句「本节是常规存档的排除清单，本包全都带上了」；
  - README「存档与转移」补 `--full` 用法与风险提示。
- **关键决定**：
  - 仍然排除可再生的缓存（`.ruff_cache` / `.pytest_cache` / `.tmp` / `__pycache__`）：
    它们没有信息量，`.tmp` 里的体检产物还会让包凭空大 20 MB；
  - 不提供「只带 data 不带 venv」之类的组合开关：常规存档已经覆盖「干净交付」场景，
    `--full` 就按字面意思给全量，避免参数爆炸；
  - 说明里把密钥风险写在最前面，包名带 `-full` 也便于一眼区分，降低误发概率。
- **验证**：全量包 773+N 项、含 `.venv/Scripts/python.exe`、`data/api-token.txt`、`settings.json`；
  `testzip` 无损坏、SHA256 与 sidecar 一致；解压后 `WebCrawler/WebCrawler.exe --cli --version` 正常；
  常规存档流程未受影响（跑一次对照确认）。
- **未决 / 下次入口**：全量包约 60–70 MB，上传网盘前自己加密；如需给别人，仍建议用常规存档。

### 2026-11-20 · 存档改名：标准包 / 全量包

- **目标**：负责人说「能不能改改名，分不出」——两个包只差一个 `-full` 后缀，扫一眼分不清。
- **做了什么**：
  - 产物名改成 `WebCrawler-<版本>-标准包-<日期>.zip` / `WebCrawler-<版本>-全量包-<日期>.zip`；
  - 包内解压目录统一为 ASCII 的 `WebCrawler-<版本>/`（不随包名变），命令行里好敲；
  - 说明与 SHA256 仍是同名 sidecar；README「存档与转移」同步命名规则。
- **关键决定**：
  - 名字里去掉提交短号：它只影响追溯，却让文件名变长、更容易看花；提交号仍写在包内说明里；
  - 用「标准包 / 全量包」而不是「精简 / 完整」：标准包不是阉割版，只是按设计不带本机密钥与
    虚拟环境；「全量包」对应 `--full`，字面一致；
  - zip 内目录保持 ASCII，避免个别解压工具把中文目录名弄乱。
- **验证**：两个包重新生成后用 `testzip`、说明一致性、SHA256、解压后 `WebCrawler.exe --cli --version`
  全部复核；常规包 779 项 / 42.5 MB、全量包 5,888 项 / 77.4 MB。

### 2026-11-20 · CI 编码失败：cp1252 打印中文崩（1.38.2）

- **目标**：负责人贴了 GitHub Actions 截图：`test (3.12)` 红，`Unit tests` 36 秒，
  `UnicodeEncodeError: 'charmap' codec can't encode characters …`，`FAILED (errors=2)`。
- **定位**：Actions 的 windows runner 是英文系统，stdout 被重定向成管道时默认编码是 cp1252；
  本地控制台是 cp936，能编中文，所以一直没暴露。用 `PYTHONIOENCODING=cp1252` 本地复现，
  两个用例稳定复现：`test_config_check.test_cli_exit_codes_and_json`（`check-config` 打印中文）
  与 `test_login_takeover.test_takeover_helper_passes_events`（接管提示打印中文）。
- **做了什么**：
  - `crawler/cli.py` 新增 `_force_utf8_streams()`，`main()` 一开始把 stdout / stderr
    `reconfigure(encoding="utf-8", errors="replace")`；真实控制台本来就是 UTF-8（PEP 528），
    受影响的主要是管道 / 日志 / CI；
  - `tests/test_cli_encoding.py`：把 stdout 换成严格 cp1252 流，跑 `check-config` 断言不崩、
    输出仍含中文；
  - `.github/workflows/ci.yml` 加 `PYTHONUTF8=1` / `PYTHONIOENCODING=utf-8`（双保险，
    也让 CI 日志本身是 UTF-8）。
- **关键决定**：
  - 在 CLI 入口统一处理，而不是给每处 `print` 加编码参数：打印点太多，入口一层足够；
  - `errors="replace"`：极端环境下宁可输出 `?` 也不要整条命令崩掉；
  - CI 仍保留环境变量：即使以后哪段代码绕开 CLI 入口，也能按 UTF-8 跑。
- **验证**：`PYTHONIOENCODING=cp1252` 复现——修复前 `FAILED (errors=2)`，修复后
  `Ran 672 tests … OK`；正常环境 672 通过、ruff 全绿；打包版 `--version` 1.38.2、`--smoke` 0；
  体检 45 项（43 通过 / 2 跳过）。
- **未决 / 下次入口**：CI 是否转绿要在 Actions 页看；`release.yml` 只打包不跑测试，
  若想把「打包前先测」也加上，可以在 release job 里复用 ci 的步骤。

### 2026-11-20 · Release 构建失败：.ps1 缺 BOM（1.38.3）

- **目标**：负责人贴了 Release 工作流截图：`Build WebCrawler.exe` 3 秒失败，
  `ParserError … Missing closing '}' in statement block`，指向 `build_exe.ps1:52`。
- **定位**：脚本本地能跑、CI 上 3 秒就挂，基本排除逻辑问题。检查发现 `build_exe.ps1` 是
  **UTF-8 无 BOM**；PowerShell 5.1 只在文件带 BOM 时按 UTF-8 解码，否则用系统 ANSI 代码页。
  Actions runner 是英文系统（cp1252），中文 UTF-8 字节里常见的 `0x93 / 0x94` 正好映射成
  智能引号 `“ ”`（PS 5.1 把这两个字符也当字符串定界符），字符串被截断 → 解析失败。
  本地是 cp936（GBK），双字节字符把这两个字节吃掉了，所以看不出问题。
- **做了什么**：
  - `build_exe.ps1`、`tools/check.ps1` 重新存成 UTF-8 with BOM；
  - 新增 `tests/test_build_scripts.py`：所有含非 ASCII 的 `.ps1` 必须带 BOM；
  - CHANGELOG 里注明 `1.38.2` 的 Release 仍会失败，以 `1.38.3` 为准。
- **关键决定**：
  - 选 BOM 而不是「把脚本里的中文全删掉」：BOM 是 PS 5.1 的标准做法，保留中文提示；
  - 选 BOM 而不是「让 workflow 用 pwsh 7」：Release 里显式 `shell: powershell` 是为了
    与本地构建一致，pgwsh 7 的行为差异反而更难排查；
  - 用测试兜住：以后再写新的 `.ps1`，忘加 BOM 会直接红。
- **验证**：用 PS 5.1 解析器 + cp1252 解码模拟英文 runner——修复前
  `PARSE FAIL (2 errors): The string is missing the terminator`，修复后 `PARSE OK`；
  本地 `build_exe.ps1` 重新打包成功；673 个测试通过、ruff 全绿、打包版 `--version` 1.38.3、
  `--smoke` 0；体检 45 项（43 通过 / 2 跳过）。
- **未决 / 下次入口**：`v1.38.2` 的 Release 仍然会失败（tag 里脚本无 BOM），以 `v1.38.3` 为准；
  若以后加 `installer.iss` 之类带中文的 Inno 脚本，也要确认编码（ISCC 建议 UTF-8 with BOM）。

### 2026-11-20 · Release 构建失败：主题素材被 gitignore（1.38.4）

- **目标**：负责人贴了新截图：BOM 修好之后 `Build WebCrawler.exe` 28 秒又失败，
  这次是脚本自己 `throw "打包失败"`（第 90 行），说明 PyInstaller 返回了非 0。
- **定位**：`build_exe.ps1` 传了 `--icon "assets\theme\app.ico"` 与
  `--splash "assets\theme\splash.png"`，而 `assets/theme/*.ico`、`*.png` 在 `.gitignore` 里
  （由 `design/source` 本地生成），CI 检出后这两个文件根本不存在 → PyInstaller 直接报错退出。
  本地一直有这两个文件，所以没暴露。
- **做了什么**：
  - `build_exe.ps1` 改成参数数组拼装：图标优先主题图标、缺失时退回仓库内的 `assets/app.ico`、
    再没有就跳过 `--icon`；启动画面缺失就跳过 `--splash` 并打印提示；
  - `launcher_gui.py` / `ui/app.py` 关闭启动画面前先看 `_PYI_SPLASH_IPC`，
    没有启动图的构建不再让 `pyi_splash` 往 stderr 打一段 traceback。
- **关键决定**：
  - 不把主题素材提交进仓库：它们由设计稿生成、且带第三方商标元素，保持本地专用；
  - 不做「CI 现场生成素材」：生成脚本依赖 `design/source`（同样被忽略），CI 上也没有输入；
  - 构建脚本做优雅降级而不是硬失败：CI 拿到的 exe 图标回退、无启动图，但功能完整；
  - launcher 的环境变量守卫：`pyi_splash` 是在 import 阶段访问 `_PYI_SPLASH_IPC` 的，
    只包 try/except 挡不住它自己打的报错。
- **验证**：临时移走两个主题素材模拟 CI → 打包成功、日志提示「改用 assets\app.ico」「跳过 --splash」、
  产物版本/冒烟正常且 stderr 干净；恢复素材重新打包后主题完整；673 测试、ruff、体检 45 项通过。
- **未决 / 下次入口**：CI 构建的 Release exe 没有启动画面与主题图标，属预期；
  若以后要发布带主题的正式包，得把生成好的素材加密/私有存放，或在 release 里从密文还原。

### 2026-11-22 · Sitemap 兼容性修复（1.38.5）

- **目标**：升级项目，补齐 Sitemap 站点从配置到抓取的使用流程。
- **决定**：保留现有 YAML 定义。缺少起始网址时，选择器检查从 Sitemap 取样，登录态从 Sitemap 地址取得站点域名。重跑内容页时直接请求失败的网址。
- **验证**：679 个测试通过。Ruff、模板校验和 12 个站点的配置体检通过。Windows 成品用本地 HTTP 服务验证了 `check` 和 `run`，并通过界面自检。
- **后续**：`sitemap` 与 `extract` 通过 YAML 配置，图形界面显示 Sitemap 地址和页数上限。

### 2026-11-24 · 说明与界面收尾（1.38.5）

- **目标**：把 1.38.5 的说明补齐，并让界面各处的页数显示一致，然后重新打包收尾。
- **做了什么**：站点库卡片、定时任务确认 / 编辑窗口、一键抓初始化改用 `site.page_limit`；README 补 Sitemap 站点置灰页数框、站点库 / 定时任务显示上限、设置记忆的例外；重跑系统体检；两份 Word 说明更新为 1.38.5、679 测试、约 23 MB，并写明 Sitemap 已支持。
- **验证**：679 测试、Ruff、模板校验通过；打包版 `--version` 输出 1.38.5、`--smoke` 退出码 0、体检 42/42 项通过；成品约 23 MB（exe 21.50 MB），技术说明仍为 1 页。
- **未决 / 下次入口**：无。

### 2026-11-24 · 文档分层：给人看与给 AI 看（1.38.5）

- **目标**：让项目可以交接——同一套事实分成「人看的维护手册」与「AI 看的接手说明」，避免每次换人 / 换会话都重新摸索。
- **决定**：不新造一套架构文档，而是以现有 `README`（使用）、`DEVLOG`（过程）、`CHANGELOG`（结果）为底座，补两份入口：根目录 `AGENTS.md` 放事实、命令、代码地图与硬约束；`docs/维护者手册.md` 展开架构、扩展、测试、发版与交接清单。README 增加文档地图，双向指路。
- **放弃**：把所有内容塞进 README（使用者文档会变得过长）；用 docx 做维护手册（不好 diff、不好随代码更新）。
- **验证**：文档中的命令、版本、测试数与当前基线一致（1.38.5 / 679 / 约 23 MB）；README 目录树与相对链接检查通过；成品已带上 `AGENTS.md` 与 `docs/` 下的交接文档。
- **后续**：以后每轮改动仍按 DEVLOG 追加；新增模块或命令时同步 `AGENTS.md` 的代码地图与手册的模块表。

### 2026-11-29 · 界面设计打磨（未升版）

- **目标**：在现有「石墨终端 + 纸面档案 + 酸柠檬信号」的视觉语言上，把主窗口、站点库、编辑器、设置、定时任务、一键抓等窗口打磨得更统一，不改抓取逻辑，不升版本。第一轮偏保守之后，按「就是做的好看就行」把主窗口工作区做成与主视觉同级的观感，而不是只求一致。
- **做了什么**：
  - `theme.py` 拉开字号层级（说明 10 / 正文 11 / 小节 12 / 品牌 17），表格行高与表头字重分开；补齐冷钢灰变体缺失的纸面色与悬停 / 按下代币；新增 `style_window()` / `DIALOG_X` / `DIALOG_Y`。
  - 所有子窗口接入石墨标题栏与统一外边距；条目详情改用与其他窗口一致的圆角卡片。
  - 控件、点选覆盖层、启动进度条去掉写死色值，全部引用主题名；文档字符串与 README 设计说明与当前（小圆角 + YaHei / Segoe）外观对齐。
  - 第二轮（工作区观感）：任务卡加大内边距；智能搜索改成「标题行 + 整宽输入 + 粘贴网址」；日志两条工具栏收成一条（F5 / Esc 只留在页脚）；预览与日志同一套卡片壳，分隔条加居中握柄。
  - 预览空态改为居中的酸柠檬条 + 标题 + 下一步说明，不再露出空表头。空态与表格用 grid 对切：`ttk.Treeview` 是原生控件，Frame 叠上去会被表头盖住。
  - `_fit_vertical` 把采集视图的预览保底提到约 160px（窗口不够时再降到 110），先压日志高度，避免空态被裁成一条缝。不放大默认窗口，也不隐藏停止 / 暂停等控件。
  - 第三轮（排版与效果）：`theme.py` 增加字体探测与 `tracked()`；当时中文走 Noto Sans SC，拉丁标识走 Xolonium 字距，读数走 Bahnschrift，等宽走 Cascadia Code；主视觉带发丝淡影、柠檬扫光和空态呼吸条。
  - 第四轮（Penumbra / 更静的编辑气质）：按选定的设计方向把外壳从抬头显示感改成静夜编辑气质。石墨底色收成更深的玄黑（`#08080A` / `#141416`），发丝分割改用弱灰，酸柠檬只保留为单一信号。展示与小节标题改走衬线（中文 Noto Serif SC，拉丁 Sitka Display / Georgia），界面正文仍走 Noto Sans SC / 微软雅黑 UI / Segoe UI Variable，等宽仍用 Cascadia Code。不捆绑新字库、不加第三方包。
  - 去掉主视觉扫光、5px 发丝发光、空态呼吸条和顶栏斜纹 / 柠檬色块；拉丁标识不再加字距，也不再用 Xolonium。顶栏改成细线六边形标记，小节标题左侧改成发丝而非柠檬条。主 / 次 / 柔按钮略呈胶囊，但保持桌面工具密度。站点库当前项指示改为 1px 细线。动效仍遵守 `REDUCED_MOTION` 与 `motion.py` 开关。
- **关键决定 / 放弃的方案**：
  - 只进化现有主题，不另起一套配色或把 Web CSS 套件原样搬到 Tk。
  - 不改版本号，变更写入「未发布」并续写当天会话；不重打包、不改内核或配置契约，也不丢弃此前工作区里与本轮无关的本地改动。
  - 不引入第三方依赖；这一轮不向仓库添加字体文件，只用本机已装的字体（第六轮因用户新增字体要求而例外，见下）。
  - 第一轮的字号 / 代币 / 标题栏还不够像一次视觉升级；第二轮把工作区当成主视觉同级来排；第三轮的抬头显示字体与扫光与本轮选定的「更静」方向冲突，已收掉，而不是叠在上面。
  - 放弃用 Frame 覆盖空表格的空态方案（Windows 上会裁字、露出色条）。
  - 不在 Tk 上模拟 CSS 模糊、半透明玻璃或额外霓虹（青 / 品红）。柠檬只作信号，不作身份铺色。
- **验证**：compileall、ruff 通过；预览 26 项与界面相关 165 项离线测试通过；`launcher_gui.py --smoke` 退出码 0；已重拍 `docs/gui.png`，另存 `.screenshots/ui-penumbra-2026-11-29.png`（未覆盖前三张过程截图）。
- **未决 / 下次入口**：
  - ttk 输入框仍然无法圆角。
  - 命令面板为保持紧凑，仍用比其他对话框更窄的内边距。
  - 站点库、编辑器、设置、定时任务、一键抓等常用窗跟主题字体与表面走，没有再单独做营销站式排版。
  - 全量测试里若先跑界面再跑带线程的 fetcher 用例，可能在进程收尾时触发 `Tcl_AsyncDelete`；该用例单独跑通过。
- **第五轮（布局：Railway 画布 + Resend 指标，未升版）**
  - **目标**：用户说「是设计界面，不是风格」，又从四个高级设计参考里选了 1（Railway 项目画布）和 4（Resend 指标页）。这一轮改的是信息架构和布局，不换 Penumbra 的配色与字体。
  - **做了什么**：
    - 新增 `ui/panels/monitor.py`（`MonitorMixin`）：三张大号状态卡 + 整宽 Canvas 趋势图（条数 / 耗时切换、悬停看单轮）。读数绑定已有的 `metric_vars` 与派生指标。空闲时退回上一轮；去重数不在历史里，就显示「—」，不编造。趋势优先只读内核 `history.read_history()`（只取 kind=run，近 20 轮），读不到再退回界面自己的 `_history`。
    - 新增 `ui/panels/pipeline.py`（`PipelineMixin`）：点阵 Canvas 加四张圆角卡片和折线连接。宽画布一排错落，窄画布 2×2 蛇形。卡片状态复用原 `_set_hero_flow(stage, state)` 的语义，`crawl.py` 的调用点不用改。点卡片调 `_open_editor(focus=分区标题)`；没选站点时打开站点库。按下后移动超过 5px 算拖动，不触发打开；双击空白处复位。偏移只存在内存里，不写 settings，配置契约不变。
    - 右侧抽屉：原右栏的「本次运行 / 最近运行 / 登录态」三张卡原样搬进「本次 / 活动」分页。日志卡全局只有一份，靠 `grid(in_=…)` 在日志视图和抽屉之间换宿主，并 `lift()` 抬起叠放顺序。`_set_right_visible` / `_toggle_right_panel` 改为开合抽屉，旧的命令面板项与页脚链接都还在。
    - `app.py`：`_build_hero` 换成 `_build_page_head`。状态胶囊（`status_box` / `status_pulse` / `hero_context_var`）保留，`_set_status` 的过渡不变。去掉主视觉画布、读数和流程条绘制，以及 `_build_right`。`_apply_view` 改成 7 行、5 个视图。`_fit_vertical` 只在日志视图管日志保底高度；采集视图仍在矮窗口收起阶段轨。`Ctrl+F` 在抽屉日志可见时就地聚焦，否则跳到日志视图。
    - `editor.py`：`SiteEditor` 加了可选参数 `focus`，按 `_card` 标题记录分区，打开后滚到该分区；不传时行为不变。
    - `widgets.py`：导航新增「流水线」（`nodes` 图标），去掉编号、高度 72→64；`AppHeader.SECTIONS` 加 `flow`。`theme.py` 新增 `FONT_PAGE_TITLE` / `FONT_METRIC` / `TREND_FILL` / `FLOW_DOT`，冷钢灰变体同步。
    - `tools/capture_ui.py`：加 `--view`、`--drawer` 和 `--with-settings`。`--with-settings` 只读借用站点与历史，不写回、不启动 API、不检查更新。
  - **关键决定 / 放弃的方案**：
    - 流水线放在独立视图（导航第二项），没有塞进首页下半屏：首页保持指标页的留白，画布需要整块高度才像画布。
    - 快捷键不重排：`Ctrl+1–4` 仍是采集 / 站点 / 日志 / 结果，流水线用新的 `Ctrl+5`，页首因此出现过「流水线 · 05」，第六轮已去掉页首与导航序号。
    - 不做无限缩放、连线编辑或节点增删；卡片位置第五轮没做记忆，第六轮改为按站点保存。
    - 首页不再同时摆日志和结果预览，它们各有视图，日志也在抽屉里。原日志 / 预览之间的拖动分隔条随之不再显示（`_log_height` 仍会保存）；第六轮在「结果」视图恢复。
    - 不新增内核接口：趋势只读已有的运行历史文件，状态卡只读已有指标。
  - **验证**：compileall、ruff 通过；界面相关 14 个模块 171 项通过（`test_app_settings` 新增 `OverviewPipelineLayoutTest` 6 项：视图与单一日志卡宿主、抽屉开合与分页、阶段状态与点卡打开编辑器、拖动不误开、状态卡回退上一轮与趋势汇总、纵轴取整）；全量 685 项通过，这次 fetcher 用例没有复现 WinError 10053 抖动；`launcher_gui.py --smoke` 退出码 0。用临时目录跑了一轮离线示例：阶段 0→1→2 推进，计数实时更新，切视图、切抽屉分页、开合抽屉都没有回调异常。截图：`.screenshots/ui-monitor-2026-11-29.png`、`.screenshots/ui-pipeline-2026-11-29.png`，`docs/gui.png` 换成监控首页。
  - **未决 / 下次入口**：
    - 当时列的三项（趋势图偏扁、抽屉日志栏偏挤、卡片位置不记忆）已在第六轮解决。
    - `theme.py` 里的 `HERO_BG` / `HERO_IMAGE` 与 `assets/theme/hero-blur.png` 暂时保留未用，方便回退或给启动画面复用。

- **第六轮（打磨 + 流浪地球式字体，未升版）**
  - **目标**：用户认可「Resend 监控首页 + Railway 流水线画布」方向，让继续优化；随后追加「字体可以改成流浪地球那样的风格」。要解决第五轮自己列的毛糙点，再统一做一遍视觉整理，并把字体换成电影界面式的工业科幻感。
  - **做了什么**：
    - 首页：`cards.py` 收紧任务卡内边距，智能搜索标签与输入同行，示例文字挪进提示行；`monitor.py` 收紧状态卡、缩小大号读数、趋势画布请求高度降到 96 让它随窗口伸缩，纵轴 3 条刻度并取整；空格子给原因（`_monitor_empty_caption`），去重没有来源就写去重键，不编数。
    - 流水线：`pipeline.py` 重写。布局 `_pipe_layout`（宽则一排居中、窄则 2×2），卡片三行说明（`_pipe_details`），文字按像素宽度截断（`_fit_text`，不再按字符数估），正交折线加箭头（`_pipe_route` / `_draw_pipe_link`），运行中虚线 `dashoffset` 流动（`root.after(90)`，遵守 `REDUCED_MOTION`、最小化与非流水线视图时暂停），卡片下方「本次运行」计数带，没跑时回退上一轮读数。
    - 位置记忆：`Settings.pipeline_layout`（站点键 → 8 个比例）存进界面本地的 `settings.json`，`_clean_layout` 丢弃坏数据；拖动比例夹在 ±1 内；工具栏「复位布局」与双击空白处复位。`sites.yaml` 与内核不动。
    - 抽屉：日志头拆成 `_log_head_row1` + `_log_filters`，抽屉里筛选与搜索另起一行（`_set_log_compact`），`_fit_drawer` 让抽屉宽度在 380–440 随窗口走。
    - 分隔条：「结果」视图恢复日志在上、分隔条、预览在下（`_place_log_card` 按视图决定日志卡宿主，`_fit_vertical` 管 log / result 两个视图）。「日志」视图仍只有日志。
    - 序号：页首和导航都不再带序号（`AppHeader.SECTIONS` 的代码置空）。
    - 字体：`theme.py` 新增 `BUNDLED_FONTS`、`load_bundled_fonts()`（`AddFontResourceExW` + `FR_PRIVATE`）、`HEITI` / `TECH_WIDE` / `TECH` 与 `_wide()`。`assets/fonts/` 放 Michroma Regular 与 Chakra Petch SemiBold（均为 SIL OFL，附 `OFL-*.txt` 与 `NOTICE.md`；已有的 `assets;assets` 打包规则会带上）。页面标题 / 小节 / 品牌 / 启动画面标题改 Noto Sans SC Bold；`FONT_KICKER`、`FONT_NUMBER`、`FONT_METRIC`、`FONT_GIANT` 走 Michroma，`FONT_DATA` 走 Chakra Petch SemiBold；`FONT_SUBTITLE` 回到正文无衬线。
    - `tools/capture_ui.py` 增加 `--demo-run SECONDS`：用临时目录跑离线示例并在运行中截图，不碰项目的 `data/`。
  - **关键决定 / 放弃的方案**：
    - 字体选 Michroma 做加宽方正的展示面：电影里的屏幕字更接近 Eurostile / Microgramma，Michroma 是同一路的开源近似；它没有中文，所以中文标题单独走粗黑体。Orbitron / Saira 在 Google Fonts 上只有可变字体，GDI 对可变字体的字重支持不稳，放弃。小读数用静态的 Chakra Petch SemiBold。
    - 字体随包而不是要求安装：PLAN 上没有这些字体，打包版也不能假设用户装过；只用 FR_PRIVATE，不写注册表、不要管理员权限，缺文件时按 Bahnschrift / Segoe UI 回退，`_wide()` 按回退字体补偿字号。这是第四轮「不向仓库添加字体文件」的明确例外，由用户新增要求触发。
    - 不做拖拽后的自动吸附或对齐线，位置就是比例偏移。
    - 趋势图没有加错误点或末值标签，避免首页信息过密。
  - **验证**：compileall、ruff 通过；界面相关 14 个模块 175 项通过；全量 693 项通过；`launcher_gui.py --smoke` 退出码 0；离线示例实跑一轮无回调异常。截图见 `.screenshots/ui-*-v2-2026-11-29.png`，`docs/gui.png` 换成新首页。
  - **未决 / 下次入口**：
    - 随包字体只在 Windows 上载入；打包版（PyInstaller）里的 `assets/fonts` 路径按代码推断（`sys._MEIPASS` 与 exe 旁），这次没有重新打包实测。
    - Tk 的字重只有 normal / bold，中文「黑体」靠 bold；若要更粗的 Black 字重，需要再随包一个静态 Noto Sans SC Black。
    - 趋势图只在有 `run-history.jsonl` 时才有内容，新装机器首页会显示空态说明。
    - 第五轮的未决项（趋势图太扁、抽屉工具栏挤、位置不记忆）已在本轮解决。

- **第七轮（动效强度 + 背景装饰，未升版）**
  - **目标**：用户在 v2 之后要「动态效果，要在设置可选」，并且「让背景不这么单调」。要求仍然是：Tk Canvas、不加包、不碰内核与 `sites.yaml`、系统减少动画优先。
  - **做了什么**：
    - 偏好：`settings.py` 加 `EFFECT_LEVELS`（off / simple / rich）与 `BACKGROUND_STYLES`（plain / grid / orbit），`Settings.effects`（默认 simple）与 `Settings.background`（默认 grid）；坏值回默认，旧文件没有这两个字段时用默认。`settings_dialog.py` 新增「动效强度」「背景」两行，原来的「动效」改名「系统动画」（仍是跟随系统 / 始终开启 / 关闭，下次启动生效），新两项保存后立即套用（`_apply_look_preferences`）。
    - 动效：新增 `ui/effects.py`。`level()` 在 `motion.REDUCED_MOTION` 为真时一律返回 off；`NumberTicker`（状态卡数字滚动）、`fade_label`（文字前景色从底色补到目标色，当作淡入）、`scramble`（rich 页标识解码）、`bind_card_glow`（卡片悬停描边，simple 提亮、rich 渐变成暗柠檬）、`FrameGate`（补间限帧）。趋势图 `_start_trend_intro` 按进度裁剪折线与面积（`_clip_progress`，线头按比例插值）。流水线 rich：运行中卡片 `pipe_pulse` 描边与底色随慢波呼吸，悬停时卡片上移 2px 并垫一圈光晕；抽屉展开时宽度补间滑入。
    - 背景：新增 `ui/backdrop.py` 的 `BackdropCanvas`。Frame 不能透明，所以把窗口底板 / 主区 / 标题带 / 工作区这几层容器换成同色 Canvas，子控件照常 pack / grid；`card()` 暴露 `set_border` 供悬停光晕使用。点阵相对顶层窗口对齐，各层画出来是同一张网；标题带与工作区之间有一条带刻度的分隔线，运行中扫光沿它走；`shell` 层在主区周围画 HUD 角标与刻度尺。流水线画布的点阵改用同一个函数，并加了角标、底部光带 / 行星弧。
    - 环境动画：`app._fx_tick` 约 10fps，只在「rich + 非纯色 + 未最小化」时存在，驱动卫星与扫光；最小化时 `_on_window_unmap` 停掉、还原时恢复。
    - `tools/capture_ui.py`：新增 `--effects`、`--background`（只对本次截图生效，不写回设置）和 `--settings-dialog`（截设置窗口）。
  - **关键决定 / 放弃的方案**：
    - Tk 没有透明度，也不能真正「淡入」一个 Frame：淡入只对文字做（前景色补间），卡片整体仍用第五轮的入场描边。因此没有做整页内容的淡入 / 滑动切换。
    - 渐变和光晕用同心实心椭圆逐级调色，不模拟模糊；色阶只比底色亮一两档，保证正文对比度不变。
    - 不做全窗口背景图：大面积被卡片盖住，既费内存也看不见；装饰集中在标题带、页边距、卡片缝隙和流水线画布这些真的露出来的地方。
    - 数字滚动只处理整数；耗时、吞吐这类带单位的读数直接写入，避免跳字。
    - 测试里不用 `root.update()` 驱动补间：Tcl 的 `after` 队列是线程级的，前一个测试销毁的窗口留下的定时器会在这里触发 `invalid command name` 噪声；改成把 `perf_counter` 拨快后直接调 `_tick()`。
  - **验证**：compileall、ruff 通过；界面相关 14 个模块 188 项通过；全量 702 项通过（连跑两次）；`launcher_gui.py --smoke` 退出码 0；离线示例实跑无回调异常；空闲 6 秒三档 CPU 占用都在 0.1% 以下。
  - **未决 / 下次入口**：
    - 首页被卡片铺满，背景只在标题带、页边距和 16px 的卡片缝隙里露出来；想要更大的背景面积，需要缩小卡片或加留白，这一轮不动布局。
    - 页面整体的切换动画仍只有「标题淡入 + 卡片入场描边」，没有真正的内容滑动。
    - rich 的卫星动画在 Windows 默认 15.6ms 计时器精度下是 10fps，足够缓行，但不是丝滑。
    - 没有在打包版 exe 里实测；动效与背景都只依赖 Tk，没有新增资源文件。

### 2026-11-29 · 界面动效调度优化（未升版）

- **目标**：减少近期界面动效增加的定时回调和重复读数更新。
- **做法**：`Tween` 接受帧间隔，到结束时补最后一帧。数字滚动、趋势图和页面动效直接按各自的间隔调度。监控数字重复收到相同目标时复用当前补间，只在显示值变化时写入。
- **验证**：模拟时钟下，560 ms 的数字动画由 70 次定时回调降至 19 次，820 ms 的趋势线动画由 103 次降至 32 次。两者都在指定时长到达结束值。`tools/check.ps1` 的编译、Ruff 和 703 个测试通过。隔离目录执行 `build_exe.ps1` 成功，成品 `--cli --version` 输出 `1.38.5`，`--smoke` 退出码为 0。

### 2026-12-03 · Excel 导出按行暂存并保护已有工作簿

- 大批量导出时，采集管线原先一直保留所有行，写工作表时还会再复制一遍。现在每条数据只编码一次，同时更新列宽。行数据超过 256 KiB 后转入临时文件，结束时分块写入 ZIP。
- 临时工作簿与目标文件放在同一目录，ZIP 关闭成功后才替换目标。回归测试覆盖工作簿打包失败、其他输出初始化失败、暂存失败后继续写 JSONL，以及行数据释放和工作表格式。
- 本机用两列、2 万行、每条正文 512 个字符的样本运行仅导出 XLSX 的采集管线。Python 跟踪到的峰值分配从 14.55 MiB 降至 0.41 MiB。计量包括采集管线初始化、逐条写入和关闭，重新打开工作簿后核对了行数。
- 当前开发工作区通过编译、Ruff 和 708 项离线测试。命令行用本地示例运行 `--format all`，逐行比对了 Excel、CSV、JSONL 和 SQLite 的 5 条结果。

### 2026-12-09 · 统一 LLM 客户端层与爬虫钩子（未升版）

- **目标**：在不改抓取 / 解析 / 落盘主逻辑的前提下，加一层可云可本的 LLM 调用层，优先做字段抽取、目标判定、相关性打分和搜索词改写，并且 LLM 挂掉时爬虫照常跑完。
- **做了什么**：
  - 新增 `crawler/llm_client/`：`config.py`（.env / 环境变量 / settings.json 合并 + cloud/local profile）、`client.py`（requests 同步 + `asyncio.to_thread` 异步门面、并发信号量、60 秒滑动窗口限流、429/5xx/超时重试、指数退避、熔断、每日 token 预算、JSON mode / tool mode、JSON 截取与修复重试）、`cache.py`（SQLite 缓存 + 每日用量）、`metrics.py`（token / 耗时 / 失败 / 缓存 / 降级）、`features.py`（抽取 / 分类 / 打分 / 改写）、`hooks.py`（页面级与条目级增强）、`schemas.py`、`prompts.py`。
  - `crawler/config.py` 新增可选站点 `llm:` 块（`extract` / `classify` / `score` / `allow_content`），加载阶段校验字段名、类型、标签、阈值，并把 LLM 输出列追加到 `field_names`；`unique_by` 引用 LLM 字段直接报错。
  - `crawler/spider.py` 新增可选 `on_rows` 页面钩子与 `llm_text` 开关：单条页面自动挂 `_llm_text`，多条列表页只用行内字段，避免每行拿到整页正文；详情页在合并详情字段后由条目钩子补抽。
  - CLI `run` 接入 `--llm` / `--no-llm` / `--llm-profile` / `--llm-fields` / `--llm-allow-content`，摘要多一行 LLM 用量；新增 `llm-query` 子命令。GUI 抓取线程同样接入，设置面板新增「允许发送网页正文」。
  - 正文发送前复用 `crawler.llm.redact_pii` 脱敏；日志只记数字，不记正文。
  - 第一轮收口后做了一次性能优化：并发槽只在 HTTP 请求期间占用，重试退避不占槽；分类 / 打分已判掉的行不再送去后续调用；已填好的字段和行跳过抽取；批量条目编号从 `id(row)` 改为页内稳定序号，修复跨进程缓存不命中；SQLite 缓存开 WAL；解析失败也计入 token。
  - 本地模型进程管理 `local_server.py`：`LLM_AUTOSTART` / `LLM_AUTOSTOP` / `LLM_SERVER_CMD` / `LLM_SERVER_ARGS`；只对回环地址生效，启动前先探活，退出时只停本进程拉起的进程；CLI 在命令结束、GUI 在关闭窗口时停止，手动 `Start.bat` 开的服务不动。
- **关键决定 / 放弃的方案**：
  - 不引 OpenAI SDK / httpx / python-dotenv：同步继续用已有的 requests，异步用线程门面，`.env` 用 30 行解析器；打包依赖和体积不变。
  - 页面级批量优先，但不重构 `spider` 的边抓边写：列表阶段按页批量分类 / 打分 / 抽取，详情内容仍在 `on_item` 前逐条补抽；单条页面才挂整页正文。
  - 默认关闭 + 双重内容开关（`.env` 的 `LLM_ALLOW_CONTENT` 或站点 `llm.allow_content`）；不默认把网页正文发云端。
  - 保留旧 `crawler/llm.py` 的意图解析不动，避免破坏现有 GUI 流程与测试；新层只做增量。
  - 不做智能翻页判断、验证码 / 风控绕过、运行时动态新增 CSV 列。
- **验证**：`tools/check.ps1` 通过；771 个离线测试（新增 92 个：客户端重试 / 缓存 / 熔断 / 预算 / 异步 / 并发上限、配置合并、功能解析、站点配置校验、页面 / 条目钩子、PII 脱敏、稳定批量键）；本地 mock LLM 跑通 CLI 全链路：2 条数据写入 `company / category / relevance`，`_llm_text` 未进入输出，`llm-query` 返回改写结果。本机 llama.cpp b13070 + Qwen4-35B-A3B（`127.0.0.1:8080`，别名 `qwen4-35b-a3b`）实测：`/v1/models` 正常，JSON mode 输出正确、2.8 秒；`llm-query` 3.0 秒 / 385 tokens；真实页面优化前 1516 tokens / 10.6 秒，跳过被过滤行与已填字段后 1402 tokens / 9.9 秒；同一页面第二轮 4/4 缓存命中、0 token、0.0 秒。抽取结果 `ACME / 20-30k / 上海`，新闻行被 `target: 招聘` 过滤，`_llm_text` 未进入输出。本机实测 `llm-query` 自动拉起本地模型（4 秒就绪）→ 查询 3.9 秒 → 进程退出后 8080 已释放；先手动开服务再跑 CLI 时显示“沿用现有进程”，CLI 退出后端口仍开，确认不会误杀外部服务。
- **未决 / 下次入口**：
  - GUI 站点编辑器暂未提供 `llm:` 表单，只在 YAML 里配置；编辑器保存会原样保留该块。
  - 旧 DeepSeek 意图解析尚未迁到新客户端，仍未走缓存 / 熔断 / 用量统计。
  - 详情页正文仍是逐条抽取；如要按详情页批量，需要再加一个“详情合并后、写盘前”的页面级钩子。
  - `retry` 补跑只恢复解析字段，暂不重新调用 LLM；需要 AI 字段时重跑整站，或后续在 `retry.py` 加同样的 enricher。
  - 云端 DeepSeek 尚未实测；本地 llama.cpp（Qwen4-35B-A3B）已实测通过。

### 2026-12-09 · 搜索词多查询、语义去重、解析规则建议（未升版）

- **目标**：在已有 LLM 层上再加三件对爬虫直接有用的事，仍然不改抓取 / 解析 / 落盘主逻辑，且每件都能单独关掉。
- **做了什么**：
  - `run --llm-expand --llm-expand-max N`：先调 `rewrite_query` 生成查询（原词始终第一），再循环 `Spider.run()`；`Pipeline`、失败清单、enricher、Fetcher 共享，`Stats.merge()` 合并各轮统计，`--limit` 按总量计算剩余额度，任一查询熔断即停。扩展失败只记一条警告并跑原词。
  - 新增 `crawler/llm_client/dedupe.py`：文本归一化 + 中文 bigram Jaccard 先分块（倒排表 + 共现计数，避免 O(n²) 全比较），只把候选块送模型复核；模型失败时只保留“归一化后完全相同”的组，不制造误删。新增 `dedupe` 子命令：报告 JSON / `--keep` 去重 JSONL / `--no-llm` 精确去重。
  - 新增 `crawler/rule_suggest.py`：`outline_html` 把页面压成标签 / id / class / 少量文本的骨架（连续同类兄弟节点折叠），`validate_suggestion` 用 `ListRule.parse` + 真实页面 `extract_items` 校验模型给的选择器，`format_yaml` 输出站点片段。新增 `suggest` 子命令，只打印 / 写文件，不改 `sites.yaml`。
  - 摘要 / 标签不新增机制：`llm.extract.fields` 里写 `summary` 与 `tags`（`type: array`）即可，README 补了示例。
- **关键决定 / 放弃的方案**：
  - 多查询不新起进程、不复制 Pipeline：同一进程内顺序跑多个 Spider，缓存、去重索引、登录态都能复用；代价是每个查询重新翻页，换更全的覆盖。
  - 去重不做“整表送模型”或“两两让模型判”：token 随条数平方增长。规则先筛候选、模型只回答块内哪些是同一对象；模型不可用时宁漏不误删。
  - `suggest` 不接受“模型直接写配置”：选择器必须在当前页面命中才算数，避免编造的 class 进入线上配置；也不做自动应用。
  - 语义去重只处理已有输出，不做抓取时实时去重：实时去重会改变 `on_item` 的语义与统计口径，风险大于收益。
- **验证**：`tools/check.ps1` 通过；805 个离线测试（本轮新增 34 个：去重分块 / 模型复核 / 降级 / CLI、骨架压缩 / 选择器校验 / YAML、`Stats.merge` / 查询扩展 / 多查询编排与熔断）。测试全程 mock，不联网、不调用真实模型；另外用本机 llama.cpp + Qwen4-35B-A3B 实跑了 `dedupe`（4 条 → 1 组、可删 2 条，模型自动拉起 / 停止）、`suggest`（本地页面 → 容器命中 3 条、4 个字段全填充、next 解析正确）和 `run --llm-expand`（扩展出 2 个查询，`--limit 4` 跨查询生效）。
- **未决 / 下次入口**：
  - GUI 暂未接入 `--llm-expand`、`dedupe`、`suggest`，目前只在 CLI。
  - 语义去重跨批次不做全局聚类：候选块按相似度生成，跨块重复需要调低 `--threshold` 或分文件处理。
  - `suggest` 对 JSON 接口源（`source: json`）还没有点路径建议，只支持 HTML 列表页。

### 2026-12-09 · 本地全文检索与搜索式体验（未升版）

- **目标**：抓完之后能在本地像搜索引擎一样找数据；顺带补低风险护栏，不再只靠人工记目录。
- **做了什么**：
  - 新增 `crawler/search.py`：SQLite FTS5 索引，中文按 bigram、英文按词；BM25 排序，标题 token 重复三次做加权；索引按源文件 mtime / size / 字段签名复用，先写临时文件再原子替换。
  - 查询语法支持 `"短语"`、`-排除`、`field:value`；正向词 AND 无结果时自动放宽为 OR；摘要截命中词附近并高亮。
  - CLI 新增 `search`：默认索引 `<文件名>.search.sqlite`，支持 `--rebuild` / `--limit` / `--fields` / `--json`；`--llm-rerank N` 只重排前 N 条，失败保留原排序。
  - 界面新增 `crawler/ui/search_dialog.py`：`Ctrl+Shift+F` / 命令面板打开，后台线程建索引，展示命中、摘要与链接；不覆盖原文件。
  - 界面新增 `dedupe_dialog.py` / `suggest_dialog.py`：`Ctrl+Shift+D` / `Ctrl+Shift+S`，分别做语义去重和解析规则建议；抓取面板关键词行加「AI 扩展」勾选，多查询结果合并。
  - 抽出 `crawler/records.py`（读 CSV / JSONL、字段拼接）与 `crawler/textutil.py`（归一化、按原文顺序 bigram），`dedupe` 改为复用；默认正文排除 `url` / `link`，摘要不再被网址占满。
  - 新增 `tools/clean.ps1`（清 `.tmp`、`__pycache__`、ruff / pytest 缓存，`-DryRun` 只统计）与 `tests/test_architecture.py`（核心模块禁止 import `crawler.ui`）。
- **关键决定 / 放弃的方案**：
  - 不引入 jieba / 外部分词器：bigram 已够用，且不增加打包依赖；词序必须保留，否则短语检索会失效（第一版就踩了这个坑）。
  - 不用 `grep` / `LIKE`：需要 BM25 排序和短语 / 排除组合；FTS5 是标准库自带能力。
  - 索引不做增量更新：源文件变了整份重建，逻辑简单、结果可预期；数据量大到重建明显变慢时再考虑分片。
  - LLM 只做可选重排：默认检索不花钱；重排失败自动回退 BM25 顺序。
- **验证**：新增 23 个离线测试（查询解析、中文检索、标题加权、短语、排除、字段过滤、AND→OR、索引复用、CLI JSON、重排、三个界面窗口、关键词扩展、架构护栏）；全量 828 个测试通过（3 个 GUI 用例默认跳过，设 `WEBCRAWLER_TK_TESTS=1` 可单独跑），ruff 通过；本地 JSONL 冒烟：4 条数据、3 条命中、索引复用、字段过滤与摘要高亮正确。
- **未决 / 下次入口**：
  - GUI 已有本地检索、语义去重、解析规则建议三个窗口，以及抓取面板的「AI 扩展」；索引不增量更新；`--llm-rerank` 只重排前 N 条，后面保持 BM25 顺序；中文单字不建索引，至少两个汉字。
  - 下一步按约定继续：`CrawlRunner` 收口 CLI / GUI 编排、LLM 指标分桶、选择器命中骤降告警、发版收口。

### 2026-12-09 · 抓取编排收口：CrawlRunner 统一 CLI 与界面（未升版）

- **目标**：把 `cli.py` 与 `ui/panels/crawl.py` 各写一遍的抓取编排收成一份，后面新增快照 / 告警 / 质量报告只改一处；行为与测试保持不变。
- **做了什么**：
  - 新增 `crawler/runner.py`：`CrawlRequest`（本次运行参数）、`RunResult`（统计 / 快照 / 缓存命中 / 风控 / 失败数 / Pipeline）、`RunEvents`（查询、逐条、重复、实时进度、页面失败、停止 / 暂停回调）与 `CrawlRunner`。原 CLI 编排**原样搬入**：Pipeline、FailureStore、Fetcher、Downloader、查询循环、失败计数、快照对比、关闭顺序。
  - `cli.py` 的 `_cmd_run` 只保留参数校验、登录态准备、LLM 扩展 / 增强器、摘要、告警、运行历史与退出码；`_CliRunEvents.on_item` 负责前 3 条与每 20 条的日志预览。
  - `ui/panels/crawl.py` 的 `_crawl_worker` 改为 `CrawlRunner(...).run()`；新增 `_GuiRunEvents`，把事件翻译成 `ui_queue` 消息（`progress` / `item` / `dup` / `live` / `page_error`），停止与暂停由 `stop_event` / `pause_event` 提供。
  - 新增 `tests/test_runner.py`（本地 HTTP）：计数与快照基线、limit 提前停、404 失败清单、二次运行对比、dry-run 不落盘。
- **关键决定 / 放弃的方案**：
  - 增强器（enricher）仍由调用方创建与关闭：LLM 客户端的生命周期跟着调用方，`runner` 只消费 `enrich_item` / `enrich_page` / `needs_text`，避免服务层接管可选网络资源。
  - 关键词扩展仍留在 CLI 与界面各自的入口：两边的开关与提示文案不同（`--llm-expand` / 「AI 扩展」勾选），先不动；`CrawlRequest.queries` 直接接收扩展结果。
  - `fetcher_options` 用字典透传：CLI 的 robots / UA / 代理参数与界面的设置面板覆盖都走同一入口，不新增两套字段。
  - `RunEvents.on_live` 直接给合并后的字典（多查询带累计基线），界面不需要再维护偏移量；命令行默认空实现。
  - 停止 / 暂停回调在 CLI 默认返回 False，因此 CLI 的 Ctrl+C 行为与之前一致（仍由 KeyboardInterrupt 与 `Spider` 自身处理）。
- **验证**：`tools\check.ps1` 通过；833 个离线测试（新增 5 个）；ruff 通过；`tests/test_llm_expand.py` 的 mock 目标改为 `crawler.runner.Spider` / `Fetcher` 后多查询与熔断用例仍绿。
- **未决 / 下次入口**：
  - 界面侧只做了导入与 smoke 级验证，建议下次实机点一次「开始 / 暂停 / 停止 / 失败重跑」。
  - 关键词扩展的两份实现（`cli._expand_queries` 与 `ui/ai_tools.expand_queries`）可再收一处，暂不动。
  - 下一步按约定：LLM 指标按功能分桶、选择器命中骤降告警、发版收口。

### 2026-12-09 · 打包裁剪、AI 导读章节与英文分词修复（未升版）

- **目标**：把 exe 做小一点、把「原理 · 代码导读」里的 AI 能力单独写成一章，并修掉验证过程中暴露的英文检索问题。
- **做了什么**：
  - `build_exe.ps1` 增加排除表与 `--optimize 1`：排除 `setuptools`、`doctest`、`unittest`、`pydoc`、`test`、`pip`、`wheel`、`tkinter.test`，以及 `lxml.objectify`、`lxml.isoschematron`、`lxml.cssselect`、`lxml.html.diff`、`lxml.html._difflib`、`lxml.html.clean`；构建结束打印 exe 体积。
  - 导读新增第 9 章 `ai-optional`：两层开关、页面级 / 条目级挂点、多查询、语义去重、规则建议、成本与降级、命令行速查；代码块仍带 `source_file / symbol / anchor` 校验。
  - 修复 `textutil.token_list`：之前先 `normalize_text` 删掉空格再按 run 切分，英文整句粘成一个 token；改为在原文小写上切分，并补一条英文检索用例。
- **关键决定 / 放弃的方案**：
  - 不直接排除 `backports`：PyInstaller 的 pre-safe hook 会先把 `backports` 建成排除节点，再尝试把它别名到 `setuptools._vendor.backports`，两者冲突会直接打包失败。改成只排除 `setuptools`，别名落到被排除的目标上，urllib3 的可选 zstd 导入在运行时自然回退。
  - 不用 `--optimize 2`：2 会删掉所有文档字符串，第三方库若依赖 `__doc__` 会悄悄退化；1 只去 assert，收益已够。
  - 不裁 Tcl/Tk 的 encodings 与 tzdata：中文 Windows 可能用到 cp936 编码，省下的几百 KB 不值得冒兼容风险。
  - 导读不新增独立窗口，仍复用左侧章节索引；AI 内容单独成章，避免把抓取主链路和可选能力混在一起。
- **验证**：`tools\check.ps1` 通过（834 测试，新增 1 条）；`build_exe.ps1` 成功，exe 21.80 MB → 18.95 MB，成品目录约 21 MB；打包版 `--cli --version`、`--smoke`、`run --format all`（CSV / JSONL / SQLite / Excel）、`search`、`dedupe --no-llm`、`llm-query` 全部退出码 0；PYZ 模块 684 → 500，setuptools / doctest / unittest / pydoc 均为 0；导读窗口实开并切到第 9 章，状态栏显示「第 9 / 9 章」。
- **未决 / 下次入口**：
  - 旧索引是整句 token，升级后需要 `search --rebuild` 才能命中英文单词；索引版本号未变，无法自动判定重建。
  - 英文分词修好后，`dedupe` 的 Jaccard 相似度对英文文本会比之前更准，阈值行为可能略有变化，实跑时留意候选块数量。
  - 下一步仍按约定：LLM 指标按功能分桶、选择器命中骤降告警、发版收口。

### 2026-12-09 · AI 入口收拢、在线接口去厂商化与本地模型落地（未升版）

- **目标**：AI 功能在界面上不再零散、名称不再绑定 DeepSeek，并让打包版双击启动后就能用本机 llama.cpp 模型。
- **做了什么**：
  - 新增 `crawler/llm_client/probe.py`：只读 `GET /models` 的探活函数，不创建客户端、不发提示词、不写缓存；`__init__` 导出 `probe_endpoint`。
  - `crawler/ui/ai_tools.py` 重写配置合并：`config_from_settings` 支持「自动 / 本地 / 在线」三档，显式选择时覆盖 `.env` 的地址、模型、启用与正文授权；新增 `ai_status`（状态与来源）、`probe_llm`（必要时先拉起本地模型再探活）。
  - `Settings` 新增 `llm_profile`、`llm_local_base_url`、`llm_local_model`，落盘与读取都做白名单校验。
  - 设置面板 AI 区重做：连接方式下拉、云端 / 本地地址与模型、当前生效行、测试连接；标题改为「AI 能力（可选 · OpenAI 兼容接口）」。
  - 新增 `crawler/ui/ai_dialog.py`「AI 能力」总览：状态卡（状态 / 连接 / 接口 / 模型 / 来源）、测试连接、五个功能入口；左侧导航栏新增「AI」项与四角星图标，命令面板与快捷键 `Ctrl+Shift+A` 同入口，快捷键帮助补齐 AI 相关按键。
  - `crawler/ui/panels/crawl.py` 的增强器改用 `config_from_settings`，界面里选的本地模型对抓取增强同样生效。
  - `build_exe.ps1` 在打包后复制 `.env` 到 exe 旁边；根目录与成品 `settings.json` 预置本地模型配置；AGENTS 交接清单增加「分享前删除 `.env`」。
- **关键决定 / 放弃的方案**：
  - 保留「自动」档而不是让设置永远覆盖 `.env`：老用户与命令行依赖 `.env` 的行为不变；只有显式选了本地 / 在线才以界面为准，避免"改了设置却没生效"。
  - 测试连接只读 `/models`：不消耗 token、不影响缓存与指标；本地模型需要启动时先走 `ensure_started`，失败会给出可读原因。
  - 探活不放进 `ui/`：界面层只调内核 API 的约束不变，HTTP 细节留在 `llm_client`。
  - AI 窗口非模态：打开后还能继续操作主界面；五个入口复用现有窗口，不复制业务逻辑。
  - 不在代码里写死本机路径：`.env` 与 `settings.json` 承载本机配置，代码默认值保持通用；打包时复制 `.env` 属于构建期的本机化。
- **验证**：
  - `tools\check.ps1` 通过：841 个离线测试（新增 7 个：设置三字段往返、非法 profile 回退、显式本地覆盖 `.env`、自动档跟随 `.env`、状态来源、AI 窗口、设置面板 AI 区）；ruff 通过。
  - 源码侧实跑 `probe_llm`：自动拉起 llama.cpp，返回「连接成功：local · qwen4-35b-a3b @ http://127.0.0.1:8080/v1」。
  - 打包版在 `WebCrawler\` 目录内运行：`--cli llm-query "本地模型测试"` 自动启动本地模型、返回 2 个查询并自动停止，退出码 0；`--smoke` 0；exe 18.96 MB。
- **未决 / 下次入口**：
  - AI 窗口的布局只做了 Tk 构造测试与人工打开验证，尚未做像素级截图回归。
  - 本地模型自动启停依赖 `LLM_SERVER_CMD/ARGS`，换机器时要同步 `.env`；分享成品前务必删除 `.env`。
  - 下一步仍按约定：LLM 指标按功能分桶、选择器命中骤降告警、发版收口。

### 2026-12-09 · 全功能回归与缺口补齐（未升版）

- **目标**：把 CLI、界面与本地模型的主路径全部实跑一遍，找出没被测到的缺口并补上。
- **做了什么**：
  - 用本地 HTTP 站点跑了 33 项 CLI 冒烟：version / list / check-config / check / run（all 格式、dry-run、limit、JSON 源、sitemap）/ broken 详情与 retry / search（中英文）/ dedupe / templates（list/show/export/import/add）/ config（export/import）/ accounts / cookies / refresh / tasks（含 --check-system）/ har / probe / llm-query / suggest / api（/health、/sites、/tasks）。
  - 界面侧在 `WEBCRAWLER_TK_TESTS=1` 下跑了 31 个用例（检索、去重、建议、设置、AI 窗口、编辑器、向导、定时任务）。
  - 真实跑了一次 `run --llm-expand`：本地模型把「名言」扩展成 2 个查询，按 limit 抓 2 条并合并统计，服务自动启停。
  - 补测试：新增 `tests/test_llm_probe.py`（连通、模型不在列表、HTTP 500、云端无 Key、未启用五种情况），并补 AI 窗口回调与 `.env` 来源断言。
- **关键决定 / 放弃的方案**：
  - probe 的验证页必须发一次 XHR；静态页本来就不会有 JSON 接口，这属于预期行为，不改成"抓不到也返回 0"。
  - 全功能冒烟脚本放在 `.tmp` 且不提交：它依赖本机浏览器、计划任务与本地模型，不适合进离线测试集；可复用的断言已经抽进 `tests/`。
  - 不新增 CLI 子命令或配置字段；本轮只验证与补测试，避免在发版前扩大改动面。
- **验证**：`tools\check.ps1` 通过（847 个测试，新增 6 个）；ruff 通过；CLI 33 项全部通过（probe 需带 XHR 的页面，已单独验证 exit 0）；界面 31 个用例通过；本地模型 `llm-query` / `suggest` / `--llm-expand` 均实测成功。
- **未决 / 下次入口**：
  - `login` 与 `accounts login` 需要真实浏览器与账号，未在自动回归里执行，仍需人工过一次。
  - MySQL 输出依赖本机数据库，本轮未连库；有 `tests/test_mysql.py` 覆盖 mock 路径。
  - 下一步仍按约定：LLM 指标按功能分桶、选择器命中骤降告警、发版收口。

### 2026-12-09 · B 站许愿式抓取、输出范围与账号入口（未升版）

- **目标**：让「B站 GPT」这类一句话在 exe 里直接跑，并能选「视频信息 / 只要标题与链接」；同时把已有账号登录能力放到更明显的位置。
- **做了什么**：
  - 新增 `bilibili_search_links` 预设：只输出 `title` / `url`，`unique_by` 改为 `url`；网址仍用原始 `bvid` 拼。
  - `parser._apply_templates` 支持引用未进入输出的原始行字段（JSON 源），并补测试。
  - `smart_search` 新增 `scope`：识别「只要标题和链接 / 标题与链接 / 视频信息」等说法并从关键词里剥离；一键切换 B 站预设。
  - 任务卡在 B 站站点旁显示「B站输出」下拉，切换时在完整 / 精简预设之间切换；智能搜索的示例提示更新为「B站 GPT 只要标题和链接」。
  - 任务卡新增「账号」链接，命令面板新增「账号与登录」；账号窗口本身已支持账号密码 / Cookie / 主账号 / 自动登录，这次只补入口。
- **关键决定 / 放弃的方案**：
  - 用两个预设而不是运行时裁剪字段：字段、去重键、输出路径都写在 YAML 里，界面切换只是换站点，CLI 也能直接用。
  - 模板回退只对 JSON 源开放；HTML 模板仍只引用已提取字段，避免隐式依赖。
  - scope 只在 UI 层映射到 B 站预设，不影响其它站点；大模型返回的结果会再用原文补一次 scope。
  - 不下载视频文件：B 站视频流需要额外签名与授权，工具只抓公开的搜索信息与链接。
- **验证**：`tools\check.ps1` 通过（851 个测试，新增 4 个：模板原始字段、scope 解析 ×2、界面切换与许愿）；CLI 实跑 `bilibili_search_links --keyword GPT --limit 5` 输出 `title,url` 两列且 0 失败；界面测试验证下拉切换后站点 key 与字段同步。
- **未决 / 下次入口**：
  - 精简预设不抓播放量 / UP 主；需要这些字段时切回「视频信息」预设。
  - 账号入口依赖站点配置 `login` 选择器才能自动填表；验证码仍需「人工接管」。
  - 下一步仍按约定：LLM 指标按功能分桶、选择器命中骤降告警、发版收口。

### 2026-12-09 · 内置视频下载与可选 yt-dlp 接口（未升版）

- **目标**：让 exe 不只导出标题与链接，还能直接保存视频文件；要求完全内置、别人拿到包就能用，同时尽量覆盖更多站点。
- **做了什么**：
  - 新增 `crawler/video.py`：B 站 BV / 视频页链接先读 `view` 拿分 P，再用公开 WBI 签名算法调 `playurl`，取 `fnval=1` 的渐进式单文件流（360P–720P），多 P 按 `?p=` 选择，文件按 `<标题>_<BV>_<cid>.mp4` 保存。
  - 通用站点：媒体直链直接下载；普通网页抓一次 HTML，从 `<video>` / `<source>` / `og:video` / JSON-LD / 脚本文本里找地址；`.m3u8` 主列表选最高码率，未加密分片按顺序拼成 `.ts`。
  - `Fetcher.download_to` 增加单次 `headers` 与 `progress` 回调，视频下载可以补 Referer 并给界面报字节进度，不改变附件下载原有行为。
  - CLI 新增 `download`：支持 BV 号、链接、`--from` JSONL / CSV / 文本、`--limit`、`--qn`、`--out`、`--max-size-mb`、`--no-scan`、`--overwrite`、`--dry-run`；默认完全内置。
  - GUI 任务卡新增「同时下载视频」勾选（简单模式也可见），抓取结束后按条目的 `video_url` / `video` / `play_url` / `media_url` / `url` / `bvid` 顺序下载到 `<输出前缀>_videos/`，进度与结果写日志和状态栏。
  - 保留可选的 yt-dlp 接口：`--engine ytdlp` 且可配 `--ytdlp EXE`；默认不启用、不探测、不打包，模块用动态导入，避免 PyInstaller 顺手打进去。
  - 视频下载复用抓取时的登录态：CLI `download` 支持 `--storage-state`，B 站自动找 `data/bilibili_*.storage.json`；纯 localStorage / Authorization 鉴权的站点仍需 `render: true`，不自动破解登录。
  - 后续补边界：直接 `.m3u8` 走 HLS 分片；直链返回 HTML 登录页时删除假视频；`b23.tv` 短链跟随后按 BV 号解析；JSON-LD 里的 `https:\/\/` 转义斜杠可识别。
  - 修复：从流水线 / 站点视图点「开始抓取」时，缺关键词会先切回采集页再提示并聚焦输入框；补 1 个界面回归测试。
  - 边界：付费 / 会员 / 充电专属 / DRM / 登录墙不绕；DASH 与加密 HLS 直接给可读错误；下载逐个进行，停止在两条之间生效。
- **关键决定 / 放弃的方案**：
  - 不把 yt-dlp 打进 exe：轮子约 3.2 MB，还会牵进一大串模块；用户要求「包拿到就能用」，所以内置原生解析为主，yt-dlp 只留显式接口。
  - 不用 ffmpeg：本机没有，也不能要求使用者安装；因此 B 站只取渐进式单文件流，接受 360P–720P 的清晰度上限，不做 DASH 合并。
  - 上一轮「不下载视频文件」的决定作废：当时担心签名与授权边界；现在只对公开免费视频走公开的 `playurl`，付费 / 会员 / 风控仍按原边界拒绝，并在 README 与错误消息里写明。
  - 通用网页只取第一个媒体地址，不做多清晰度枚举：减少请求数，也避免把页面里的小广告视频当成主视频；需要更强站点覆盖时用 `--engine ytdlp`。
- **验证**：
  - `tools\check.ps1` 通过：879 个离线测试（视频模块 28 个；后续界面精简有增删）；ruff 通过。
  - 真实下载：`download BV1GJ411x7h7 --qn 16` 保存 10.03 MB / 360P MP4；`download https://www.w3schools.com/html/mov_bbb.mp4` 保存 770 KB；网页扫描 `html5_video.asp` 找到并保存 770 KB。
  - 打包版实跑：`WebCrawler.exe --cli download BV1GJ411x7h7 --qn 16` 保存 10.03 MB；`--cli --version`、`--smoke`、`download --dry-run` 均通过；exe 19 MB。
  - 图形界面 `launcher_gui.py --smoke` 退出码 0。
- **未决 / 下次入口**：
  - B 站高清（1080P 及以上）需要 DASH 合并，当前只能靠可选 yt-dlp + ffmpeg；如果以后允许带 ffmpeg，可再加合并路径。
  - HLS 的字节范围分片、加密分片未支持；遇到时直接报错，不做半成品文件。
  - 通用站点页面扫描依赖静态 HTML；纯 JS 注入的视频源需要 `render: true` 或 yt-dlp。
  - 版本号仍由负责人敲定；本轮未升版。

### 2026-12-09 · 流水线精简为结构视图（未升版）

- **目标**：用户反馈流水线和采集页重复；去掉重复动作与日志抽屉，只保留「看链路、改配置、跳失败」。
- **做了什么**：
  - 移除流水线工具栏的开始 / 停止 / 暂停按钮，以及右侧日志 / 本次 / 活动抽屉；日志统一到「日志」视图。
  - 工具栏保留站点库、复位布局、打开输出，新增「去采集页开始」；有页面失败时出现「失败 N · 查看」，点击切回采集页并展开失败诊断。
  - 删除抽屉相关状态与动画（`_drawer` / `_right_visible` / `_toggle_right_panel` / `_fit_drawer` / `_set_log_compact` 等），面板宽度不再需要 1240px 阈值。
  - `output_var` 改为独立初始化，`_stats_edge` / `page_spark` / `_hero_unit` 等抽屉卡片专属控件改为可选：没有卡片时安全跳过。
  - 关键词输入框与「B站输出」下拉改为紧跟站点下拉框，避免被智能搜索 / 视频下载勾选挤到下面；`tools/capture_ui.py` 去掉已删除的 `--drawer` 参数。
  - 清理抽屉遗留的死代码：删除「本次 / 最近运行 / 登录态」三张卡、`_refresh_*` 空实现、sparkline / composition / hero 高亮等不再有宿主的控件；只保留 `_refresh_pipe_login` 更新站点卡「已登录」标记。
  - 测试：删除抽屉 / 登录卡 / 最近运行卡用例，新增「结构视图 + 失败跳转」与「日志表头保持常规布局」用例。
- **关键决定 / 放弃的方案**：
  - 保留四张阶段卡和实时计数：这是流水线唯一不可替代的价值，能直观看到「站点 → 列表 → 详情 → 落盘」。
  - 不恢复整块抽屉：本次明细在采集页状态卡与趋势图，最近运行在独立窗口，登录态用任务卡「登录」入口；如果以后确实需要集中看，可做一个小浮层而不是把整块抽屉搬回来。
  - 失败跳转不直接打开日志全文，而是切回采集页展开诊断条：诊断条带 URL、原因与「重跑本轮」，比在日志里翻更直接。
- **验证**：`tools\check.ps1` 通过（879 个离线测试）；ruff 通过；`launcher_gui.py --smoke` 退出码 0。
- **未决 / 下次入口**：
  - 抽屉移除后，界面不再集中显示登录态有效期；需要时用任务卡「登录」或 `cookies` 命令查看。
  - 流水线卡片的失败徽标目前是全局「失败 N」，没有按阶段拆分；需要更细的定位时再加列表 / 详情分阶段计数。

### 2026-12-10 · 设置面板补充视频下载选项（未升版）

- **目标**：视频下载已经内置，但清晰度、目录、大小上限、网页扫描与引擎都写死在界面代码里；把它们提到设置面板，用户不用改代码或记命令行参数。
- **做了什么**：
  - `Settings` 新增 `video_qn`（默认 80）/ `video_dir`（空 = `<输出>_videos`）/ `video_scan_pages`（默认开）/ `video_max_size_mb`（0 = 不限）/ `video_engine`（native / ytdlp）/ `video_ytdlp_path`；`to_dict` / `from_dict` 同步，未知引擎回退 `native`，qn 限制 1–127，大小上限 0–10240 MB。
  - 设置面板新增「视频下载」分区：清晰度与引擎下拉、下载目录（带「浏览」）、大小上限、yt-dlp 路径、扫描普通网页勾选，并写清「留空 / 0 表示什么」。
  - 界面下载改为读设置：`_download_run_videos` 把 qn、大小上限（MB → 字节）、扫描开关、引擎与 yt-dlp 路径传给 `VideoDownloader`；新增 `_video_output_dir`，相对目录按程序根目录解析。
  - 任务卡提示从「保存到 `<输出>_videos`」改为「保存到设置里的视频目录」。
- **关键决定 / 放弃的方案**：
  - 默认值保持与旧行为完全一致（80 / 扫描开 / `<输出>_videos` / native），旧 `settings.json` 不需要迁移，也不会因为升级突然改下载位置。
  - 引擎默认仍是内置下载器：yt-dlp 只作为显式可选项，不自动探测、不打包；路径留空时仍按 Python 模块 / 命令行工具查找。
  - 大小上限用 MB 的整数输入，0 或留空都是不限；不在界面做小数点，避免「0.5 MB」这类误填。
  - CLI `download` 参数保持不变：命令行仍以显式参数为准，不读界面设置，避免脚本行为受本机偏好影响。
- **验证**：
  - `tools\check.ps1` 通过：886 个离线测试（新增 7 个：默认值、往返、坏值回退、范围钳制、对话框保存、大小上限解析、界面下载使用设置）；ruff 通过。
  - 设置窗口实拍：新分区排版正常，滚动区与底部保存键不受影响。
- **未决 / 下次入口**：
  - 定时任务与本地 API 触发的抓取还没有「同时下载视频」开关；需要时给任务描述加字段。
  - B 站 1080P 以上仍需 DASH 合并，只能显式走 yt-dlp。
  - 版本号仍由负责人敲定；本轮未升版。

### 2026-12-11 · 抓取编排、离线站点包与分享存档合流

- **目标**：合用一套 `CrawlRunner`，保留多查询和运行参数隔离，接入可离线复现的站点包。
- **实现**：多查询共用请求会话、输出、失败清单和条数上限。取消或出现页面错误时保留已有的快照基线。运行期参数与临时 LLM 抽取字段只作用于本次请求。
- **站点包与存档**：保留模板市场和命令行入口；回放样本时停用模型调用。标准包过滤 `.env` / `.env.*` 并携带名言示例 ZIP 和 `.env.example`，本机全量快照保留私有配置。
- **验证**：compileall、ruff、两条 import-linter 契约与 907 项离线测试。版本号仍为 `1.38.5`。

### 2026-12-11 · 采集诊断与历史首屏对照

- **目标**：给「本轮写入 0 条」补上可追溯原因，保留对仍有条目但已经漏字段的检测。
- **实现**：`Spider` 在去重、详情补字段和 AI 前记录原始列表行。`CrawlRunner` 对照相同站点、选择器、入口、原始查询和运行变量的非空首屏。字段比较需两次各有至少 5 条，填充率从至少 80% 降到至多 40% 时给出提示。
- **数据**：每个输出前缀旁的诊断库最多保留 64 组样本摘要。取消、失败、检测到退化和 dry-run 保留原基线。界面复用选择器检查入口，CLI 摘要展示匹配、写入和重复条数。
- **验证覆盖**：HTML、JSON、空结果、去重后的字段退化、规则与查询隔离、失败和 dry-run、界面检查入口。版本号仍为 `1.38.5`。

### 2026-12-12 · 采集工作台和站点历史

- **布局**：简单模式用两列展示任务和快捷入口。详细模式与运行中使用整行。写入后显示结果入口，失败和选择器异常复用日志诊断数据，首页同步显示。
- **历史**：指标和最近一次界面参数绑定所选站点。趋势在历史缓存中过滤站点后取最后 20 轮，允许单独切到全站，切站取消异步读数并清除旧诊断。
- **试跑**：截图使用临时数据目录和项目素材。缺少素材时停止，不回退到在线站点。简单模式试跑单独传入 3 条上限，跳过用户的网络覆盖。
- **验证**：覆盖跨站切换、控制按钮、诊断跳转、离线素材缺失与试跑上限。检查 1040×820 和 1280×870 窗口。未升版本。
- **后续**：在结果预览里按字段查看缺失样本，再从问题字段进入规则编辑和离线复测。

### 2026-12-12 · 质量中心与单项规则修复

- **取样**：界面通过 CrawlRequest.review_quality 显式开启。只对首次查询的首屏保留 200 行内的统计和每字段最多 3 个缺失、取值摘要。HTML 最多保留 200 万字符于内存。写入侧复用 Pipeline.quality，旧 JSON 和诊断库不增加正文或样本。
- **界面**：首页、结果页与诊断条进入质量中心，按填充率排列，支持选字段查看样本与基线。结果预览增加缺失筛选，沿用原导出语义。小窗口优先显示回放结果和保存按钮。
- **修复**：AI 仅在用户确认后处理标签、类名、目标字段名。允许手动候选。原规则与候选使用同一份 HTML 重新提取，拒绝无改善或破坏旧值的字段替换。单容器零命中时允许单独修复容器。保存时再回放并核对站点版本，只替换 YAML 目标标量，同目录临时校验后原子替换。
- **验证**：离线样本覆盖去重、首屏与输出口径、AI 消息、错误候选、配置并发修改、简单与映射字段、容器修复、过滤和取消。临时站点模拟 8 条全重复、作者全部缺失，模拟模型建议通过回放后确认保存，再次采集填充 8/8。没有调用真实模型。
- **未决**：首屏回放不能证明所有分页都适用，后续可扩展为站点包多页对照。版本仍为 1.38.5。

### 2026-12-12 · 采集助手、处理流程与界面统一

- 新增 collection_plan 和 AssistantDialog。站点限于本机配置，数量和格式由本地规则约束。可选模型只建议站点和关键词，编辑后清空旧方案。通过队列返回样本，销毁对话框时发出停止信号。
- 试跑复用 CrawlRunner 的 dry_run，使用首入口副本、单页或单目标网址上限和最多 3 条限制，禁用缓存、下载与增强。正式执行前回填详细模式，离线示例排除全局网络覆盖。
- 新增 ProcessMap 作为默认流水线视图。处理步骤与实际采集指标分开，保留规则画布布局。站点库、日志、设置共享可键盘操作的选项，卡片映射时提升圆角图层。
- 验证覆盖本地 HTTP 样本、参数隔离、模型输出与站点白名单、Sitemap 上限、日志与站点筛选、方案失效、设置分组和流程切换。检查 780×570 助手、1040×820 与 1280×880 主窗口。未调用线上模型，版本仍为 1.38.5。

### 2026-12-12 · 网址生成规则与启动动效

- 新增 url_plan，在同一份响应上运行列表检测和正式解析，按目标字段命中数与覆盖率挑选规则。首屏仅预览，生成的临时站点在用户确认后进入当前会话。输出前缀按入口及列表规则摘要隔离，避免不同列混写。
- quick_site 复用配置解析。助手与一键抓共用网址站点构造与首屏请求。AI 沿用结构化建议接口，只发送需求文字与标签、受限类名，不采用模型返回的翻页地址、请求配置或输出位置。
- 启动场景使用 Tk 等距投影高度场、轮廓扫描与淡入。运行 tools/capture_startup.py 可重新导出 assets/startup.png，构建时 PyInstaller 直接使用该首帧。此工具复用开发环境截图依赖，不增加运行依赖。
- 离线验证覆盖多列表、字段缺失、单次首屏请求、页数收缩、同源检查、试跑、回填、模拟模型、启动跳过及关闭清理。实际外网和在线模型不在离线测试范围。下一步可考虑多页验证后再保存规则。版本保持 1.38.5。

### 2026-12-12 · 启动图与工作台配色

- 保留 760×412 的首帧和原转场时长。Tk 启动图先计算 49 条切片的平面坐标和高度，再按绝对进度调整投影。地形抬升结束后停止更新轮廓坐标，保留扫线、峰顶定位和斜带反光。开发工具重新导出 PyInstaller 首帧。
- orbital 主题保留配置键，调整为中性石墨和亮黄，统一启动图与顶栏的斜切标记。圆角遮罩覆盖外描边，主按钮复用点击补间绘制扫光。按钮动画按 effects.enabled() 读取应用偏好和系统动效设置。
- 增加 Tk 测试，检查进度越界和回放、画布图元复用、扫光层级与关闭动效。采集链路和外部配置契约不变，版本保持 1.38.5。
- 复跑时发现本地检查未按包发现测试，遗漏 tests/__init__.py 的 Tk 回收逻辑，后续工作线程触发 Tcl_AsyncDelete。将 tools/check.ps1 的发现参数与 CI 对齐，界面测试结束时先取消本窗口的延时任务。

### 2026-12-13 · 工作台实时采集现场

- LiveFlow 用 Tk 绘制四组轴测图元，按主线程队列批次显示有限时长的脉冲，最多同时保留八批。隐藏或暂停时取消定时器。复用 QualityTracker，只累计写入行的字段填充数，不缓存额外的行或网址。
- RunEvents 新增可选 on_precheck_duplicate，向 GUI 传递提前跳过的重复事件。合并同一轮询内页面快照后的增量，修正写入和去重计数。实时读数跳过两层数字补间。最终计数以 Stats 为准。
- 离线验证包含七页本地 HTTP，35 条候选中写入 29 条，去重 6 条。按列核对 JSONL 非空数量。测试还覆盖串行和并发预检查、暂停与切站、动效取消和字段滚动。版本保持 1.38.5，配置和文件格式不变。

### 2026-12-13 · Windows 深色磨砂工作台

- 在明暗底图上试验了色键透明与系统磨砂。色键会透出后方文字，留白也会穿透点击。改用 Windows 原生 Acrylic 和深色遮罩，保持主窗口完整的点击区域，不截屏、不轮询桌面。采集现场在磨砂模式下改用深底亮字。
- 在主窗口映射和设置变更时应用材质。设置增加 frosted，默认开启。Ctrl+Shift+T 即时切换。系统接口不可用时保持实色，无新增依赖。采集配置、输出格式和版本号保持不变。
- 测试覆盖设置往返、材质切换、前景不透明度、计数保持和接口不可用的回退。另用两个受控底图和七页本机样本检查明暗背景、按钮命中与采集读数。

### 2026-12-13 · 主窗首帧与启动耗时

- 旧版默认启动时，窗口从约 1.1 秒起就已创建，到约 2.2 秒才完全不透明。测试只读取测试进程的窗口状态，未稳定复现用户报告的持续空白。
- 移除主窗口 alpha 过渡，映射后再设置 Acrylic 并通知系统重绘边框和所有子控件。简洁模式跳过第二段启动动画，丰富模式在已显示的窗口上播放 360 毫秒，设有独立的超时退出回调。
- 新增首帧和动效失败测试。验证方式包括解压后的 EXE、最大化与上次窗口位置、实色和磨砂、普通与丰富模式。版本与采集契约保持不变。

### 2026-12-13 · 工作台黑屏兼容处理

- 用户提供的显示器照片表明，系统截图界面出现前后可见内容不同。像素取样成功不足以判断显示器上实际显示正常。未确定具体驱动或合成器原因。
- 移除工作台原生 Acrylic 调用和映射回调。保留 frosted 偏好键，改在 Tk 的普通不透明画布上绘制深色雾面，原有实色选项和快捷键继续可用。
- 回归覆盖旧配置、窗口重显、画布图元数量、切换材质后读数保持。打包验证检查普通窗口和最大化窗口状态，不调用截图工具。实际显示器效果仍需用户确认。

### 2026-12-13 · 大屏采集现场与标题带

- 默认标题带与标签共用底色，移除椭圆光晕。渐变仅在流程图内绘制。保留普通不透明 Tk 窗口与星轨模式。
- LiveFlow 可用区域达到 940 × 390 时改为上下排列。读数跟随投影尺寸，明细区不触发节点点击。紧凑模式仍使用右侧栏。切换尺寸保留当前字段、选中节点与统计。
- 覆盖大屏和紧凑布局、滚动及点击边界。星轨测试改为检查五条空心轨道和卫星，默认点阵标题带检查无椭圆。

### 2026-12-14 · 可离线演示的本地检索与安全导出

- 目标：从主窗直接查已有数据，首用无文件时也能演示。保留原 CLI 和原 EXE，不启用网络、账号或付费 AI，不调整项目版本。
- 修改：检索工作台分为来源、查询、命中列表、单条详情。内置虚构模具资料、选择与复制、高亮、可中断索引、当前页新 CSV 导出。只预选当前站点最近的结果，不遍历其他用户文件。
- 内核：CSV / TSV / JSONL 流式读取，列表标签可命中；JSON 数组仍整体解析。索引格式 2 按完整文件名隔离，独立临时库完成后才替换，拒绝覆盖源文件和其他文件。核对主窗与预览销毁事件，回收未到期回调。
- 基线：19 项原检索和真实 Tk 测试通过。新增检索工作台 16 项及预览清理 1 项。主制作 81 项通过，独立复验 92 项无跳过（集合重合，不相加）；2 项导入契约通过，205 个源码/测试/入口文件编译通过。未运行全库测试或任何实站采集。
- 复验：Windows PowerShell 中设 $env:WEBCRAWLER_TK_TESTS="1"，运行 .\.venv\Scripts\python.exe -B -m unittest tests.test_search tests.test_search_dialog tests.test_search_workspace tests.test_preview tests.test_launcher tests.test_architecture tests.test_offline_demo 。另测主窗标题栏和字体，检视 1080×676、760×480 两种工作台截图。示例依次命中 5 / 2 / 1 条。
- 交付：旧打包脚本会先清目标目录，未原地执行。单文件预验因临时目录解压失败弃用；未更改系统标签或权限。用现有 PyInstaller 在空目录以 --onedir 构建 launcher_gui.py，使用提交版配置、示例和素材，不带用户 data / .env / settings。程序位于 WebCrawler/Search/WebCrawler-Search.exe，依赖同级 _internal，使用独立配置。
- 验收：相同程序副本 --smoke 返回 0，JSONL 对标签命中 / 索引复用 / 空结果为 1 / 1 / 0；最终路径 CSV 普通 / 筛选 / 空结果为 2 / 1 / 0。两组原数据校验值都没变，未推送或发布。旧用户配置与外站行为未纳入打包测试。

### 2026-12-14 · 采集桌面与本地检索可读性

- 基准：保留石墨黄风格、采集流程图和快捷键。实测 1040×820、应用 160% 下主标题与侧栏被截、空指标挤掉现场，760×480 检索仅 2 行完整可读。没有运行旧 EXE 或载入用户配置。
- 修改：分开按站点和智能搜索，收起空闲遥测及空指标。矮窗历史/本轮读数收成一行，完成后优先保留标题、质量与状态。任务按钮优先于预算摘要，流程标签随行高分配。检索按相关性排，去掉易误读的百分数；按窗口折叠次要列，显示来源、标题、正文及标签。
- 验证：独立进程实拍 100% / 160% 主窗、检索、空态和窄窗，760×480 大字可完整显示 5 条示例。发现并修复单像素回流及快速关窗按钮动画残留。两档均用本机示例实际写入 3 条、0 失败，检索「专注」命中 1 条。未访问真实站点、外部 AI 或用户配置。
- 检查：针对性离线测试主制作 91 项、独立复核 104 项（重合不相加），205 个文件内存编译、2 个导入契约通过。复现：沿用上条离线命令，追加 tests.test_app_settings.OverviewPipelineLayoutTest 中 overview / live_flow / monitor 对应局部用例。未运行全库或 Ruff。
- 交付：独立目录 WebCrawler/Studio/WebCrawler-Studio.exe，构建沿用 --onedir 与提交版公共素材；不原地运行会清旧包的脚本。相同副本 --smoke 与 JSONL 命中/复用/空结果为 1/1/0，实际路径 CSV 为 2/1/0，原文件哈希未变。旧包及 Search 包不变。

### 2026-12-14 · 寻据数据与新闻

- 避免继续给空闲监控堆控件；默认首页从可溯源内容开始，数据联动图表 / 表格，新闻按日时排序。旧采集、AI 和本地检索保留，F5 在新页不启动旧采集。
- crawler/discovery.py 负责本地文件、官方格式、按时间排序、去重与导出，crawler/ui/discovery.py 负责桌面交互。世行 WDI 引用、香港公报授权及本地格式见 README。仅「采集」请求固定源，故障保留原结果。
- 106 项定向离线验收，独立 119 项通过（有重叠不相加）。内存编译 208 个 Python 文件、导入契约 2/2。对照真实世行文件格式回放 66 条，2010–2025 快照逐值一致。实拍 1220×830 @100%、1040×820 和 960×640 @160%，已修纵轴刻度、手动点列、跨日时间与内联标签影响搜索。
- WebCrawler/Discover/WebCrawler-Discover.exe 目录版 SHA256 471d8bbeb804a0e0af95b5a0b8c505418360aa782970a70c95fb209f2ae008fb；隔离副本和最终路径 --smoke 均退出 0，JSONL 1/1/0、CSV 2/1/0，输入 SHA 不变。旧三版未动，未跑 Ruff、全量测试或用户电脑真实公网采集。
- 复现：设置 WEBCRAWLER_TK_TESTS=1 后在既有虚拟环境运行 python -B -m unittest tests.test_discovery tests.test_search_workspace。使用 --onedir 独立路径与已提交公共资源，勿在包含其他版本的现有 WebCrawler/ 上运行旧清理脚本。

### 2026-12-14 · 寻据一体化资料浏览器

- 单入口 WebCrawler/Browser/WebCrawler-Browser.exe；保留同级 _internal 与 LICENSE。整包 43,689,684 字节（41.67 MiB），对照 Discover 原始包仅增加 31,048 字节。复用 Python/Tk、SQLite、TLS、lxml 和原 LlmClient，不捆绑浏览器内核、本地模型、旧版或用户数据。SHA256 80908a387f80c1c9a85162a4d8da2593efd8c61db891ad60ee02e5e10336974f。
- crawler/ui/browser.py 整合会话标签、搜索栏、最近资料与官方白名单；crawler/ui/discovery.py 的 960×640 @160% 视图恢复曲线；同名资料按内容区分。Ctrl+Shift+A 进入单条助手，crawler/desk_ai.py 与 crawler/ui/record_ai.py 限制模式、数据范围、目的确认与错误展示。
- 验证：212 个 Python 文件内存编译、115 项定向离线测试、2 个导入契约通过。实拍 1220×830 @100%、960×640 @160%，真实 Tk 切换、曲线、RSS 筛选另存和回到采集。独立的回环模拟服务验证真实 HTTP 发送；外部 API 只用模拟响应，不调用付费服务。未跑全量测试、Ruff 或真实用户采集。
- launcher_gui.py 区分新旧窗口。成品路径追加 --smoke 只用内存示例自检跨页筛选与还原、AI 关闭、检索与采集返回。副本与最终入口自检均退出 0，--cli search 验证 JSONL 1/1/0 和 CSV 2/1/0，源文件摘要不变。具体操作和限制见 README。
- 构建使用已安装 PyInstaller --onedir --console --hide-console hide-early --optimize 1；只复制 crawler 下 Python 模块、入口与版本文件，使用 git HEAD 已提交的公共配置、示例和资源，在独立的干净目录打包，不运行会清空原有目录的旧脚本。

### 2026-12-14 · 金湾日落与主程序配色

- 推荐入口 WebCrawler/Sunset/WebCrawler-Sunset.exe；整个交付目录 43,699,400 字节，较 Browser 增加 9,716 字节。EXE SHA-256 67cb550a5b0942704aa99bda44c38d4fd5e47e5d0e2aa5d28659632e36eb764a。旧主程序和四个前版保留，哈希不变。
- 以旧主程序 orbital 的 #D9F24B 作为唯一强操作色，选中和提示用琥珀与暮梅。新页签和可取消的关闭键由 Tk 绘制；标题栏仅给当前窗口设置 DWM 属性，不改系统或模拟窗口按钮。矢量暮景在尺寸变化时重绘，未打包参考图、截图或浏览器引擎。
- 复验：启动器 --smoke 和正式目录 CSV（2/1/0）、隔离目录 JSONL（1/1/0）均过。小窗 960×640、应用缩放 160% 和普通 1220×830、100% 实拍；5 页签、图上选年、新闻筛选和导出、AI 窗口、通用采集返回无回调错误。独立定向离线回归 130 项通过；未验证真实外站、付费模型或所有 Windows 主题。
- 复现：沿用上一条独立 --onedir 流程，名称 WebCrawler-Sunset；设置 WEBCRAWLER_TK_TESTS=1 后运行 python -B -m unittest tests.test_discovery。新增关闭、窗口标题与普通/悬停文字对比度断言。

### 2026-12-14 · 研究夹与完整指标对比

- 入口 WebCrawler/Research/WebCrawler-Research.exe，43,739,764 字节（41.713 MiB），较 Sunset 增加 40,364 字节。EXE SHA-256 be7e21cabe354e5482f6fca83c664bdf11f9b09c5b696df889e07187fdf698d1。沿用隔离的 PyInstaller 目录打包策略。
- 仅手动保存时创建 ResearchData/journal.sqlite3。分开摘录与不可变基线，检查库类型和版本，事务去重，演示与正式来源不混淆。提供简报、混合 CSV 与单独的逐期对比文件。Ctrl+D 在 Tk Entry 层先行截获，防止误删光标后的字符。
- 复验：WEBCRAWLER_TK_TESTS=1 后运行 python -B -m unittest tests.test_research tests.test_discovery；定向独立回归 143 项通过。真实收录、关闭重开、保留备注、关键词 + 近 5 期下保存 7 个完整观测期、对版 8 期、示例不落盘、拒绝覆写、损坏文件与负基线均已验证。100% / 160% 真窗口及 838×532 最小对比窗实拍；独立包 --smoke 与临时 CSV、JSONL 检索通过。未读取真实研究夹、未请求外部 AI 或采集外站。

### 2026-12-14 · 金湾工坊工业主题

- 入口 WebCrawler/Forge/WebCrawler-Forge.exe；整包 43,744,066 字节（41.718 MiB），较 Research 版增加 4,302 字节。EXE SHA-256 6569cf95b26904994628fba35941210db5f09c073b79639c3e1a7de17ab0adcf。
- 本轮只改界面、窗口标识和标题断言，不修改数据、简报与 AI 的实现。原创 Tk 网格、折角分区、刻度和日落，无游戏图标或额外字体依赖。各版本的研究库仍分开使用；README 已写明如何备份和沿用旧资料。
- 实测 100%/160% 双尺寸截图、首页键鼠、5 标签、数据新闻、AI 窗口、研究夹重开、完整基线 7 期→新版对照 8 期、统计筛选与带来源导出、旧采集往返。旧包生成的临时模拟库可正常打开，两版简报和对比输出字节相同。主制作定向回归 130/130；最终入口 --smoke 0、离线 JSONL 1/1/0 和 CSV 2/1/0，未调用外站或付费 AI。

### 2026-12-14 · 金湾工坊 · 雾面

- 本机 WebCrawler/Glass/WebCrawler-Glass.exe；43,751,052 字节（41.724 MiB），比工业版增加 6,986 字节，SHA-256 4937edbeb92a0d23eadf7ad83c10ddf7a6e07c39f6d59ef192f4d5c233175640。
- 保留 Forge 回退。不做系统玻璃、不读桌面像素。内置程序化日落按共享斜投影混合；Tk 只在程序内合成。色带字节切片替代逐层多边形，重用同一视口的网格，隐藏首页释放旧画布和回调。仅改高度会单独更新子控件坐标，空闲不循环重绘。
- 验证：定向测试 132/132，含色板投影、对比与标签释放；100% / 160% 同样例实拍、网格相位、主窗原生按钮、数据 / 新闻 / 研究夹与简报、原采集往返。正式 --smoke 0，离线 JSONL 1/1/0 和 CSV 2/1/0。未访问外部站点或付费模型，未上传用户文档。

### 2026-12-14 · 清理发布入口

- 本机发布目录唯一程序为 WebCrawler/Glass/WebCrawler-Glass.exe。00 启动寻据（最新版）.lnk 直接指向该 EXE，起始目录 Glass，无参数。标题末尾识别「金湾工坊 · 雾面」，Ctrl+0 返回资料浏览器。
- 用户确定只留新版本。旧 WebCrawler.exe 与 Search、Studio、Discover、Browser、Sunset、Research、Forge 七个旧程序目录（325,710,934 B），另加 Studio QA 副本（43,614,156 B），共 369,325,090 B 已送 Windows 回收站，逐项通过原路径、文件数、体积及程序 SHA 检查。不代表实际释放同等磁盘空间。
- 原有数据、凭据、主配置、设置、源码与最新完整包不变。三份站点配置均等同于 Glass 内置默认值，与 Search 使用说明另有独立备份。勿清理 .tmp/cleanup-20261214，此处保存本次记录和留存文件；恢复旧版时只应按需恢复具体项，不要覆盖当前 Glass。
- 清理前校验无旧程序占用，各版 1,022 文件的独立运行库与新包匹配，其中标准库 ZIP 按内部 155 个文件逐一比对。旧打包脚本会清空整个 WebCrawler，禁止对当前发布区原地执行。

### 2026-12-14 · 黑白分析工位（开发预览，未切正式）

- 本轮先压缩为单一搜索与两组示例，再按反馈放弃门户式首页。当前试验模块 crawler/ui/station.py 用灰阶读数、选中反白、纵向工位和底部功能键。数据以公历时间排列，曲线与期差柱共用横轴，期差取同一完整序列的上期；新闻仅在同日且空间允许时显示发布时间轴，点击时间点可选择摘要。取设备视觉语言，不嵌入影视画面、标志或第三方图标。
- 隔离预览：在仓库根运行 .\.venv\Scripts\python.exe -B tools\preview_station.py；加 --smoke 用独立临时目录验收。预览资料放在 .tmp/terminal-20261214/preview-data，不读取或合并正式库；请勿在预览中存唯一原件。F1 数据、F2 新闻，Ctrl+L 筛本页、Esc 清空，点击「资料浏览器」退出工位继续用旧交互。研究夹、AI、本地检索与通用采集保留原有界面。
- 验证：预览入口 --smoke 返回 0。1220×830 / 100% 与 960×640 / 160% 用隔离 Tk 真窗口复核选期、筛选、收录、CSV 回读、焦点、切换和返回；当日新闻点 14:20 切到相应摘要。定向 136/136 项通过，218 份 Python 编译、2/2 依赖约束通过。无真实外站或付费模型测试。
- 当前源码与本机正式包不是同一外观。公开发布目录仍只留 Glass 的 WebCrawler-Glass.exe（SHA-256 4937edbeb92a0d23eadf7ad83c10ddf7a6e07c39f6d59ef192f4d5c233175640），快捷方式、配置、运行库和正式资料不变；先等视觉确认。内部候选仅供开发，不应拿来替换启动入口。

### 2026-12-14 · 相位盘 / 动态工位（仅独立预览，未切正式）

- 使用方式：在项目根执行 .\.venv\Scripts\pythonw.exe -B .\tools\preview_station.py。--still 直达静态页，--plain 回到上一轮黑白工位，--smoke 使用独立临时目录自检。预览的研究夹、配置及动效标记仍在 .tmp/terminal-20261214/preview-data，请勿保存唯一原件；不迁移正式库，不替换正式 EXE 或快捷方式。
- 设计：不引用片头、影视图标、音频或外部素材。参考电影设备的明暗层级、Territory Studio 的 HAB 显示器分工与 NASA DSN Now 的触点联动，保留黑白结构，冰青外轨只标记交互。首启约 1 秒，真实记录逐段呈现，外轨扫迹没有百分比或连接假读数；Esc 跳过，右上可重播或关闭。尊重系统客户端动画偏好（Windows SPI_GETCLIENTAREAANIMATION，只读），次开不强制重播。退回原浏览器或采集页时停止定时器。
- 实现：crawler/ui/phase.py 中 PhaseStation 复用原工位、浏览器与同一条所选记录。数据沿开环按记录顺序定位，实际间隔仅下方的公历折线表达；新闻仅对同一日、时间齐全且不重复的记录启用北京时间盘，否则按序。鼠标点／拖、键盘 ← →、明细、趋势或时间按钮共同选择；密集资料可逐条键盘微调。F1／F2 切换数据和新闻，Ctrl+L 筛本页。研究夹、本地检索、采集、AI 沿用原有辅助页。未调整网络策略，不主动采集或调用外部模型。
- 验证：100% 1220×830、160% 960×640 隔离实窗首轮 1.00/1.05 秒；16 个年度触点（最窄中心距 48 px）、2015 与 2020、新闻 14:20、365 行本地样本均联动。重开、关闭动效、减少动态、Esc、首键、视图离开、资料夹双源收录、检索 5 条、AI 关闭、采集往返均通过。修正窄屏端点与下缘折线相交、扫迹越过数值、新闻换行。真实程序窗口 GIF 6.35 秒 38 帧，内容为重播接入、点击和拖动并切换到新闻示例；路径 .tmp/phase-20261214/r1-寻据_相位盘_交互实录.gif。
- 定向离线 142/142（含 tests/test_phase.py 六项），内存编译 220 个 Python 文件，依赖边界 2/2，独立 --smoke 退出 0；非所有网络/付费功能的在线验证。WebCrawler/Glass/WebCrawler-Glass.exe SHA256 仍为 4937edbeb92a0d23eadf7ad83c10ddf7a6e07c39f6d59ef192f4d5c233175640。

### 2026-12-14 · 赤线相位盘 / 60 Hz 启动（仅独立预览）

- 入口：双击 tools\preview_red.cmd；命令 .\.venv\Scripts\pythonw.exe -B .\tools\preview_station.py --replay。默认脚本首开红版播放一次，预览入口重播；沿用旧的 dial.still 偏好、Windows 动画设置和 --still，新增独立 dial.red.seen，保留原 dial.seen。右上关闭/重播，Esc 可跳，首个按键或点击照常生效。所有资料仍在 .tmp/terminal-20261214/preview-data，不是正式库。
- 设计：炭黑、白字、辰砂红指针和按钮，浅珊瑚小字、酒红选中行，另有字重与边线提示。第一帧即完整显示真实记录；双弧对位 → 变速扫针 → 归入当前记录，同步收起记录下划线。窄窗限制扫针内缘，新闻摘要只配置一次合适字号；销毁后不再调用已释放的 Canvas。
- 工程：取代每 22 ms 重画整窗（旧实测约 45 fps），以 perf_counter 绝对时钟定 60 Hz 槽，迟到跳过旧槽，不补帧。只重绘局部运动层，静止后取消计时器；不加引擎、视频或联网请求。预览双击脚本的 --smoke 从其他目录运行退出 0。WEBCRAWLER_TK_TESTS=1 开启后 15 组定向离线 172/172、220 份内存编译、2 项依赖边界均通过。未在受限环境运行 Ruff，未访问真实外部 AI 或用户凭据。
- Windows 测量：1220×830、960×640（Tk 缩放模拟 160%，程序内文字比例封顶 1.24）各首开 1 轮和重播 2 轮。最终 phase.py 298c1299，每轮 1.1s 共 67 个不同自有窗口画面、66 个间隔，绘制提交均值 59.955–60.022 fps。窗口像素采样 P95 17.57–18.24 ms，396 个间隔中窄窗冷启 1 次慢采样 60.23 ms。不是物理上屏锁帧保证。独立复核确认 2015、14:20、跳过/首击、开关、系统减少动态及销毁；初切新闻有首排延迟，录制中最长约 0.19s，切页不承诺 60 fps。
- 证据：.tmp/redline-20261214/ 下 wide4、narrow4 截图，wide-sample、narrow-sample 时序，take2/Xunju_Redline_60.mp4（1220×830，4.5 s，H.264、60 fps、静音、600400 B，SHA256 ce71ad8ca4801f928f83e04bd1c87cacc500a4eb065f43f22cfa450e1f53ad70）。仅采自有离线窗口，按抓取时间映射 60 Hz 视频格；静止段保留原画面，不插值。首启抓到 67 个不同画面，视频取整后前 67 帧中有 66 个不同画面。270/270 帧回读、时间戳、原画对照通过，最低亮度 PSNR 50.69 dB。正式 WebCrawler/Glass/WebCrawler-Glass.exe SHA256 仍为 4937edbeb92a0d23eadf7ad83c10ddf7a6e07c39f6d59ef192f4d5c233175640，未更换快捷方式或发布。

### 2026-12-14 · 赤线相位盘 / 快进慢提示（取代上版自动片头，仅独立预览）

- 入口仍是双击 tools\preview_red.cmd，直接准备资料。取消默认重播、首开标记和展示下限，不改旧偏好；仅开发者显式传入 --replay 才演示刻度。实际准备过程在阶段切换时若已超过 160 ms，才显示当前工作；进入浏览器立即撤下，不补时、不报假百分比。--still、Windows 减少动态和底部动效开关均受尊重。
- 实际导入或采集超过 160 ms，显示“正在读取 / 显示上一份结果”，只让小标记活动；可点“停止等待”或 Esc，停止等待不表示撤回已发出的请求。快任务不闪，完成、取消、换任务和关闭均清理回调；迟到结果不会覆盖新任务。
- 首屏去掉重播控件，搜索框加宽 87 px，右上改为来源与当前条数。下方分三组，只突出“收录所选”，键盘焦点保留白框。1220×830 与 960×640（Tk 模拟 160%）可见记录分别 11→12、7→8。宽窄数据、新闻、筛选、等待、结束与 Tab 焦点截图均复核；独立预览未替换 Glass。
- 首次切新闻的延迟主要来自中文字体回退和隐藏页排版。Windows 优先使用实测可用的微软雅黑 UI；预览期间收起后台正文，切回恢复；空闲时分批准备首条新闻字形，交互优先。1220×830 同机离线，首屏就绪约半秒后点新闻至 Tk 两次空闲，原 245.8 ms，单换字体 96.6 ms，最终两次 30.5 / 29.0 ms；再切 15.4 / 15.6 ms。首次仍观察到约 96 ms 后续事件空档，提前点击可能来不及预热，不代表硬件上屏或全程 60 fps。
- 验证：从其他目录调用 tools\preview_red.cmd --smoke 返回 0；176 项离线测试通过，230 个 Python 文件内存编译通过。受控慢任务约 161 ms 提示，78 次活动标记回调跨 1274.75 ms（约 60.4 Hz，仅应用回调），关闭动效为 0；快任务无标记，取消、重试及返回浏览器通过。测试未访问外部 API 或用户资料。证据位于 .tmp/buffer-20261214/ 的 wide3、narrow3、verify2、verifystill2 和 finalfast*.json。正式 WebCrawler\Glass\WebCrawler-Glass.exe SHA-256 仍为 4937edbe…3175640。

### 2026-12-14 · 寻据资料浏览器 / 01 · 浏览路径与双尺寸实窗基线

- 仅工具预览：tools\preview_red.cmd 默认进入浏览器，不播放演示片头。保留 BrowserShell 的资料、收录、研究夹、AI、采集与 DiscoveryDesk，用单页相位盘读记录。程序不改动正式 Glass。历史和地址草稿留在本次会话；检索只用示例及本次载入资料，未实现网页内核、通用网页抓取或全网检索。
- 固定两入口（世界银行数据 / 校园快讯示例）。本机输入“工业设计”→2 条→08:00→后退仍选第 2 条→前进→新标签输入 2015→切回仍在 08:00。混合检索“202”得 12 条，Ctrl+单击开后台页，支持 5 签、关闭恢复与分支历史。完整 HTTP(S) 地址只经主动提交交给系统浏览器，协议、主机及账户信息做基本筛选，不做 DNS 判定；资料原文仍只允许原有官方地址。外链调用全程用替身，不曾实开外站。
- 从工程外目录调用启动脚本 --smoke 成功。两个实际 Tk 客户区 1220×830 与 960×640（Tk 模拟 160%）各 17 张，操作链无回调异常；独立复核 10,000 次历史分支与 96 组分页。修复鼠标按下分页将负索引写入历史、尾页错位和 PgDn 只滚一行。证据 .tmp/navigator-20261214/{wide1,narrow1}/report.json。
- 基线仍可见：两条长输入栏视觉打架，窄窗同比数值被省略、5 标签标题过短，结果页来源统计容易误解。下一轮据实拍再调层次、结果筛选与键盘路径。

### 2026-12-14 · 寻据资料浏览器 / 02 · 阅读层级与检索设计

- 地址栏首屏获取输入焦点，内容页改成「来源、记录数、短 Ctrl+F 筛选」；原竖栏不再重复展示主页、研究夹与 AI。标签随窗口伸缩，窄窗五签优先保留年份和检索词。
- 搜索页按全部、数据、新闻展示实际命中数，支持左右键切换，分开展示日期、数值与摘要。多指标表格原来点「销量 2023」会跳到产量 40，修正后进入销量 61；首页也传入卡片对应记录。
- 1220×830 / 960×640（Tk 160% 模拟）各 17 张实窗回放。两档新闻阅读区各增宽 58 / 50 px，窄窗完整显示「较 2014 +800万」，首帧焦点描边 #FF514D。离线 Tk 与动效回归 29 项通过；独立复核 256 组分类与翻页组合通过。还在复核文件导入和无间隔键盘操作，不是正式发行包。

### 2026-12-14 · 寻据资料浏览器 / 03 · 先验证再导航，关闭后释放资源

- 复现三项导入回归：从首页打开 CSV 插入了未访问的示例页，后退丢失“201／近 10 期／2016”，不存在的文件也会改变历史。改为后台核验后再提交导航；失败、Esc、切到别页或关闭标签会保留原页面或丢弃迟到结果。切到另一个标签时仍可在后台读完，不抢焦点。“导入文件”和 Ctrl+O 同一入口，跨数据与新闻可用。
- 修复销毁窗口未解绑 StringVar 观察者。真实 Windows Tk 隔离往返数据、新闻各 6 次，关闭后弱引用仍存活的旧页面 12→0，查询回调 12→0，Tk 变量 26→0，字体对象 124→初始 17。这里统计对象数，不是进程内存 MB。
- 3 个失败用例修复后均通过。慢读、关闭、返回、切标签、恢复示例、页内导入及资源回收等共 36 项离线测试通过，独立复核 56 组文件读取组合。仅调整源码中界面与观察者生命周期，未覆盖发行文件、正式配置或用户数据。

### 2026-12-14 · 寻据资料浏览器 / 04 · 结果页按真实命中打开

- 用户复制“1,379,860,000 人”回搜原来无结果；补齐中英文千位分隔和未分组值检索，本页筛选与全局检索一致。
- 修正按左键切新闻立刻按 Enter 却打开数据、翻页后立即确认无响应的问题。确认时直接使用当前类别的目标，不依赖下次重绘。日期列加宽到能完整容纳高缩放的 YYYY-MM-DD；标题从命中附近截取，新闻来源具名显示。地址栏误输入提示可撤销，不吞掉其他操作反馈。
- 旧版三组失败回归已分别在 Windows 隔离窗口复现；修复后导航、相位盘、数据和新闻离线套件 68 项通过。长新闻的阅读位置另做专测。

### 2026-12-14 · 寻据资料浏览器 / 05 · 按锚点恢复长文，辨清读数与来源

- 相同长文滚到 45% 后返回再前进，旧版页内位置漂到宽 5.03%／窄 1.00%。改存首个可见字符和行内像素偏移，校准 Tk 延迟换行，按需显示滚动条；窄窗超长标题降级字号。同一条长文前进后，两个窗口的完整客户区像素逐一相等，刷新与恢复关闭标签也保留阅读位置。
- 未知来源不能自行获得世界银行许可标识。自填“世界银行 WDI”的 CSV 只标本地文件，不再显示 SP.POP.TOTL 或 CC BY 4.0；随附快照保留原署名与许可。修复两字单位、带小数增量截断；同分钟多条新闻按序号区分。“复制来源”只含来源和引用信息，“复制记录”另含摘要。
- 两档各 12 张隔离实窗核验，来源、阅读恢复与快捷键定向测试通过。独立视觉复核含 1,323 组首页／检索宽高组合与 560 组读数排版；这些是合成布局用例，不代表每组都在实际显示器上截图。

### 2026-12-14 · 寻据资料浏览器 / 06 · 保留标签控件，分清同日多指标

- 标签保留原按钮，不再随表内选期全部销毁重建；按实际宽度保留指标和时间，同一表的“产量 2024”和“销量 2024”在五签窄窗下仍可辨。地址栏多指标使用“指标 日期”，单指标仍可按日期检索。文件尚在后台读取时切回通用采集，隐藏页面取消接收，不能改标题、抢焦点或新增历史。
- 同机 Windows、五签、选择 60 次，入口为选中记录到 Tk 事件队列完成。标签/关闭控件总数 600→10，单次中位数 23.63→10.88 ms、P95 25.18→11.64 ms。含控件处理与 Tk 回绘，不是显示器实际刷新率。导航、相位盘和解析离线回归 73 项通过。

### 2026-12-14 · 寻据资料浏览器 / 07 · 继续阅读与浏览器快捷键

- 首页只在用户真的读过资料后显示“继续阅读”，最多三条。已打开就切回，不复制标签；当前历史内的阅读位置直接恢复，关闭后可从会话中的阅读节点回到原记录。资料沿用原快照，读取列表本身仅保留弱引用，不把历史写到磁盘。
- 顶栏 ? 与非输入区的问号键展示当前浏览器自己的快捷键，不再错用旧采集页帮助。Esc 回到原控件，不占额外标签，不吃网址中的 ?。全局检索与“搜索已采集”入口分开。
- 开发入口三档实窗（960×640 模拟 160%、1220×830、1920×1080）各 11 张回放。帮助、草稿、读取过一至三条、关闭后恢复和五签均通过；导航套件 34 项通过。

### 2026-12-14 · 寻据资料浏览器 / 08 · 大表与隐藏控件

- 用隔离 5,000 条日表实测发现：相位盘绘制之外还创建了一套不可见的旧阅读器。将资料模型与表格显示分开，旧版保留完整控件，浏览预览只建指标选择和选中信号。搜索结果的数值和单位另列右对齐，分页头预留序号宽度，大屏增高趋势图。
- 同样的 5,000 条样例，导入时 Tk 心跳最大空档 960×640 为 421.4→126.7ms、1920×1080 为 271.0→106.2ms；这是单轮主线程观察，不是文件总耗时或显示帧率。另测采集页切换丢弃迟到的导入回复。导航、相位盘与资料解析 76 项离线测试通过。

### 2026-12-14 · 寻据资料浏览器 / 09 · 同文多标签与迟到的本地导入

- “继续阅读”按实际浏览节点恢复。两签同一篇新闻在 11% 与 67% 处，最近的标签打开或已关闭，都能回 67%。后台导入完成时不抹掉后来输入的草稿、选区、插入位置；按 Esc 仍回到刚读入的真实记录。动效偏好在同一会话共享。
- 5,000 行实窗中同一列大数先统一去分组符，再调整字号，超限明确标为近似。密集新闻改用等距序号：7 分钟内 7 条新闻从 4/7→7/7 可点，跨午夜同理。三套测试 80 项通过；独立复核另测 96 组迟到回复与焦点。

### 2026-12-14 · 寻据资料浏览器 / 10 · 密集曲线也能读准一条记录

- 5,000 个点挤在数百个像素时，不再画成实心白色细栅栏。趋势按等宽日历时间分段，均值线与范围带明确标注，原始的 5,000 个命中坐标和当前红点仍在，源数据与导出不变。图形仅随尺寸或筛选改变重算。
- 同一测试数据，切换第 1、2450 条记录的两次 Tk paint 实测小窗约 15.7 / 13.7 → 7.9 / 6.8ms（不含最终上屏）。同一记录的表盘、右栏序号和页码范围统一，所选号优先于稀疏刻度。尾页不回填重复记录，正反翻页均实测。三套测试累计 83 项通过。

### 2026-12-14 · 寻据资料浏览器 / 11 · 宽屏阅读和复用的功能回归

- 同一天的短讯现在可在有余量时直接点其他标题切换，长文不挤占阅读空间。阅读器专用滚动条提高明暗对比。首版复查后，中宽窗让出重复的时间轴给标题，全屏同时保留两者；全屏能放下所有数据时回到第一行，不再留半屏空白。
- 旧 BrowserShell、多指标与独立 DiscoveryDesk 保持完整控件，预览不再短暂映射不可见表格。实际临时文件验证只导出筛选行、重复文件拒绝覆盖、收录去重。用离线替身确认官方采集后退/前进和仅将已选记录交给 AI 界面，不调用真实模型，不改用户剪贴板。首轮相关测试 88 项通过。

### 2026-12-14 · 寻据资料浏览器 / 12 · 字体同页对照：降低层级噪声，不把整页等比缩小

- Windows Tk 实际选择并比较「等线粗体 + 微软雅黑 UI 常规」与「雅黑 UI 粗体 + 常规」，每版分别检查 960×640 模拟 160%、1220×830、1920×1080。选择等线标题和活动签，正文保留雅黑 UI，缺少等线时回退系统字体。未安装、嵌入或下载字体。
- 非选中项不加粗；地址栏和标签减一档，首页标题、卡片和结果行重排。高缩放窄窗首页主标题实际墨迹高度 31→24px，三档每屏记录 4/6/9→5/7/10 条。数字、日期列选中前后不换字族，保持对齐。密集图现用整数日序号划分区间，避免像素浮点误差。

### 2026-12-14 · 寻据资料浏览器 / 13 · 交付验收：同名指标、五档实窗与入口

- 补齐五标签同前缀、纯分隔符、同名异来源/单位、跨年同日和第十个指标的窄窗退化规则。对齐金额、日期，选中行不再变换数字字族；可读空间足够才补第二行首页摘要。独立复查 6,912 组常见多指标签未发现重名或越界；极窄的两位数编号再单测，不把样例检查外推成任意文件保证。
- 960×640（Tk 模拟 160%）、1220×830、1366×768（模拟 125%）、1440×900（模拟 200%）、1920×1080 各走完 17 个页面状态，包括搜索、进退、五签、空结果和外链提示。外部打开均以拦截记录替代，不连接外网。1220 和 960 长文在约 45% 处后退再前进整窗像素一致；另测约 64% 处刷新、关闭重开保留位置。
- 系统探测窗的焦点事件先在屏外隔离处理，再测试键盘，不抢桌面焦点。设置 WEBCRAWLER_TK_TESTS=1，运行 tests.test_navigation / phase / discovery / research / desk_ai / search / search_workspace / search_dialog / smart_search / architecture / import_contract 共 160 项，通过。项目外运行 tools\preview_red.cmd --smoke 返回 0；234 个 Python 文件仅内存编译通过；本轮 11 个相关文件按 Python 3.9 语法解析通过（非 3.9 运行时测试），git diff --check 检查相关文件通过。
- 入口、用途与边界已写入 README.md / CHANGELOG.md。未发布、未改正式包、快捷方式或用户资料。WebCrawler\Glass\WebCrawler-Glass.exe SHA-256 仍为 4937edbeb92a0d23eadf7ad83c10ddf7a6e07c39f6d59ef192f4d5c233175640。
- 另验：同一工作区末版在三种尺寸下重拍首页、检索、新闻、数据和五标签页，15 张 PNG 的 SHA-256 均与展示稿一致。跨年份、来源、单位、窗口宽度、缩放及活动状态的 17,280 个标题组合独立检查未见重名或越界。除核心 160 项外，旧组件另跑 156 项断言通过；单独运行原有 test_app_settings 时有 30 条窗口销毁后的 ttk ThemeChanged 提示，仅记为测试清理告警，并不宣称所有旧组件无告警。
- 末版屏外真窗换选 60 次：5 标签共 10 个标签/关闭控件全部复用，选择到 Tk 更新中位 10.42ms、P95 12.1ms（不是实际显示帧率）。另测 12 次打开资料再回首页；退出后查询和地址监听、计时器、检测变量均为 0，字体数量 17 与基线相同。

### 条目模板

```
### YYYY-MM-DD · 一句话主题

- 目标：
- 做了什么：
- 关键决定 / 放弃的方案：
- 验证（测试、实拍、冒烟）：
- 未决 / 下次入口：
```

### 2026-12-14 · 寻据解构主义图标提案
新增 assets/xunju-deconstruct.svg 和 assets/xunju-deconstruct.ico：以错位取景框、红色检索切线和非对称黑色外框组成。ICO 共 9 个尺寸（16–256 px），逐个解码，检查透明边角与主要色块；预览及交付压缩包保存在 .tmp/deconstructed-icon。仅新增设计稿，未连接启动入口、未修改原图标或正式 EXE。

### 2026-12-14 · 解构图标接入资料浏览器开发预览
tools/preview_red.cmd 沿用原入口；tools/preview_station.py 在采集窗口完成初始化后为预览显式设置多尺寸 ICO，文件缺失时保留原图标，非 Windows 不调用。用同一入口 --smoke 返回 0；隔离窗口以 WM_GETICON 验证新图标句柄，缺文件回退保留句柄。未目视任务栏图标缓存；正式 Glass EXE 哈希 4937edbe…5640 不变，正式快捷方式和原图标未写入。

### 2026-12-14 · 资料浏览器并入正式入口

- **目标**：让原快捷方式直接进入统一浏览器，不把开发预览当正式产品，不迁移账号或采集数据。保留维护者版本 1.38.5，不对外发布。
- **界面与交互**：启动与独立预览复用 Navigator。真实准备超过 160 ms 且后续仍有工作时才显示阶段提示，不设最短播放时间；正常打开聚焦地址栏。解构索引图标覆盖 PE、主窗、页内标记和准备提示，标签、研究夹、单条 AI 与通用采集统一深底红标。Ctrl+Shift+G 进入采集，Ctrl+0 返回；Ctrl+1 至 Ctrl+5、Ctrl+Shift+T 依当前视图分派。解决矮屏被强拉到 820 高、设置被挡、长 URL 挤占表格及站点页闪白。
- **兼容性**：保存设置沿用原对象，保留模型档位、地址及其他现有字段；不覆盖损坏的设置文件。程序数据根目录仍是 Glass；上层旧资料不合并。AI 只在明确操作后处理所选条目，网络与付费模型均未实连。
- **构建与切换**：`tools/build_navigator.py` 在新目录内用当前源码和清单式公开样例打包。候选 1,022 个运行库文件中，除 base_library.zip 的容器外完全相同，压缩包内 155 项逐个摘要相同。用原运行库和候选 EXE 再验后，仅原子替换 EXE 和 `WebCrawler/README.md` 顶部说明，原手册正文逐字节保留。入口快捷方式、工作目录、运行库、LICENSE、个人配置及资料未修改。整包 43,861,210 字节，较原版增加 110,158 字节。
- **验证**：最终源码与构建输入逐字节核对，隔离回归 1,104/1,104；独立验收冻结模块 280/280（与前者有重叠）。检查 1220×830、1366×688、960×640 三种窗口及缩放，PE 16 至 256 共 9 档图标。验证新闻与数据、本地文件导入、后退/恢复标签、研究夹与版本对比、筛选导出、离线采集 3 条再返回、配置保留和双端 AI 模拟。旧测试批量销毁 Tk 窗口有 ThemeChanged 清理提示；正常主循环及冷启动自检无此问题。未直接运行此前出现启动错误的 Ruff。切换后只读复制正式 1,024 文件到隔离目录，与候选逐字节一致；`--smoke` 和 `--cli --version` 均返回 0，目录前后相同。
- **可回退**：现用 EXE 的 SHA-256 为 `fe1bb5a5a9ed5b71ed92248c383be84809c488474ee3d29171e7c1ebb8b8136f`。原 EXE 和入口说明分别保存于 `.tmp/navigator-release-20261214/rollback/WebCrawler-Glass.exe.bak`、`README.md.bak`，已复核旧 SHA-256（`4937edbe…3175640`、`4538240b…7696019`）。需要回退时先关闭程序、核对摘要，再仅替换这两个文件，不覆盖账号、设置或数据。

### 2026-12-15 · 资料工作台与 A/B 对读

**目标。** 让“打开自己的资料 → 在数据和新闻里找 → 比对 → 回到原记录 → 留下能查证的简报”在一个工作区内完成。复用现有 Tk 事件循环、采集内核、研究夹与 AI 同意流程。没有引入浏览器引擎、新运行时、在线联想或额外网络任务。[操作示例、实拍、设计参考与取舍](docs/资料工作台.md)。

**重要改动。**

- `ui/start_page.py` 首次进入先导入，有资料时展示会话书架与继续阅读；来源和类别分两行计数，混搜时即使 12 条数据里只有 1 条新闻，也能直接切到新闻。结果可先预览、再进原记录。紧凑布局留足中文正文空间。首页「移出」只影响将来的检索。
- `ui/navigator.py`、`ui/suggestions.py`：本机分段建议；↑ ↓ 主动选中，直接 Enter 查全部。批量导入只接收手动选择的 1–5 个文件，整批通过才提交。损坏输入不留半批记录，停止等待会丢弃迟到结果。切页保留地址栏草稿、筛选、选择和回退位置；采集热键仍由采集页处理。
- `ui/reader_board.py` 缩小相位盘，悬停走势不改选择，单击或定位极值才回到原行。新闻标注日期与时间。`reading.py` 维护跨标签快照；`research.py` 复用收录校验、来源脱敏和只写新文件的导出。来源、指标、单位、粒度、演示身份不满足条件只并读，不混算。同一期读数不作增长，A 非正不算百分数。换栏重算基准。`ui/reading.py` 双栏可回原记录、交换、指定替换、导出；图表独立刻度不代替数字比较。
- **A 被否决。** 首轮即使通过源码 1,144 项和冻结模块 304 项，仍在 1220×830 反复切签、移出、打开帮助和批量加载时两次卡住。追踪见临时验证目录 `work4/wide/trace.txt`：主线程在 Thread.start 等登记，子线程恰好在登记前触发循环回收，Tk 变量析构同步请求主线程，出现互等。
- **B 修复。** 在界面线程释放关闭页持有的 Tk 变量、观察器等引用；新文件工作线程只持有数据。19 个 UI 模块的 25 处派发统一经过 `ui/workers.py`：只在主线程新线程登记的短窗口暂停自动循环回收，用 finally 恢复原状态；不在整个任务里停 GC，不等待任务结束。补充启动失败、回收与关闭压力回归，修正窄屏署名、溢出滚动及趋势重绘。

**验收。** 源码 Windows 隔离基线 1,104 → 1,150 项（新增 46 项，耗时 95.371 s）。压低阈值并在文件线程主动回收，25 轮×5 份文件，13 次取消；25 个关闭页的资源释放检查通过。五档尺寸与 Tk 缩放、135 个实窗状态，正常主循环无回调错误。全套旧 Tk 快速销毁测试中的 37 条 ThemeChanged 关闭提示与改前同量。另独立抽取冻结模块 142 个，实载 128，310/310 通过；六轮多标签批量导入与导出、损坏输入、拒绝覆盖及返回采集实测通过。两组测试有重叠，不相加。

**本机交付与回退。** 产品版本保留 1.38.5，帮助页标识 2026.12.15。正式入口 `WebCrawler/00 启动寻据（最新版）.lnk` 不变。确认无进程占用、旧版与候选摘要、备份后，原子替换 `WebCrawler/Glass/WebCrawler-Glass.exe` 与上级入口说明 `WebCrawler/README.md`（历史部分逐字节保留）。原 1,022 个 _internal 文件、LICENSE、快捷方式、设置和用户资料未动。按实际安装目录的 1,024 个分发文件计 43,915,915 字节，比旧版多 54,705。将正式文件按白名单复制到新隔离目录，--smoke 及 --cli --version 均返回 0；另有中文空格路径复测。

| 文件 | 旧 SHA-256 | 新 SHA-256 |
| --- | --- | --- |
| WebCrawler-Glass.exe | `fe1bb5a5a9ed5b71ed92248c383be84809c488474ee3d29171e7c1ebb8b8136f` | `9776a83fe54bb0fa8f012803d4f314684a2786d62b11937e4bcaaa7fbbdd35cf` |
| 入口 README.md | `1b3d09d32773ab5afd2aee804bf7de11ce8015ed974a647f5f51ede8a118cc63` | `9a58f0c976fe2059ea9b961bc99d3a3185dc1e20f614ba05ea8562a1d598f36a` |

本次验证目录为 `.tmp/rd-workbench-20261215`。保留回退能力期间不要清理该目录。回退时先正常退出程序，核对当前文件为上述新摘要，且 `rollback/WebCrawler-Glass.exe.bak` 与 `rollback/README.md.bak` 均为上述旧摘要。任一不符即停止。先保存当前两份文件，再仅原子还原对应两份文件；复核 SHA-256 后复制干净分发文件到临时目录重测启动。不能把测试目录或备份整目录覆盖正式数据。源码侧旧说明和实窗截图备份在 `docs-before/`。新构建请使用 `tools/build_navigator.py` 的隔离输出，不要原地运行旧版 `build_exe.ps1`。

**边界与遗留。** 未对外发布，未动版本号。只验证离线与模拟协议，不宣称已测付费模型或实时公网。鉴于此前受限环境 Ruff 启动异常，本次没有直接启动 Ruff，也未宣称 CI 全绿。静态抽查发现 `crawler/reading.py` 的 Decimal 和 `crawler/ui/navigator.py` 的 PANEL 可能未使用；保持已验收源码与正式 B 一致，下一次构建前在合适环境完成静态清理和回归。


## 2026-12-15 · 采集结果直读（独立试用，不覆盖正式入口）

### 使用与复现

双击 `寻据试用/WebCrawler-Glass.exe`。原来的快捷方式仍打开正式版。试用版首屏红色按钮为「打开采集结果」，图形窗口标题带「试用」和一个工作区短码。产品版本仍为 1.38.5。

- **离线试跑**：Ctrl+Shift+G → 右侧「离线试跑」（详细模式为「试跑示例」）→ 「在寻据中读」。有多个格式时只接入本轮一个合格文件，优先 JSONL。Ctrl+0 返回之前的浏览界面。若被取消、失败、为空或文件变动，不改原有资料。
- **练习**：Ctrl+Shift+O 选择「使用说明/practice」中的两份虚构试模资料。Ctrl+L 搜“试模”，查看已载资料。依次选 10 月的 120 件作 A、11 月的 152 件作 B，核对 +32 件 / +26.67%。换成文摘时不再计算涨跌。
- **复现**：在具备依赖的独立源码副本中设置 WEBCRAWLER_TK_TESTS=1，运行 `python -B -m unittest discover -s tests`。新构建用 `python -B tools/build_navigator.py`，不原地打包，不上传。开发留档仅含增量源文件、对应校验清单和说明。

### 选择与改动

最直接的问题是原有采集器和阅读工作台不互通。以本地试采的文本、新闻、数值三组 CSV 与 JSONL 加一份工作台自己导出的新闻 CSV 验证。旧版只能读回 1/7。没有增加浏览器内核或第二套采集器，沿用同一标签、历史、研究夹和对读流程。

1. 新增本机采集文摘与 JSONL 解析，正文、标题、来源、标签和日期区分处理；无日期不编造，ID 和常见互动计数不作指标。字段映射相同的文摘会合并。数值和文本请分文件；单份上限 2 MiB、5,000 条，最多 5 份一批。批次失败不提交。大文件或未映射字段可单独全文查找，首次会在原文件旁建立本机索引。
2. 采集页只在成功后提供显式交接。检查文件身份与时间，不扫历史目录。首页可无关键词浏览，结果按来源和类型筛选，预览出处与命中位置，直接入栏和指定替换。
3. 长文仅在只读视图中分段，选区、研究夹和对读 CSV 保留正文换行；Markdown 沿用单行清洗。超出 32 KiB 的研究夹条目会明确拒绝，不默默截断。图形版按可执行文件所在目录隔离工作区和窗口；`--cli` 仍使用调用目录的优先级。

### 实际验证与边界

- Windows 源码基线 1,150/1,150，试用版 1,191/1,191。全量跑完耗时 100.284 秒。快速批量销毁 Tk 测试窗口仍出现 37 次 ThemeChanged 清理提示，与原版一致。未把这些提示说成完全消除。
- 冻结模块独立回归 419/419，与源码检查有重叠，不相加。首次同时存在其它 Tk 测试窗口时有两项键盘焦点/超时失败，停止其它测试窗口后按原条件重跑。原生 EXE 另测自检、版本、3 路本机示例采集与全文查找，共 6 路。7 份样本全部读回，74 项额外输入与边界断言通过。
- 使用成品冻结代码，在 Windows 上以 960×640、1280×820、1366×768、1440×900、1920×1080 五种离屏窗口检查 75 个界面状态，覆盖标签、草稿、回退、移出刷新、读回、对读和两种导出。这不是五台实体显示器。曾有一张采集结束瞬间截图不完整，追加 960×640 与 1280×820 两档复测，0.9 秒与 2.8 秒重绘清晰，交接按钮几何稳定，实点成功。另以两个测试工作区同时启动，分别用 HTML、JSON 示例各采 3 条，各自读取自己的输出。未在正式版个人资料上试跑。
- 首包在 36,006 字连续正文上出现滚动迟滞，退回修正。对照两个试用构建，定位文末 6.641 → 0.109 秒，前进恢复 1.312 → 0.203 秒。含测试等待，仅为本机样本，不代表所有电脑或文件。源码静态编译 240 份、依赖契约 2 条通过。Ruff 单独检查未获得有效结果，不计通过。
- 1,024 个分发文件共 43,937,777 字节，比正式版多 21,862 字节，不含说明、练习与开发留档。除 EXE 外，仅基础运行库压缩包的文件顺序有别；逐项核验 155 个内部文件完全一致。SHA-256：`98334bffc0825227a3ed6f9e4726c69353ff023ede37af5e2fe2c53229e9b3bc`。
- 未对外发布，无新增公网采集入口；没有连真实付费模型。使用自己的资料时需主动选择本机文件或确认本次采集结果；可选联网服务的实时可用性和费用未实测。下一步是试用反馈，不自动迁移或覆盖正式版。

## 2026-12-15 · 官方来源在线读取（独立 Windows 试用）

在寻据首页的「演示资料」标题旁点「在线读世行」或「在线读公报」。两张演示卡仍可离线打开。启动、演示和关键词检索不会访问这两个网站。
只有主动点击才从两个固定官方地址读取。成功回执标出北京时间、条数和读取量，资料默认留在当前会话、不写磁盘；如需长期保留，主动导出或收入研究夹。重复读取发现内容不变时，保留原筛选和选中位置。
DNS、连接超时、证书、HTTP 和资料格式错误分别提示。失败保留原内容。若只是暂时断网，可先打开演示或本地文件。选择「停止等待」会丢弃迟到的结果；旧请求尚未结束时，不会再发同源请求。

以下为 2026-12-15 在当前 Windows 网络中实测，不代表其他网络或未来可用性。取材时开启 TLS 证书校验，未使用帐号或付费 AI。

| 来源 | 测试域名 | HTTPS | 解析与耗时 | 数据示例 |
| --- | --- | --- | --- | --- |
| 世界银行 · 中国总人口 | `api.worldbank.org` | HTTP 200 | 66 条 / 13,006 B / 1.28 秒 | 2025 年 1,406,585,000 人 |
| 香港政府新闻公报 | `www.info.gov.hk` | HTTP 200 | 100 条 / 362,183 B / 1.61 秒 | 本次最新公报日期 2026-12-15 14:35 |

固定来源的接口说明：[世界银行 API](https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures)、[香港开放数据平台](https://data.gov.hk/sc-data/dataset/hk-isd-gnmis-gnmis/resource/1bbc3e19-7820-4496-8eb6-245e7273b023)。

- 核验：两个首页按钮分别实网读取一次，冷启动和点演示零外部请求。Windows 源码全量 1,198/1,198；独立冻结回归 426/426（与源码有重叠，不相加）。旧运行库配新 EXE 实测原生自检、命令行、本机采集与全文查找。代理/登录和真实 AI 均未使用。不将 Ruff 未返回结果计为通过
- 文件：程序 5,526,252 字节；含原运行库及许可 43,941,122 字节（比上一试用版增加 3,345 字节）。本轮只换试用程序，未再增加一套依赖。旧文件的回滚与核验材料另存，不是第二个启动入口。
- SHA-256：`e9c0378b3ea265cf1cf23299e30b802fe2deb0ceb6261c24e4fcb0f7b443972d`。正式程序、快捷方式和正式设置未改。未验证真实 AI 服务、其他网络或其它网站。
- 空间：不内嵌浏览器内核，不新增 Python 或 Windows 运行依赖。联网读取默认不保存缓存；保存和导出仍由用户发起。
 
### 建议，尚未实现

- P0 **公开来源架**：先选 3–5 个稳定的官方数据和新闻源，显示更新时间、最后成功条数和错误原因。世行再加指标、地区、年份筛选。每源只留一份可离线查看的快照，总量设硬上限，例如 6 MiB，注明是否过时；源支持条件请求时才减少重复下载。
- P1 **研究专题**：把标签、筛选、A/B 和来源保存成可以重开的项目，导出带出处的简报。本地 AI 优先；用外部 API 时明确告知要发送哪条资料，输出回链原记录。
- P2 **空间账单**：分别显示程序、已保存资料、搜索索引和构建缓存大小。先预览可重建项，再由用户确认可逆处理；不要删除原始数据或裁掉运行库。

## 2026-12-21 · 研究专题与版本整理

- 对比原工作区与 d38c777，排除换行差异后内容一致。原分支保留，在 codex/research-missions 对齐主线 b00ae18，沿用既有的采集结果直读与公开来源。原工作区 1,150 项、主线 1,206 项均通过。
- crawler/missions.py 负责快照、试跑、复查、检索、证据和离线报告。专题库在 ResearchData/missions.sqlite3。首屏只取列表字段，定时器属于当前进程。暂停或删除时丢弃尚未返回的任务。默认分享排除 ResearchData，完整快照仍是私用。
- 复用单条问答的本机接口与逐次确认机制。回答只校验每行编号是否在范围内，内容仍需核对。未实测真实模型与外网监控。图中同标题仅供定位。复查测试用模拟页面与回调，未长时间挂机。
- 核对 config/sites.yaml 相对 a3a8ab3 的变更，只有注释和 bilibili_search_links 公开预设。同步构建摘要，仍从 Git 对象读取公开配置。沿用 tools/build_navigator.py 隔离构建，未用旧打包脚本。
- tools/check.ps1 通过 1,217 项，import-linter 两条契约通过，本机按约定跳过 Ruff。直接加载产物中的模块验证 11 项专题用例。独立包与原运行库副本分别通过 --cli --version 和 --smoke。ZIP 仅含独立程序、许可和运行库，1,024 个文件。
- 本机只替换 WebCrawler/Glass/WebCrawler-Glass.exe，SHA-256 为 583d1a95166728005440c13d11c8016d6b0de73da428c798a162ed30cc7c12f9。旧程序保存在 .tmp/mission-safe/preinstall.bak，SHA-256 为 9776a83fe54bb0fa8f012803d4f314684a2786d62b11937e4bcaaa7fbbdd35cf。原有设置、运行库和独立试用目录保留。不要整体清除 .tmp。

## 2026-12-21 · 星 STARRY 信息观测站

- 正式更名。保留内核、历史配置格式和研究库位置。WebView2 桌面外壳通过匿名管道连接 Python，界面资源均在 StarryUI 内。用户已同意引入 Three.js 0.187.0 与 Microsoft.Web.WebView2 1.0.4402.50。SDK 固定 SHA-256，三维几何、标识和交互为原创。
- 观测站和工厂使用 WebGL。首页首屏试跑与离线演示向工厂发送阶段事件，预览确认后才保存。高级采集、问答与定时监控走经典工作台。WebView2 缓存使用旁边的 data 子目录，本机环境无法写入 LocalAppData 下新建的缓存位置。
- Windows 离线基线 1,217 项，最终 1,221 项通过，两条架构契约通过。按本机约定没有运行 Ruff。使用 tools/build_navigator.py 构建，在原运行库副本验证 --cli --version、--smoke、--proof。系统 WebView2 成功渲染五个画面，未实测付费模型和长期联网任务。
- 独立构建 47,191,388 字节，程序 SHA-256 为 ad787dbbe40042bcac5a0cf1a21fcc7c823b2b6d618643eb787aff5696d43119。分享包 20,809,744 字节，含 1,038 个文件，未包含研究库、设置和环境文件。常用目录只保留新版启动入口，旧文件移至 .tmp/starry-rollback，勿清空 .tmp。

### 2026-12-21 · 星 STARRY 场景与专题问答

- 统一纸白、墨色、信号黄与仪表数字。三处场景共用灯光、镜头与剖切控制，隐藏线稿中的密集地形，保留首屏可操作的 HTML 和图形降级。新增随包字体及其许可，未增加生产依赖。
- 资料库可查最近快照差异。问答沿用 missions 和 desk_ai 的检索、服务校验及引用检查，预览后按令牌确认一次，关闭或返回编辑时丢弃。模型用离线替身测试。定时监控与简报沿用经典窗口。
- 独立构建目录 .tmp/atlas3，保留原运行库与本机配置。程序 SHA-256 为 15964519c4483b4a78de75c15bb64f25d57a2ee30d2ece41d85eeb739ed69b3e。STARRY-Windows.zip 共 1,040 项、20,854,743 字节，CRC 通过，无环境文件、用户设置或研究数据。旧入口与分享包退到 .tmp/atlas-rollback。
- 安装目录和干净构建的 --cli --version 与 --smoke 通过，两份副本各通过十个 WebView2 静态画面检查。并行验收曾触发经典窗口 Ctrl+L 焦点测试失败，桌面回归需单独执行。
- 最终单独运行 tools/check.ps1，1,222 项离线测试、两条架构契约全部通过。按项目约定跳过本机 Ruff。

### 2026-12-21 · 太空站与单窗口整合

- 移除雪岭和港口模型，保留太空站、三种光照和采集进度。原生标题栏与主题同步。移动视图控件，收起不常用的选项。WebView2 作为唯一桌面入口，取消 --classic、旧窗口桥接和自动回退。旧源码仅供历史维护与回归，打包排除 tkinter、crawler.gui 与 crawler.ui。
- 采集与复查共用同站分页规则，默认 1 页，上限 10 页。显式开启动态渲染。导入文件只传所选内容，网页与文件均先预览后保存。资料与研究支持本次运行内 15 分钟定时复查，以及当前检索和问答快照简报。旧图形编辑器等高级工具未逐项迁移，配置文件与 CLI 保留。
- 前测有一次历史 Tk 窗口获取焦点失败。最终独立运行 tools/check.ps1 通过 1,223 项测试和两项架构检查。干净副本 --proof 通过 13 个 WebView2 画面与标题栏按钮检查。分享版与本机均通过 --cli --version、--smoke。未调用真实模型或长时间联网监控。
- .tmp/orbit2/dist/STARRY 为隔离构建，38,238,404 字节。分享包 16,731,522 字节，115 个文件，已检查 CRC 和环境文件。用户启动目录只保留当前入口，保留配置和数据，替换前运行文件移至 .tmp/orbit-backup。

### 2026-12-21 · 浏览器、自然语言采集与 ISS

- STARRY 1.38.5 继续使用原程序路径和站点、设置、资料目录。WebView2 标签与控制页使用不同的用户目录。网页标签关闭主机对象与消息访问，公开页面采集不使用网页标签里的登录信息。最多 10 个标签、8 个网址合并。
- 任务规划优先使用用户给定的网址，模型只输出来源类型、查询和字段。支持本机和外部兼容模型，按次确认外部调用。默认 GitHub 与 Bing 新闻，普通网页搜索不访问被 robots 禁止的搜索结果页，另支持配置 Brave Search API。站点配置表单与 YAML、集成 CLI、点选和计划任务从高级工具进入。旧 Tk 源码仍用于历史测试，未加入安装包。
- NASA VTAD 的 ISS_stationary.glb 及字体按 NOTICE 标注来源。桌面载入本地 GLB，无需运行时下载。Ctrl+K 代替轮盘。
- 全量离线测试 1,232 项通过，2 条架构检查通过，按约定跳过 Ruff。nova3 验证 16 个画面及网页子窗口、版本与 --smoke。另用本机模拟的 OpenAI 兼容 HTTP 服务跑通规划、收录、问答。公开查询实测 GitHub 25 条和新闻 10 条。未实测付费模型、Brave 付费调用、真实账号和长期计划任务。
- 本机升级前后 config/sites.yaml 与 settings.json 哈希不变。程序 SHA-256 为 7692e851c87b220a07d4498410f319f0c74d5047b062adeb98fcd03ad0a9a1fb。分享包 125 文件，54,088,223 字节，CRC 通过。自动审批拒绝批量清理旧构建，52 项旧构建与预览包移到 .tmp/Retired-builds，未永久删除。含配置、数据的历史目录保留。

### 2026-12-22 · STARRY 浏览器主窗口

- 常驻标签栏和地址栏，新标签显示国际空间站并聚焦输入框。网页采集助手可折叠。桌面自检增加新建标签、关闭后恢复原网页和地址栏焦点验证。
- 改动前后离线检查通过，1,232 项测试和 2 条架构契约通过。隔离构建 tabs1 在本地网页完成 16 个画面验证。安装后版本检查与 --smoke 返回 0，站点配置和设置哈希不变。
- 快捷方式指向新版。上次程序和分享包移至 .tmp/Retired-builds/previous-80efc07，数据原位保留。新分享包通过 CRC 检查，不含个人配置和运行数据。

### 2026-12-22 · 浏览器网页研究助手

- 当前页、勾选标签统一走 WebView2 正文提取，最多 8 页，前 12,000 字按问题匹配选择摘录。快照独立于待收录的采集任务，复用专题批量写入、模型预览、逐行引用和 HTML 简报。
- 改动前 1,232 项、改动后 1,234 项，均跳过 135 项，无失败。两条架构契约通过，按约定未运行 Ruff。隔离构建 native1 通过 17 个桌面场景，测试页验证隐藏内容和文本框过滤、摘录导出。本机模拟兼容服务验证双页分析、确认前零请求、确认后一次请求与引用锚点。未实测付费服务。
- 本机旧程序归档至 .tmp/Retired-builds/previous-40041a8，升级后版本和 --smoke 检查通过，设置及站点配置哈希保持不变。分享包 125 个文件，CRC 通过。

### 2026-12-22 · STARRY 本机模型按需启动

- 本机单独登记已核实的 llama.cpp 和 Qwen 权重，%LOCALAPPDATA%/STARRY/llama.json 记录 server、weights、sha256、port、alias、context、threads 和 cpu_moe，不进仓库和分享包。只供本机现有 Qwen 环境使用，不扫描下载目录。沿用 LocalModelManager，仅关闭自己启动的进程。默认 600 秒闲置释放，单独启动时关闭思考模式。手动连接优先。
- 模型状态和整机显存定时更新，连接与生成显示经过时间。本机连接自测回复预算从 16 提到 512。离线回归 1,239 项，1,104 通过、135 跳过，2 项架构检查通过。按约定未运行 Ruff。
- qw1 构建完成 17 个桌面场景。隔离副本通过测试脚本驱动实际界面，验证本机默认选择、连接、显存、双页引用和报告。另在源码实测字段规划与直接触发回收回调，没有实等 10 分钟。未验证付费服务。
- 安装后版本和启动自检均返回 0，设置和站点文件哈希不变。旧运行文件和分享包归档于 .tmp/Retired-builds/previous-e22de22。新包 125 个文件通过 CRC 校验。

### 2026-12-22 · 本地阅读、媒体和浏览管理

- 未新增依赖。WebView2 文件对象和媒体控件负责播放，系统 PDF、OCR 负责已读页，Windows PowerShell 以固定命令从标准输入接收 16 kHz PCM，调用现有 System.Speech 中文识别器。字幕与转写支持跳转，最多十个时间组交给本机模型命名。实际转写存在错字。网页标签关闭外部拖放，本地阅读区、顶部和首页支持拖放。
- 标签分组、网页分屏、历史和会话恢复、确认保存下载接入同一窗口。外部 Magpie 由当前用户的 STARRY/magpie.json 登记绝对路径和文件指纹。已核对目标程序，模拟启动调用。未开启实际缩放、验证 DLSSNR 画质、外网下载或所有编解码组合。
- 排查了构建目录继承 Low 标记导致 SAPI 初始化失败。构建只将生成的 STARRY.exe 恢复为普通 Medium，不改变 WebView 窗口或用户数据权限。
- 基线 1,239 项，完成后 1,242 项含相同的 135 项跳过，架构契约两项通过。按约定未运行 Ruff。media2 构建通过 18 个桌面场景。独立副本模拟拖入 MP4、PDF，实际验证语音识别、PDF 文字、Qwen 章节、双来源研究报告。部署后 --smoke 和版本检查返回 0。配置哈希不变。原程序归档 previous-27d986e，分享包 CRC 正常，127 个文件，不含私人设置、模型或 Magpie。

### 2026-12-23 · 图形启动和 Magpie 全屏对照

- PyInstaller 使用 windowed，GUI 提供缺失的标准流，桌面诊断写入 data/desktop.log。仅在 --cli 下接回父控制台或管道。打包版版本、列表、非法命令输出和退出码分别验证。两个 EXE 的 PE 子系统均为 Windows GUI。
- 无边框播放使用当前显示器实际边界，恢复之前的窗口位置、大小和状态。媒体页缩小隐藏 WebGL 画布。显式使用 Magpie 入口会释放 STARRY 自行启动的模型，独立启动的模型不受管理。未修改 Magpie 设置。
- Magpie 历史记录中一次 WinForms 全屏采样 2.6–3.8 FPS，另一次窗口源 1436×886，目标为 2334×1440。12 月 23 日以相同 30 FPS 合成片在 2560×1440 上测试 Alt+Shift+A。新版无边框 14 个样本平均捕获 30.13、排队 119.90，Edge 原生全屏 15 个样本平均 30.09、119.92。旧版原生全屏在本机模型未加载时也正常，低帧率根因未复现，未证明画质等同。已停止缩放。
- edge1 打包最后的 icacls 设置临时文件完整性遭拒，改为明确警告。部署保留原启动文件的 Medium 权限并核对哈希。升级前文件归档 previous-e689a90。127 文件分享包通过 CRC 检查。1,244 项源码测试含 135 跳过，两个架构契约及 18 个桌面场景通过，按约定未运行 Ruff。原设置和站点配置未变。
