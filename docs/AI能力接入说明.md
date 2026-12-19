# AI 能力接入说明

> 读者：项目负责人、维护者、接手这个仓库的开发者。
> 内容：这个项目现在是什么、AI 层怎么接进来的、本轮新增了什么、怎么用、怎么验证、还有哪些边界。
> 对应代码基线：`1.38.5`（版本号未因本轮改动上调），886 个离线测试。

---

## 1. 项目概况

### 1.1 一句话

Windows 桌面网页采集工具：用 YAML 描述站点（起始页、列表容器、字段、翻页、详情、去重键），
代码负责请求、解析、翻页、详情补字段、去重与落盘；站点差异尽量收敛到配置，换一个网站通常不改代码。

**不做什么**：不破解验证码、不绕过登录 / 风控、不伪造浏览器指纹；默认遵守 robots.txt；
只面向公开页面与用户自有登录态。

### 1.2 主链路

```
config.py → fetcher.py（+ cdp.py）→ parser.py → spider.py → pipeline.py / storage*.py
                                      ↑
                               selector_check.py / autodetect.py（辅助）
```

- `crawler/config.py`：YAML → 强类型 dataclass，加载阶段预编译选择器、拒绝未知键；
- `crawler/fetcher.py`：会话、UA、按 host 限速、重试、robots、编码、登录态；`render` 交给 `cdp.py`；
- `crawler/parser.py`：CSS / XPath / 点路径取值、多值、清洗、翻页链接；
- `crawler/spider.py`：翻页推进、详情补字段、sitemap 遍历、失败记录、统计；
- `crawler/pipeline.py` + `storage*.py`：字段顺序、去重、CSV / JSONL / SQLite / Excel / MySQL 边抓边写；
- `crawler/ui/`：窗口装配与面板，只调内核 API，不直接发请求 / 解析 HTML / 写文件；
- `launcher_gui.py`：统一入口，默认 GUI，`--cli` 走命令行，`--smoke` 自检。

### 1.3 运行环境与工程基线

| 项目 | 当前值 |
|---|---|
| 版本 | `1.38.5`，三处版本文件需一致：`crawler/__init__.py`、`version_gui.txt`、`installer.iss` |
| Python | 3.9+（CI 用 3.12），Windows 11 为主要验证环境 |
| 测试 | 886 个离线测试（`unittest`，含本地 HTTP 端到端） |
| 静态检查 | ruff，`select = ["E4","E7","E9","F"]`，行宽 120 |
| 日常检查 | `tools\check.ps1`（compileall + ruff + 全量测试） |
| 打包 | `build_exe.ps1` → `WebCrawler.exe`；安装包脚本 `installer.iss` |
| 成品 | `WebCrawler/`，README / CHANGELOG / docs 随包 |

发版流程、六处版本同步、交接清单见仓库根目录 `AGENTS.md` 与 `docs/维护者手册.md`。

---

## 2. AI 层总览

### 2.1 分层

```
crawler/llm_client/          统一 LLM 客户端层
├── config.py        .env / 环境变量 / settings.json 合并；cloud / local profile
├── client.py        同步 requests + 异步门面；限流 / 重试 / 熔断 / 预算 / JSON mode / 修复重试
├── cache.py         SQLite 缓存（WAL）+ 每日 token 记录
├── metrics.py       token、耗时、失败、缓存、降级统计
├── prompts.py       提示词集中管理（带版本号，改提示词自动使旧缓存失效）
├── schemas.py       JSON Schema 与输入输出 dataclass
├── features.py      抽取 / 分类 / 打分 / 改写 / 规则建议（每个能力一个纯函数）
├── hooks.py         把能力接到 Spider 的页面级 / 条目级钩子
├── local_server.py  本地模型进程管理（只回环、只停自己拉起的进程）
└── dedupe.py        语义去重：规则预筛 + 模型复核

crawler/rule_suggest.py      解析规则建议：HTML 骨架化 + 真实页面校验 + YAML 片段
```

设计原则：

1. **增量**：不改抓取 / 解析 / 落盘主逻辑，只加钩子和后处理；
2. **可关**：LLM 默认关闭，`--no-llm` 优先于一切；
3. **可降级**：任何 LLM 失败都回退原规则，爬虫照常跑完；
4. **可预算**：缓存、批量、每日 token 上限、限流、熔断都在客户端层统一处理；
5. **内容边界**：网页正文默认不发送，需 `LLM_ALLOW_CONTENT=1` 或站点 `llm.allow_content: true`；
   发送前对手机号 / 邮箱 / 证件号做正则脱敏。

### 2.2 常用配置（`.env`）

| 变量 | 作用 | 默认 |
|---|---|---|
| `LLM_ENABLED` | 总开关 | `0` |
| `LLM_PROFILE` | `cloud` / `local` | `cloud` |
| `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | OpenAI 兼容地址 / 模型 / Key；不绑定厂商 | 默认 DeepSeek 官方，可改 |
| `LLM_TIMEOUT` / `LLM_MAX_RETRIES` / `LLM_CONCURRENCY` / `LLM_RPM` | 超时 / 重试 / 并发 / 每分钟上限 | 30 / 2 / 4 / 60 |
| `LLM_DAILY_TOKEN_BUDGET` | 每日 token 上限，`0` 为不限 | `200000` |
| `LLM_CACHE` / `LLM_CACHE_TTL` | `sqlite` / `memory` / `off`，缓存 TTL | `sqlite` / 86400 |
| `LLM_ALLOW_CONTENT` | 是否允许发送网页正文 | `0` |
| `LLM_FEATURES` | 站点增强启用的能力：`extract,classify,score,query` | 全部 |
| `LLM_STRUCTURED_MODE` | `json`（JSON mode）/ `tool`（function calling） | `json` |
| `LLM_AUTOSTART` / `LLM_AUTOSTOP` | 自动拉起 / 关闭本地模型 | `0` / `1` |
| `LLM_SERVER_CMD` / `LLM_SERVER_ARGS` / `LLM_SERVER_CWD` | 本地模型启动命令、参数、工作目录 | 空 |

### 2.3 界面里的 AI 入口与连接方式

- 左侧导航栏「AI」或 `Ctrl+Shift+A` 打开「AI 能力」窗口：显示当前生效的
  profile / 模型 / 接口 / 配置来源，可只读探活（`/models`，不消耗 token），
  并直接打开检索、去重、规则建议与关键词扩展。
- 设置面板的「AI 能力（可选）」有连接方式三档：
  - 自动：沿用 `.env` / 环境变量，`settings.json` 只做兜底（旧行为）；
  - 本地模型：以设置面板的本地地址 / 模型为准，并覆盖 `.env` 的同名项；
  - 在线 API：以设置面板的地址 / 模型 / Key 为准。
  选后两者时，启用与正文授权也以设置面板的勾选为准。
- `settings.json` 新增 `llm_profile`、`llm_local_base_url`、`llm_local_model`
  三个字段；空值表示「跟随 .env」。
- 打包版会把项目根目录的 `.env` 复制到 exe 旁边，双击启动也能读本地模型配置；
  分享成品前请检查或删除该文件（可能含云端 Key 与本机路径）。

### 2.4 站点级 `llm:` 块（已有能力）

```yaml
llm:
  allow_content: true
  extract:
    fields:
      company: 公司名称
      salary: 薪资范围
      summary: 一句话摘要（不超过 60 字）
      tags: {description: 3–5 个主题标签, type: array}
  classify:
    field: category
    labels: [招聘, 新闻, 广告]
    target: 招聘
  score:
    field: relevance
    query: Java 后端
    threshold: 0.5
    drop_below: false
```

- 新增列自动追加到各输出格式；LLM 输出列不能用于 `unique_by`（加载阶段直接报错）；
- 分类 / 打分已经判掉的行不再送后续调用；已填字段和行会跳过，减少 token；
- 摘要、标签不需要新机制：就是普通抽取字段，`tags` 用 `array`，CSV 里按 `" | "` 拼接。

---

## 3. 本地模型自动启停

### 3.1 行为

- 只对回环地址（`127.0.0.1` / `localhost` / `::1`）生效；
- 启动前先探活：服务已经开着就直接沿用，**不会接管**；
- 退出时只停本进程拉起的那个进程；手动 `Start.bat` 开的服务不会被误杀；
- CLI 在命令结束的 `finally` 里停止，GUI 在关闭窗口时停止；`LLM_AUTOSTOP=0` 时保留；
- API / 计划任务可能并发起多个 CLI 进程，这类场景建议 `LLM_AUTOSTART=0`，由外部统一管理共享服务。

### 3.2 配置示例

```env
LLM_AUTOSTART=1
LLM_AUTOSTOP=1
LLM_SERVER_CMD=D:\path\to\llama-server.exe
LLM_SERVER_ARGS=["-m","D:\\models\\your-model.gguf","--host","127.0.0.1","--port","8080","--alias","your-model","-np","1"]
LLM_SERVER_CWD=D:\path\to\llama.cpp\bin
LLM_SERVER_START_TIMEOUT=120
LLM_SERVER_STOP_TIMEOUT=10
```

参数优先用 JSON 数组（`.env` 里写成一行），避免 Windows 路径和引号被拆错。

### 3.3 实测

本机 llama.cpp b13070 + Qwen4-35B-A3B（`127.0.0.1:8080`）：

- 自动拉起约 4–5 秒就绪；
- 查询 / 去重 / 规则建议结束后进程退出，端口释放；
- 先手动开服务再跑 CLI 时显示“沿用现有进程”，退出后端口仍开。

---

## 4. 本轮新增（2026-12-09）

### 4.1 搜索词扩展 + 多查询抓取

**目标**：一个关键词抓不全时，让模型给出同义词 / 上位词 / 英文写法，逐个查询抓取并合并结果。

**流程**：

1. `run --llm-expand` 先把原关键词交给 `rewrite_query`；
2. 原词永远排第一，扩展词去重、去空、限制长度，最多 `--llm-expand-max` 条；
3. 每个查询创建一个 `Spider`，共享同一个 `Fetcher`、`Pipeline`、失败清单和 LLM 增强器；
4. 每轮统计用 `Stats.merge()` 合并；`--limit` 按“总量还差多少”分配；
5. 任一查询熔断（连续失败达到上限）即停止后续查询；
6. 扩展失败只记一条警告，继续用原词跑，不影响抓取。

**命令**：

```powershell
python launcher_gui.py --cli run jobs --keyword "Java 后端" --llm-expand --llm-expand-max 3
```

**参数与边界**：

| 参数 | 说明 |
|---|---|
| `--llm-expand` | 显式开启；会强制 `LLM_ENABLED=1`，但不要求站点配 `llm:` |
| `--llm-expand-max N` | 含原词最多跑几个查询，默认 3；`1` 等于不扩展、也不调用模型 |
| `--no-llm` | 优先于 `--llm-expand`，只跑原词 |
| 站点要求 | `start_urls` 必须含 `{keyword}`，否则给出提示并忽略 |

**输出**：摘要多一行 `查询数 : N（多查询合并统计）`；列表页、写入条目、去重、详情页、失败次数都是合并值；
变更检测用合并后的快照（任一轮有页面错误则本轮不建立新基线，避免误报）。

**代码入口**：`crawler/cli.py` 的 `_expand_queries()` 与 `_cmd_run()` 内的查询循环；
`crawler/spider.py` 的 `Stats.merge()`。

### 4.2 摘要 / 标签 / 语义去重

#### 摘要与标签

不需要新能力，直接写进 `llm.extract.fields`：

```yaml
llm:
  allow_content: true
  extract:
    fields:
      summary: 一句话摘要（不超过 60 字）
      tags: {description: 3–5 个主题标签, type: array}
```

适合场景：抓完直接给下游做检索、分类、简报；`summary` 是短文本，`tags` 是数组，
JSONL 保留结构，CSV 用 `" | "` 拼接。

#### 语义去重

**为什么不做“整表送模型”**：两两比较的 token 账单随条数平方增长；几百条就会烧掉预算。

**流程**：

1. **精确分组**：文本去掉标点 / 空白、转小写后完全相同 → 直接判重；
2. **候选分块**：对剩余条目做中文 bigram + 英文词的 Jaccard 相似度，
   用倒排表 + 共现计数只比较“共现够多”的对，避免 O(n²)；相似度 ≥ `--threshold` 的连成一块；
3. **模型复核**：每个候选块单独一次调用，只回答“这块里哪些是同一条”；
4. **降级**：模型失败时只保留精确重复，宁可漏掉近重复，也不制造误删；
5. **输出**：默认只出报告；`--keep` 写出去重后的 JSONL（每组保留第一条）。

**命令**：

```powershell
# 出报告（默认字段：全部文本列，排除以下划线开头的内部列）
python launcher_gui.py --cli dedupe data/jobs.jsonl --fields title,company --output data/jobs.dups.json

# 写去重后的 JSONL
python launcher_gui.py --cli dedupe data/jobs.jsonl --fields title,company --keep data/jobs.dedup.jsonl

# 不调用模型，只做归一化后的精确去重
python launcher_gui.py --cli dedupe data/jobs.jsonl --no-llm
```

**参数**：

| 参数 | 说明 |
|---|---|
| `path` | CSV / TSV / JSONL / JSON 数组；按扩展名自动识别 |
| `--id-field` | 唯一标识字段；默认依次尝试 `url` / `link` / `_url` / `id` / `key` / 行号 |
| `--fields` | 参与比较的列，逗号分隔；默认全部文本 / 数字列（跳过 `_` 开头的内部列） |
| `--threshold` | 规则预筛阈值 0–1，默认 0.45；越低送模型的候选越多、越贵 |
| `--max-items` | 最多比较多少条 |
| `--no-llm` | 只做精确去重 |
| `--output` | 重复组报告 JSON |
| `--keep` | 去重后的 JSONL |
| `--json` | 报告直接打到标准输出 |

报告结构：

```json
{
  "file": "data/jobs.jsonl",
  "items": 120,
  "duplicates": 7,
  "groups": [
    {"keys": ["https://x/1", "https://x/2"], "method": "llm", "reason": "同一职位"}
  ],
  "candidate_blocks": 3,
  "llm_failed": 0
}
```

`method` 为 `rule`（归一化后相同）或 `llm`（模型判定）。

**代码入口**：`crawler/llm_client/dedupe.py`；提示词与 schema 在 `prompts.py` / `schemas.py`；
CLI 在 `crawler/cli.py` 的 `_cmd_dedupe()`。

### 4.3 解析规则建议

**目标**：给一个新站点时，不用从浏览器 Elements 里一个个复制选择器。

**流程**：

1. 抓样例页（可用已有站点的请求头 / 登录态 / 渲染设置）；
2. 把 HTML 压成骨架：只保留标签、`id`、`class`、`role`、链接、少量叶子文本；
   丢掉 `script` / `style` / `svg` 等；连续同类兄弟节点折叠成“同类节点 N 个”；
3. 模型返回 `container`、字段选择器（`text` / `href` / `src` / `html`）、`next`；
4. **真实页面校验**：用 `ListRule.parse` 编译选择器，再跑爬虫自己的 `extract_items` 和
   `find_next_url`，得到命中条数、每个字段的填充数、下一页地址；
5. 只有校验通过才打印 YAML（`--json` 会保留失败原因和片段，`--output` 在失败时不写文件）；
   校验失败返回非零并说明原因。

**命令**：

```powershell
# 直接给样例页
python launcher_gui.py --cli suggest "https://example.com/jobs" --key jobs

# 借用已有站点的请求设置 / 登录态，并从站点入口取地址
python launcher_gui.py --cli suggest --site jobs

# 写到文件，人工确认后再粘进 sites.yaml
python launcher_gui.py --cli suggest "https://example.com/jobs" --key jobs --output config/jobs.suggested.yaml
```

**参数**：

| 参数 | 说明 |
|---|---|
| `url` | 样例页地址；给了 `--site` 时可省略 |
| `--site` | 用已有站点的配置抓取，并把现有容器 / 字段作为参考 |
| `--key` | 输出片段里的站点 key，默认 `new_site` |
| `--name` | 站点显示名 |
| `--max-chars` | 发给模型的骨架长度上限，默认 12000 |
| `--json` | 输出结构化结果（含 `yaml` 字段） |
| `--output` | 写入 YAML 文件；校验不通过时不写 |
| `--no-robots` / `--user-agent` | 临时覆盖请求行为 |

**边界**：

- 只打印 / 写文件，**不会自动修改** `sites.yaml`；
- 地址里还有 `{keyword}` / `{page}` 占位符时拒绝执行，要求给一个具体页面；
- 目前只支持 HTML 列表页，JSON 接口源还没有点路径建议。

**代码入口**：`crawler/rule_suggest.py`（骨架化、校验、YAML）；模型调用在
`crawler/llm_client/features.py` 的 `suggest_selectors()`；CLI 在 `_cmd_suggest()`。

---

## 5. 成本控制与降级汇总

| 能力 | 调用粒度 | 成本控制 | 失败时 |
|---|---|---|---|
| 字段抽取 / 分类 / 打分 | 一页一批 / 详情逐条 | 批量、稳定编号、缓存、跳过已填字段和被过滤行 | 保留原值，记一次降级 |
| 搜索词扩展 | 每次运行一次 | 最多 N 条、去重、长度限制 | 只跑原词 |
| 语义去重 | 每个候选块一次 | 规则预筛、倒排表限流、块大小上限 12 | 只保留精确重复 |
| 解析规则建议 | 每次命令一次 | 骨架长度上限；重复节点折叠 | 返回非零，不改配置 |

客户端层的统一保障：并发信号量、RPM 滑动窗口、429/5xx/超时指数退避、熔断、
每日 token 预算、SQLite 缓存（TTL）、解析失败也计 token。

---

## 6. 测试与验证

### 6.1 自动化

```powershell
powershell -ExecutionPolicy Bypass -File tools\check.ps1
```

结果：compileall 通过、ruff 通过、**当轮 805 个离线测试全部通过**（本轮新增 34 个；当前 841 个）：

- `tests/test_llm_dedupe.py`：精确分组、相似度分块、模型复核、数字编号映射、
  模型失败降级、`dedupe --no-llm` / 报告 / `--keep`；
- `tests/test_rule_suggest.py`：骨架压缩、脚本剔除、字符上限、选择器校验、
  非法选择器、下一页失败降级、YAML 片段、`suggest` 命令；
- `tests/test_llm_expand.py`：`Stats.merge`、查询扩展顺序 / 上限 / 失败回退、
  多查询编排、熔断即停。

全部测试离线：本地 HTTP、mock 客户端，不联网、不产生真实费用。

### 6.2 本机实测（llama.cpp + Qwen4-35B-A3B）

| 场景 | 结果 |
|---|---|
| `dedupe` 4 条招聘数据 | 1 个重复组、可删 2 条；803 tokens / 9.2s；模型自动拉起并停止 |
| `suggest` 本地页面 | 骨架 543 字符；容器命中 3 条；4 个字段全部填充；下一页解析正确；745 tokens / 5.5s |
| `run --llm-expand` | 扩展出 2 个查询；`--limit 4` 跨查询生效（3 + 1）；427 tokens / 4.9s；2 个列表页 |

实测中发现本地模型会把编号重排成 `1/2/3`，已加“数字编号 → 原始 key”的容错映射并补回归测试。

---

## 7. 文件清单

### 新增（AI 接入相关，含上一轮 LLM 层）

| 文件 | 作用 |
|---|---|
| `crawler/llm_client/`（含 10 个模块） | 统一 LLM 客户端层、缓存、指标、提示词、钩子、本地进程管理、语义去重 |
| `crawler/rule_suggest.py` | HTML 骨架化、选择器校验、YAML 片段 |
| `tests/test_llm_*.py`（5 个）+ `tests/test_llm_dedupe.py`、`tests/test_llm_expand.py`、`tests/test_rule_suggest.py` | 客户端 / 配置 / 功能 / 钩子 / 本地进程 / 去重 / 扩展 / 规则建议 |
| `.env.example` | LLM 配置示例 |

### 本轮修改

| 文件 | 改动 |
|---|---|
| `crawler/cli.py` | `--llm-expand` / `--llm-expand-max`、多查询循环、`dedupe`、`suggest` |
| `crawler/spider.py` | `Stats.merge()`（多查询统计合并） |
| `crawler/llm_client/prompts.py` | 去重 / 规则建议提示词，`PROMPT_VERSION` 升级 |
| `crawler/llm_client/schemas.py` | 去重 / 规则建议 JSON Schema |
| `crawler/llm_client/features.py` | `suggest_selectors()` |
| `crawler/llm_client/__init__.py` | 导出新能力 |
| `README.md` | 新命令、摘要 / 标签用法、成本边界 |
| `CHANGELOG.md` / `DEVLOG.md` | 面向使用者 / 开发者的本轮记录 |
| `AGENTS.md` / `docs/维护者手册.md` | 代码地图、测试数、文档索引 |

---

## 8. 使用示例：从零接一个新站点

```powershell
# 1. 先看看模型建议的规则（不写入配置）
python launcher_gui.py --cli suggest "https://example.com/jobs" --key jobs --profile local

# 2. 把打印出的片段粘进 config/sites.yaml，按需补 next / detail / unique_by

# 3. 验证选择器
python launcher_gui.py --cli check jobs

# 4. 小范围试跑
python launcher_gui.py --cli run jobs --limit 5 --dry-run

# 5. 正式抓取，关键词扩展 + 摘要 / 标签
python launcher_gui.py --cli run jobs --keyword "Java 后端" --llm-expand --llm --llm-allow-content

# 6. 对结果做语义去重
python launcher_gui.py --cli dedupe data/jobs.jsonl --fields title,company --keep data/jobs.dedup.jsonl
```

每一步都可以单独关掉 AI：`--no-llm`、`--llm-expand-max 1`、`dedupe --no-llm`。

---

## 9. 已知边界与后续可做

### 9.1 当前边界

- `dedupe` / `suggest` / `--llm-expand` 已接界面：`Ctrl+Shift+D`、`Ctrl+Shift+S`，以及抓取面板关键词行的「AI 扩展」；
- 语义去重不做跨候选块的全局聚类；跨块重复需要调低 `--threshold` 或分文件处理；
- `suggest` 只支持 HTML 列表页，不支持 JSON 接口源的点路径建议；
- `retry` 补跑只恢复解析字段，不重新调用 LLM；需要 AI 字段时重跑整站；
- 云端 DeepSeek 尚未实测，本地 llama.cpp 已实测通过；
- `dedupe` / `suggest` 是显式命令，不受 `LLM_FEATURES` 门控，`--no-llm` / `--profile` 控制连接。

### 9.2 还可以用 AI 做什么（按性价比排序）

| 方向 | 价值 | 成本 | 状态 |
|---|---|---|---|
| 异常页面识别（验证码页 / 登录页 / 空列表 / 风控页） | 高：提前停，省时间，告警更准 | 低：一页一次或规则 + 小模型 | 未做，建议下一轮 |
| 抓取结果质量巡检（缺失字段、明显错位、脏数据） | 中高：直接提升可用性 | 低：复用抽取 / 分类 | 未做 |
| 详情页批量抽取 | 中：减少详情页调用次数 | 中：需要新的“详情合并后、写盘前”页面钩子 | 未做 |
| 智能翻页判断（是否还有下一页 / 是否重复页） | 中：对结构不规则的站点有用 | 中：每页一次调用 | 未做 |
| 结果聚类 / 主题报告 | 中：适合做日报、选题 | 中：需要聚类 + 汇总两次调用 | 未做 |
| JSON 接口源的点路径建议 | 中：补齐 `suggest` 的另一半 | 中：需要接口样本结构 | 未做 |
| 反爬提示（只提示，不绕过） | 低中：帮助调整频率 / Header | 低 | 未做，且受项目边界约束 |

---

## 10. 维护提示

- 改提示词后同步升级 `crawler/llm_client/prompts.py` 的 `PROMPT_VERSION`，旧缓存会自动失效；
- 改配置格式或落盘格式前先看 `DEVLOG.md` §2 与当前基线，不要凭记忆改；
- 新增依赖要同步 `requirements.txt`、`build_exe.ps1` 的 import 检查列表、CI 安装步骤；
- 测试必须离线：用本地 HTTP / mock，不要引入需要外网的用例；
- 版本号由项目负责人敲定，不要自行升版；发版时六处同步见 `AGENTS.md` §7。

---

## 11. 换会话继续

需要换聊天 / 上下文压缩后接着做时，先看 [会话交接日志.md](会话交接日志.md)：
里面有当前快照、最新一条会话记录、验证命令、已知边界和下一步；新会话可以直接粘贴其中的开场提示。
