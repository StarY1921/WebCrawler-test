"""命令行入口：run / list / check / retry。

四个命令各有明确用途：

    list   看看配了哪些站点
    check  抓起始页并打印命中条数 + 首条样例，用来验证选择器（最常用）
    run    正式抓取并落盘
    retry  只补跑失败清单里的详情页，按唯一键回写已有输出

把 check 单独做出来，是因为新手 80% 的时间耗在"为什么一条都没抓到"上。
先 check 再 run，比直接跑完看空 CSV 高效得多。
"""

from __future__ import annotations

import argparse
import csv
import getpass
import json
import logging
import os
import sqlite3
import sys
import threading
import time
import unicodedata
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .account_flow import prepare_account_states
from .account_login import AccountLoginError, LoginNeedsHuman, auto_login
from .accounts import (
    AccountError,
    delete_account,
    import_account,
    list_accounts,
    load_account,
    parse_accounts_file,
    read_import_file,
    set_primary,
    state_path,
)
from .config import (
    AppConfig,
    ConfigError,
    ExtractRule,
    ListRule,
    SiteConfig,
    SitemapRule,
    load_config,
)
from .config_check import (
    format_report_text as format_config_report,
    inspect_config,
    report_json as config_report_json,
)
from .alerts import ALERT_MODES, AlertError, send_alert, should_alert
from .failures import FailureStore, failure_path
from .fetcher import FetchError, Fetcher
from .history import record_run
from .llm_client import (
    BatchScoreItem,
    DedupeItem,
    DedupeResult,
    LlmClient,
    LlmConfig,
    LlmConfigError,
    QueryRewriteRequest,
    apply_field_override,
    build_enricher,
    exact_groups,
    find_duplicate_groups,
    get_local_server,
    rewrite_query,
    score_relevance_batch,
    stop_local_server,
    suggest_selectors,
)
from .rule_suggest import format_yaml, outline_html, validate_suggestion
from .login import login_site, login_state_path, state_base_dir, state_cookies, state_summary
from .paths import bundled_root, resolve_config
from .pipeline import Pipeline, with_auto_dedupe
from .quality import format_quality_line
from .records import iter_records, read_records, record_identity, record_text, record_title
from .retry import merge_outputs, retry_all_failures
from .selector_check import format_report_text, run_selector_check
from .crawl_diagnostics import CrawlDiagnosis
from .runner import CrawlRequest, CrawlRunner, RunEvents
from .search import SearchIndex, build_match_query, default_index_path, parse_query
from .snapshot import diff_lines
from .storage_mysql import MysqlError
from .video import VideoDownloader, extract_bvid, is_bilibili_target

logger = logging.getLogger("crawler")


# ---------------------------------------------------------------------------
# 参数
# ---------------------------------------------------------------------------

# 让 -c/-v 既能写在子命令前，也能写在子命令后。
# default=SUPPRESS 是关键：子命令里没写时不要覆盖顶层的值。
_COMMON_AFTER = dict(default=argparse.SUPPRESS, help=argparse.SUPPRESS)


def _env_int(name: str, default: int) -> int:
    """读取整数环境变量；值非法时回退默认值，不让命令直接崩掉。"""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _parse_vars(pairs: Optional[list[str]]) -> Dict[str, str]:
    """把 --var oid=123 解析成 {"oid": "123"}；格式错误抛 ValueError。"""
    result: Dict[str, str] = {}
    for item in pairs or []:
        name, sep, value = str(item).partition("=")
        name = name.strip()
        if not sep or not name:
            raise ValueError(f"变量格式应为 NAME=VALUE：{item!r}")
        result[name] = value.strip()
    return result


def _add_mysql_args(parser: argparse.ArgumentParser, title: str) -> None:
    """给 run / retry 共用一组 MySQL 连接参数，默认值读环境变量。"""
    group = parser.add_argument_group(title)
    group.add_argument(
        "--mysql-host", default=os.environ.get("CRAWLER_MYSQL_HOST", "127.0.0.1"),
        help="MySQL 地址（默认 127.0.0.1）",
    )
    group.add_argument(
        "--mysql-port", type=int, default=_env_int("CRAWLER_MYSQL_PORT", 3306),
        help="MySQL 端口（默认 3306）",
    )
    group.add_argument(
        "--mysql-user", default=os.environ.get("CRAWLER_MYSQL_USER", "root"),
        help="MySQL 用户名（默认 root）",
    )
    group.add_argument(
        "--mysql-password", default=os.environ.get("CRAWLER_MYSQL_PASSWORD", ""),
        help="MySQL 密码（也可用环境变量 CRAWLER_MYSQL_PASSWORD）",
    )
    group.add_argument(
        "--mysql-database", default=os.environ.get("CRAWLER_MYSQL_DATABASE", "webcrawler"),
        help="数据库名（默认 webcrawler）",
    )
    group.add_argument(
        "--mysql-table", default=os.environ.get("CRAWLER_MYSQL_TABLE", "crawler_items"),
        help="表名（默认 crawler_items）",
    )
    group.add_argument(
        "--mysql-no-create-db", action="store_true",
        help="不自动创建数据库（默认会自动建库）",
    )


def _add_account_args(parser: argparse.ArgumentParser) -> None:
    """run / check / retry / refresh 共用账号保底参数。"""
    parser.add_argument(
        "--account", action="append", metavar="NAME",
        help="指定账号，可重复；第一个是主账号，其余按顺序保底",
    )
    parser.add_argument(
        "--no-auto-login", action="store_true",
        help="登录态失效时不使用保存的账号密码自动登录",
    )
    parser.add_argument(
        "--no-accounts", action="store_true",
        help="忽略账号库，只用 --storage-state / 默认登录态",
    )


def _add_run_source_args(parser: argparse.ArgumentParser) -> None:
    """内部参数：谁触发了这次运行（运行历史 / 任务健康面板用）。"""
    parser.add_argument(
        "--run-source", choices=("cli", "gui", "scheduled", "api"), default="cli",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--task-name", default="", help=argparse.SUPPRESS,
    )


def _add_llm_args(parser: argparse.ArgumentParser) -> None:
    """run 的 LLM 增强参数；连接信息仍走 .env / 环境变量。"""
    group = parser.add_argument_group("LLM 增强（可选，默认关闭）")
    group.add_argument(
        "--llm", action="store_true",
        help="启用站点 YAML 里 llm: 配置的抽取 / 分类 / 打分",
    )
    group.add_argument(
        "--no-llm", action="store_true",
        help="强制关闭 LLM 增强（优先于 --llm 和 .env）",
    )
    group.add_argument(
        "--llm-profile", choices=("cloud", "local"),
        help="切换云端 / 本地模型预设（本地默认 Ollama 11434）",
    )
    group.add_argument(
        "--llm-fields", metavar="NAME[:说明],...",
        help="临时覆盖站点抽取字段，例如 company:公司,salary:薪资",
    )
    group.add_argument(
        "--llm-allow-content", action="store_true",
        help="允许把网页正文发给模型；不写则看 LLM_ALLOW_CONTENT / 站点 llm.allow_content",
    )
    group.add_argument(
        "--llm-expand", action="store_true",
        help="用模型把关键词扩展成多个查询，逐个抓取并合并结果与统计",
    )
    group.add_argument(
        "--llm-expand-max", type=int, default=3, metavar="N",
        help="扩展后最多跑几个查询（含原词，默认 3）",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crawler",
        description="星 STARRY · 配置化网页爬虫：YAML 描述站点，支持翻页、详情页、去重、CSV/JSONL 输出。",
    )
    parser.add_argument(
        "-c", "--config", default=None,
        help="站点配置文件（默认 exe 旁的 config/sites.yaml；缺失时自动复制内置配置）",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="输出调试日志")
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )

    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="按站点配置执行一次抓取")
    run.add_argument("site", help="站点 key（sites 下的名字）")
    run.add_argument("-o", "--out", help="输出路径前缀，默认取站点配置里的 output")
    run.add_argument(
        "-f", "--format", choices=("csv", "jsonl", "sqlite", "mysql", "xlsx", "both", "all"),
        default="both",
        help="输出格式（both=csv+jsonl，all=再加 sqlite/xlsx；sqlite / mysql 支持跨次去重）",
    )
    run.add_argument("--max-pages", type=int, help="覆盖站点的 max_pages")
    run.add_argument("--limit", type=int, help="最多写入多少条，到量即停")
    run.add_argument("--keyword", help="关键词，替换 start_urls 里的 {keyword} 占位符")
    run.add_argument(
        "--var", action="append", metavar="NAME=VALUE",
        help="覆盖站点自定义变量，如 --var oid=123（可重复）",
    )
    run.add_argument(
        "--no-cache", action="store_true",
        help="关闭 304 本地缓存（默认开启：重复抓取只传验证器，内容没变就不重下正文）",
    )
    run.add_argument(
        "--auto-dedupe", action="store_true",
        help="有 unique_by 的站点额外写一份 SQLite，跨次运行跳过已抓条目",
    )
    run.add_argument(
        "--sitemap", metavar="URL",
        help="实验：临时改用 sitemap 模式，把它列出的每个网址当一页抽取",
    )
    run.add_argument(
        "--extract", action="store_true",
        help="实验：给每条数据补 _text（正文）与 _markdown 两列，适合喂给大模型",
    )
    _add_llm_args(run)
    run.add_argument("--webhook", help="运行结束发送告警的 Webhook 地址")
    run.add_argument(
        "--alert-on", choices=ALERT_MODES, default="fail",
        help="告警条件：fail=失败或没有新数据，error=有错误，empty=没有新数据，"
        "changed=有新增或内容变化，always=每次，never=从不",
    )
    run.add_argument("--delay", type=float, help="覆盖请求间隔（秒）")
    run.add_argument(
        "--concurrency", type=int, metavar="N",
        help="详情页并发数 1–4（默认 1；列表页始终顺序翻页）",
    )
    run.add_argument("--jitter", type=float, help="覆盖随机抖动上限（秒）")
    run.add_argument(
        "--no-robots", action="store_true",
        help="忽略 robots.txt（仅在你确认有权抓取时使用）",
    )
    run.add_argument("--user-agent", help="覆盖 User-Agent")
    run.add_argument(
        "--storage-state",
        help="登录态 JSON（crawler login 生成）；默认自动使用 data/<站点>.storage.json",
    )
    _add_account_args(run)
    _add_run_source_args(run)
    run.add_argument(
        "--ua-pool", action="append", metavar="UA",
        help="UA 池，可重复；按请求随机切换（与 --user-agent 同时给出时以单个 UA 为准）",
    )
    run.add_argument(
        "--proxy-pool", action="append", metavar="URL",
        help="代理池，可重复；按请求轮换，例如 http://127.0.0.1:7890",
    )

    _add_mysql_args(run, "MySQL 输出（-f mysql 时使用）")

    run.add_argument(
        "--dry-run", action="store_true",
        help="只打印结果、不写文件，用来快速验证选择器（建议配合 --limit）",
    )
    run.add_argument("-c", "--config", **_COMMON_AFTER)
    run.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    download = sub.add_parser(
        "download",
        help="下载视频：B 站 BV 号 / 媒体直链 / 网页视频（内置，不依赖外部工具）",
    )
    download.add_argument(
        "targets", nargs="*",
        help="BV 号、视频页链接或媒体直链；也可用 --from 从抓取结果里读",
    )
    download.add_argument(
        "--from", dest="from_file", metavar="FILE",
        help="从 JSONL / CSV / 文本读取地址（优先取 video_url、video、url、bvid 字段）",
    )
    download.add_argument(
        "-o", "--out", default="data/videos", help="下载目录（默认 data/videos）",
    )
    download.add_argument("--limit", type=int, default=0, help="最多下载几条")
    download.add_argument(
        "--qn", type=int, default=80,
        help="B 站首选清晰度（默认 80=1080P；渐进式单文件通常最高 720P）",
    )
    download.add_argument(
        "--max-size-mb", type=int, default=0, help="单个文件大小上限（MB，0 不限）",
    )
    download.add_argument(
        "--no-scan", action="store_true",
        help="不抓网页找视频地址，只处理 BV 号与媒体直链",
    )
    download.add_argument(
        "--overwrite", action="store_true", help="同名文件覆盖而不是跳过",
    )
    download.add_argument(
        "--engine", choices=("native", "ytdlp"), default="native",
        help="下载引擎：native=完全内置（默认）；ytdlp=显式使用可选接口",
    )
    download.add_argument(
        "--ytdlp", metavar="EXE", default="",
        help="yt-dlp 可执行文件路径；留空时用已安装的 yt_dlp Python 模块",
    )
    download.add_argument(
        "--storage-state",
        help="登录态 JSON（crawler login 生成）；默认自动找 data/bilibili_*.storage.json",
    )
    download.add_argument(
        "--no-robots", action="store_true", help="忽略 robots.txt（仅抓公开页面时按需使用）",
    )
    download.add_argument(
        "--delay", type=float, default=1.0, help="同域名请求间隔（默认 1 秒）",
    )
    download.add_argument(
        "--dry-run", action="store_true", help="只列出将下载的条目，不联网",
    )
    download.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    listing = sub.add_parser("list", help="列出所有已配置站点")
    listing.add_argument("-c", "--config", **_COMMON_AFTER)
    listing.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    llm_query = sub.add_parser("llm-query", help="用 LLM 改写 / 扩展搜索词")
    llm_query.add_argument("query", help="原始搜索词或一句话")
    llm_query.add_argument("--context", default="", help="目标站点 / 背景，可选")
    llm_query.add_argument("--max", type=int, default=5, help="最多返回几条（默认 5）")
    llm_query.add_argument(
        "--profile", choices=("cloud", "local"), help="临时切换云端 / 本地模型预设"
    )
    llm_query.add_argument("--json", action="store_true", help="以 JSON 输出")
    llm_query.add_argument("-c", "--config", **_COMMON_AFTER)
    llm_query.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    config_check = sub.add_parser(
        "check-config", help="静态体检：不联网检查站点配置与本地文件"
    )
    config_check.add_argument(
        "--strict", action="store_true", help="有警告也返回非零退出码（适合 CI）"
    )
    config_check.add_argument("--json", action="store_true", help="以 JSON 输出")
    config_check.add_argument("-c", "--config", **_COMMON_AFTER)
    config_check.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS
    )

    check = sub.add_parser("check", help="抓起始页并检查选择器命中情况")
    check.add_argument("site", help="站点 key")
    check.add_argument("--show", type=int, default=3, help="展示前几条样例（默认 3）")
    check.add_argument("--url", help="指定样例页面；仅配置 sitemap 时默认取其中第一个匹配页面")
    check.add_argument("--keyword", help="关键词，替换 start_urls 里的 {keyword}")
    check.add_argument(
        "--var", action="append", metavar="NAME=VALUE",
        help="覆盖站点自定义变量，如 --var oid=123（可重复）",
    )
    check.add_argument("--no-robots", action="store_true", help="忽略 robots.txt")
    check.add_argument("--user-agent", help="覆盖 User-Agent")
    check.add_argument(
        "--storage-state",
        help="登录态 JSON（crawler login 生成）；默认自动使用 data/<站点>.storage.json",
    )
    _add_account_args(check)
    check.add_argument(
        "--ua-pool", action="append", metavar="UA",
        help="UA 池，可重复；按请求随机切换",
    )
    check.add_argument(
        "--proxy-pool", action="append", metavar="URL",
        help="代理池，可重复；按请求轮换",
    )
    check.add_argument("-c", "--config", **_COMMON_AFTER)
    check.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    retry = sub.add_parser("retry", help="只补跑失败清单里的详情页 / 列表页")
    retry.add_argument("site", help="站点 key")
    retry.add_argument("-o", "--out", help="输出路径前缀；默认与上次相同")
    retry.add_argument("--limit", type=int, help="本次最多补跑多少条")
    retry.add_argument("--delay", type=float, help="覆盖请求间隔（秒）")
    retry.add_argument("--no-robots", action="store_true", help="忽略 robots.txt")
    retry.add_argument("--user-agent", help="覆盖 User-Agent")
    retry.add_argument(
        "--storage-state",
        help="登录态 JSON；不填时自动使用 data/<站点>.storage.json",
    )
    _add_account_args(retry)
    _add_run_source_args(retry)
    retry.add_argument(
        "--mysql", action="store_true",
        help="同时把补跑结果写回 MySQL（-f mysql 的任务用）",
    )
    _add_mysql_args(retry, "MySQL 回写（--mysql 时使用）")
    retry.add_argument("-c", "--config", **_COMMON_AFTER)
    retry.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    login = sub.add_parser("login", help="打开浏览器手动登录，保存 Cookie 供后续抓取使用")
    login.add_argument("site", help="站点 key")
    login.add_argument("--url", help="要打开的登录页；默认取首个起始网址或 sitemap 地址")
    login.add_argument(
        "-o", "--out",
        help="登录态保存路径；默认 data/<站点>.storage.json",
    )
    login.add_argument("--timeout", type=float, default=600.0, help="等待登录的最长秒数（默认 600）")
    login.add_argument("-c", "--config", **_COMMON_AFTER)
    login.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    refresh = sub.add_parser("refresh", help="用登录态访问一次站点，刷新 Cookie 并回写")
    refresh.add_argument("site", help="站点 key")
    refresh.add_argument("--url", help="用于保活的地址；默认取首个起始网址或 sitemap 地址")
    refresh.add_argument("--delay", type=float, help="覆盖请求间隔（秒）")
    refresh.add_argument("--no-robots", action="store_true", help="忽略 robots.txt")
    refresh.add_argument("--user-agent", help="覆盖 User-Agent")
    refresh.add_argument(
        "--storage-state",
        help="登录态 JSON；不填时自动使用 data/<站点>.storage.json",
    )
    _add_account_args(refresh)
    _add_run_source_args(refresh)
    refresh.add_argument("-c", "--config", **_COMMON_AFTER)
    refresh.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    cookies = sub.add_parser("cookies", help="查看登录态里的全部 Cookie（默认打码）")
    cookies.add_argument("site", help="站点 key")
    cookies.add_argument(
        "--show-values", action="store_true",
        help="显示明文 Cookie 值（会出现在终端历史里，谨慎使用）",
    )
    cookies.add_argument("--json", action="store_true", help="以 JSON 输出")
    cookies.add_argument(
        "--storage-state",
        help="指定登录态 JSON；默认自动使用 data/<站点>.storage.json",
    )
    cookies.add_argument("-c", "--config", **_COMMON_AFTER)
    cookies.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    accounts = sub.add_parser(
        "accounts", help="账号库：导入 Cookie / 账号密码、设置主账号、自动登录"
    )
    accounts.add_argument(
        "action",
        choices=("list", "import", "remove", "use", "login"),
        help="list=列表，import=导入，remove=删除，use=设为主账号，"
        "login=立即自动登录（遇到验证码可加 --takeover 人工完成）",
    )
    accounts.add_argument("site", help="站点 key")
    accounts.add_argument("name", nargs="?", help="账号名（也可用 --name）")
    accounts.add_argument("--name", dest="name_option", help="账号名")
    accounts.add_argument("--username", help="账号用户名（导入时使用）")
    accounts.add_argument(
        "--password", help="账号密码（不推荐：会进终端历史；建议改用 --password-stdin）"
    )
    accounts.add_argument(
        "--password-stdin", action="store_true", help="从标准输入读一行密码"
    )
    accounts.add_argument(
        "--cookie", help='浏览器里的 Cookie 头，如 "SESSDATA=...; bili_jct=..."'
    )
    accounts.add_argument("--cookie-file", help="从文件读 Cookie 头或 cookies.txt")
    accounts.add_argument(
        "--state-file", help="导入已有的 Playwright storage_state JSON"
    )
    accounts.add_argument("--file", help="批量导入 JSON / CSV（name,username,password,cookie,note）")
    accounts.add_argument("--note", help="备注")
    accounts.add_argument(
        "--primary", action="store_true", help="导入后设为主账号"
    )
    accounts.add_argument(
        "--takeover", action="store_true",
        help="自动登录遇到验证码时打开可见浏览器，由你完成登录后保存登录态",
    )
    accounts.add_argument(
        "--timeout", type=float, default=300.0,
        help="人工接管等待登录的最长秒数（默认 300）",
    )
    accounts.add_argument("-c", "--config", **_COMMON_AFTER)
    accounts.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    tasks = sub.add_parser(
        "tasks", help="定时任务健康：上次运行、条数、失败与是否超期"
    )
    tasks.add_argument("--json", action="store_true", help="以 JSON 输出")
    tasks.add_argument(
        "--check-system", action="store_true",
        help="同时核对 Windows 计划任务是否存在（会调一次 PowerShell）",
    )
    tasks.add_argument("--webhook", help="有异常任务时发一条告警到这个地址")
    tasks.add_argument(
        "--alert-on", default="any",
        choices=("any", "fail", "stale", "missing", "never"),
        help="告警条件：any=任一异常（默认），fail=失败或任务缺失，"
        "stale=超期未运行，missing=计划任务不存在，never=不发",
    )
    tasks.add_argument(
        "--create-task", action="store_true",
        help="把这次巡检注册成每日 Windows 计划任务（需要同时给 --webhook）",
    )
    tasks.add_argument(
        "--task-time", default="09:00", help="巡检任务每天运行时间（默认 09:00）"
    )
    tasks.add_argument(
        "--task-title", default="任务巡检", help="巡检任务显示名称（默认「任务巡检」）"
    )
    tasks.add_argument("-c", "--config", **_COMMON_AFTER)
    tasks.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    api = sub.add_parser(
        "api", help="启动本地 HTTP API（只监听本机，Bearer 令牌鉴权）"
    )
    api.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    api.add_argument("--port", type=int, default=8799, help="监听端口（默认 8799）")
    api.add_argument("--token", default="", help="指定令牌；留空则读取/生成本机令牌文件")
    api.add_argument(
        "--print-token", action="store_true", help="只打印地址与令牌后退出"
    )
    api.add_argument("-c", "--config", **_COMMON_AFTER)
    api.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    config_cmd = sub.add_parser("config", help="站点配置导入 / 导出")
    config_cmd.add_argument(
        "action", choices=("export", "import"), help="export=导出，import=导入"
    )
    config_cmd.add_argument("path", nargs="?", help="导出目标或导入来源（YAML）")
    config_cmd.add_argument(
        "--replace", action="store_true", help="导入时整体替换，而不是按 key 合并"
    )
    config_cmd.add_argument(
        "--keep-existing", action="store_true", help="导入时保留同名站点，只添加新站点"
    )
    config_cmd.add_argument("-c", "--config", **_COMMON_AFTER)
    config_cmd.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    har = sub.add_parser("har", help="从浏览器导出的 HAR 文件生成站点配置（JSON 接口）")
    har.add_argument("file", help="HAR 文件路径（Network 面板右键 Save all as HAR with content）")
    har.add_argument(
        "--filter", default="", help="只保留地址包含该子串的请求，如 api.example.com/list"
    )
    har.add_argument("--limit", type=int, default=10, help="最多列出几个候选（默认 10）")
    har.add_argument("--json", action="store_true", help="以 JSON 输出候选")
    har.add_argument("--write", metavar="KEY", help="把候选写成站点并合并进 sites.yaml")
    har.add_argument("--out", metavar="FILE", help="把候选写成独立的 YAML 站点文件")
    har.add_argument("--index", type=int, default=1, help="选第几个候选（从 1 开始，默认 1）")
    har.add_argument("--pages", type=int, default=1, help="地址带 {page} 时的页数上限")
    har.add_argument(
        "--secrets", action="store_true", help="保留 Cookie / Authorization 请求头"
    )
    har.add_argument("--name", help="站点显示名称")
    har.add_argument("-c", "--config", **_COMMON_AFTER)
    har.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    probe = sub.add_parser(
        "probe", help="用系统浏览器打开页面，捕获 XHR / JSON 接口并生成站点配置"
    )
    probe.add_argument("url", help="要打开的页面地址")
    probe.add_argument(
        "--wait", type=float, default=2.0, help="页面加载后额外等待秒数（默认 2）"
    )
    probe.add_argument(
        "--filter", default="", help="只保留地址包含该子串的请求"
    )
    probe.add_argument("--limit", type=int, default=10, help="最多列出几个候选（默认 10）")
    probe.add_argument("--json", action="store_true", help="以 JSON 输出候选")
    probe.add_argument("--write", metavar="KEY", help="把候选写成站点并合并进 sites.yaml")
    probe.add_argument("--out", metavar="FILE", help="把候选写成独立的 YAML 站点文件")
    probe.add_argument("--index", type=int, default=1, help="选第几个候选（从 1 开始）")
    probe.add_argument("--pages", type=int, default=1, help="地址带 {page} 时的页数上限")
    probe.add_argument(
        "--secrets", action="store_true", help="保留 Cookie / Authorization 请求头"
    )
    probe.add_argument("--name", help="站点显示名称")
    probe.add_argument("-c", "--config", **_COMMON_AFTER)
    probe.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    dedupe = sub.add_parser(
        "dedupe", help="对已有输出做语义去重：规则预筛候选，模型复核重复组"
    )
    dedupe.add_argument("path", help="CSV / JSONL 输出文件")
    dedupe.add_argument(
        "--id-field", help="唯一标识字段；默认依次尝试 url / link / id / 行号"
    )
    dedupe.add_argument(
        "--fields", help="参与比较的字段，逗号分隔；默认使用全部文本列"
    )
    dedupe.add_argument(
        "--threshold", type=float, default=0.45,
        help="规则预筛相似度阈值 0–1（默认 0.45；调低会送更多候选给模型）",
    )
    dedupe.add_argument("--max-items", type=int, help="最多比较多少条")
    dedupe.add_argument(
        "--no-llm", action="store_true", help="不调用模型，只做文本归一化后的精确去重"
    )
    dedupe.add_argument(
        "--profile", choices=("cloud", "local"), help="临时切换云端 / 本地模型预设"
    )
    dedupe.add_argument("--output", metavar="FILE", help="把重复组报告写成 JSON")
    dedupe.add_argument("--keep", metavar="FILE", help="写出删除后续重复后的 JSONL")
    dedupe.add_argument("--json", action="store_true", help="以 JSON 输出报告")
    dedupe.add_argument("-c", "--config", **_COMMON_AFTER)
    dedupe.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    search = sub.add_parser(
        "search", help="在已抓取的数据里做全文检索（本地索引，BM25 排序）"
    )
    search.add_argument("path", help="CSV / TSV / JSONL / JSON 数组")
    search.add_argument(
        "query",
        help="查询词；支持 \"短语\"、-排除、field:value（如 company:ACME）",
    )
    search.add_argument("--index", help="索引文件；默认 <文件名含扩展名>.search.sqlite")
    search.add_argument(
        "--rebuild", action="store_true", help="强制重建索引（源文件没变时默认复用）"
    )
    search.add_argument("--limit", type=int, default=10, help="返回条数（默认 10）")
    search.add_argument(
        "--fields", help="参与索引的字段，逗号分隔；默认全部文本 / 数字列"
    )
    search.add_argument(
        "--llm-rerank", type=int, metavar="N",
        help="用模型重排前 N 条（需要 LLM 配置；失败自动保留原排序）",
    )
    search.add_argument(
        "--profile", choices=("cloud", "local"), help="临时切换云端 / 本地模型预设"
    )
    search.add_argument("--json", action="store_true", help="以 JSON 输出")
    search.add_argument("-c", "--config", **_COMMON_AFTER)
    search.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    suggest = sub.add_parser(
        "suggest",
        help="抓一个页面，让模型建议列表解析规则（只打印 / 写文件，不自动应用）",
    )
    suggest.add_argument("url", nargs="?", help="样例页面地址；给了 --site 时可省略")
    suggest.add_argument(
        "--site", help="借用已有站点的请求设置 / 登录态抓取，并提供现有规则作参考"
    )
    suggest.add_argument("--key", default="new_site", help="输出片段里的站点 key")
    suggest.add_argument("--name", help="站点显示名称，默认同 key")
    suggest.add_argument(
        "--max-chars", type=int, default=12000, help="发给模型的页面骨架长度上限"
    )
    suggest.add_argument(
        "--profile", choices=("cloud", "local"), help="临时切换云端 / 本地模型预设"
    )
    suggest.add_argument("--json", action="store_true", help="以 JSON 输出建议")
    suggest.add_argument("--output", metavar="FILE", help="把 YAML 片段写入文件")
    suggest.add_argument(
        "--no-robots", action="store_true", help="忽略 robots.txt（仅在你确认有权抓取时使用）"
    )
    suggest.add_argument("--user-agent", help="覆盖 User-Agent")
    suggest.add_argument("-c", "--config", **_COMMON_AFTER)
    suggest.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    templates = sub.add_parser(
        "templates",
        help="站点模板市场：列出 / 预览 / 添加 / 导入 / 导出模板，以及离线站点包",
    )
    templates.add_argument(
        "action",
        choices=("list", "show", "add", "import", "export", "import-pack", "export-pack"),
        help="list=列模板，show=看 YAML，add=添加到站点，"
        "import=导入模板文件/URL，export=把现有站点导出成模板，"
        "import-pack=导入离线站点包 zip，export-pack=把站点打成离线站点包",
    )
    templates.add_argument(
        "id", nargs="?",
        help="list=搜索词（可空），show/add=模板 id，import=文件路径或 URL，"
        "export / export-pack=站点 key，import-pack=zip 路径",
    )
    templates.add_argument(
        "path", nargs="?", help="export 的输出文件，或 export-pack 的 zip"
    )
    templates.add_argument("--category", default="", help="按分类过滤（list）")
    templates.add_argument("--json", action="store_true", help="以 JSON 输出（list）")
    templates.add_argument("--key", help="add 时的站点 key，默认用模板 id")
    templates.add_argument(
        "--keep-existing", action="store_true", help="add 时同名站点不覆盖"
    )
    templates.add_argument("--name", help="export / export-pack 时的显示名称")
    templates.add_argument(
        "--fixtures",
        default="",
        help="export-pack 时的样本目录（HTML / JSON）；站点已配置 fixtures 时可省略",
    )
    templates.add_argument("-c", "--config", **_COMMON_AFTER)
    templates.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)

    return parser


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def _force_utf8_streams() -> None:
    """把被重定向的 stdout / stderr 切到 UTF-8。

    Windows 下管道 / 重定向时的默认编码是系统代码页（英文系统是 cp1252），
    打印中文或 emoji 会抛 UnicodeEncodeError（GitHub Actions 的 windows runner
    就是这样挂的）。真实控制台在 Python 3.6+ 本来就是 UTF-8（PEP 528），
    所以这里主要影响管道、日志与重定向到文件的场景。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            continue


# ---------------------------------------------------------------------------
# download
# ---------------------------------------------------------------------------

_DOWNLOAD_FIELDS = (
    "video_url", "video", "play_url", "media_url", "url", "link", "bvid",
)


def _read_download_targets(path: Path) -> List[str]:
    """从 JSONL / CSV / 文本读取待下载地址；解析不了的行按文本兜底。"""
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        values: List[str] = []
        for line in path.read_text(
            encoding="utf-8-sig", errors="replace"
        ).splitlines():
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            try:
                record = json.loads(text)
            except ValueError:
                values.append(text)
                continue
            if isinstance(record, dict):
                for name in _DOWNLOAD_FIELDS:
                    value = record.get(name)
                    if isinstance(value, str) and value.strip():
                        values.append(value.strip())
                        break
            elif isinstance(record, str):
                values.append(record)
        return values
    if suffix in (".csv", ".tsv"):
        values = []
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(
                handle, delimiter="\t" if suffix == ".tsv" else ","
            )
            for row in reader:
                for name in _DOWNLOAD_FIELDS:
                    value = str(row.get(name) or "").strip()
                    if value:
                        values.append(value)
                        break
        return values
    return [
        line.strip()
        for line in path.read_text(
            encoding="utf-8-sig", errors="replace"
        ).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _unique_targets(values: List[str]) -> List[str]:
    seen: set[str] = set()
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _default_download_state() -> str:
    """优先复用 B 站搜索的登录态，让需要登录的视频也能下载。"""
    base = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path.cwd()
    )
    for key in ("bilibili_video", "bilibili_search", "bilibili_search_links"):
        path = login_state_path(base, key)
        if path.is_file():
            return str(path)
    return ""


def _cmd_download(args: argparse.Namespace) -> int:
    """下载视频：B 站走内置接口，其它站点找页面里的媒体地址。"""
    values = list(args.targets or [])
    if args.from_file:
        source = Path(args.from_file).expanduser()
        if not source.is_file():
            print(f"读取失败：文件不存在 {source}", file=sys.stderr)
            return 2
        try:
            values += _read_download_targets(source)
        except OSError as exc:
            print(f"读取失败：{exc}", file=sys.stderr)
            return 2

    targets = _unique_targets(values)
    if not targets:
        print(
            "没有要下载的地址：给 BV 号 / 链接，或用 --from 指定抓取结果",
            file=sys.stderr,
        )
        return 2
    limit = max(0, int(args.limit or 0))
    if limit:
        targets = targets[:limit]
    out_dir = Path(args.out).expanduser()

    if args.dry_run:
        print(f"视频下载：去重后 {len(targets)} 条 → {out_dir}")
        for index, target in enumerate(targets, start=1):
            print(f"  {index}. {target}")
        print("（--dry-run：只列出，不联网）")
        return 0

    bili_only = all(extract_bvid(target) for target in targets)
    has_bili = any(is_bilibili_target(target) for target in targets)
    if has_bili and not args.no_robots:
        print(
            "提示：包含 B 站视频，按现有预设关闭本轮 robots 检查"
            "（api.bilibili.com 的 robots 禁止全部路径）",
            file=sys.stderr,
        )
    site = SiteConfig(
        key="video_download",
        name="视频下载",
        start_urls=["https://www.bilibili.com/"],
        list_rule=ListRule(container="body", fields={}),
        output=str(out_dir),
        respect_robots=False if (args.no_robots or has_bili) else True,
        headers={"Referer": "https://www.bilibili.com/"} if bili_only else {},
        delay=max(0.0, float(args.delay or 0)),
        timeout=30.0,
    )
    storage_state = args.storage_state or _default_download_state()
    max_size = max(0, int(args.max_size_mb or 0)) * 1024 * 1024
    print(f"视频下载：{len(targets)} 条 → {out_dir}")

    downloader: Optional[VideoDownloader] = None
    try:
        with Fetcher(site, logger=logger, storage_state=storage_state) as fetcher:
            downloader = VideoDownloader(
                fetcher,
                out_dir,
                logger=logger,
                qn=args.qn,
                max_size=max_size,
                scan_pages=not args.no_scan,
                overwrite=args.overwrite,
                engine=args.engine,
                ytdlp_command=args.ytdlp,
            )
            for index, target in enumerate(targets, start=1):
                if index > 1:
                    print()
                print(f"[{index}/{len(targets)}] {target}")
                path = downloader.handle(target)
                if path is not None:
                    print(f"  已保存：{path}")
    except KeyboardInterrupt:
        print(
            "\n已中断：已下载的文件保留，未完成的 .part 下次可续传",
            file=sys.stderr,
        )
        return 130
    except (FetchError, OSError, ValueError) as exc:
        print(f"下载失败：{exc}", file=sys.stderr)
        return 1

    if downloader is None:
        return 1
    print(downloader.summary())
    if downloader.errors:
        print("失败原因：", file=sys.stderr)
        for message in downloader.errors[:10]:
            print(f"  - {message}", file=sys.stderr)
    return 0 if downloader.failed == 0 else 1


def _cmd_llm_query(args: argparse.Namespace) -> int:
    """独立的小工具：不读站点配置，只调用一次搜索词改写。"""
    overrides = {"LLM_ENABLED": "1"}
    if getattr(args, "profile", None):
        overrides["LLM_PROFILE"] = str(args.profile)
    base_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path.cwd()
    )
    config = LlmConfig.from_env(overrides=overrides, base_dir=base_dir)
    if config.profile == "cloud" and not config.api_key:
        print(
            "未配置 LLM_API_KEY：请填写 .env，或加 --profile local 使用本地模型",
            file=sys.stderr,
        )
        return 2
    if config.autostart:
        try:
            get_local_server(config).ensure_started()
        except Exception as exc:  # noqa: BLE001 - 起不来就给出可读提示
            stop_local_server()
            print(f"本地模型启动失败：{exc}", file=sys.stderr)
            return 1
    try:
        client = LlmClient(config)
    except Exception as exc:  # noqa: BLE001 - 初始化失败给出可读提示
        stop_local_server()
        print(f"LLM 初始化失败：{exc}", file=sys.stderr)
        return 1
    try:
        result = rewrite_query(
            client,
            QueryRewriteRequest(
                query=str(args.query),
                context=str(getattr(args, "context", "") or ""),
                max_queries=max(1, int(getattr(args, "max", 5) or 5)),
            ),
        )
    finally:
        client.close()
        stop_local_server()
    if result is None:
        print("LLM 没有返回可用结果；请检查 .env 和模型服务", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(
            json.dumps(
                {"queries": result.queries, "reason": result.reason},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for query in result.queries:
            print(query)
    return 0


def _open_llm_client(
    args: argparse.Namespace, *, base_dir: Path, hint: str
) -> Tuple[Optional[LlmClient], int]:
    """按命令行参数创建 LLM 客户端；失败时返回 (None, 退出码)。"""
    overrides = {"LLM_ENABLED": "1"}
    if getattr(args, "profile", None):
        overrides["LLM_PROFILE"] = str(args.profile)
    try:
        config = LlmConfig.from_env(overrides=overrides, base_dir=base_dir)
    except Exception as exc:  # noqa: BLE001 - 配置错误给出可读提示
        print(f"LLM 配置失败：{exc}", file=sys.stderr)
        return None, 2
    if config.profile == "cloud" and not config.api_key:
        print(hint, file=sys.stderr)
        return None, 2
    if config.autostart:
        try:
            get_local_server(config).ensure_started()
        except Exception as exc:  # noqa: BLE001 - 起不来就给出可读提示
            stop_local_server()
            print(f"本地模型启动失败：{exc}", file=sys.stderr)
            return None, 1
    try:
        return LlmClient(config), 0
    except Exception as exc:  # noqa: BLE001
        stop_local_server()
        print(f"LLM 初始化失败：{exc}", file=sys.stderr)
        return None, 1


def _cmd_dedupe(args: argparse.Namespace) -> int:
    """对已有 CSV / JSONL 做语义去重；默认只出报告，不覆盖原文件。"""
    path = Path(str(args.path)).expanduser()
    if not path.exists():
        print(f"文件不存在：{path}", file=sys.stderr)
        return 2
    try:
        records = read_records(path)
    except (OSError, ValueError) as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 2
    if not records:
        print("文件里没有可比较的记录", file=sys.stderr)
        return 1

    fields = [
        item.strip()
        for item in str(getattr(args, "fields", "") or "").split(",")
        if item.strip()
    ]
    id_field = getattr(args, "id_field", None)
    items: List[DedupeItem] = []
    by_key: Dict[str, Dict[str, Any]] = {}
    for index, record in enumerate(records):
        key = record_identity(record, index, id_field)
        if key in by_key:
            suffix = 2
            while f"{key}-{suffix}" in by_key:
                suffix += 1
            key = f"{key}-{suffix}"
        by_key[key] = record
        items.append(
            DedupeItem(
                key=key,
                text=record_text(record, fields, limit=1200),
                title=record_title(record)[:200],
            )
        )
    max_items = getattr(args, "max_items", None)
    if max_items and max_items > 0:
        items = items[:max_items]
    threshold = float(getattr(args, "threshold", 0.45) or 0.45)

    base_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path.cwd()
    )
    client: Optional[LlmClient] = None
    if not getattr(args, "no_llm", False):
        client, code = _open_llm_client(
            args,
            base_dir=base_dir,
            hint="未配置 LLM_API_KEY：请填写 .env，或加 --profile local / --no-llm",
        )
        if client is None:
            return code

    try:
        if client is None:
            groups, _ = exact_groups(items)
            result = DedupeResult(groups=groups, exact=len(groups), checked=len(items))
        else:
            result = find_duplicate_groups(client, items, threshold=threshold)
    finally:
        if client is not None:
            client.close()
        stop_local_server()

    payload = {
        "file": str(path),
        "items": len(items),
        "duplicates": result.duplicates,
        "groups": [
            {"keys": group.keys, "method": group.method, "reason": group.reason}
            for group in result.groups
        ],
        "candidate_blocks": result.blocks,
        "llm_failed": result.failed,
    }
    if getattr(args, "keep", ""):
        dropped = set()
        for group in result.groups:
            dropped.update(group.keys[1:])
        keep_path = Path(str(args.keep)).expanduser()
        written = 0
        with keep_path.open("w", encoding="utf-8") as handle:
            for item in items:
                if item.key in dropped:
                    continue
                handle.write(
                    json.dumps(by_key.get(item.key, {}), ensure_ascii=False) + "\n"
                )
                written += 1
        print(f"去重后数据   : {written} 条 → {keep_path}")
    if getattr(args, "output", ""):
        out = Path(str(args.output)).expanduser()
        out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"重复组报告   : {out}")
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"比较条目     : {len(items)}")
    print(f"重复组       : {len(result.groups)}（可删 {result.duplicates} 条）")
    if client is not None:
        print(f"模型复核     : {result.blocks} 个候选块，失败 {result.failed}")
    for group in result.groups[:20]:
        line = f"- [{group.method}] {' | '.join(group.keys)}"
        if group.reason:
            line += f"  {group.reason}"
        print(line)
    if len(result.groups) > 20:
        print(f"… 其余 {len(result.groups) - 20} 组，用 --output 或 --json 查看")
    if not result.groups:
        print("没有发现重复；可用 --threshold 0.3 放宽候选，或确认 --fields 选对了列。")
    return 0


def _rerank_hits(
    client: LlmClient, query: str, hits: List[Any], top_n: int
) -> List[Any]:
    """用模型给前 N 条打相关性分并重排；失败时保留原顺序。"""
    selected = hits[: max(1, int(top_n or 0))]
    if not selected:
        return hits
    items = [
        BatchScoreItem(
            key=str(index),
            text=(hit.snippet or hit.title or "")[:1200],
            title=hit.title,
        )
        for index, hit in enumerate(selected)
    ]
    scores = score_relevance_batch(client, query, items)
    for index, hit in enumerate(selected):
        result = scores.get(str(index))
        if result is not None:
            hit.llm_score = result.score
    ranked = sorted(selected, key=lambda hit: hit.llm_score, reverse=True)
    return ranked + hits[len(selected):]


def _cmd_search(args: argparse.Namespace) -> int:
    """对已抓取的数据建本地索引并检索；默认复用索引，源文件变了才重建。"""
    path = Path(str(args.path)).expanduser()
    if not path.is_file():
        print(f"文件不存在或不是普通文件：{path}", file=sys.stderr)
        return 2
    fields = [
        item.strip()
        for item in str(getattr(args, "fields", "") or "").split(",")
        if item.strip()
    ]
    index_path = (
        Path(str(args.index)).expanduser()
        if getattr(args, "index", "")
        else default_index_path(path)
    )
    parsed = parse_query(str(getattr(args, "query", "") or ""))
    if not build_match_query(parsed):
        print(
            "查询里至少需要一个正向关键词；-排除 与 field:value 不能单独使用",
            file=sys.stderr,
        )
        return 2
    index = SearchIndex(index_path)
    rebuilt = False
    if getattr(args, "rebuild", False) or not index.is_fresh(path, fields):
        try:
            count = index.build(path, iter_records(path), fields or None)
        except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
            print(f"索引构建失败：{exc}", file=sys.stderr)
            return 1
        rebuilt = True
        print(f"索引已重建：{index_path}（{count} 条）", file=sys.stderr)

    try:
        outcome = index.search(
            parsed, limit=max(1, int(getattr(args, "limit", 10) or 10))
        )
    except (ValueError, sqlite3.Error) as exc:
        print(f"检索失败：{exc}", file=sys.stderr)
        return 1

    reranked = bool(getattr(args, "llm_rerank", 0))
    if reranked:
        base_dir = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else Path.cwd()
        )
        client, code = _open_llm_client(
            args,
            base_dir=base_dir,
            hint="未配置 LLM_API_KEY：请填写 .env，或加 --profile local",
        )
        if client is None:
            return code
        try:
            outcome.hits = _rerank_hits(
                client, parsed.raw, outcome.hits, int(args.llm_rerank)
            )
        finally:
            client.close()
            stop_local_server()

    if getattr(args, "json", False):
        payload = {
            "query": parsed.raw,
            "index": str(index_path),
            "rebuilt": rebuilt,
            "total": outcome.total,
            "relaxed": outcome.relaxed,
            "hits": [
                {
                    "score": hit.score,
                    "llm_score": hit.llm_score if reranked else None,
                    "title": hit.title,
                    "snippet": hit.snippet,
                    "key": hit.key,
                    "record": hit.record,
                }
                for hit in outcome.hits
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"索引         : {index_path}" + ("（本次重建）" if rebuilt else "（复用）"))
    print(f"查询         : {parsed.raw}")
    if outcome.relaxed:
        print("匹配         : 正向词已从 AND 放宽为 OR")
    print(f"命中         : {outcome.total} 条（显示 {len(outcome.hits)} 条）")
    for number, hit in enumerate(outcome.hits, start=1):
        score = hit.llm_score if reranked else hit.score
        print(f"{number:>2}. {score:.3f}  {hit.title or '（无标题）'}")
        if hit.snippet:
            print(f"    {hit.snippet}")
        print(f"    {hit.key}")
    if not outcome.hits:
        print("没有命中；可以少写几个词、去掉 -排除，或换一个更短的关键词。")
        if any(len(term) == 1 and "\u4e00" <= term <= "\u9fff" for term in parsed.terms):
            print("提示：中文单字暂不建立索引，请改用两个以上字符。")
    return 0


def _cmd_suggest(config: AppConfig, args: argparse.Namespace) -> int:
    """抓样例页 → 骨架 → 模型建议 → 真实页面校验 → 打印 YAML 片段。"""
    site: Optional[SiteConfig] = None
    url = str(getattr(args, "url", "") or "").strip()
    site_key = str(getattr(args, "site", "") or "").strip()
    if site_key:
        try:
            site = config.get(site_key)
        except ConfigError as exc:
            print(f"配置错误：{exc}", file=sys.stderr)
            return 2
        url = url or site.entry_url
    if not url.startswith(("http://", "https://")):
        print(
            "suggest 需要一个 http(s) 地址，或用 --site 指定已配置站点",
            file=sys.stderr,
        )
        return 2
    if "{" in url:
        print(
            "样例地址里还有 {keyword} / {page} 之类的占位符，请给一个具体页面地址",
            file=sys.stderr,
        )
        return 2

    fetch_site = site
    if fetch_site is None:
        fetch_site = SiteConfig(
            key="suggest",
            name="suggest",
            start_urls=[url],
            list_rule=ListRule.parse(
                {"container": "body", "fields": {"title": "title"}}, "suggest"
            ),
            output="data/suggest",
        )
    try:
        with Fetcher(
            fetch_site,
            respect_robots=False if getattr(args, "no_robots", False) else None,
            user_agent=getattr(args, "user_agent", None),
        ) as fetcher:
            resp = fetcher.get(url)
    except FetchError as exc:
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - 网络层错误给出可读提示
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1

    html = resp.text
    max_chars = max(2000, int(getattr(args, "max_chars", 12000) or 12000))
    outline = outline_html(html, max_chars=max_chars)
    context = ""
    if site is not None:
        context = f"站点 {site.name}（{site.key}）"
        if site.list_rule.fields:
            context += (
                f"；现有容器 {site.list_rule.container}"
                f"；现有字段 {', '.join(site.list_rule.fields)}"
            )

    base_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path.cwd()
    )
    client, code = _open_llm_client(
        args,
        base_dir=base_dir,
        hint="未配置 LLM_API_KEY：请填写 .env，或加 --profile local 使用本地模型",
    )
    if client is None:
        return code
    try:
        suggestion = suggest_selectors(client, outline, context=context)
    finally:
        client.close()
        stop_local_server()
    if suggestion is None:
        print("模型没有返回可用的建议；请检查 .env 和模型服务", file=sys.stderr)
        return 1

    final_url = resp.url or url
    report = validate_suggestion(html, suggestion, final_url, url=url, show=3)
    key = str(getattr(args, "key", "new_site") or "new_site")
    snippet = format_yaml(
        key, final_url, report, name=str(getattr(args, "name", "") or "")
    )
    if getattr(args, "output", ""):
        if report.error:
            print(f"校验未通过，未写入 {args.output}", file=sys.stderr)
        else:
            out = Path(str(args.output)).expanduser()
            out.write_text(snippet, encoding="utf-8")
            print(f"规则片段     : {out}")
    payload = {
        "url": url,
        "final_url": final_url,
        "container": report.container,
        "fields": report.fields,
        "next": report.next_rule,
        "hits": report.hits,
        "fill": report.fill,
        "samples": report.samples,
        "next_url": report.next_url,
        "notes": report.notes,
        "rejected": report.rejected,
        "error": report.error,
        "yaml": snippet,
    }
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if not report.error else 1

    print(f"页面         : {final_url}")
    print(f"页面骨架     : {len(outline)} 字符")
    if report.error:
        print(f"校验失败     : {report.error}")
        return 1
    print(f"容器         : {report.container} → 命中 {report.hits} 条")
    for name, filled in report.fill.items():
        print(f"  - {name}: {filled}/{report.hits} 条有值")
    if report.next_rule:
        print(
            f"下一页       : {report.next_rule['selector']} → "
            f"{report.next_url or '未解析到链接'}"
        )
    for item in report.rejected:
        print(f"已忽略       : {item}")
    if report.notes:
        print(f"说明         : {report.notes}")
    print()
    print(snippet)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    _force_utf8_streams()
    args = build_parser().parse_args(argv)
    verbose = bool(getattr(args, "verbose", False))
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s  %(levelname)-5s  %(message)s",
        datefmt="%H:%M:%S",
    )

    # 搜索词改写 / 语义去重不需要站点配置，先于配置文件解析处理
    if args.command == "llm-query":
        return _cmd_llm_query(args)
    if args.command == "dedupe":
        return _cmd_dedupe(args)
    if args.command == "search":
        return _cmd_search(args)
    if args.command == "download":
        return _cmd_download(args)

    try:
        if args.config:
            config_path = Path(args.config).expanduser()
        else:
            # 打包版首次运行：exe 旁没有 config 时，从内置资源复制一份出来
            base_dir = (
                Path(sys.executable).resolve().parent
                if getattr(sys, "frozen", False)
                else Path.cwd()
            )
            config_path = resolve_config(base_dir, bundled_root())
            print(f"已准备配置文件：{config_path}", file=sys.stderr)
        args.config = str(config_path)
        config = load_config(config_path)
    except FileNotFoundError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    if args.command == "list":
        return _cmd_list(config)
    if args.command == "check-config":
        return _cmd_check_config(config, args)
    if args.command == "tasks":
        return _cmd_tasks(args)
    if args.command == "api":
        return _cmd_api(args)
    if args.command == "config":
        return _cmd_config(args)
    if args.command == "har":
        return _cmd_har(args)
    if args.command == "probe":
        return _cmd_probe(args)
    if args.command == "templates":
        return _cmd_templates(config, args)
    if args.command == "suggest":
        return _cmd_suggest(config, args)

    try:
        site = config.get(args.site)
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    try:
        if args.command == "check":
            return _cmd_check(site, args)
        if args.command == "login":
            return _cmd_login(site, args)
        if args.command == "refresh":
            return _cmd_refresh(site, args)
        if args.command == "cookies":
            return _cmd_cookies(site, args)
        if args.command == "accounts":
            return _cmd_accounts(site, args)
        if args.command == "retry":
            return _cmd_retry(site, args)
        return _cmd_run(site, args)
    except KeyboardInterrupt:
        # Pipeline 的每条 flush 保证 Ctrl+C 时已抓数据不会丢
        print("\n已中断：已抓到的数据已经写入磁盘", file=sys.stderr)
        return 130
    except MysqlError as exc:
        print(f"MySQL 写入失败：{exc}", file=sys.stderr)
        print("已抓到的数据仍保存在 CSV / JSONL 中（如果同时启用了这些格式）", file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        # 锁库 / 磁盘满等写库错误不再伪装成"重复"，直接给出可读提示
        print(f"SQLite 写入失败：{exc}", file=sys.stderr)
        print("已抓到的数据仍保存在 CSV / JSONL 中（如果同时启用了这些格式）", file=sys.stderr)
        return 1
    finally:
        # 只停本进程拉起的本地模型；手动开的服务不受影响
        stop_local_server()


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------

def _width(text: str) -> int:
    """终端显示宽度：中文按 2 列算，避免列表表格错位。"""
    return sum(
        2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        for ch in text
    )


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _width(text))


def _cmd_tasks(args: argparse.Namespace) -> int:
    """定时任务健康：配置 + 运行历史，可选核对系统任务与发告警。"""
    from .alerts import AlertError, send_text_alert
    from .scheduler import list_task_names
    from .task_health import (
        build_task_alert,
        format_task_table,
        load_scheduled_tasks,
        should_alert_tasks,
        task_health,
    )

    base_dir = state_base_dir(Path(str(args.config)))
    tasks = load_scheduled_tasks(base_dir)
    webhook = str(getattr(args, "webhook", "") or "").strip()
    mode = str(getattr(args, "alert_on", "any") or "any")

    if getattr(args, "create_task", False):
        if not webhook:
            print(
                "--create-task 需要同时给 --webhook，否则无人值守时看不到巡检结果",
                file=sys.stderr,
            )
            return 2
        from .scheduler import TASK_PREFIX, create_task

        title = str(getattr(args, "task_title", "") or "任务巡检").strip()[:60]
        task_time = str(getattr(args, "task_time", "09:00") or "09:00").strip()
        task = {
            "name": title,
            "site": "",
            "kind": "health",
            "format": "both",
            "frequency": "daily",
            "time": task_time,
            "webhook": webhook,
            "alert_on": mode,
            "task_name": TASK_PREFIX + "health_patrol",
        }
        ok, message = create_task(
            task,
            executable=sys.executable,
            frozen=bool(getattr(sys, "frozen", False)),
            working_dir=str(base_dir),
            sites={},
        )
        if not ok:
            print(f"创建巡检任务失败：{message}", file=sys.stderr)
            return 1
        print(
            f"已创建每日巡检任务：{title}（每天 {task_time}，"
            f"Webhook 告警条件 {mode}）"
        )

    registered = list_task_names() if (
        getattr(args, "check_system", False) or webhook
    ) else None
    rows = task_health(base_dir, tasks=tasks, registered=registered)
    if getattr(args, "json", False):
        print(
            json.dumps(
                {"tasks": rows, "history_file": str(base_dir / "data" / "run-history.jsonl")},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(format_task_table(rows))
        print()
        print(f"运行历史：{base_dir / 'data' / 'run-history.jsonl'}")
        if registered is None:
            print("提示：加 --check-system 可核对 Windows 计划任务是否还在。")
    if not webhook:
        return 0
    if not should_alert_tasks(rows, mode):
        print("任务健康正常，未发送告警。")
        return 0
    try:
        send_text_alert(
            webhook, "星 STARRY · 任务健康巡检", build_task_alert(rows)
        )
    except AlertError as exc:
        print(f"告警发送失败：{exc}", file=sys.stderr)
        return 1
    print("已发送任务健康告警。")
    return 0


def _cmd_api(args: argparse.Namespace) -> int:
    """启动本地 HTTP API（前台阻塞，Ctrl+C 停止）。"""
    from .api import ApiServer, load_or_create_token

    base_dir = state_base_dir(Path(str(args.config)))
    token = str(getattr(args, "token", "") or "").strip() or load_or_create_token(
        base_dir
    )
    host = str(getattr(args, "host", "127.0.0.1") or "127.0.0.1")
    port = int(getattr(args, "port", 8799) or 8799)
    if getattr(args, "print_token", False):
        print(f"地址：http://{host}:{port}")
        print(f"令牌：{token}")
        return 0
    if host not in ("127.0.0.1", "localhost", "::1"):
        print(
            f"警告：API 监听 {host}，同一网络的其他设备也能访问；"
            "请确认令牌没有泄露，并只在可信网络使用。",
            file=sys.stderr,
        )
    server = ApiServer(base_dir, Path(str(args.config)), host=host, port=port, token=token)
    print(f"本地 API 已启动：http://{host}:{port}")
    print(f"令牌：{token}")
    print("端点：/health /sites /tasks /history /run /jobs；Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止本地 API。")
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    from .config_io import export_config, import_config

    target = str(getattr(args, "path", "") or "").strip()
    if not target:
        print(
            "用法：crawler config export <文件> / crawler config import <文件>",
            file=sys.stderr,
        )
        return 2
    config_path = Path(str(args.config))
    try:
        if args.action == "export":
            summary = export_config(config_path, Path(target))
            print(f"已导出 {summary['sites']} 个站点到：{Path(target)}")
        else:
            summary = import_config(
                config_path,
                Path(target),
                replace=bool(getattr(args, "replace", False)),
                keep_existing=bool(getattr(args, "keep_existing", False)),
            )
            print(
                f"导入完成：新增 {summary['added']}，覆盖 {summary['updated']}，"
                f"跳过 {summary['skipped']}；当前共 {summary['total']} 个站点"
            )
        return 0
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"读写失败：{exc}", file=sys.stderr)
        return 1


def _candidates_json(candidates: List[Any]) -> List[Dict[str, Any]]:
    return [
        {
            "url": item.url,
            "method": item.method,
            "status": item.status,
            "container": item.container,
            "fields": list(item.fields),
            "items": item.item_count,
            "request_body": (
                "json"
                if item.request_json is not None
                else ("form" if item.request_form is not None else "")
            ),
        }
        for item in candidates
    ]


def _emit_candidates(candidates: List[Any], args: argparse.Namespace) -> int:
    """打印接口候选；带 --write / --out 时把选中的一条写成站点配置。"""
    from .har import (
        HarError,
        build_site_dict,
        default_key,
        format_candidates,
        write_site,
    )

    needle = str(getattr(args, "filter", "") or "").strip().lower()
    if needle:
        candidates = [item for item in candidates if needle in item.url.lower()]
    limit = max(1, int(getattr(args, "limit", 10) or 10))
    candidates = candidates[:limit]

    if getattr(args, "json", False):
        print(
            json.dumps(
                {"candidates": _candidates_json(candidates)},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(format_candidates(candidates))

    dest_key = str(getattr(args, "write", "") or "").strip()
    out_path = str(getattr(args, "out", "") or "").strip()
    if not dest_key and not out_path:
        return 0 if candidates else 1
    if not candidates:
        print("没有候选可写，未生成配置。", file=sys.stderr)
        return 1

    index = max(1, min(int(getattr(args, "index", 1) or 1), len(candidates)))
    chosen = candidates[index - 1]
    key = dest_key or default_key(chosen)
    try:
        site = build_site_dict(
            chosen,
            key,
            name=str(getattr(args, "name", "") or ""),
            pages=int(getattr(args, "pages", 1) or 1),
            secrets=bool(getattr(args, "secrets", False)),
        )
        if out_path:
            import yaml

            target = Path(out_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                yaml.safe_dump(
                    {"sites": {key: site}}, allow_unicode=True, sort_keys=False
                ),
                encoding="utf-8",
            )
            print(f"已写入 {target}（站点 {key}）；确认后可用 crawler config import 合并")
        else:
            summary = write_site(Path(str(args.config)), key, site)
            print(
                f"已写入站点 {key}：新增 {summary['added']} / 覆盖 "
                f"{summary['updated']}；当前共 {summary['total']} 个站点"
            )
    except (HarError, ConfigError, OSError) as exc:
        print(f"生成配置失败：{exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_har(args: argparse.Namespace) -> int:
    from .har import HarError, load_har

    try:
        candidates = load_har(
            Path(str(args.file)), secrets=bool(getattr(args, "secrets", False))
        )
    except HarError as exc:
        print(f"HAR 读取失败：{exc}", file=sys.stderr)
        return 1
    if not candidates:
        print(
            "HAR 里没有可用的 JSON 响应：确认导出时勾了「with content」，"
            "且页面确实调用了 JSON 接口。",
            file=sys.stderr,
        )
        return 1
    return _emit_candidates(candidates, args)


def _cmd_probe(args: argparse.Namespace) -> int:
    from .cdp import BrowserError, CDPBrowser
    from .har import analyze_response

    url = str(getattr(args, "url", "") or "").strip()
    if not url.startswith(("http://", "https://")):
        print("probe 需要一个 http(s) 地址", file=sys.stderr)
        return 2
    wait_ms = max(0, int(float(getattr(args, "wait", 2.0) or 0) * 1000))
    try:
        browser = CDPBrowser(headless=True, timeout=30)
        try:
            browser.navigate(
                url,
                wait_until="domcontentloaded",
                timeout=30,
                render_wait=wait_ms,
                capture=True,
            )
            captured = browser.captured_json()
        finally:
            browser.close()
    except BrowserError as exc:
        print(f"打开页面失败：{exc}", file=sys.stderr)
        return 1

    candidates = []
    for item in captured:
        headers = item.get("headers") or {}
        mime = ""
        for name, value in headers.items():
            if str(name).lower() == "content-type":
                mime = str(value)
                break
        candidate = analyze_response(
            str(item.get("url", "")),
            item.get("payload"),
            method=str(item.get("method") or "GET"),
            status=int(item.get("status") or 200),
            headers=headers,
            body_mime=mime,
            body_text=str(item.get("post_data") or ""),
            secrets=bool(getattr(args, "secrets", False)),
            origin="probe",
        )
        if candidate is not None:
            candidates.append(candidate)
    seen: set[tuple[str, str]] = set()
    unique = []
    for item in sorted(candidates, key=lambda row: row.score, reverse=True):
        marker = (item.method, item.url)
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(item)
    if not unique:
        print(
            "没有捕获到 JSON 接口。页面可能还没发请求：试 `--wait 5`；"
            "需要点一下才加载的页面，先用 `har` 导入更稳。",
            file=sys.stderr,
        )
        return 1
    return _emit_candidates(unique, args)


def _cmd_templates(config: AppConfig, args: argparse.Namespace) -> int:
    """站点模板市场：list / show / add / import / export，以及离线站点包。"""
    import yaml

    from .site_pack import SitePackError, export_site_pack, import_site_pack
    from .templates import (
        TemplateError,
        describe_templates_json,
        export_template_file,
        filter_templates,
        format_template_table,
        import_template_source,
        install_template,
        load_templates,
        site_to_template,
        template_to_yaml,
    )

    base_dir = state_base_dir(Path(str(args.config)))
    action = str(args.action)

    if action == "import-pack":
        source = str(args.id or "").strip()
        if not source:
            print("用法：crawler templates import-pack <站点包.zip>", file=sys.stderr)
            return 2
        try:
            summary = import_site_pack(
                Path(str(args.config)),
                source,
                key=str(args.key or ""),
                keep_existing=bool(getattr(args, "keep_existing", False)),
                base_dir=base_dir,
            )
        except SitePackError as exc:
            print(f"导入失败：{exc}", file=sys.stderr)
            return 1
        if summary["skipped"]:
            print(f"站点 {summary['key']} 已存在，未覆盖。")
            return 0
        print(
            f"站点包已导入：{summary['key']}（样本 {summary['files']} 个，"
            f"目录 {summary['fixtures']}）"
        )
        print(f"离线抓取：crawler run {summary['key']}")
        return 0

    if action == "export-pack":
        site_key = str(args.id or "").strip()
        if not site_key:
            print(
                "用法：crawler templates export-pack <站点key> <输出.zip> [--fixtures 目录]",
                file=sys.stderr,
            )
            return 2
        target = Path(str(args.path or f"{site_key}.zip"))
        try:
            path = export_site_pack(
                Path(str(args.config)),
                site_key,
                target,
                fixtures=str(args.fixtures or "") or None,
                name=str(args.name or ""),
            )
        except SitePackError as exc:
            print(f"导出失败：{exc}", file=sys.stderr)
            return 1
        print(f"站点包已导出：{path}")
        print("同学导入：crawler templates import-pack <这个 zip>")
        return 0

    if action == "import":
        source = str(args.id or "").strip()
        if not source:
            print(
                "用法：crawler templates import <模板文件|URL>", file=sys.stderr
            )
            return 2
        try:
            path = import_template_source(base_dir, source)
        except TemplateError as exc:
            print(f"导入失败：{exc}", file=sys.stderr)
            return 1
        print(f"模板已导入：{path}")
        print("查看：crawler templates show <id>；添加：crawler templates add <id>")
        return 0

    if action == "export":
        site_key = str(args.id or "").strip()
        if not site_key:
            print(
                "用法：crawler templates export <站点key> <输出文件>", file=sys.stderr
            )
            return 2
        try:
            config.get(site_key)
        except ConfigError as exc:
            print(f"配置错误：{exc}", file=sys.stderr)
            return 2
        try:
            raw_doc = yaml.safe_load(
                Path(str(args.config)).read_text(encoding="utf-8")
            ) or {}
            raw_site = (raw_doc.get("sites") or {}).get(site_key) or {}
        except (OSError, yaml.YAMLError) as exc:
            print(f"读取配置失败：{exc}", file=sys.stderr)
            return 1
        doc = site_to_template(site_key, raw_site, name=str(args.name or ""))
        target = Path(str(args.path or f"{site_key}.template.yaml"))
        try:
            path = export_template_file(target, doc)
        except (TemplateError, OSError) as exc:
            print(f"导出失败：{exc}", file=sys.stderr)
            return 1
        print(f"模板已导出：{path}")
        return 0

    templates, errors = load_templates(base_dir)
    for message in errors:
        print(f"跳过模板：{message}", file=sys.stderr)

    if action == "list":
        rows = filter_templates(
            templates, query=str(args.id or ""), category=str(args.category or "")
        )
        if args.json:
            print(describe_templates_json(rows))
        else:
            print(format_template_table(rows))
            print()
            print(f"共 {len(rows)} 个模板；添加：crawler templates add <id>")
        return 0

    template_id = str(args.id or "").strip()
    template = next((item for item in templates if item.id == template_id), None)
    if template is None:
        print(
            f"未找到模板 {template_id!r}；运行 crawler templates list 查看可用模板",
            file=sys.stderr,
        )
        return 1

    if action == "show":
        print(f"{template.name}（{template.id}）")
        if template.description:
            print(template.description)
        print(
            f"分类：{template.category} · 需要："
            f"{'、'.join(template.requires) or '无'} · 来源：{template.source}"
        )
        print()
        print(template_to_yaml(template))
        return 0

    # add
    try:
        summary = install_template(
            Path(str(args.config)),
            template,
            key=str(args.key or ""),
            keep_existing=bool(args.keep_existing),
        )
    except (TemplateError, ConfigError, OSError) as exc:
        print(f"添加失败：{exc}", file=sys.stderr)
        return 1
    if summary["skipped"]:
        print(
            f"站点 {summary['key']} 已存在，未覆盖（去掉 --keep-existing 可覆盖）"
        )
        return 0
    print(f"已添加模板 {template.id} → 站点 {summary['key']}")
    hint = " --keyword ..." if template.requires else ""
    print(f"运行：STARRY.exe --cli run {summary['key']}{hint}")
    return 0


def _cmd_list(config: AppConfig) -> int:
    print(f"配置文件：{config.path}")
    print(f"共 {len(config.sites)} 个站点\n")

    print(_pad("KEY", 22) + _pad("名称", 38) + _pad("页数", 6) + "起始 URL")
    print("-" * 100)
    for key, site in config.sites.items():
        if site.sitemap is not None:
            urls = site.sitemap.url
        else:
            urls = "、".join(site.start_urls[:2])
            if len(site.start_urls) > 2:
                urls += " …"
        name = site.name + (" · 关键词" if site.needs_keyword else "")
        print(
            _pad(key, 22)
            + _pad(name, 38)
            + _pad(str(site.page_limit), 6)
            + urls
        )

    name = "STARRY.exe --cli" if getattr(sys, "frozen", False) else "python -m crawler"
    print(f"\n用法：{name} check <KEY>   # 先验证选择器")
    print(f"      {name} run <KEY>     # 再正式抓取")
    return 0


# ---------------------------------------------------------------------------
# check-config
# ---------------------------------------------------------------------------

def _cmd_check_config(config: AppConfig, args: argparse.Namespace) -> int:
    """静态体检：不联网，检查 YAML 配置组合与登录态文件。"""
    report = inspect_config(
        config, base_dir=state_base_dir(Path(str(config.path)))
    )
    if getattr(args, "json", False):
        print(config_report_json(report))
    else:
        print(format_config_report(report))
    if report.errors:
        return 1
    if getattr(args, "strict", False) and report.warnings:
        return 1
    return 0


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------

def _resolve_storage_state(
    site: SiteConfig, args: argparse.Namespace
) -> Optional[str]:
    """登录态优先级：命令行 > 站点配置 > 默认 data/<key>.storage.json。"""
    explicit = getattr(args, "storage_state", None)
    if explicit:
        return str(explicit)
    if site.storage_state:
        return str(site.storage_state)
    config_path = Path(str(getattr(args, "config", "config/sites.yaml")))
    default = login_state_path(state_base_dir(config_path), site.key)
    if default.is_file():
        return str(default)
    return None


def _prepare_run_state(
    site: SiteConfig, args: argparse.Namespace, logger: logging.Logger
) -> tuple[Optional[str], List[str]]:
    """运行前的登录态保底：显式 > 站点配置 > 主账号/备用账号 > 默认 > 匿名。"""
    explicit = getattr(args, "storage_state", None)
    if explicit:
        return str(explicit), []
    if site.storage_state:
        return str(site.storage_state), []
    if getattr(args, "no_accounts", False):
        return _resolve_storage_state(site, args), []

    base_dir = state_base_dir(Path(str(getattr(args, "config", "config/sites.yaml"))))
    requested = getattr(args, "account", None) or []
    states, attempts = prepare_account_states(
        base_dir,
        site,
        requested=requested,
        auto_login_enabled=not getattr(args, "no_auto_login", False),
        logger=logger,
    )
    if states:
        chosen = next(
            (item for item in attempts if item.state == states[0]), None
        )
        if chosen is not None:
            mode = "自动登录" if chosen.auto_logged else "复用登录态"
            logger.info("账号保底：使用 %s（%s）", chosen.name, mode)
        if len(states) > 1:
            logger.info("账号保底：另有 %d 个备用账号可用", len(states) - 1)
        return states[0], states[1:]

    legacy = _resolve_storage_state(site, args)
    if legacy:
        logger.info("账号保底：没有可用账号，使用默认登录态")
        return legacy, []
    if attempts:
        logger.warning("账号保底：所有账号都不可用，按匿名请求继续")
    return None, []


def _cmd_check(site: SiteConfig, args: argparse.Namespace) -> int:
    keyword = str(getattr(args, "keyword", "") or "").strip()
    if site.needs_keyword and not keyword:
        print(
            f"站点 {site.key} 需要关键词：请加 --keyword，例如 --keyword 猫",
            file=sys.stderr,
        )
        return 2
    try:
        variables = _parse_vars(getattr(args, "var", None))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    for name in variables:
        if name not in site.variables:
            print(
                f"提示：站点 {site.key} 没有变量 {name}，--var 不会生效",
                file=sys.stderr,
            )
    logger = logging.getLogger("crawler")
    state, _fallback = _prepare_run_state(site, args, logger)
    report = run_selector_check(
        site,
        url=getattr(args, "url", None),
        keyword=keyword,
        variables=variables,
        storage_state=state,
        show=max(0, int(args.show)),
        respect_robots=False if args.no_robots else None,
        user_agent=args.user_agent,
        user_agents=getattr(args, "ua_pool", None),
        proxies=getattr(args, "proxy_pool", None),
    )
    print(format_report_text(report))
    if report.error:
        return 1
    # 命中 0 条视为失败，方便脚本/CI 判断选择器是否真的可用
    return 0 if report.hits > 0 else 1


# ---------------------------------------------------------------------------
# accounts
# ---------------------------------------------------------------------------

def _read_imported_text(args: argparse.Namespace) -> tuple[str, str]:
    """返回 (cookie_text, state_text)；--cookie-file 自动区分 JSON 与 cookies.txt。"""
    from .accounts import parse_storage_state

    state_text = ""
    cookie_text = str(getattr(args, "cookie", "") or "")
    if getattr(args, "state_file", None):
        state_text = read_import_file(Path(str(args.state_file)))
    if getattr(args, "cookie_file", None):
        text = read_import_file(Path(str(args.cookie_file)))
        if parse_storage_state(text) is not None:
            state_text = state_text or text
        else:
            # cookies.txt 与 Cookie 头都交给解析器自动识别
            cookie_text = cookie_text or text
    return cookie_text, state_text


def _takeover_cli_login(
    site: SiteConfig, args: argparse.Namespace, name: str, base_dir: Path
) -> Dict[str, Any]:
    """CLI 版人工接管：开可见浏览器，回终端按 Enter 表示登录完成。"""
    from .account_login import takeover_login

    rule = site.login
    target = (rule.url if rule is not None else "") or site.entry_url
    print("需要你在浏览器里完成验证码 / 手机验证。")
    print(f"正在打开浏览器窗口：{target}")
    print("完成后回到终端按 Enter；也可以直接按 Ctrl+C 取消。")

    done = threading.Event()
    cancel = threading.Event()

    def ask() -> None:
        try:
            input("登录完成后按 Enter…")
            done.set()
        except EOFError:  # 没有可交互终端（计划任务 / 管道）
            cancel.set()

    threading.Thread(target=ask, daemon=True).start()
    timeout = float(getattr(args, "timeout", 300.0) or 300.0)
    return takeover_login(
        site,
        state_file=state_path(base_dir, site.key, name),
        done_event=done,
        cancel_event=cancel,
        timeout=timeout,
        logger=logging.getLogger("crawler"),
    )


def _cmd_accounts(site: SiteConfig, args: argparse.Namespace) -> int:
    base_dir = state_base_dir(Path(str(args.config)))
    action = str(args.action)

    if action == "list":
        rows = list_accounts(base_dir, site.key)
        if not rows:
            print(f"站点 {site.key} 还没有账号；用 accounts import 导入 Cookie 或账号密码。")
            return 0
        print(f"站点：{site.key}（{site.name}）  账号目录：{base_dir / 'data' / 'accounts' / site.key}")
        print()
        print(f"{'主':<2} {'账号':<18} {'用户名':<20} {'密码':<4} {'Cookie':<6} {'状态'}")
        print("-" * 82)
        for item in rows:
            state = "可用" if item.state_exists and not item.state.get("error") else "未登录"
            if item.state.get("error"):
                state = "损坏"
            print(
                f"{'*' if item.primary else '':<2} {item.name[:18]:<18} "
                f"{item.username[:20]:<20} {'已存' if item.has_password else '-':<4} "
                f"{item.cookies:<6} {state}"
            )
            if item.last_error:
                print(f"   ! {item.last_error[:90]}")
        return 0

    if action == "remove":
        name = str(args.name or args.name_option or "").strip()
        if not name:
            print("需要账号名：accounts remove <站点> <账号名>", file=sys.stderr)
            return 2
        removed = delete_account(base_dir, site.key, name)
        print(f"已删除 {len(removed)} 个文件。" if removed else "账号不存在。")
        return 0 if removed else 1

    if action == "use":
        name = str(args.name or args.name_option or "").strip()
        if not name:
            print("需要账号名：accounts use <站点> <账号名>", file=sys.stderr)
            return 2
        try:
            set_primary(base_dir, site.key, name)
        except AccountError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"已把 {name} 设为主账号；run / check / retry 会优先使用。")
        return 0

    if action == "login":
        name = str(args.name or args.name_option or "").strip()
        if not name:
            print("需要账号名：accounts login <站点> <账号名>", file=sys.stderr)
            return 2
        account = load_account(base_dir, site.key, name)
        if account is None:
            print(f"账号不存在：{name}", file=sys.stderr)
            return 1
        username = str(account.get("username") or "")
        password = str(account.get("password") or "")
        if not username or not password:
            print("账号没有保存用户名或密码，无法自动登录；请重新导入。", file=sys.stderr)
            return 2
        if site.login is None:
            print(
                f"站点 {site.key} 没有配置 login 规则；请在 sites.yaml 增加 "
                "login.url / username / password 选择器。",
                file=sys.stderr,
            )
            return 2
        try:
            result = auto_login(
                site,
                username=username,
                password=password,
                state_file=state_path(base_dir, site.key, name),
                logger=logging.getLogger("crawler"),
            )
        except LoginNeedsHuman as exc:
            print(f"需要人工完成验证：{exc}", file=sys.stderr)
            if not getattr(args, "takeover", False):
                print(
                    f"可以加 --takeover 打开浏览器人工完成，"
                    f"或运行：crawler login {site.key}",
                    file=sys.stderr,
                )
                return 1
            try:
                result = _takeover_cli_login(site, args, name, base_dir)
            except (AccountLoginError, OSError) as take_exc:
                print(f"人工接管登录失败：{take_exc}", file=sys.stderr)
                return 1
            print(
                f"登录成功：{result['path']}（{result['cookies']} 条 Cookie，"
                f"已加密保存到账号 {name}）"
            )
            return 0
        except (AccountLoginError, OSError) as exc:
            print(f"自动登录失败：{exc}", file=sys.stderr)
            return 1
        print(f"登录成功：{result['path']}（{result['cookies']} 条 Cookie）")
        return 0

    # import
    if getattr(args, "file", None):
        try:
            text = read_import_file(Path(str(args.file)))
            items = parse_accounts_file(text)
        except AccountError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if not items:
            print("批量文件里没有可用账号（需要 name/username/password/cookie 列）", file=sys.stderr)
            return 2
        count = 0
        for index, item in enumerate(items):
            try:
                summary = import_account(
                    base_dir,
                    site.key,
                    item.name,
                    username=item.username,
                    password=item.password,
                    note=item.note,
                    url=site.entry_url,
                    cookie_text=item.cookie_text,
                    state_text=item.state_text,
                    make_primary=bool(args.primary and index == 0),
                )
            except AccountError as exc:
                print(f"跳过 {item.name}：{exc}", file=sys.stderr)
                continue
            count += 1
            print(
                f"已导入 {summary['name']}：Cookie {summary['cookies']} 条"
                f"{'，已保存密码' if summary['has_password'] else ''}"
            )
        return 0 if count else 1

    name = str(args.name or args.name_option or "").strip()
    if not name:
        print("需要账号名：accounts import <站点> --name 名字 ...", file=sys.stderr)
        return 2
    cookie_text, state_text = _read_imported_text(args)
    username = str(args.username or "").strip()
    password = str(args.password or "")
    if getattr(args, "password_stdin", False):
        password = sys.stdin.readline().rstrip("\r\n")
    elif username and not password and not cookie_text and not state_text:
        try:
            password = getpass.getpass("密码（输入不回显）：")
        except (EOFError, KeyboardInterrupt):
            password = ""
    if not cookie_text and not state_text and not (username and password):
        print(
            "没有可导入的内容：至少给 --cookie / --state-file，或 --username + 密码",
            file=sys.stderr,
        )
        return 2

    try:
        summary = import_account(
            base_dir,
            site.key,
            name,
            username=username,
            password=password,
            note=str(args.note or ""),
            url=site.entry_url,
            cookie_text=cookie_text,
            state_text=state_text,
            make_primary=bool(args.primary),
        )
    except AccountError as exc:
        print(f"导入失败：{exc}", file=sys.stderr)
        return 2
    print(
        f"已导入账号 {summary['name']}：Cookie {summary['cookies']} 条"
        f"{'，已保存密码' if summary['has_password'] else ''}"
    )
    if summary["cookies"] == 0:
        print("提示：还没有登录态；请运行 accounts login 自动登录，或 crawler login 人工登录。")
    return 0


def _cmd_login(site: SiteConfig, args: argparse.Namespace) -> int:
    """打开可见浏览器，等用户手动登录 / 过验证码后保存 Cookie。"""
    path = (
        Path(str(args.out)).expanduser()
        if getattr(args, "out", None)
        else login_state_path(
            state_base_dir(Path(str(getattr(args, "config", "config/sites.yaml")))),
            site.key,
        )
    )
    target = getattr(args, "url", "") or site.entry_url
    print(f"登录态保存到：{path}")
    print(f"即将打开浏览器：{target}")
    print("请在浏览器窗口里完成登录 / 验证码；完成后回到这里按 Enter。")

    timeout = float(getattr(args, "timeout", 600.0))

    def wait_for_user() -> None:
        holder: Dict[str, Any] = {}

        def ask() -> None:
            try:
                input("登录完成后按 Enter…")
                holder["done"] = True
            except EOFError as exc:  # 没有交互终端
                holder["error"] = exc

        worker = threading.Thread(target=ask, daemon=True)
        worker.start()
        worker.join(max(1.0, timeout))
        if worker.is_alive():
            raise RuntimeError(f"等待登录超过 {timeout:.0f} 秒")
        if holder.get("error") is not None:
            raise RuntimeError("没有可交互的终端，无法等待登录完成")

    try:
        result = login_site(
            site,
            path,
            url=getattr(args, "url", "") or "",
            wait_for_user=wait_for_user,
            timeout=timeout,
            logger=logger,
        )
    except Exception as exc:  # noqa: BLE001 - 浏览器/文件异常都要给出可读提示
        print(f"登录失败：{exc}", file=sys.stderr)
        return 1

    print(f"已保存 {result['cookies']} 条 Cookie。")
    print("之后 run / check 会自动使用这份登录态；过期后重跑 login。")
    return 0


def _cmd_refresh(site: SiteConfig, args: argparse.Namespace) -> int:
    """访问一次站点，把 Set-Cookie 合并回登录态；适合计划任务保活。"""
    logger = logging.getLogger("crawler")
    state, _fallback = _prepare_run_state(site, args, logger)
    if not state:
        print(
            f"站点 {site.key} 没有登录态；先运行 crawler login {site.key}",
            file=sys.stderr,
        )
        return 2
    if args.delay is not None:
        if args.delay < 0:
            print("--delay 不能为负数", file=sys.stderr)
            return 2
        site.delay = args.delay

    target = getattr(args, "url", "") or site.entry_url
    target = target.replace("{keyword}", "").replace("{page}", "1")
    for name, value in (site.variables or {}).items():
        target = target.replace("{" + name + "}", str(value))

    try:
        with Fetcher(
            site,
            respect_robots=False if args.no_robots else None,
            user_agent=args.user_agent,
            storage_state=state,
        ) as fetcher:
            resp = fetcher.get(target)
    except Exception as exc:  # noqa: BLE001 - 网络异常要给出可读提示
        print(f"刷新失败：{exc}", file=sys.stderr)
        return 1

    print(f"刷新完成：HTTP {resp.status}；登录态：{state}")
    _record_history(site, args, kind="refresh", ok=True, note="登录态保活")
    return 0


def _mask_cookie_value(value: Any) -> str:
    text = str(value or "")
    if not text:
        return ""
    if len(text) <= 4:
        return "***"
    return "***" + text[-4:]


def _cookie_expiry_text(value: Any) -> str:
    try:
        if value in (None, "", -1, 0):
            return "会话"
        stamp = float(value)
        if stamp <= 0:
            return "会话"
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))
    except (TypeError, ValueError, OSError):
        return str(value)


def _cookie_flags(cookie: Dict[str, Any]) -> str:
    flags = []
    if cookie.get("httpOnly"):
        flags.append("HttpOnly")
    if cookie.get("secure"):
        flags.append("Secure")
    same_site = str(cookie.get("sameSite") or "")
    if same_site:
        flags.append(same_site)
    return ",".join(flags)


def _mask_origins(origins: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """localStorage 里常放 token，默认输出也要打码。"""
    masked: List[Dict[str, Any]] = []
    for item in origins:
        entry = dict(item)
        storage = entry.get("localStorage")
        if isinstance(storage, list):
            entry["localStorage"] = [
                {**kv, "value": _mask_cookie_value(kv.get("value"))}
                if isinstance(kv, dict)
                else kv
                for kv in storage
            ]
        masked.append(entry)
    return masked


def _cmd_cookies(site: SiteConfig, args: argparse.Namespace) -> int:
    """读取并打印登录态里的全部 Cookie；默认打码。"""
    state = _resolve_storage_state(site, args)
    if not state:
        print(
            f"站点 {site.key} 没有登录态；先运行 crawler login {site.key}",
            file=sys.stderr,
        )
        return 2
    path = Path(state)
    try:
        cookies, origins = state_cookies(path)
        summary = state_summary(path)
    except ValueError as exc:
        print(f"读取登录态失败：{exc}", file=sys.stderr)
        return 1

    show_values = bool(getattr(args, "show_values", False))
    if show_values:
        print(
            "警告：下面会显示明文 Cookie，注意终端历史和截图泄露",
            file=sys.stderr,
        )

    if getattr(args, "json", False):
        payload = {
            "site": site.key,
            "path": str(path),
            "encrypted": bool(summary.get("encrypted")),
            "cookies": [
                {
                    **cookie,
                    "value": cookie.get("value", "")
                    if show_values
                    else _mask_cookie_value(cookie.get("value", "")),
                }
                for cookie in cookies
            ],
            "origins": origins if show_values else _mask_origins(origins),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"站点      : {site.key}（{site.name}）")
    print(f"登录态    : {path}（{'已加密' if summary.get('encrypted') else '明文'}）")
    print(f"Cookie    : {len(cookies)} 条；localStorage: {len(origins)} 个 origin")
    if not cookies:
        return 0
    header = (
        f"{'#':>3}  {'名称':<22} {'值':<28} {'域':<24} "
        f"{'路径':<8} {'过期':<18} 属性"
    )
    print()
    print(header)
    print("-" * 118)
    for index, cookie in enumerate(cookies, start=1):
        name = str(cookie.get("name", ""))[:22]
        value = (
            str(cookie.get("value", ""))
            if show_values
            else _mask_cookie_value(cookie.get("value", ""))
        )
        print(
            f"{index:>3}  {name:<22} {value[:28]:<28} "
            f"{str(cookie.get('domain', ''))[:24]:<24} "
            f"{str(cookie.get('path', ''))[:8]:<8} "
            f"{_cookie_expiry_text(cookie.get('expires')):<18} "
            f"{_cookie_flags(cookie)}"
        )
    return 0


def _record_history(
    site: SiteConfig,
    args: argparse.Namespace,
    *,
    kind: str,
    ok: bool,
    items: int = 0,
    errors: int = 0,
    elapsed: float = 0.0,
    added: int = 0,
    changed: int = 0,
    note: str = "",
) -> None:
    """写一条运行历史；任何异常都不能影响抓取结果。"""
    try:
        base_dir = state_base_dir(
            Path(str(getattr(args, "config", "config/sites.yaml")))
        )
        record_run(
            base_dir,
            kind=kind,
            site=site.key,
            ok=ok,
            items=items,
            errors=errors,
            elapsed=elapsed,
            added=added,
            changed=changed,
            output=str(getattr(args, "out", "") or site.output),
            source=str(getattr(args, "run_source", "cli") or "cli"),
            task=str(getattr(args, "task_name", "") or ""),
            keyword=str(getattr(args, "keyword", "") or ""),
            note=note,
        )
    except Exception:  # noqa: BLE001 - 历史是附加能力
        logger.debug("写入运行历史失败", exc_info=True)


def _expand_queries(
    config: LlmConfig,
    site: SiteConfig,
    keyword: str,
    max_queries: int,
    *,
    skip: bool = False,
) -> List[str]:
    """把关键词扩展成多个查询；任何失败都退回只用原词。

    这里不负责停本地模型：服务由调用链末尾统一停，方便随后的增强复用。
    """
    base = str(keyword or "").strip()
    limit = max(1, int(max_queries or 1))
    if not base or limit == 1 or skip:
        return [base]
    if config.profile == "cloud" and not config.api_key:
        logger.warning("未配置 LLM_API_KEY，搜索词扩展跳过，只跑原词")
        return [base]
    client: Optional[LlmClient] = None
    try:
        if config.autostart:
            get_local_server(config).ensure_started()
        client = LlmClient(config)
        result = rewrite_query(
            client,
            QueryRewriteRequest(
                query=base,
                context=f"{site.name}（{site.key}）",
                max_queries=limit,
            ),
        )
    except Exception as exc:  # noqa: BLE001 - 扩展失败不能阻止抓取
        logger.warning("搜索词扩展失败，只跑原词：%s", exc)
        return [base]
    finally:
        if client is not None:
            client.close()

    ordered: List[str] = [base]
    seen = {base.lower()}
    for item in (result.queries if result is not None else []):
        text = " ".join(str(item or "").split())
        if not text or len(text) > 60:
            continue
        lowered = text.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        ordered.append(text)
        if len(ordered) >= limit:
            break
    if len(ordered) > 1:
        logger.info("搜索词扩展：%s", " / ".join(ordered))
    return ordered


def _cmd_run(site: SiteConfig, args: argparse.Namespace) -> int:
    keyword = str(getattr(args, "keyword", "") or "").strip()
    if site.needs_keyword and not keyword:
        print(
            f"站点 {site.key} 需要关键词：请加 --keyword，例如 --keyword 猫",
            file=sys.stderr,
        )
        return 2
    if keyword and not site.needs_keyword:
        print(
            f"提示：站点 {site.key} 的 start_urls 没有 {{keyword}}，--keyword 不会生效",
            file=sys.stderr,
        )
    try:
        variables = _parse_vars(getattr(args, "var", None))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    for name in variables:
        if name not in site.variables:
            print(
                f"提示：站点 {site.key} 没有变量 {name}，--var 不会生效",
                file=sys.stderr,
            )

    # 命令行参数只覆盖这一轮，不写回内存里的站点配置。
    if args.max_pages is not None:
        if args.max_pages < 1:
            print("--max-pages 必须 >= 1", file=sys.stderr)
            return 2

    if args.delay is not None:
        if args.delay < 0:
            print("--delay 不能为负数", file=sys.stderr)
            return 2

    if args.jitter is not None:
        if args.jitter < 0:
            print("--jitter 不能为负数", file=sys.stderr)
            return 2

    if args.limit is not None and args.limit < 1:
        print("--limit 必须 >= 1", file=sys.stderr)
        return 2

    concurrency = args.concurrency or 1
    if concurrency < 1 or concurrency > 4:
        print("--concurrency 必须在 1–4 之间", file=sys.stderr)
        return 2

    if args.no_robots:
        logger.warning("已关闭 robots.txt 检查，请确认你有权抓取该站点")

    # 实验功能（1.38.0）：命令行临时开 sitemap / 正文提取，不用改 YAML
    sitemap_rule = None
    sitemap_url = str(getattr(args, "sitemap", "") or "").strip()
    if sitemap_url:
        try:
            sitemap_rule = SitemapRule.parse(sitemap_url, f"站点 {site.key}.sitemap")
        except ConfigError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        logger.info(
            "sitemap 模式：%s（最多 %d 页，max_pages 在此模式下不生效）",
            sitemap_url, sitemap_rule.max_urls,
        )
    extract_rule = None
    if getattr(args, "extract", False):
        extract_rule = ExtractRule()
        logger.info("正文提取已开启：输出会多出 _text 与 _markdown 两列")

    formats = with_auto_dedupe(
        [args.format], site.unique_by, bool(args.auto_dedupe)
    )
    mysql_options = None
    if "mysql" in formats:
        mysql_options = {
            "host": args.mysql_host,
            "port": args.mysql_port,
            "user": args.mysql_user,
            "password": args.mysql_password,
            "database": args.mysql_database,
            "table": args.mysql_table,
            "create_database": not args.mysql_no_create_db,
        }

    output = args.out or site.output

    def on_item(item: Dict[str, Any], accepted: bool, count: int) -> None:
        if accepted and (count <= 3 or count % 20 == 0):
            logger.info("第 %d 条：%s", count, _preview(item))

    base_dir = state_base_dir(Path(str(args.config)))
    if getattr(args, "llm_fields", ""):
        try:
            site = replace(site)
            apply_field_override(site, args.llm_fields)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    llm_overrides: Dict[str, str] = {}
    if getattr(args, "no_llm", False):
        llm_overrides["LLM_ENABLED"] = "0"
    elif getattr(args, "llm", False) or getattr(args, "llm_expand", False):
        llm_overrides["LLM_ENABLED"] = "1"
    if getattr(args, "llm_profile", None):
        llm_overrides["LLM_PROFILE"] = str(args.llm_profile)
    if getattr(args, "llm_allow_content", False):
        llm_overrides["LLM_ALLOW_CONTENT"] = "1"
    try:
        llm_config = LlmConfig.from_env(overrides=llm_overrides, base_dir=base_dir)
    except LlmConfigError as exc:
        logger.warning("LLM 配置不可用，本次只用规则：%s", exc)
        llm_config = LlmConfig()

    # 搜索词扩展先于增强器：扩展失败只跑原词，不影响后面的抓取与落盘
    queries = [keyword]
    if getattr(args, "llm_expand", False):
        if getattr(args, "no_llm", False):
            logger.warning("--no-llm 优先，本次忽略 --llm-expand，只跑原词")
        elif site.fixtures:
            logger.warning("离线样本不调用模型，本次只跑原词")
        elif not keyword:
            logger.warning("--llm-expand 需要 --keyword，本次忽略")
        elif not site.needs_keyword:
            logger.warning("站点 %s 的 start_urls 没有 {keyword}，--llm-expand 不会生效", site.key)
        else:
            queries = _expand_queries(
                llm_config,
                site,
                keyword,
                int(getattr(args, "llm_expand_max", 3) or 3),
                skip=not llm_config.enabled,
            )

    try:
        enricher = build_enricher(site, llm_config, keyword=keyword, logger_=logger)
    except Exception as exc:  # noqa: BLE001 - LLM 初始化失败不能阻止抓取
        logger.warning("LLM 初始化失败，本次只用规则：%s", exc)
        enricher = None
    if getattr(args, "llm", False) and enricher is None:
        logger.info(
            "LLM 已请求启用，但站点没有可执行的 llm 配置，或未允许发送网页内容"
        )

    try:
        result = CrawlRunner(
            CrawlRequest(
                site=site,
                output=output,
                formats=formats,
                limit=args.limit,
                keyword=keyword,
                queries=queries,
                variables=variables,
                concurrency=concurrency,
                use_cache=not args.no_cache,
                dry_run=bool(args.dry_run),
                respect_robots=False if args.no_robots else None,
                user_agent=args.user_agent,
                user_agents=args.ua_pool,
                proxies=args.proxy_pool,
                mysql=mysql_options,
                download_base_dir=base_dir,
                max_pages=args.max_pages,
                delay=args.delay,
                jitter=args.jitter,
                sitemap=sitemap_rule,
                extract=extract_rule,
                prepare_storage_state=lambda: _prepare_run_state(site, args, logger),
            ),
            logger=logger,
            events=RunEvents(on_item=on_item),
            enricher=enricher,
        ).run()
    finally:
        if enricher is not None:
            enricher.close()
        stop_local_server()
    stats = result.stats
    pipeline = result.pipeline
    cache_hits = result.cache_hits
    risk = result.risk
    pending_failures = result.pending_failures
    change = result.change

    _print_summary(
        site, stats, pipeline, args,
        cache_hits=cache_hits, risk=risk, pending_failures=pending_failures,
        change=change,
        llm_line=enricher.summary_line() if enricher is not None else "",
        query_count=len(result.queries),
        diagnosis=result.diagnosis,
    )
    if args.webhook and should_alert(args.alert_on, stats):
        outputs = [str(path) for path in pipeline.paths] if pipeline else []
        try:
            note = ""
            if change is not None and not change.baseline and change.has_change:
                detail = diff_lines(change, limit=2)
                if detail:
                    note = "变更明细：\n" + "\n".join(detail)
            send_alert(
                args.webhook, f"{site.key}（{site.name}）", stats, outputs, note=note
            )
        except AlertError as exc:
            logger.warning("告警未发送：%s", exc)
    # Non-zero when nothing was written and at least one page-level error occurred
    if getattr(stats, "aborted", False):
        print(f"警告：{stats.abort_reason}", file=sys.stderr)
    exit_code = 1 if (
        getattr(stats, "aborted", False)
        or (stats.items == 0 and stats.errors > 0)
    ) else 0
    _record_history(
        site,
        args,
        kind="run",
        ok=exit_code == 0,
        items=stats.items,
        errors=stats.errors,
        elapsed=stats.elapsed,
        added=stats.added,
        changed=stats.changed,
        note=(
            "dry-run" if args.dry_run
            else (str(getattr(stats, "abort_reason", ""))[:200] if exit_code else "")
        ),
    )
    return exit_code


def _cmd_retry(site: SiteConfig, args: argparse.Namespace) -> int:
    """补跑失败清单里的详情页与列表页，并按唯一键回写已有输出。"""
    if not site.unique_by:
        print(
            "站点没有配置 unique_by，补跑后无法安全回写；请先在 sites.yaml 里配置",
            file=sys.stderr,
        )
        return 2
    if args.delay is not None:
        if args.delay < 0:
            print("--delay 不能为负数", file=sys.stderr)
            return 2
        site.delay = args.delay

    out = args.out or site.output
    path = failure_path(out)
    print(f"失败清单：{path}")

    store = FailureStore(path, site=site.key, logger=logger)
    try:
        pending = store.count_pending()
        detail_pending = len(store.pending("detail"))
        list_pending = len(store.pending("list"))
        print(
            f"待重跑  ：{detail_pending} 条详情页 + {list_pending} 条列表页"
            f"（清单共 {pending} 条）"
        )
        if pending == 0:
            return 0
        state, fallback_states = _prepare_run_state(site, args, logger)
        with Fetcher(
            site,
            respect_robots=False if args.no_robots else None,
            user_agent=args.user_agent,
            storage_state=state,
            fallback_states=fallback_states,
        ) as fetcher:
            result = retry_all_failures(
                site, fetcher, store, limit=args.limit, logger_=logger
            )
    finally:
        store.close()

    mysql_options = None
    if getattr(args, "mysql", False):
        mysql_options = {
            "host": args.mysql_host,
            "port": args.mysql_port,
            "user": args.mysql_user,
            "password": args.mysql_password,
            "database": args.mysql_database,
            "table": args.mysql_table,
            "create_database": not args.mysql_no_create_db,
        }

    files = merge_outputs(
        out,
        site.field_names,
        site.unique_by,
        result.updates,
        site_key=site.key,
        logger_=logger,
        mysql=mysql_options,
    )
    files += merge_outputs(
        out,
        site.field_names,
        site.unique_by,
        result.new_updates,
        site_key=site.key,
        only_new=True,
        logger_=logger,
        mysql=mysql_options,
    )

    print()
    print("=" * 68)
    print(f"尝试补跑 : {result.attempted}")
    print(f"成功补全 : {result.ok}")
    print(f"新增条目 : {len(result.new_updates)}")
    print(f"仍然失败 : {result.failed}")
    print(f"剩余待跑 : {result.remaining}")
    if files:
        print("更新文件 :")
        for item in files:
            print(f"  - {item}")
    print("=" * 68)
    exit_code = 0 if result.remaining == 0 else 1
    _record_history(
        site,
        args,
        kind="retry",
        ok=exit_code == 0,
        items=result.ok + len(result.new_updates),
        errors=result.failed,
        note=f"剩余 {result.remaining}",
    )
    return exit_code


def _print_summary(
    site: SiteConfig,
    stats: Any,
    pipeline: Optional[Pipeline],
    args: argparse.Namespace,
    cache_hits: int = 0,
    risk: Optional[dict] = None,
    pending_failures: int = 0,
    change: Optional[Any] = None,
    llm_line: str = "",
    query_count: int = 1,
    diagnosis: Optional[CrawlDiagnosis] = None,
) -> None:
    print()
    print("=" * 68)
    print(f"站点         : {site.describe()}")
    if query_count > 1:
        print(f"查询数       : {query_count}（多查询合并统计）")
    print(f"列表页       : {stats.pages}")
    print(f"写入条目     : {stats.items}" + ("（dry-run，未写文件）" if args.dry_run else ""))
    print(f"重复跳过     : {stats.duplicates}")
    print(f"详情页       : {stats.detail_pages}")
    concurrency = int(getattr(args, "concurrency", 0) or 0)
    if concurrency > 1:
        print(f"详情并发     : {concurrency}（列表页仍顺序翻页）")
    print(f"失败次数     : {stats.errors}")
    if diagnosis is not None:
        print(f"采集诊断     : {diagnosis.title} · {diagnosis.detail}")
        if diagnosis.check_selectors:
            print(f"检查规则     : crawler check {site.key}（沿用本轮关键词与变量）")
    print(f"耗时         : {stats.elapsed:.1f}s")
    if stats.skipped_details:
        print(
            f"跳过详情     : {stats.skipped_details} 条"
            "（唯一键已存在，未重复请求）"
        )
    if cache_hits:
        print(f"缓存命中     : {cache_hits} 页（304，未重新下载正文）")
    if risk:
        print(
            f"风控         : {risk['hits']} 次"
            f"（刷新 Cookie {risk['refreshes']} 次）"
            + (f"；最近：{risk['last']}" if risk.get("last") else "")
        )
    if pending_failures:
        name = "STARRY.exe --cli" if getattr(sys, "frozen", False) else "python -m crawler"
        print(
            f"失败清单     : {pending_failures} 条待重跑"
            f"（{name} retry {site.key}）"
        )
    downloads = int(getattr(stats, "downloads", 0) or 0)
    download_errors = int(getattr(stats, "download_errors", 0) or 0)
    if downloads or download_errors:
        size = int(getattr(stats, "download_bytes", 0) or 0)
        line = f"附件下载     : {downloads} 个"
        if size:
            line += f"（{size / (1024 * 1024):.2f} MB）"
        if download_errors:
            line += f" · 失败 {download_errors}"
        print(line)
    if getattr(stats, "aborted", False):
        print(f"熔断         : {stats.abort_reason}")
    if llm_line:
        print(llm_line)
    if change is not None:
        if change.baseline:
            print("变更         : 已建立快照基线（下次运行开始比较）")
        else:
            print(f"变更         : 新增 {change.added} / 变化 {change.changed}")
            for line in diff_lines(change, limit=3):
                print(f"  · {line}")
    if pipeline is not None:
        quality_line = format_quality_line(pipeline.quality)
        if quality_line:
            print(quality_line)
        quality_path = pipeline.quality_report_path()
        if quality_path is not None:
            print(f"质量报告     : {quality_path}")

    if pipeline is not None:
        target = pipeline.mysql_target()
        if target:
            print(f"输出库       : MySQL {target}")
        if pipeline.paths:
            print("输出文件     :")
            for path in pipeline.paths:
                size = path.stat().st_size if path.exists() else 0
                print(f"  - {path}（{size:,} 字节）")
        total = pipeline.total()
        if total is not None:
            print(f"库内累计     : {total} 条（跨次去重后）")
    print("=" * 68)


def _preview(item: Dict[str, Any], width: int = 100) -> str:
    """日志里的单行预览，太长就截断，避免刷屏。"""
    text = json.dumps(item, ensure_ascii=False)
    return text if len(text) <= width else text[:width] + "…"
