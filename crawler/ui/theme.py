"""资料工作台的晴册、夜航配色及共用字体、控件、原生标题栏。"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Optional

from ..appearance import DARK_THEME, THEME_ENV, active_theme

# Tk 控件与自绘图元使用同一配色。下次载入 GUI 时才取新设置，不重建存活的标签。
THEME_VARIANT = active_theme(os.environ.get(THEME_ENV))
DARK_UI = THEME_VARIANT == DARK_THEME
UI_SCALE = 1.0

# 底面、面板、文字。边界与中性文字不混用：弱线不承担键盘焦点与控件识别。
BG = "#F5F7EF"
CARD = "#FFFEFA"
CARD_2 = "#EDF4EB"
CARD_HOVER = "#E3F1EB"
PRESS_BG = "#CFE8DD"
INPUT_BG = "#FFFFFF"
BORDER = "#CBD9D2"
BORDER_STRONG = "#879C95"
BORDER_HOVER = "#517B73"
BORDER_SOFT = "#DCE6DE"
DIVIDER = "#DFE8E0"
TEXT = "#21364A"
MUTED = "#455E68"
FAINT = "#526970"

# 青绿负责交互；浅青只作底色。亮柠黄只作书签/提示，错误仍具有独立色与文字。
ACCENT = "#00695C"
ACCENT_HOVER = "#004D43"
ACCENT_SOFT = "#E8F4EC"
ACCENT_SOFT_2 = "#D1ECE0"
ACCENT_DIM = "#669E90"
ACTION = "#087669"
ACTION_HOVER = "#005F54"
ACTION_DISABLED = "#E7ECE6"
ACTION_DISABLED_TEXT = "#556763"
ACTION_TEXT = "#FFFFFF"
CITRUS = "#FDE191"
CITRUS_LIGHT = "#FFF4CB"
CITRUS_INK = "#695015"
BLUE_TINT = "#DFEEF7"
BLUE_NOTE = "#265D7C"
GRAPH = "#17796B"

HEADER = "#EAF2E8"
OK = "#266549"
OK_BG = "#E2F2E7"
WARN = "#77520E"
WARN_BG = "#FFF1CA"
ERROR = "#983947"
ERROR_BG = "#FCECF0"
IDLE = "#546A6D"
MAGENTA = "#874C78"

# 夜航使用真正黑底。浅灰细线分区，白色主操作；状态用文字标记，不靠彩色。
if DARK_UI:
    BG, CARD, INPUT_BG, HEADER = "#000000", "#000000", "#000000", "#000000"
    CARD_2, CARD_HOVER, PRESS_BG = "#101010", "#1B1B1B", "#282828"
    BORDER, BORDER_STRONG, BORDER_HOVER = "#383838", "#898989", "#AEAEAE"
    BORDER_SOFT, DIVIDER = "#242424", "#2C2C2C"
    TEXT, MUTED, FAINT = "#F5F5F5", "#CFCFCF", "#B0B0B0"
    ACCENT, ACCENT_HOVER = "#EEEEEE", "#FFFFFF"
    ACCENT_SOFT, ACCENT_SOFT_2, ACCENT_DIM = "#161616", "#242424", "#888888"
    ACTION, ACTION_HOVER = "#EEEEEE", "#FFFFFF"
    ACTION_DISABLED, ACTION_DISABLED_TEXT, ACTION_TEXT = "#171717", "#9E9E9E", "#080808"
    CITRUS, CITRUS_LIGHT, CITRUS_INK = "#BCBCBC", "#202020", "#DDDDDD"
    BLUE_TINT, BLUE_NOTE, GRAPH = "#171717", "#C9C9C9", "#D2D2D2"
    OK, OK_BG = "#D5D5D5", "#121212"
    WARN, WARN_BG = "#DCDCDC", "#1A1A1A"
    ERROR, ERROR_BG = "#FFFFFF", "#282828"
    IDLE, MAGENTA = "#AAAAAA", "#D5D5D5"

HEADER_SUB, HEADER_HATCH, GOLD = MUTED, HEADER, CITRUS_INK
IDLE_BG, CYAN = CARD_2, BLUE_NOTE

# 独立的表格/日志表面仍保持边缘对比。
LIGHT_BG = CARD
LIGHT_INK = TEXT
LIGHT_MUTED = MUTED
LIGHT_LINE = BORDER
PAPER_HEAD = CARD_2
PAPER_HOVER = CARD_HOVER
PAPER_PRESS = PRESS_BG
PAPER_SELECT = ACCENT_SOFT_2
PAPER_SELECT_FG = TEXT
PAPER_BAR = GRAPH
LOG_BG = INPUT_BG
LOG_FG = TEXT
LOG_INFO = MUTED
LOG_TIME = FAINT
LOG_SELECT = ACCENT_SOFT_2
PREVIEW_ODD = "#080808" if DARK_UI else "#F3F7F1"
PREVIEW_HEAD = CARD_2
PREVIEW_SELECT = ACCENT_SOFT_2
PREVIEW_SELECT_FG = ACCENT
PREVIEW_FLASH = CITRUS_LIGHT
TREND_FILL = ACCENT_SOFT
FLOW_DOT = BORDER
BACKDROP_DOT = "#171717" if DARK_UI else "#E1E9DF"
BACKDROP_LINE = "#1C1C1C" if DARK_UI else "#E0EAE1"
BACKDROP_STAR = "#323232" if DARK_UI else "#BDCDC3"
BACKDROP_GLOW = ACCENT_SOFT

FLAT_UI = True
RADIUS = 9
HERO_BG = BG
HERO_IMAGE = False

# 中文与阅读数字沿用已安装的字体；保留捆绑字库供兼容入口。

def _font_families_installed() -> set[str]:
    """用字体注册表探测已装字体，避免在导入时创建 Tk 根窗口。"""
    names: set[str] = set()
    try:
        import winreg
    except ImportError:
        return names
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
    )
    suffixes = (
        " (TrueType)", " (OpenType)", " (TrueType Collection)",
        " (All res)", " (TrueType Collection Font)",
    )
    for hive, path in roots:
        try:
            key = winreg.OpenKey(hive, path)
        except OSError:
            continue
        try:
            index = 0
            while True:
                try:
                    label, _value, _typ = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                family = label
                for suffix in suffixes:
                    if family.endswith(suffix):
                        family = family[: -len(suffix)]
                        break
                family = family.strip()
                if family:
                    names.add(family)
        finally:
            key.Close()
    return names


_FONT_FAMILIES = {name.lower(): name for name in _font_families_installed()}

# 随包分发的拉丁字体（SIL OFL，见 assets/fonts/NOTICE.md）：族名 → 文件名。
BUNDLED_FONTS = {
    "Michroma": "Michroma-Regular.ttf",
    "Chakra Petch SemiBold": "ChakraPetch-SemiBold.ttf",
}


def _bundled_font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "assets" / "fonts")
        bundled = getattr(sys, "_MEIPASS", None)
        if bundled:
            dirs.append(Path(bundled) / "assets" / "fonts")
    dirs.append(Path(__file__).resolve().parents[2] / "assets" / "fonts")
    return dirs


def load_bundled_fonts() -> list[str]:
    """把 assets/fonts 里的字体按「仅本进程可见」载入，返回载入成功的族名。

    只走 Windows 自带的 AddFontResourceExW（FR_PRIVATE），不写注册表、不要管理员
    权限，进程退出即消失。别的平台、关掉（CRAWLER_BUNDLED_FONTS=0）或文件缺失时
    返回空列表，界面退回回退字体。
    """
    if os.environ.get("CRAWLER_BUNDLED_FONTS", "1").strip() == "0":
        return []
    if sys.platform != "win32":
        return []
    try:
        import ctypes

        add_font = ctypes.windll.gdi32.AddFontResourceExW  # type: ignore[attr-defined]
        add_font.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
        add_font.restype = ctypes.c_int
    except (AttributeError, OSError, ImportError):
        return []
    loaded: list[str] = []
    for family, filename in BUNDLED_FONTS.items():
        for folder in _bundled_font_dirs():
            path = folder / filename
            if not path.is_file():
                continue
            try:
                if add_font(str(path), 0x10, None) > 0:  # FR_PRIVATE
                    loaded.append(family)
                    _FONT_FAMILIES[family.lower()] = family
            except OSError:
                pass
            break
    return loaded


BUNDLED_LOADED = load_bundled_fonts()


def _pick_family(*candidates: str) -> str:
    """按优先级挑选已装字体；一个都没有就退回最后一个候选。"""
    for name in candidates:
        found = _FONT_FAMILIES.get(name.lower())
        if found:
            return found
    return candidates[-1]


def tracked(text: str, gap: str = "\u200a") -> str:
    """给全大写拉丁标识加一点字距，中文和空格保持原样。"""
    if not text:
        return text
    parts: list[str] = []
    word: list[str] = []

    def flush() -> None:
        if word:
            parts.append(gap.join(word))
            word.clear()

    for char in text:
        if char == " ":
            flush()
            parts.append("  ")
        else:
            word.append(char)
    flush()
    return "".join(parts)


FAMILY = _pick_family("Noto Sans SC", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI")
FAMILY_MEDIUM = _pick_family("Noto Sans SC Medium", FAMILY)
FAMILY_LIGHT = _pick_family(
    "Noto Sans SC DemiLight", "Noto Sans SC Light", FAMILY,
)
SERIF = _pick_family("Noto Serif SC", "Noto Sans SC", "Microsoft YaHei UI", "Georgia")
SERIF_MEDIUM = _pick_family("Noto Serif SC Medium", "Noto Serif SC SemiBold", SERIF)
SERIF_LIGHT = _pick_family("Noto Serif SC Light", "Noto Serif SC ExtraLight", SERIF)
SERIF_LATIN = _pick_family(
    "Sitka Display", "Sitka Heading", "Georgia", "Palatino Linotype", "Times New Roman",
)
DIN = _pick_family("Segoe UI Variable Text", "Segoe UI", "Bahnschrift", "Tahoma")
DIN_BOLD = _pick_family(
    "Segoe UI Variable Text Semibold", "Segoe UI Variable Text Semibol",
    "Segoe UI", "Bahnschrift",
)
DISPLAY = _pick_family(
    "Sitka Display", "Segoe UI Variable Display", "Georgia", "Segoe UI",
)
KICKER = _pick_family(
    "Segoe UI Variable Small", "Segoe UI Variable Text", "Segoe UI", "Bahnschrift",
)
MONO = _pick_family("Cascadia Code", "Cascadia Mono", "Consolas", "Courier New")
HEITI = FAMILY                                    # 中文标题：粗黑体（配 bold）
TECH_WIDE = DIN_BOLD
TECH = DIN_BOLD


def _wide(size: int) -> list:
    """数字使用系统无衬线；不额外放大宽字或增加字距。"""
    return [TECH_WIDE, size, "bold"]


# 字体粗细在进程启动时定稿（设置面板保存后提示重启生效）。
# Tk 只支持 normal / bold 两档，所以这里只做「常规 / 加粗」。
FONT_WEIGHT = os.environ.get("CRAWLER_FONT_WEIGHT", "normal").strip().lower()
BODY_WEIGHT = "bold" if FONT_WEIGHT == "bold" else "normal"


def _face(family: str, size: int, weight: str | None = None) -> tuple:
    """已是 Medium/Light 等独立字族时不再叠 bold，避免双倍加粗。"""
    lowered = family.lower()
    if any(token in lowered for token in (" medium", " semibold", " bold", " black")):
        return (family, size) if weight else (family, size)
    if weight:
        return (family, size, weight)
    return (family, size)


# 字号层级：衬线承担展示与章节，无衬线承担表单、表格和密排界面。
# 用 list 而不是 tuple：apply_theme 里用 Tk 的已装字族再精修时，已导入的引用会一起更新。
FONT = list(_face(FAMILY, 11, BODY_WEIGHT))
FONT_SMALL = list(_face(FAMILY, 10, BODY_WEIGHT))
FONT_CAPTION = list(_face(FAMILY_LIGHT, 10, BODY_WEIGHT if FAMILY_LIGHT == FAMILY else None))
FONT_BOLD = list(_face(FAMILY_MEDIUM, 11, "bold"))
FONT_HEADING = list(_face(FAMILY_MEDIUM, 10, "bold"))
FONT_SECTION = list(_face(HEITI, 12, "bold"))
FONT_TITLE = list(_face(HEITI, 26, "bold"))
FONT_SUBTITLE = list(_face(FAMILY, 12, BODY_WEIGHT))
FONT_BRAND = list(_face(HEITI, 14, "bold"))
FONT_NUMBER = _wide(20)
FONT_HERO_NUMBER = _wide(14)
FONT_DATA = [TECH, 12]
FONT_CODE = [DIN, 10]
FONT_KICKER = _wide(8)
FONT_MONO = [MONO, 11]
FONT_GIANT = _wide(44)
FONT_DISPLAY_LATIN = [SERIF_LATIN, 28, "italic"]
FONT_PAGE_TITLE = list(_face(HEITI, 18, "bold"))   # 页面标题带：粗黑体
FONT_METRIC = _wide(28)                    # 概览页三张状态卡的大号读数


def refine_fonts(root: tk.Misc) -> None:
    """用 Tk 的字族列表精修一次：注册表往往只写到家族名，不写 Medium / Cascadia。"""
    global FAMILY, FAMILY_MEDIUM, FAMILY_LIGHT
    global SERIF, SERIF_MEDIUM, SERIF_LIGHT, SERIF_LATIN
    global DIN, DIN_BOLD, DISPLAY, KICKER, MONO, HEITI, TECH_WIDE, TECH
    try:
        installed = {name.lower(): name for name in root.tk.call("font", "families")}
    except tk.TclError:
        return
    if not installed:
        return

    def pick(*candidates: str) -> str:
        for name in candidates:
            found = installed.get(name.lower())
            if found:
                return found
        return candidates[-1]

    FAMILY = pick("Noto Sans SC", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI")
    FAMILY_MEDIUM = pick("Noto Sans SC Medium", FAMILY)
    FAMILY_LIGHT = pick("Noto Sans SC DemiLight", "Noto Sans SC Light", FAMILY)
    SERIF = pick("Noto Serif SC", "Noto Sans SC", "Microsoft YaHei UI", "Georgia")
    SERIF_MEDIUM = pick("Noto Serif SC Medium", "Noto Serif SC SemiBold", SERIF)
    SERIF_LIGHT = pick("Noto Serif SC Light", "Noto Serif SC ExtraLight", SERIF)
    SERIF_LATIN = pick(
        "Sitka Display", "Sitka Heading", "Georgia", "Palatino Linotype", "Times New Roman",
    )
    DIN = pick("Segoe UI Variable Text", "Segoe UI", "Bahnschrift", "Tahoma")
    DIN_BOLD = pick(
        "Segoe UI Variable Text Semibold", "Segoe UI Variable Text Semibol",
        "Segoe UI", "Bahnschrift",
    )
    DISPLAY = pick("Sitka Display", "Segoe UI Variable Display", "Georgia", "Segoe UI")
    KICKER = pick(
        "Segoe UI Variable Small", "Segoe UI Variable Text", "Segoe UI", "Bahnschrift",
    )
    MONO = pick("Cascadia Code", "Cascadia Mono", "Consolas", "Courier New")
    HEITI = FAMILY
    TECH_WIDE = DIN_BOLD
    TECH = DIN_BOLD
    FONT[:] = list(_face(FAMILY, 11, BODY_WEIGHT))
    FONT_SMALL[:] = list(_face(FAMILY, 10, BODY_WEIGHT))
    FONT_CAPTION[:] = list(
        _face(FAMILY_LIGHT, 10, BODY_WEIGHT if FAMILY_LIGHT == FAMILY else None)
    )
    FONT_BOLD[:] = list(_face(FAMILY_MEDIUM, 11, "bold"))
    FONT_HEADING[:] = list(_face(FAMILY_MEDIUM, 10, "bold"))
    FONT_SECTION[:] = list(_face(HEITI, 12, "bold"))
    FONT_TITLE[:] = list(_face(HEITI, 26, "bold"))
    FONT_SUBTITLE[:] = list(_face(FAMILY, 12, BODY_WEIGHT))
    FONT_BRAND[:] = list(_face(HEITI, 14, "bold"))
    FONT_NUMBER[:] = _wide(20)
    FONT_HERO_NUMBER[:] = _wide(14)
    FONT_DATA[:] = [TECH, 12]
    FONT_CODE[:] = [DIN, 10]
    FONT_KICKER[:] = _wide(8)
    FONT_MONO[:] = [MONO, 11]
    FONT_GIANT[:] = _wide(44)
    FONT_DISPLAY_LATIN[:] = [SERIF_LATIN, 28, "italic"]
    FONT_PAGE_TITLE[:] = list(_face(HEITI, 18, "bold"))
    FONT_METRIC[:] = _wide(28)

    # 和资料浏览器对齐：固定高度的面板不让 Windows DPI、Tk 和应用缩放三次叠乘。
    # 明确保存的应用字号比例仍独立生效，系统缩放只为固定面板预留适度余量。
    dpi = float(root.tk.call("tk", "scaling")) / UI_SCALE
    points = min(1.0, (1.12 * 96 / 72) / max(0.5, dpi))
    for spec in (
        FONT, FONT_SMALL, FONT_CAPTION, FONT_BOLD, FONT_HEADING, FONT_SECTION,
        FONT_TITLE, FONT_SUBTITLE, FONT_BRAND, FONT_NUMBER, FONT_HERO_NUMBER,
        FONT_DATA, FONT_CODE, FONT_KICKER, FONT_MONO, FONT_GIANT,
        FONT_DISPLAY_LATIN, FONT_PAGE_TITLE, FONT_METRIC,
    ):
        spec[1] = max(5, round(spec[1] * points))

# ---------------------------------------------------------------------------
# 间距：统一走 4 的倍数
# ---------------------------------------------------------------------------

PAGE_X = 28             # 页面左右留白
PAGE_Y = 20             # 页面上下留白
GAP = 16                # 区块/卡片之间
CARD_X = 20             # 卡片内左右留白
CARD_Y = 18             # 卡片内上下留白
DIALOG_X = 16           # 子窗口外边距（统一原先 16/18 与 14/16 的混用）
DIALOG_Y = 16
RADIUS_HINT = RADIUS    # 现代主题统一圆角


def apply_ui_scale(root: tk.Tk, scale: float) -> None:
    """按用户偏好放大/缩小界面。必须在创建控件前调用，只影响之后的字号解析。"""
    global UI_SCALE
    try:
        factor = max(0.8, min(1.6, float(scale)))
    except (TypeError, ValueError):
        return
    UI_SCALE = factor
    if abs(factor - 1.0) < 0.01:
        return
    try:
        base = float(root.tk.call("tk", "scaling"))
        root.tk.call("tk", "scaling", base * factor)
    except tk.TclError:
        pass


def apply_theme(root: tk.Tk) -> None:
    """统一样式。clam 才允许自定义颜色，vista 主题会忽略大部分配置。"""
    refine_fonts(root)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", font=FONT, background=BG, foreground=TEXT)

    # 输入类控件：白底、清楚的边沿，聚焦时用青色描边。
    # padding 从 7 收到 5：输入框高度少 4px，任务卡在 820 高的窗口里更紧凑。
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(
            name,
            padding=5,
            fieldbackground=INPUT_BG,
            background=INPUT_BG,
            foreground=TEXT,
            insertcolor=TEXT,
            bordercolor=BORDER_STRONG,
            lightcolor=BORDER_STRONG,
            darkcolor=BORDER_STRONG,
            arrowcolor=MUTED,
        )
        style.map(
            name,
            fieldbackground=[("readonly", INPUT_BG), ("disabled", CARD_2)],
            foreground=[("disabled", FAINT)],
            bordercolor=[("focus", ACCENT), ("hover", BORDER_HOVER)],
            lightcolor=[("focus", ACCENT)],
            darkcolor=[("focus", ACCENT)],
        )

    style.configure(
        "Error.TSpinbox",
        fieldbackground=ERROR_BG,
        foreground=TEXT,
        insertcolor=TEXT,
        bordercolor=ERROR,
        lightcolor=ERROR,
        darkcolor=ERROR,
        arrowcolor=ERROR,
    )
    style.map(
        "Error.TSpinbox",
        bordercolor=[("focus", ERROR), ("hover", ERROR)],
        lightcolor=[("focus", ERROR)],
        darkcolor=[("focus", ERROR)],
    )

    style.configure(
        "Search.TEntry",
        padding=(9, 6),
        fieldbackground=INPUT_BG,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
    )
    style.map(
        "Search.TEntry",
        fieldbackground=[("focus", INPUT_BG)],
        bordercolor=[("focus", ACCENT)],
        lightcolor=[("focus", ACCENT)],
        darkcolor=[("focus", ACCENT)],
    )

    # 勾选框用实心青底和白色记号，与选中状态一致。
    style.configure(
        "TCheckbutton",
        background=CARD,
        foreground=TEXT,
        focuscolor=CARD,
        padding=2,
        indicatorbackground=INPUT_BG,
        indicatorforeground=ACTION_TEXT,
        upperbordercolor=BORDER_STRONG,
        lowerbordercolor=BORDER_STRONG,
        indicatormargin=(0, 0, 8, 0),
    )
    style.map(
        "TCheckbutton",
        background=[("active", CARD)],
        foreground=[("active", TEXT)],
        indicatorbackground=[("selected", ACCENT), ("active", CARD_2)],
        upperbordercolor=[("selected", ACCENT), ("active", BORDER_STRONG)],
        lowerbordercolor=[("selected", ACCENT), ("active", BORDER_STRONG)],
    )

    style.configure(
        "Small.TButton",
        padding=(9, 3),
        background=CARD,
        foreground=MUTED,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        focuscolor=CARD,
        font=FONT_SMALL,
    )
    style.map(
        "Small.TButton",
        background=[("active", CARD_2)],
        foreground=[("active", TEXT)],
        bordercolor=[("hover", BORDER_STRONG)],
    )

    style.configure(
        "Accent.Horizontal.TProgressbar",
        troughcolor=BG,
        bordercolor=BG,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        background=ACCENT,
    )

    # 滚动条：ttk 只有 clam 才能上色；经典 tk 滚动条在 Windows 上会被画成白色
    for orient_name in ("Vertical", "Horizontal"):
        style.configure(
            f"Dark.{orient_name}.TScrollbar",
            background=BORDER,
            troughcolor=BG,
            bordercolor=BG,
            lightcolor=BORDER,
            darkcolor=BORDER,
            arrowcolor=MUTED,
            arrowsize=12,
            gripcount=0,
            width=10,
        )
        style.map(
            f"Dark.{orient_name}.TScrollbar",
            background=[("active", BORDER_STRONG), ("pressed", BORDER_STRONG)],
            arrowcolor=[("active", TEXT)],
        )
        style.configure(
            f"Paper.{orient_name}.TScrollbar",
            background=LIGHT_MUTED,
            troughcolor=LIGHT_BG,
            bordercolor=LIGHT_BG,
            lightcolor=LIGHT_MUTED,
            darkcolor=LIGHT_MUTED,
            arrowcolor=LIGHT_INK,
            arrowsize=12,
            gripcount=0,
            width=10,
        )
        style.map(
            f"Paper.{orient_name}.TScrollbar",
            background=[("active", LIGHT_INK), ("pressed", LIGHT_INK)],
            arrowcolor=[("active", LIGHT_INK)],
        )

    style.configure(
        "Preview.Treeview",
        background=CARD,
        fieldbackground=CARD,
        foreground=TEXT,
        rowheight=32,
        borderwidth=0,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        font=FONT_SMALL,
    )
    style.map(
        "Preview.Treeview",
        background=[("selected", PREVIEW_SELECT)],
        foreground=[("selected", PREVIEW_SELECT_FG)],
    )
    style.configure(
        "Preview.Treeview.Heading",
        background=PREVIEW_HEAD,
        foreground=MUTED,
        relief="flat",
        borderwidth=0,
        font=FONT_HEADING,
        padding=(10, 8),
    )
    style.map("Preview.Treeview.Heading", background=[("active", CARD_2)])

    # 纸面表格：配置页与历史记录用同一套墨色读数
    style.configure(
        "Paper.Treeview",
        background=LIGHT_BG,
        fieldbackground=LIGHT_BG,
        foreground=LIGHT_INK,
        rowheight=32,
        borderwidth=0,
        bordercolor=LIGHT_LINE,
        lightcolor=LIGHT_LINE,
        darkcolor=LIGHT_LINE,
        font=FONT_SMALL,
    )
    style.map(
        "Paper.Treeview",
        background=[("selected", PAPER_SELECT)],
        foreground=[("selected", PAPER_SELECT_FG)],
    )
    style.configure(
        "Paper.Treeview.Heading",
        background=PAPER_HEAD,
        foreground=LIGHT_INK,
        relief="flat",
        borderwidth=0,
        font=FONT_HEADING,
        padding=(10, 8),
    )
    style.map("Paper.Treeview.Heading", background=[("active", PAPER_HOVER)])

    # 下拉列表是原生 Tk Listbox，只能通过 option 数据库上色
    root.option_add(
        "*TCombobox*Listbox.font",
        f"{{{FAMILY}}} {FONT[1]}",
    )
    menu_bg = BG if DARK_UI else CARD_2
    root.option_add("*TCombobox*Listbox.background", menu_bg)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", PREVIEW_SELECT)
    root.option_add("*TCombobox*Listbox.selectForeground", ACCENT)
    root.option_add("*TCombobox*Listbox.borderWidth", 0)
    root.option_add("*Menu.background", menu_bg)
    root.option_add("*Menu.foreground", TEXT)
    root.option_add("*Menu.activeBackground", ACCENT_SOFT_2)
    root.option_add("*Menu.activeForeground", ACCENT)
    root.option_add("*Menu.font", f"{{{FAMILY}}} 10 {BODY_WEIGHT}")


# ---------------------------------------------------------------------------
# 素材定位
# ---------------------------------------------------------------------------


def asset_path(
    base_dir: Path, bundled_dir: Optional[Path], name: str
) -> Optional[Path]:
    """先找 exe/项目旁的 assets，再找 PyInstaller 解压出来的内置素材。"""
    candidates = [Path(base_dir) / "assets" / name]
    if bundled_dir is not None:
        candidates.append(Path(bundled_dir) / "assets" / name)
    for path in candidates:
        if path.is_file():
            return path
    return None


def _colorref(value: str) -> int:
    """#RRGGBB → Windows COLORREF（0x00BBGGRR）。"""
    raw = value.lstrip("#")
    red, green, blue = (int(raw[index:index + 2], 16) for index in (0, 2, 4))
    return (blue << 16) | (green << 8) | red


def apply_dark_titlebar(window: tk.Misc) -> None:
    """只给本窗口选择浅/深系统标题栏；不改 Windows 全局外观。

    Win10 2004+ 用 DWMWA_USE_IMMERSIVE_DARK_MODE（20）；Win11 再直接给
    标题栏、边框和标题文字上色。任何一步失败都安静跳过，界面照常可用。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        parent = ctypes.windll.user32.GetParent
        parent.argtypes, parent.restype = (wintypes.HWND,), wintypes.HWND
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        set_attribute.restype = ctypes.c_long
        handle = window.winfo_id()
        hwnd = parent(handle) or handle
        dark = ctypes.c_int(DARK_UI)
        for attribute in (20, 19):
            if set_attribute(
                hwnd, attribute, ctypes.byref(dark), ctypes.sizeof(dark)
            ) == 0:
                break
        caption, edge, ink = getattr(window, "caption_palette", (BG, BORDER, TEXT))
        for attribute, color in (
            (35, caption),        # DWMWA_CAPTION_COLOR
            (34, edge),    # DWMWA_BORDER_COLOR
            (36, ink),      # DWMWA_TEXT_COLOR
        ):
            value = ctypes.c_int(_colorref(color))
            set_attribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:  # noqa: BLE001 - 非 Win11 或旧版 dwmapi 没有这些属性
        pass


def style_window(window: tk.Misc) -> None:
    """给窗口使用当前主题底色和原生标题栏。

    窗口映射到屏幕时再刷一次标题栏：部分系统在首次创建时还没有
    完整 HWND，设置窗口已经用这个办法避免白边闪回。
    """
    try:
        window.configure(bg=BG)
    except tk.TclError:
        pass
    apply_dark_titlebar(window)

    def _on_map(event: tk.Event) -> None:
        if event.widget is window:
            apply_dark_titlebar(window)

    try:
        window.bind("<Map>", _on_map, add="+")
    except tk.TclError:
        pass
