# AGENTS.md · AI 接手说明

> 给 AI / 自动化代理的项目入口。人类读者请先看 [README](README.md) 与
> [docs/维护者手册.md](docs/维护者手册.md)。
>
> 本文件只写**事实、命令、边界和索引**；为什么这么设计、放弃了什么，见
> [DEVLOG.md](DEVLOG.md)。面向使用者的变化见 [CHANGELOG.md](CHANGELOG.md)。

## 1. 接手顺序（必读）

1. 读 `DEVLOG.md` 的 §1 当前基线、§2 版本号规则、最近 1–2 条会话记录。
2. 读本文件 §4 代码地图、§5 数据契约、§6 硬约束。
3. 需要改功能时，再读 `docs/维护者手册.md` 的「架构」「扩展」「发版」三章。
4. 动手前跑一次 `tools\check.ps1`，确认基线是绿的；改完再跑一次。

## 2. 项目一句话

Windows 桌面网页采集工具：用 YAML 描述站点（起始页、列表容器、字段、翻页、详情、
去重键），代码负责请求、解析、翻页、详情补字段、去重与落盘；站点差异尽量收敛到配置，
换一个网站通常不改代码。

**不做什么**：不破解验证码、不绕过登录 / 风控、不伪造浏览器指纹；默认遵守
robots.txt；只面向公开页面与用户自有登录态。

## 3. 当前基线（2026-12-15，本机）

| 项目 | 值 |
|---|---|
| 版本 | `1.38.5`，三处版本文件必须一致：`crawler/__init__.py`、`version_gui.txt`、`installer.iss` |
| 测试 | 本机试用版：1,191 个源码测试，419 个冻结模块独立检查，有重叠 |
| 静态检查 | 本机编译与 import-linter；CI 仍按既有规则执行 Ruff |
| 成品 | 试用入口 `寻据试用/WebCrawler-Glass.exe`，43,937,777 字节（程序与运行库、许可）；原正式快捷方式与原运行库未替换 |
| 体检 | `docs/health-check.md` 历史基线 42/42 项通过；新版验收见 [资料工作台](docs/资料工作台.md) |
| 运行环境 | Python 3.9+（CI 用 3.12）；Windows 11 为主要验证环境 |

本次使用 `tools/build_navigator.py` 隔离构建，产物位于独立临时目录的 `dist/WebCrawler-Glass/`。§7–8 里的 `build_exe.ps1` 和 `WebCrawler.exe` 是旧打包流程，不能在现有成品目录原地使用。保留回退文件期间勿整体清空 `.tmp`，位置和校验依据见 DEVLOG 最新条目。

## 4. 代码地图

主链路（内核不依赖界面，可单独跑 CLI / 测试）：

```
config.py → fetcher.py（+ cdp.py）→ parser.py → spider.py → pipeline.py / storage*.py
                                      ↑
                               selector_check.py / autodetect.py（辅助）
```

| 路径 | 职责 | 什么时候改 |
|---|---|---|
| `crawler/config.py` | YAML → 强类型 dataclass；预编译选择器、拒绝未知键、校验取值 | 新增/调整配置字段 |
| `crawler/fetcher.py` | 会话、UA、按 host 限速、重试、robots、编码、登录态；`render` 转 `cdp.py` | 请求层行为 |
| `crawler/cdp.py` | 系统 Edge / Chrome 的 DevTools 协议；JS 渲染、页面动作、点选 | 浏览器驱动 |
| `crawler/parser.py` | CSS / XPath / 点路径取值、多值、清洗、翻页链接 | 解析规则 |
| `crawler/autodetect.py` | 从页面结构自动识别容器 / 字段 / 下一页 | 一键抓、编辑器向导 |
| `crawler/spider.py` | 翻页推进、详情补字段、sitemap 遍历、失败记录、统计 | 调度流程 |
| `crawler/runner.py` | 一次抓取的编排：查询循环、失败清单、快照、进度回调；CLI 与界面共用 | 抓取编排 |
| `crawler/crawl_diagnostics.py` | 采集诊断、首屏历史命中与字段填充率 | 采集质量与诊断条 |
| `crawler/site_pack.py` | 站点包导入 / 导出与离线样本定位 | 分享配置、离线回归 |
| `crawler/pipeline.py` | 字段顺序、去重、CSV / JSONL / SQLite / Excel / MySQL 边抓边写 | 输出格式 |
| `crawler/video.py` | 视频下载：B 站 WBI `playurl` 渐进流、通用直链 / 网页发现 / 未加密 HLS、可选 yt-dlp 接口 | 视频下载 |
| `crawler/storage.py` / `storage_mysql.py` | SQLite / MySQL 跨次去重与 upsert | 落盘实现 |
| `crawler/selector_check.py` | `check` 与界面共用的选择器检查 | 检查逻辑 |
| `crawler/rule_suggest.py` | 骨架化 HTML、校验模型建议的选择器、生成 YAML 片段 | `suggest` 命令 |
| `crawler/search.py` | 本地 FTS5 全文检索：bigram 分词、BM25、短语 / 排除 / 字段过滤 | `search` 命令 |
| `crawler/records.py` / `textutil.py` | 已有输出读取、字段拼接；文本归一化与分词（去重 / 搜索共用） | 后处理与分词 |
| `crawler/sitemap.py` | sitemap 解析、递归、过滤、`collect_rule` | sitemap 模式 |
| `crawler/retry.py` | 失败清单补跑（详情页 / 列表页 / sitemap） | 重跑逻辑 |
| `crawler/scheduler.py` | Windows 计划任务创建 / 删除 / 查询、任务校验 | 定时任务 |
| `crawler/cli.py` | `run/list/check/retry/login/refresh/cookies/accounts/tasks/api/config/har/probe/templates/check-config/llm-query/dedupe/search/suggest` | 命令行 |
| `crawler/llm_client/` | OpenAI 兼容客户端层：配置、缓存、限流、重试、熔断、指标、抽取 / 分类 / 打分 / 改写 / 语义去重 / 规则建议与爬虫钩子 | LLM 能力 |
| `crawler/ui/navigator.py` / `start_page.py` / `suggestions.py` | 标签、草稿、联想、检索范围、批量导入 | 首页与检索 |
| `crawler/capture_import.py` / `discovery.py` | 本机表格和 JSONL 严格识别，文摘映射，指标和时间字段判定 | 文件读回 |
| `crawler/ui/app.py` / `ui/text_flow.py` | 本轮采集交接、长行显示与选区复制 | 采集与阅读 |
| `tests/test_capture_import.py` / `test_start_workspace.py` / `test_collector_bridge.py` | 采集、查找、对读、回退和拒绝错误输入 | 新增回归 |
| `crawler/ui/reader_board.py` / `ui/reading.py` | 原始记录、趋势、新闻与 A/B 并读视图 | 阅读界面 |
| `crawler/reading.py` / `research.py` | 两条快照、口径判定、导出及研究夹 | 证据与持久化 |
| `crawler/ui/workers.py` | Tk 回收与线程派发边界 | 后台工作与关闭 |
| `tests/test_workbench.py` / `test_reading.py` / `test_ui_workers.py` | 资料工作台与派发回归 | 桌面验证 |
| `crawler/ui/app.py` + `ui/panels/` | 窗口装配与各面板（mixin）、本地检索 / 去重 / 规则建议 / AI 能力总览窗口；只调内核 API | 界面行为 |
| `crawler/ui/editor.py` / `picker.py` | 站点表单、浏览器点选 | 配置编辑体验 |
| `launcher_gui.py` | 统一入口：默认 GUI，`--cli` 走命令行，`--smoke` 自检 | 启动逻辑 |
| `tools/check.ps1` | compileall + import-linter + 全量测试；Ruff 默认跳过 | 日常检查 |
| `tools/clean.ps1` | 清理 `.tmp`、`__pycache__`、ruff / pytest 缓存 | 工作区减负 |
| `tools/health_check.py` | 打包版、干净目录、预设、登录、实验功能的系统体检 | 发版前 |
| `build_exe.ps1` / `installer.iss` | PyInstaller 打包（含裁剪排除表与 `--optimize 1`）/ 可选安装包 | 发版 |

## 5. 数据契约（改动前先确认）

- **配置**：一个站点是 `SiteConfig`；核心字段见 `crawler/config.py` 的 dataclass。
  常用：`start_urls`、`list`、`next`、`detail`、`unique_by`、`max_pages`、`delay`、
  `render`、`storage_state`、`request`、`cursor`、`actions`、`sitemap`、`extract`、
  `llm`（可选：抽取字段 / 分类 / 打分）。
- **页数上限**：普通站点看 `max_pages`；配了 `sitemap` 时看 `sitemap.max_urls`，
  统一用 `SiteConfig.page_limit` 取当前模式的上限（界面显示也用它）。
- **入口**：统一用 `SiteConfig.entry_url`；仅配 sitemap 时它就是 sitemap 地址。
- **输出**：`csv` / `jsonl` / `sqlite` / `xlsx` / `mysql`；`both` = csv+jsonl，
  `all` = csv+jsonl+sqlite+xlsx。CSV 带 BOM，列表值用 `" \| "` 拼接，JSONL 保留结构。
- **去重**：`unique_by` 生成条目签名；SQLite / MySQL 跨次去重，CSV / JSONL 默认追加，
  开启自动去重时额外维护 SQLite 索引。
- **路径**：配置里的 `output` 是相对路径时，GUI 相对 exe / 项目根目录解析；运行时数据在
  `data/`，不提交。
- **登录态**：`storage_state` 为 Playwright 格式（cookies / origins.localStorage）；
  账号与登录态用 Windows DPAPI 加密，密码不回显、不进日志。

## 6. 硬约束（不要破坏）

1. 界面层只调内核 API：不在 `crawler/ui/` 里直接发请求、解析 HTML 或写文件。
2. 配置格式与落盘格式是对外契约；改之前先看 `DEVLOG.md` §2 和当前基线，不要凭记忆改。
3. 新增第三方依赖：同步 `requirements.txt`、`build_exe.ps1` 里的 import 检查列表、
   CI 安装步骤；能用标准库就不加依赖。
4. 测试必须离线：用本地 HTTP / mock；不要引入需要外网的用例。
5. 不破解验证码、不绕过登录 / 风控；robots 默认开启。
6. 成品目录只放运行所需与交接说明：exe、`config/`、`assets/`、README、CHANGELOG、
   `AGENTS.md`、`docs/` 下的截图与说明；不要把 `design/`、`data/`、`settings.json`、
   `.venv` 打进包。
7. 版本号由项目负责人敲定；不要自行升版本。发版时六处同步见 §7。
8. 渲染 / 点选依赖系统 Edge 或 Chrome（CDP），不重新引入 Playwright 或 `picker_deps`。

## 7. 改动流程

1. 搜索并读完相关模块与对应测试（`tests/test_*.py`）。
2. 先补 / 改测试，再改内核；界面最后接线。
3. 跑 `.\tools\check.ps1`。
4. 涉及打包 / 版本 / 界面时：`build_exe.ps1` → `WebCrawler.exe --cli --version` →
   `WebCrawler.exe --smoke`（界面自检不带 `--cli`）；必要时跑 `tools\health_check.py`。
5. 更新 `CHANGELOG.md`（面向使用者）与 `DEVLOG.md`（面向开发者，追加会话记录）。
6. 发版同步六处：`crawler/__init__.py`、`version_gui.txt`、`installer.iss`、
   README 徽章与测试数、`CHANGELOG.md`、`DEVLOG.md` §1。

## 8. 验证矩阵

```powershell
# 日常：语法 + 架构契约 + 全量离线测试；本机默认不启动 Ruff
.\tools\check.ps1

# 打包并验证版本 / 冒烟
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
.\WebCrawler\WebCrawler.exe --cli --version
.\WebCrawler\WebCrawler.exe --smoke

# 发版前：系统体检（写 docs\health-check.md）
.\.venv\Scripts\python.exe tools\health_check.py

# 生成可转移存档（标准包 / 全量包）
.\.venv\Scripts\python.exe tools\make_archive.py
```

## 9. 已知坑

- **本机 Ruff**：Windows 曾记录 `ruff.exe` 产生 `0xc0000142`。本机默认检查不会运行它；不可单独运行 Ruff 或传 `-RunRuff`，除非另行确认本机工具已恢复。语法、架构与测试照常，CI 不受影响。

- **PowerShell 5.1**：不支持 `&&` / 三元 / 空合并；用 `;` 和 `if/else`。脚本保存为
  UTF-8 with BOM，否则英文系统上 PS 5.1 解析中文会出错。
- **PyInstaller onefile**：解压到 `%TEMP%`。若 `.venv` 的 python.exe 带 Low 完整性标签，
  会报 `Could not create temporary directory!`；`build_exe.ps1` 已用 `icacls` 修正。
  个别机器的安全软件会拦 Temp 解压，可换一个可写 TEMP 验证。
- **sitemap 模式**：`max_pages` 不生效，上限是 `max_urls`；CLI 会提示这一点。
- **render / 点选**：浏览器按需启动，单实例单页面，渲染是串行的；企业策略禁用远程调试时
  会失败，可用 `WEBCRAWLER_BROWSER` 指定浏览器路径。
- **CI / Release**：主题图标缺失时使用仓库图标。启动首帧为 `assets/startup.png`，
  修改启动场景后可在 Windows 开发环境运行 `tools/capture_startup.py` 重新生成。
- **体检**：外网站点域名无法解析时标记「跳过」，不算产品失败。

## 10. 文档索引

| 读者 | 文档 | 用途 |
|---|---|---|
| 使用者 | [README.md](README.md) | 安装、图形界面、配置详解、CLI、排错 |
| 维护者 | [docs/维护者手册.md](docs/维护者手册.md) | 架构、扩展、测试、发版、交接 |
| 架构 / 搜索 | [docs/架构与搜索功能说明.md](docs/架构与搜索功能说明.md) | 分层、模块职责、抓取链路、本地检索 `search` |
| AI 能力 / 交接 | [docs/AI能力接入说明.md](docs/AI能力接入说明.md) | LLM 层结构、新命令、成本与降级、实测记录 |
| 换会话 / 续做 | [docs/会话交接日志.md](docs/会话交接日志.md) | 当前快照、最新进度、下一步、开场提示 |
| 评审 / 对外 | `docs/review/配置化网页爬虫-技术说明.docx`、`docs/review/待解决问题清单.docx` | 一页纸说明与待决项 |
| AI / 交接 | 本文件、[DEVLOG.md](DEVLOG.md) | 基线、版本规则、每轮取舍 |
| 变更记录 | [CHANGELOG.md](CHANGELOG.md) | 面向使用者的逐版结果 |

## 11. 交接检查清单

- [ ] `tools\check.ps1` 通过（915 测试）
- [ ] 三处版本文件一致，README 徽章 / 测试数同步
- [ ] `WebCrawler.exe --cli --version` 与 `WebCrawler.exe --smoke` 正常
- [ ] 成品体积无异常增长，目录里无 `picker_deps`
- [ ] 分享成品前删除 `WebCrawler\data\`、`WebCrawler\settings.json` 与 `WebCrawler\.env`
      （含密钥 / 本机模型路径 / 运行数据），或直接用 `tools\make_archive.py` 生成标准包
- [ ] `CHANGELOG.md` 与 `DEVLOG.md` 已追加本轮记录
- [ ] 发版时两份 docx 的版本、测试数、体积已更新
