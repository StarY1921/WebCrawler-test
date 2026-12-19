"""视频下载：内置原生解析 + 可选 yt-dlp 增强。

目标是**完全内置、拿到包就能用**：不依赖 yt-dlp、ffmpeg 或 Playwright，
只用标准库与 requests 完成下面这些事：

* **B 站**（BV 号 / 视频页链接）：``view`` 取分 P，WBI 签名调 ``playurl``，
  下载 ``fnval=1`` 的渐进式单文件 MP4（常见 360P–720P，不需要合并）；
* **通用直链**：``.mp4`` / ``.webm`` / ``.flv`` / ``.m4v`` / ``.mov`` / ``.mkv`` 等；
* **通用网页**：抓一次 HTML，从 ``<video>`` / ``<source>`` / ``og:video`` /
  JSON-LD / 脚本里的媒体地址找出视频；
* **HLS**（``.m3u8``）：主列表选最高码率，未加密的分片按顺序拼成 ``.ts``；
* **可选 yt-dlp**：只提供显式接口（``engine="ytdlp"`` 或直接调用
  ``download_with_ytdlp``），不做任何自动探测；不装也完全不影响内置能力。

不做什么：不绕付费 / 会员 / DRM / 登录墙；不破解验证码；不下载加密 HLS；
不并发下载多个视频（避免把站点打成压力测试）。
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlparse

from .download import format_size, sanitize_filename

logger = logging.getLogger("crawler")

VIEW_URL = "https://api.bilibili.com/x/web-interface/view"
NAV_URL = "https://api.bilibili.com/x/web-interface/nav"
PLAYURL_URL = "https://api.bilibili.com/x/player/wbi/playurl"
BILI_REFERER = "https://www.bilibili.com/"

# B 站 WBI 签名用的字符重排表；64 个下标覆盖 0–63
MIXIN_KEY_TAB = (
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
    61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
    36, 20, 34, 44, 52,
)

QUALITY_NAMES = {
    127: "8K",
    126: "杜比视界",
    125: "HDR",
    120: "4K",
    116: "1080P60",
    112: "1080P+",
    80: "1080P",
    74: "720P60",
    64: "720P",
    32: "480P",
    16: "360P",
    6: "240P",
}

VIDEO_SUFFIXES = (
    ".mp4", ".webm", ".flv", ".m4v", ".mov", ".mkv", ".ts",
)
PLAYLIST_SUFFIXES = (".m3u8",)
DASH_SUFFIXES = (".mpd",)

_BVID_RE = re.compile(r"[Bb][Vv]([0-9A-Za-z]{10})")
_VIDEO_SRC_RE = re.compile(
    r"<(?:video|source)\b[^>]*\bsrc\s*=\s*(?:\"([^\"]+)\"|'([^']+)'|([^\s>]+))",
    re.I,
)
_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.I)
_ATTR_RE = re.compile(
    r"([a-zA-Z_:.-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))"
)
_JSON_CONTENT_RE = re.compile(r"\"contentUrl\"\s*:\s*\"([^\"]+)\"")
_EMBEDDED_MEDIA_RE = re.compile(
    r"https?://[^\s\"'<>\\]+?\.(?:mp4|webm|flv|m4v|mov|mkv|m3u8)"
    r"(?:\?[^\s\"'<>\\]*)?",
    re.I,
)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_FORMAT_ATTR_RE = re.compile(r"([A-Z0-9-]+)=([^,]*)")

_MEDIA_META_KEYS = frozenset(
    {
        "og:video",
        "og:video:url",
        "og:video:secure_url",
        "twitter:player:stream",
    }
)

# B 站短链域名：没有 BV 号，但跟随跳转后就是视频页
BILI_SHORT_HOSTS = frozenset({"b23.tv", "bili2233.cn"})


class VideoError(RuntimeError):
    """视频解析 / 下载失败；消息可以直接展示给使用者。"""


class _NoProgressiveStream(VideoError):
    """B 站没有返回渐进式单文件流（通常只剩 DASH），调用方可尝试降级。"""


# ---------------------------------------------------------------------------
# B 站：BV 号、WBI 签名、view / playurl
# ---------------------------------------------------------------------------

def extract_bvid(text: str) -> str:
    """从 BV 号或视频页链接里取出规范 BV 号；没有返回空字符串。"""
    match = _BVID_RE.search(str(text or ""))
    return f"BV{match.group(1)}" if match else ""


def is_bilibili_target(text: str) -> bool:
    """BV 号、B 站域名或短链都算 B 站目标（短链要跟随跳转后再解析）。"""
    if extract_bvid(text):
        return True
    host = (urlparse(str(text or "")).hostname or "").lower()
    if host == "bilibili.com" or host.endswith(".bilibili.com"):
        return True
    return host in BILI_SHORT_HOSTS or host.endswith(".b23.tv")


def mixin_key(orig: str) -> str:
    """按 B 站固定的下标表重排 img_key + sub_key，取前 32 位。"""
    return "".join(orig[index] for index in MIXIN_KEY_TAB if index < len(orig))[:32]


def sign_params(
    values: Dict[str, Any],
    key: str,
    wts: Optional[int] = None,
) -> Dict[str, str]:
    """给查询参数补 wts 与 w_rid（WBI 签名），返回可直接 urlencode 的字典。"""
    params = {
        str(name): str(value)
        for name, value in values.items()
        if value is not None and str(value) != ""
    }
    params["wts"] = str(int(wts if wts is not None else time.time()))
    filtered = {name: re.sub(r"[!'()*]", "", value) for name, value in params.items()}
    query = urlencode(sorted(filtered.items()))
    params["w_rid"] = hashlib.md5((query + key).encode("utf-8")).hexdigest()
    return params


def _url_stem(url: str) -> str:
    return Path(urlparse(str(url or "")).path).stem


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clean_title(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _bili_error(code: Any, message: Any, where: str) -> str:
    known = {
        -400: "请求参数不正确",
        -404: "视频不存在或已被删除",
        -403: "没有访问权限（可能需要登录、会员或受地区限制）",
        62002: "视频不可见（可能已删除、设为私密或受地区限制）",
        62004: "视频正在审核中",
        87007: "该视频为充电专属，只支持公开免费视频",
        87008: "该视频为充电专属，只支持公开免费视频",
        -10403: "该视频受地区限制，当前网络无法访问",
    }
    detail = known.get(code) or str(message or "").strip() or "未知错误"
    return f"{where}失败（code={code}）：{detail}"


@dataclass(frozen=True)
class VideoPage:
    """B 站的一个分 P。"""

    cid: int
    page: int = 1
    title: str = ""
    duration: int = 0


@dataclass(frozen=True)
class VideoInfo:
    bvid: str
    aid: int
    title: str
    author: str
    duration: int
    pages: Tuple[VideoPage, ...]

    @property
    def first_cid(self) -> int:
        return self.pages[0].cid if self.pages else 0


@dataclass
class VideoStream:
    """一个可直接下载的单文件流（或 HLS 清单）。"""

    url: str
    size: int = 0
    quality: int = 0
    suffix: str = ".mp4"
    headers: Dict[str, str] = field(default_factory=dict)
    backup_urls: List[str] = field(default_factory=list)

    @property
    def quality_name(self) -> str:
        if self.quality in QUALITY_NAMES:
            return QUALITY_NAMES[self.quality]
        return f"{self.quality}P" if self.quality else "未知清晰度"


def parse_view(payload: Any, bvid_hint: str = "") -> VideoInfo:
    """解析 view 接口返回；付费 / 充电专属 / 不可见时给出可读错误。"""
    if not isinstance(payload, dict):
        raise VideoError("视频信息接口返回格式异常")
    code = payload.get("code")
    if code != 0:
        raise VideoError(_bili_error(code, payload.get("message") or payload.get("msg"), "读取视频信息"))
    data = payload.get("data")
    if not isinstance(data, dict):
        raise VideoError("视频信息接口没有返回 data")

    rights = data.get("rights") or {}
    if _as_int(rights.get("pay")) or _as_int(rights.get("ugc_pay")):
        raise VideoError("这是付费视频，只支持公开免费视频")
    if data.get("is_upower_exclusive"):
        raise VideoError("这是充电专属视频，只支持公开免费视频")

    pages: List[VideoPage] = []
    for index, item in enumerate(data.get("pages") or [], start=1):
        if not isinstance(item, dict):
            continue
        cid = _as_int(item.get("cid"))
        if not cid:
            continue
        pages.append(
            VideoPage(
                cid=cid,
                page=_as_int(item.get("page"), index) or index,
                title=_clean_title(item.get("part")),
                duration=_as_int(item.get("duration")),
            )
        )
    if not pages:
        cid = _as_int(data.get("cid"))
        if cid:
            pages.append(
                VideoPage(cid=cid, duration=_as_int(data.get("duration")))
            )
    if not pages:
        raise VideoError("接口没有返回可下载的分 P（cid）")

    return VideoInfo(
        bvid=str(data.get("bvid") or bvid_hint or ""),
        aid=_as_int(data.get("aid")),
        title=_clean_title(data.get("title")),
        author=_clean_title((data.get("owner") or {}).get("name")),
        duration=_as_int(data.get("duration")),
        pages=tuple(pages),
    )


def parse_playurl(payload: Any) -> VideoStream:
    """解析 playurl 的 durl；只剩 DASH 时抛 _NoProgressiveStream 供降级。"""
    if not isinstance(payload, dict):
        raise VideoError("取视频地址接口返回格式异常")
    code = payload.get("code")
    if code != 0:
        raise VideoError(_bili_error(code, payload.get("message") or payload.get("msg"), "取视频地址"))
    data = payload.get("data")
    if not isinstance(data, dict):
        raise VideoError("取视频地址接口没有返回 data")

    for item in data.get("durl") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        backups = [
            str(value).strip()
            for value in (item.get("backup_url") or [])
            if str(value).strip()
        ]
        return VideoStream(
            url=url,
            size=_as_int(item.get("size")),
            quality=_as_int(data.get("quality")),
            suffix=_suffix_from_url(url) or ".mp4",
            backup_urls=backups,
        )

    if data.get("dash"):
        raise _NoProgressiveStream(
            "该清晰度只提供 DASH 分离音视频（合并需要 ffmpeg），已尝试更低清晰度"
        )
    raise _NoProgressiveStream("接口没有返回可下载的单文件地址")


class WbiSigner:
    """获取并缓存 WBI 密钥；没有密钥时签名接口只返回 v_voucher。"""

    def __init__(
        self,
        get: Callable[[str], Any],
        *,
        logger_: Optional[logging.Logger] = None,
    ) -> None:
        self._get = get
        self.logger = logger_ or logger
        self._key = ""
        self._expires = 0.0

    def key(self) -> str:
        if self._key and time.time() < self._expires:
            return self._key
        payload = _get_json(self._get, NAV_URL, "获取 WBI 密钥")
        data = payload.get("data") if isinstance(payload, dict) else None
        image = (data or {}).get("wbi_img") or {}
        img_key = _url_stem(image.get("img_url", ""))
        sub_key = _url_stem(image.get("sub_url", ""))
        if not img_key or not sub_key:
            raise VideoError("没有拿到 WBI 签名密钥，请稍后重试或调大间隔")
        self._key = mixin_key(img_key + sub_key)
        self._expires = time.time() + 3600
        return self._key

    def sign(self, values: Dict[str, Any]) -> Dict[str, str]:
        return sign_params(values, self.key())


def _get_json(get: Callable[[str], Any], url: str, where: str) -> Dict[str, Any]:
    try:
        resp = get(url)
    except Exception as exc:  # noqa: BLE001 - 统一转成可读错误
        raise VideoError(f"{where}请求失败：{exc}") from exc
    payload = getattr(resp, "text", None)
    if isinstance(resp, dict):
        return resp
    try:
        data = json.loads(str(payload or ""))
    except ValueError as exc:
        status = getattr(resp, "status", "?")
        raise VideoError(f"{where}返回的不是 JSON（HTTP {status}）") from exc
    if not isinstance(data, dict):
        raise VideoError(f"{where}返回格式异常")
    return data


# ---------------------------------------------------------------------------
# 通用网页：找媒体地址
# ---------------------------------------------------------------------------

def _absolute(url: str, base: str) -> str:
    text = str(url or "").strip().replace("&amp;", "&").replace("\\/", "/")
    if not text:
        return ""
    joined = urljoin(base, text)
    return joined if joined.lower().startswith(("http://", "https://")) else ""


def _meta_attrs(tag: str) -> Dict[str, str]:
    attrs: Dict[str, str] = {}
    for match in _ATTR_RE.finditer(tag):
        name = match.group(1).lower()
        value = next(
            (group for group in match.groups()[1:] if group is not None), ""
        )
        attrs[name] = value
    return attrs


def find_media_urls(html: str, base_url: str) -> List[str]:
    """从页面 HTML 里按「video 标签 → og/twitter → JSON-LD → 脚本文本」找地址。"""
    text = str(html or "")
    found: List[str] = []

    def add(value: str) -> None:
        url = _absolute(value, base_url)
        if url and url not in found:
            found.append(url)

    for match in _VIDEO_SRC_RE.finditer(text):
        add(next((group for group in match.groups() if group), ""))

    for tag in _META_TAG_RE.findall(text):
        attrs = _meta_attrs(tag)
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key in _MEDIA_META_KEYS:
            add(attrs.get("content", ""))

    for match in _JSON_CONTENT_RE.finditer(text):
        add(match.group(1))

    for match in _EMBEDDED_MEDIA_RE.finditer(text):
        add(match.group(0))

    return found


def _html_title(html: str) -> str:
    match = _TITLE_RE.search(str(html or ""))
    return _clean_title(_unescape(match.group(1))) if match else ""


def _unescape(text: str) -> str:
    return (
        str(text or "")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
    )


def _looks_like_html(path: Path) -> bool:
    """下载结果是不是网页（登录页 / 错误页 / 嵌入页），避免存成假视频。"""
    try:
        with path.open("rb") as handle:
            head = handle.read(512)
    except OSError:
        return False
    text = head.lstrip().lower()
    return text.startswith((b"<!doctype html", b"<html", b"<head", b"<body"))


def _suffix_from_url(url: str) -> str:
    suffix = Path(unquote(urlparse(str(url or "")).path)).suffix.lower()
    if suffix in VIDEO_SUFFIXES:
        return suffix
    return ""


def is_media_url(url: str) -> bool:
    """是否直链视频 / 播放列表 / DASH 清单。"""
    path = urlparse(str(url or "")).path.lower()
    return path.endswith(VIDEO_SUFFIXES + PLAYLIST_SUFFIXES + DASH_SUFFIXES)


def _page_number(url: str) -> int:
    query = parse_qs(urlparse(str(url or "")).query)
    raw = (query.get("p") or [""])[0]
    return max(1, _as_int(raw, 1))


# ---------------------------------------------------------------------------
# 可选 yt-dlp：显式接口，不做自动探测
# ---------------------------------------------------------------------------

def _cookie_header(fetcher: Any) -> str:
    session = getattr(fetcher, "session", None)
    headers = getattr(session, "headers", {}) or {}
    return str(headers.get("Cookie", "") or "")


def _proxy_url(fetcher: Any) -> str:
    proxies = getattr(getattr(fetcher, "session", None), "proxies", {}) or {}
    return str(proxies.get("https") or proxies.get("http") or "")


def _ytdlp_format(with_ffmpeg: bool) -> str:
    """没有 ffmpeg 时只选单文件，避免下载完无法合并。"""
    if with_ffmpeg:
        return "bv*+ba/b[acodec!=none][vcodec!=none]/b"
    return "best[acodec!=none][vcodec!=none]/best"


def download_with_ytdlp(
    url: str,
    out_dir: Path,
    *,
    fetcher: Any = None,
    executable: str = "",
    logger_: Optional[logging.Logger] = None,
    progress: Optional[Callable[[str, int, int], None]] = None,
) -> Path:
    """可选的 yt-dlp 适配器：只有显式调用才会用到，不做任何自动检测。

    ``executable`` 留空时使用 Python 模块 ``yt_dlp``；填了路径就用子进程。
    两者都没有时抛 VideoError，内置下载不受影响。
    """
    log = logger_ or logger
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cookie = _cookie_header(fetcher)
    proxy = _proxy_url(fetcher)
    ffmpeg = shutil.which("ffmpeg")
    template = str(out_dir / "%(title).100s [%(id)s].%(ext)s")

    if executable:
        return _download_with_ytdlp_exe(
            url, template, exe=executable, cookie=cookie, proxy=proxy,
            ffmpeg=bool(ffmpeg), logger_=log,
        )
    return _download_with_ytdlp_module(
        url, template, cookie=cookie, proxy=proxy, ffmpeg=bool(ffmpeg),
        logger_=log, progress=progress,
    )


def _download_with_ytdlp_module(
    url: str,
    template: str,
    *,
    cookie: str,
    proxy: str,
    ffmpeg: bool,
    logger_: logging.Logger,
    progress: Optional[Callable[[str, int, int], None]],
) -> Path:
    try:
        # 动态导入，避免打包时把可选的 yt-dlp 一起打进 exe
        yt_dlp = importlib.import_module("yt_dlp")
    except ImportError as exc:  # noqa: BLE001 - 可选依赖缺失时转可读错误
        raise VideoError(
            "没有安装可选依赖 yt-dlp；可执行 pip install yt-dlp，"
            "或用 executable 参数指定 yt-dlp 可执行文件"
        ) from exc

    logger_.info("视频下载：使用 yt-dlp 模块")

    def hook(data: Dict[str, Any]) -> None:
        if progress is None or data.get("status") != "downloading":
            return
        try:
            progress(
                str(data.get("filename") or ""),
                int(data.get("downloaded_bytes") or 0),
                int(data.get("total_bytes") or data.get("total_bytes_estimate") or 0),
            )
        except Exception:  # noqa: BLE001 - 进度回调异常不影响下载
            pass

    options: Dict[str, Any] = {
        "outtmpl": template,
        "format": _ytdlp_format(ffmpeg),
        "noplaylist": True,
        "nooverwrites": True,
        "windowsfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "http_headers": {"Cookie": cookie} if cookie else {},
    }
    if proxy:
        options["proxy"] = proxy
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            path = ""
            if isinstance(info, dict):
                path = str(
                    info.get("filepath")
                    or (info.get("requested_downloads") or [{}])[0].get("filepath")
                    or ""
                )
            if not path:
                raise VideoError("yt-dlp 没有返回保存路径")
            return Path(path)
    except VideoError:
        raise
    except Exception as exc:  # noqa: BLE001 - 统一成可读错误
        raise VideoError(f"yt-dlp 下载失败：{exc}") from exc


def _download_with_ytdlp_exe(
    url: str,
    template: str,
    *,
    exe: str,
    cookie: str,
    proxy: str,
    ffmpeg: bool,
    logger_: logging.Logger,
) -> Path:
    logger_.info("视频下载：使用 yt-dlp 可执行文件 %s", exe)
    command = [
        exe,
        "--no-playlist",
        "--no-overwrites",
        "--newline",
        "--windows-filenames",
        "--print",
        "after_move:filepath",
        "-f",
        _ytdlp_format(ffmpeg),
        "-o",
        template,
    ]
    if cookie:
        command += ["--add-header", f"Cookie:{cookie}"]
    if proxy:
        command += ["--proxy", proxy]
    command.append(url)
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3600,
            check=False,
        )
    except OSError as exc:
        raise VideoError(f"yt-dlp 启动失败：{exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoError("yt-dlp 下载超时（1 小时）") from exc

    lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        reason = detail[-1] if detail else f"退出码 {result.returncode}"
        raise VideoError(f"yt-dlp 下载失败：{reason}")
    if not lines:
        raise VideoError("yt-dlp 没有输出保存路径")
    path = Path(lines[-1])
    if not path.is_file():
        raise VideoError(f"yt-dlp 报告的文件不存在：{path}")
    return path


# ---------------------------------------------------------------------------
# 下载器
# ---------------------------------------------------------------------------

class VideoDownloader:
    """按顺序下载视频；统计与错误集中在这里，CLI 与界面共用。

    ``engine``：``native``（默认，完全内置）、``ytdlp``（显式使用可选接口，
    ``ytdlp_command`` 留空时走 Python 模块，填路径则走可执行文件）。
    """

    def __init__(
        self,
        fetcher: Any,
        out_dir: Path,
        *,
        logger: Optional[logging.Logger] = None,
        qn: int = 80,
        max_size: int = 0,
        scan_pages: bool = True,
        overwrite: bool = False,
        engine: str = "native",
        ytdlp_command: str = "",
        progress: Optional[Callable[[str, int, int], None]] = None,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.fetcher = fetcher
        self.out_dir = Path(out_dir)
        self.logger = logger or logging.getLogger("crawler")
        self.qn = max(1, int(qn or 80))
        self.max_size = max(0, int(max_size or 0))
        self.scan_pages = bool(scan_pages)
        self.overwrite = bool(overwrite)
        self.engine = engine if engine in ("native", "ytdlp") else "native"
        self.ytdlp_command = str(ytdlp_command or "").strip()
        self.progress = progress
        self.should_stop = should_stop
        self.saved = 0
        self.skipped = 0
        self.failed = 0
        self.bytes = 0
        self.errors: List[str] = []
        self._signer: Optional[WbiSigner] = None

    # ------------------------------------------------------------------

    def handle(self, target: str, title: str = "", direct: bool = False) -> Optional[Path]:
        """下载一条并记录失败；批量调用用这个，不抛异常。"""
        try:
            return self.download(target, title=title, direct=direct)
        except VideoError as exc:
            self.failed += 1
            self.errors.append(str(exc))
            self.logger.warning("视频下载失败：%s", exc)
            return None
        except Exception as exc:  # noqa: BLE001 - 网络 / 磁盘异常也不能中断整批
            self.failed += 1
            message = f"{type(exc).__name__}：{exc}"
            self.errors.append(message)
            self.logger.warning("视频下载失败：%s", message)
            return None

    def download(self, target: str, title: str = "", direct: bool = False) -> Path:
        if self.should_stop is not None and self.should_stop():
            raise VideoError("已停止")
        text = str(target or "").strip()
        if not text:
            raise VideoError("下载地址为空")

        if self.engine == "ytdlp":
            return self._download_ytdlp(text, title)

        bvid = extract_bvid(text)
        if bvid:
            return self._download_bilibili(bvid, _page_number(text), title)

        if text.lower().startswith(("http://", "https://")):
            path = urlparse(text).path.lower()
            if is_media_url(text) or direct:
                if path.endswith(DASH_SUFFIXES):
                    raise VideoError("DASH 清单（.mpd）需要合并音视频，暂不支持")
                if path.endswith(PLAYLIST_SUFFIXES):
                    return self._download_hls(text, title)
                return self._download_direct(text, title)
            if not self.scan_pages:
                raise VideoError(f"不是媒体直链：{text}")
            return self._download_page(text, title)

        raise VideoError(f"无法识别的下载地址：{text}")

    def summary(self) -> str:
        parts = [f"下载视频 {self.saved} 个"]
        if self.bytes:
            parts.append(format_size(self.bytes))
        if self.skipped:
            parts.append(f"跳过 {self.skipped}")
        if self.failed:
            parts.append(f"失败 {self.failed}")
        return " · ".join(parts)

    # ------------------------------------------------------------------
    # B 站
    # ------------------------------------------------------------------

    def _download_bilibili(self, bvid: str, page_no: int, title: str) -> Path:
        info = parse_view(
            _get_json(self.fetcher.get, f"{VIEW_URL}?bvid={bvid}", "读取视频信息"),
            bvid,
        )
        index = min(max(1, page_no), len(info.pages)) - 1
        page = info.pages[index]
        try:
            stream = self._resolve_stream(bvid, page.cid)
        except _NoProgressiveStream as exc:
            raise VideoError(str(exc)) from exc

        display = title or (
            f"{info.title} P{page.page}" if len(info.pages) > 1 else info.title
        )
        stem = f"{display}_{bvid}_{page.cid}"
        base = self._base_path(stem, stream.suffix)
        if base.exists() and not self.overwrite:
            self.skipped += 1
            self.logger.info("视频已存在，跳过：%s", base.name)
            return base

        stream.headers = {
            "Referer": f"https://www.bilibili.com/video/{bvid}",
            "Origin": BILI_REFERER.rstrip("/"),
        }
        self.logger.info(
            "B站视频：%s（%s%s）",
            display or bvid,
            stream.quality_name,
            f"，{format_size(stream.size)}" if stream.size else "",
        )
        return self._download_stream(stream, self._unique_path(base))

    def _resolve_stream(self, bvid: str, cid: int) -> VideoStream:
        if self._signer is None:
            self._signer = WbiSigner(self.fetcher.get, logger_=self.logger)
        last_error: Optional[_NoProgressiveStream] = None
        for qn in self._qn_candidates():
            params = {
                "bvid": bvid,
                "cid": cid,
                "qn": qn,
                "fnval": "1",
                "fnver": "0",
                "fourk": "0",
            }
            signed = self._signer.sign(params)
            payload = _get_json(
                self.fetcher.get,
                f"{PLAYURL_URL}?{urlencode(signed)}",
                "取视频地址",
            )
            try:
                return parse_playurl(payload)
            except _NoProgressiveStream as exc:
                last_error = exc
                continue
        raise last_error or _NoProgressiveStream("没有可下载的清晰度")

    def _qn_candidates(self) -> List[int]:
        candidates = [self.qn, 64, 32, 16]
        seen: List[int] = []
        for value in candidates:
            if value not in seen:
                seen.append(value)
        return seen

    # ------------------------------------------------------------------
    # 通用站点
    # ------------------------------------------------------------------

    def _download_page(self, page_url: str, title: str) -> Path:
        try:
            resp = self.fetcher.get(page_url)
        except Exception as exc:  # noqa: BLE001 - 统一成可读错误
            raise VideoError(f"打开页面失败：{exc}") from exc
        status = int(getattr(resp, "status", 200) or 200)
        if status >= 400:
            raise VideoError(f"打开页面失败：HTTP {status}")
        # 短链（b23.tv 等）会跳到视频页：跟着最终地址识别 BV 号，交给 B 站解析
        final_url = str(getattr(resp, "url", "") or page_url)
        bvid = extract_bvid(final_url)
        if bvid:
            return self._download_bilibili(bvid, _page_number(final_url), title)
        html = str(getattr(resp, "text", "") or "")
        media = find_media_urls(html, page_url)
        if not media:
            raise VideoError(
                "页面里没有找到视频地址（可能需要登录，或视频由脚本动态加载）"
            )

        picked = media[0]
        name = title or _html_title(html) or Path(unquote(urlparse(page_url).path)).stem
        self.logger.info("页面视频：%s", _absolute(picked, page_url))
        if urlparse(picked).path.lower().endswith(PLAYLIST_SUFFIXES):
            return self._download_hls(picked, name, referer=page_url)
        if urlparse(picked).path.lower().endswith(DASH_SUFFIXES):
            raise VideoError("页面只提供 DASH 清单（.mpd），合并需要 ffmpeg，暂不支持")
        return self._download_direct(picked, name, referer=page_url)

    def _download_direct(self, url: str, title: str, referer: str = "") -> Path:
        suffix = _suffix_from_url(url) or ".mp4"
        name = title or Path(unquote(urlparse(url).path)).stem or "video"
        base = self._base_path(name, suffix)
        if base.exists() and not self.overwrite:
            self.skipped += 1
            self.logger.info("视频已存在，跳过：%s", base.name)
            return base
        stream = VideoStream(url=url, suffix=suffix)
        if referer:
            stream.headers["Referer"] = referer
        self.logger.info("开始下载视频：%s", url)
        return self._download_stream(stream, self._unique_path(base))

    def _download_ytdlp(self, url: str, title: str) -> Path:
        """显式使用可选 yt-dlp 接口；没有安装时抛出可读错误。"""
        path = download_with_ytdlp(
            url,
            self.out_dir,
            fetcher=self.fetcher,
            executable=self.ytdlp_command,
            logger_=self.logger,
            progress=self.progress,
        )
        size = path.stat().st_size if path.is_file() else 0
        self.saved += 1
        self.bytes += size
        self.logger.info("视频已保存：%s（%s）", path.name, format_size(size))
        self._notify(path.name, size, size)
        return path

    def _download_hls(self, playlist_url: str, title: str, referer: str = "") -> Path:
        """下载未加密 HLS：主列表选最高码率，分片按顺序拼接。"""
        try:
            resp = self.fetcher.get(playlist_url)
        except Exception as exc:  # noqa: BLE001 - 统一成可读错误
            raise VideoError(f"读取 HLS 清单失败：{exc}") from exc
        text = str(getattr(resp, "text", "") or "")
        if not text.lstrip().startswith("#EXTM3U"):
            raise VideoError("HLS 清单格式不正确")

        if "#EXT-X-STREAM-INF" in text:
            variants = _hls_variants(text, playlist_url)
            if not variants:
                raise VideoError("HLS 主列表里没有可用的清晰度")
            _, playlist_url = max(variants, key=lambda item: item[0])
            return self._download_hls(playlist_url, title, referer=referer)

        if "#EXT-X-BYTERANGE" in text:
            raise VideoError("HLS 使用字节范围分片，暂不支持")
        if _hls_encrypted(text):
            raise VideoError("HLS 分片已加密，内置下载不支持（需要 ffmpeg）")

        segments = [
            urljoin(playlist_url, line.strip())
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        if not segments:
            raise VideoError("HLS 清单里没有分片地址")
        if len(segments) > 5000:
            raise VideoError(f"HLS 分片过多（{len(segments)}），已停止")

        init_url = _hls_init(playlist_url, text)
        suffix = ".mp4" if init_url else ".ts"
        name = title or Path(unquote(urlparse(playlist_url).path)).stem
        base = self._base_path(name, suffix)
        if base.exists() and not self.overwrite:
            self.skipped += 1
            self.logger.info("视频已存在，跳过：%s", base.name)
            return base
        target = self._unique_path(base)
        headers = {"Referer": referer} if referer else {}

        self.out_dir.mkdir(parents=True, exist_ok=True)
        temp_dir = Path(tempfile.mkdtemp(prefix=".hls-", dir=str(self.out_dir)))
        parts: List[Path] = []
        total_bytes = 0
        try:
            urls = ([init_url] if init_url else []) + segments
            for index, url in enumerate(urls, start=1):
                if self.should_stop is not None and self.should_stop():
                    raise VideoError("已停止")
                part = temp_dir / f"{index:05d}.part"
                try:
                    info = self.fetcher.download_to(
                        url,
                        part,
                        max_size=0,
                        resume=False,
                        headers=headers or None,
                    )
                except Exception as exc:  # noqa: BLE001 - 指出是哪个分片失败
                    raise VideoError(
                        f"HLS 分片 {index}/{len(urls)} 下载失败：{exc}"
                    ) from exc
                total_bytes += int(info.get("size") or 0)
                parts.append(part)
                self._notify(target.name, total_bytes, 0)
                if index % 20 == 0 or index == len(urls):
                    self.logger.info("HLS 分片 %d/%d", index, len(urls))
            with target.open("wb") as output:
                for part in parts:
                    with part.open("rb") as source:
                        shutil.copyfileobj(source, output)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        if _looks_like_html(target):
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise VideoError("HLS 分片返回的是网页而不是视频（可能需要登录或链接已失效）")
        size = target.stat().st_size
        self.saved += 1
        self.bytes += size
        self.logger.info("视频已保存：%s（%s）", target.name, format_size(size))
        self._notify(target.name, size, size)
        return target

    # ------------------------------------------------------------------
    # 下载与命名
    # ------------------------------------------------------------------

    def _download_stream(self, stream: VideoStream, target: Path) -> Path:
        last_error: Optional[Exception] = None
        for url in [stream.url, *stream.backup_urls]:
            if self.should_stop is not None and self.should_stop():
                raise VideoError("已停止")
            try:
                info = self.fetcher.download_to(
                    url,
                    target,
                    max_size=self.max_size,
                    resume=True,
                    headers=stream.headers or None,
                    progress=lambda done, total: self._notify(
                        target.name, done, total
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - 换备用地址再试
                last_error = exc
                self.logger.warning("视频下载失败，尝试下一个地址：%s", exc)
                continue
            if _looks_like_html(target):
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
                last_error = VideoError(
                    "地址返回的是网页而不是视频文件（可能需要登录或页面已失效）"
                )
                self.logger.debug("%s：%s", last_error, url)
                continue
            size = int(info.get("size") or 0)
            self.saved += 1
            self.bytes += size
            self.logger.info("视频已保存：%s（%s）", target.name, format_size(size))
            return target
        if isinstance(last_error, VideoError):
            raise last_error
        raise VideoError(f"视频下载失败：{last_error}")

    def _base_path(self, stem: str, suffix: str) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        name = sanitize_filename(stem, fallback="video", limit=100)
        return self.out_dir / f"{name}{suffix}"

    def _unique_path(self, base: Path) -> Path:
        if self.overwrite or not base.exists():
            return base
        counter = 2
        while counter <= 1000:
            candidate = base.with_name(f"{base.stem}_{counter}{base.suffix}")
            if not candidate.exists():
                return candidate
            counter += 1
        return base

    def _notify(self, name: str, done: int, total: int) -> None:
        if self.progress is None:
            return
        try:
            self.progress(name, done, total)
        except Exception:  # noqa: BLE001 - 进度回调异常不影响下载
            pass


# ---------------------------------------------------------------------------
# HLS 小工具
# ---------------------------------------------------------------------------

def _hls_encrypted(text: str) -> bool:
    for line in text.splitlines():
        if not line.strip().upper().startswith("#EXT-X-KEY"):
            continue
        method = ""
        for name, value in _FORMAT_ATTR_RE.findall(line):
            if name.strip().upper() == "METHOD":
                method = value.strip().strip('"').upper()
        if method and method != "NONE":
            return True
    return False


def _hls_variants(text: str, base_url: str) -> List[Tuple[int, str]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    variants: List[Tuple[int, str]] = []
    for index, line in enumerate(lines):
        if not line.upper().startswith("#EXT-X-STREAM-INF"):
            continue
        bandwidth = 0
        for name, value in _FORMAT_ATTR_RE.findall(line):
            if name.strip().upper() == "BANDWIDTH":
                bandwidth = _as_int(value.strip().strip('"'))
        for nxt in lines[index + 1:]:
            if nxt.startswith("#"):
                continue
            variants.append((bandwidth, urljoin(base_url, nxt)))
            break
    return variants


def _hls_init(base_url: str, text: str) -> str:
    match = re.search(r"#EXT-X-MAP:[^\n]*URI=\"([^\"]+)\"", text)
    return urljoin(base_url, match.group(1)) if match else ""
