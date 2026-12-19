"""应用内设置面板：界面偏好 + 网络覆盖 + 更新检查。

界面 / 动效 / 主题在进程启动时定稿，所以修改后提示「下次启动生效」；
网络覆盖（代理池、UA 池、Cookie）在下一次抓取时直接生效，不改写 sites.yaml。
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from .. import __version__
from ..appearance import THEME_CHOICES, active_theme
from ..api import (
    embedded_api,
    load_or_create_token,
    start_embedded_api,
    stop_embedded_api,
)
from ..config_io import export_config, import_config
from ..update import describe_manifest, fetch_manifest
from .ai_tools import ai_status, probe_llm, settings_for_llm
from .motion import animate_window
from .settings import Settings
from .theme import (
    BG,
    BORDER,
    CARD,
    CARD_X,
    CARD_Y,
    FONT_SMALL,
    INPUT_BG,
    MUTED,
    TEXT,
    DIALOG_X,
    DIALOG_Y,
    DARK_UI,
    style_window,
)
from .widgets import (
    card,
    hairline,
    link_button,
    primary_button,
    scrollbar,
    Choice,
    section_label,
    secondary_button,
)
from .workers import start_worker

_THEME_LABELS = THEME_CHOICES
_SCALE_LABELS = (("90%", 0.9), ("100%", 1.0), ("110%", 1.1), ("125%", 1.25))
_WEIGHT_LABELS = (("常规", "normal"), ("加粗", "bold"))
_MOTION_LABELS = (("跟随系统", "auto"), ("始终开启", "on"), ("关闭", "off"))
_EFFECT_LABELS = (("关闭", "off"), ("简洁（默认）", "simple"), ("丰富", "rich"))
_FROSTED_LABELS = ((("深灰纸面" if DARK_UI else "薄荷纸面"), True), ("实色", False))
_BACKGROUND_LABELS = (("纯色", "plain"), ("点阵（默认）", "grid"), ("星轨", "orbit"))
_LLM_PROFILE_LABELS = (
    ("自动（读 .env / 环境变量）", ""),
    ("本地模型（llama.cpp / Ollama）", "local"),
    ("在线 API（OpenAI 兼容）", "cloud"),
)
_VIDEO_QUALITY_LABELS = (
    ("1080P（默认，按可用清晰度回退）", 80),
    ("720P", 64),
    ("480P", 32),
    ("360P（省流量）", 16),
)
_VIDEO_ENGINE_LABELS = (
    ("内置下载器（默认，无需额外安装）", "native"),
    ("yt-dlp（可选，需本机已安装）", "ytdlp"),
)


def _label_of(labels: tuple[tuple[str, object], ...], value: object) -> str:
    for text, raw in labels:
        if raw == value:
            return text
    return labels[0][0]


def _value_of(labels: tuple[tuple[str, object], ...], label: str) -> object:
    for text, raw in labels:
        if text == label:
            return raw
    return labels[0][1]


def _closest_scale(value: object) -> str:
    """settings.json 里手写 1.05 这类值时，下拉框显示最接近的一档。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return _SCALE_LABELS[1][0]
    text, _raw = min(_SCALE_LABELS, key=lambda item: abs(float(item[1]) - number))
    return text


class SettingsDialog(tk.Toplevel):
    """模态设置窗口：保存后通过回调交回一份新的 Settings。"""

    def __init__(
        self,
        master: tk.Misc,
        settings: Optional[Settings],
        on_save: Callable[[Settings], None],
        *,
        base_dir: Optional[Path] = None,
        config_path: Optional[Path] = None,
        on_config_changed: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self._base_dir = Path(base_dir) if base_dir is not None else Path.cwd()
        self._config_path = (
            Path(config_path)
            if config_path is not None
            else self._base_dir / "config" / "sites.yaml"
        )
        self._on_config_changed = on_config_changed
        self._api_server = None
        self.title("设置")
        self.configure(bg=BG)
        # 高度按屏幕算并居中，内容区可滚动，保存键永远在可视范围内
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        height = min(820, max(560, screen_h - 120))
        x = max(16, (screen_w - 814) // 2)
        y = max(16, (screen_h - height) // 2 - 20)
        self.geometry(f"814x{height}+{x}+{y}")
        self.minsize(735, 545)
        self.transient(master.winfo_toplevel())
        self._base = settings or Settings()
        self._on_save = on_save
        self._update_queue: "queue.Queue[str]" = queue.Queue()

        outer = tk.Frame(self, bg=BG, padx=DIALOG_X, pady=DIALOG_Y)
        outer.pack(fill="both", expand=True)
        wrap = card(outer)
        wrap.pack(fill="both", expand=True)
        shell = tk.Frame(wrap, bg=CARD)
        shell.pack(fill="both", expand=True, padx=CARD_X, pady=CARD_Y)

        # 先把「保存 / 取消」占住底部，再把表单放进可滚动区域：
        # 屏幕再矮也不会出现按钮被挤出屏幕、找不到保存键的情况
        footer = tk.Frame(shell, bg=CARD)
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        primary_button(footer, "保存", self._save).pack(side="right")
        secondary_button(footer, "取消", lambda: self.destroy()).pack(
            side="right", padx=(0, 10)
        )

        view = tk.Frame(shell, bg=CARD)
        view.pack(fill="both", expand=True)
        rail = tk.Frame(view, bg=CARD)
        rail.pack(side="left", fill="y", padx=(0, 20))
        section_label(rail, "设置").pack(anchor="w", pady=(2, 18))
        self._sections = {}
        self._nav = {}
        canvas = tk.Canvas(view, bg=CARD, highlightthickness=0, bd=0)
        bar = scrollbar(view, canvas.yview, "vertical")
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._canvas = canvas
        host = tk.Frame(canvas, bg=CARD)
        self._scroll_window = canvas.create_window(
            (0, 0), window=host, anchor="nw"
        )
        host.bind(
            "<Configure>",
            lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(self._scroll_window, width=event.width),
        )

        def page(title, code):
            pane = tk.Frame(host, bg=CARD)
            self._sections[title] = pane
            option = Choice(rail, f"{len(self._sections):02}    {title}",
                            lambda: self._select_section(title), width=16)
            option.pack(fill="x", pady=(0, 4))
            self._nav[title] = option
            section_label(pane, title, code).pack(anchor="w", pady=(0, 12))
            return pane

        inner = page("外观与采集", "GENERAL")
        tk.Label(
            inner,
            text="晴册是浅色，夜航是纯黑灰白。主题与字号保存后，下次打开才生效；不会关闭当前标签。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(8, 8))
        hairline(inner).pack(fill="x", pady=(0, 12))

        self._theme_var = tk.StringVar(
            value=_label_of(_THEME_LABELS, active_theme(self._base.theme))
        )
        self._scale_var = tk.StringVar(value=_closest_scale(self._base.ui_scale))
        self._weight_var = tk.StringVar(
            value=_label_of(_WEIGHT_LABELS, self._base.font_weight)
        )
        self._motion_var = tk.StringVar(
            value=_label_of(_MOTION_LABELS, self._base.motion)
        )
        self._build_row(inner, "主题", self._theme_var, _THEME_LABELS)
        self._build_row(inner, "字号缩放", self._scale_var, _SCALE_LABELS)
        self._build_row(inner, "字体粗细", self._weight_var, _WEIGHT_LABELS)
        self._build_row(inner, "系统动画", self._motion_var, _MOTION_LABELS)
        self._effects_var = tk.StringVar(
            value=_label_of(_EFFECT_LABELS, self._base.effects)
        )
        self._background_var = tk.StringVar(
            value=_label_of(_BACKGROUND_LABELS, self._base.background)
        )
        self._build_row(inner, "动效强度", self._effects_var, _EFFECT_LABELS)
        self._build_row(inner, "背景图案", self._background_var, _BACKGROUND_LABELS)
        self._frosted_var = tk.StringVar(value=_label_of(_FROSTED_LABELS, self._base.frosted))
        self._build_row(inner, "流水线底色", self._frosted_var, _FROSTED_LABELS)
        tk.Label(
            inner,
            text="采集页 Ctrl+Shift+T 切换流水线底色；资料浏览器中该键恢复标签。"
            "关闭系统动画或启用 Windows 减少动画后，所有动效都会关闭。",
            font=FONT_SMALL, fg=MUTED, bg=CARD, anchor="w", justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(0, 8))

        self._auto_dedupe_var = tk.BooleanVar(value=self._base.auto_dedupe)
        ttk.Checkbutton(
            inner,
            text="自动去重（有 unique_by 的站点额外保存 SQLite）",
            variable=self._auto_dedupe_var,
        ).pack(anchor="w", pady=(8, 2))
        tk.Label(
            inner,
            text="开启后跨次运行会跳过已抓条目，并在输出旁多一个 .sqlite3 去重库；"
            "关闭后只做本次运行内去重。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(0, 4))

        inner = page("视频下载", "VIDEO")
        tk.Label(
            inner,
            text="采集页任务卡勾选「同时下载视频」后生效：按结果里的视频链接保存文件，"
            "只下载公开免费视频。B 站支持 1080P 以下的单文件清晰度，拿不到就自动降档。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(2, 8))

        self._video_qn_var = tk.StringVar(
            value=_label_of(_VIDEO_QUALITY_LABELS, self._base.video_qn)
        )
        self._video_engine_var = tk.StringVar(
            value=_label_of(_VIDEO_ENGINE_LABELS, self._base.video_engine)
        )
        self._build_row(inner, "清晰度", self._video_qn_var, _VIDEO_QUALITY_LABELS)
        self._build_row(inner, "下载引擎", self._video_engine_var, _VIDEO_ENGINE_LABELS)

        self._video_dir_var = tk.StringVar(value=self._base.video_dir)
        dir_row = tk.Frame(inner, bg=CARD)
        dir_row.pack(fill="x", pady=(0, 6))
        tk.Label(
            dir_row, text="下载目录", font=FONT_SMALL, fg=MUTED, bg=CARD, width=10,
            anchor="w",
        ).pack(side="left")
        ttk.Entry(
            dir_row, textvariable=self._video_dir_var, font=FONT_SMALL
        ).pack(side="left", fill="x", expand=True)
        link_button(dir_row, "浏览", self._pick_video_dir).pack(
            side="right", padx=(8, 0)
        )

        self._video_max_var = tk.StringVar(
            value=str(self._base.video_max_size_mb)
            if self._base.video_max_size_mb
            else ""
        )
        self._entry_row(inner, "大小上限MB", self._video_max_var)
        self._video_ytdlp_var = tk.StringVar(value=self._base.video_ytdlp_path)
        self._entry_row(inner, "yt-dlp 路径", self._video_ytdlp_var)
        self._video_scan_var = tk.BooleanVar(value=self._base.video_scan_pages)
        ttk.Checkbutton(
            inner,
            text="扫描普通网页找视频地址（<video> / og:video / JSON-LD）",
            variable=self._video_scan_var,
        ).pack(anchor="w", pady=(0, 2))
        tk.Label(
            inner,
            text="下载目录留空 = 输出前缀旁的 <输出>_videos；相对路径相对程序目录。"
            "大小上限 0 或留空表示不限制。yt-dlp 路径留空时按命令行工具查找，"
            "仅下载引擎选 yt-dlp 时才需要。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(0, 4))

        inner = page("网络覆盖", "NETWORK")
        tk.Label(
            inner,
            text="只对抓取与选择器检查生效，不改写 sites.yaml；留空表示沿用站点配置。"
            "代理池一行一个，按请求轮换；UA 池配多个时每次请求随机挑一个。"
            "代理示例：http://127.0.0.1:7890",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(2, 8))

        lines = []
        for item in [self._base.proxy, *self._base.proxies]:
            if item and item not in lines:
                lines.append(item)
        self._proxy_text = self._text_row(
            inner,
            "代理池（一行一个，按请求轮换）",
            "\n".join(lines),
            height=2,
        )
        self._ua_text = self._text_row(
            inner,
            "UA 池（一行一个，按请求随机挑选）",
            "\n".join(self._base.user_agents),
            height=2,
        )
        self._cookie_text = self._text_row(
            inner, "Cookie（整段粘贴）", self._base.cookie, height=2
        )

        inner = page("AI 服务", "MODEL")
        tk.Label(
            inner,
            text="云端 DeepSeek / OpenAI / 本地 llama.cpp 都走同一接口。"
            "启用后可做五件事：抓取时补字段与过滤、关键词扩展、检索重排、"
            "语义去重、解析规则建议。正文默认不发送；API Key 用 DPAPI 加密保存。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(2, 8))

        profile_row = tk.Frame(inner, bg=CARD)
        profile_row.pack(fill="x", pady=(0, 6))
        tk.Label(
            profile_row,
            text="连接方式",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            width=10,
            anchor="w",
        ).pack(side="left")
        self._llm_profile_var = tk.StringVar(
            value=_label_of(_LLM_PROFILE_LABELS, self._base.llm_profile)
        )
        ttk.Combobox(
            profile_row,
            textvariable=self._llm_profile_var,
            values=[text for text, _raw in _LLM_PROFILE_LABELS],
            state="readonly",
            font=FONT_SMALL,
        ).pack(side="left", fill="x", expand=True)

        self._llm_enabled_var = tk.BooleanVar(value=self._base.llm_enabled)
        ttk.Checkbutton(
            inner, text="启用 AI 增强（默认关闭）", variable=self._llm_enabled_var
        ).pack(anchor="w", pady=(0, 6))
        self._llm_allow_var = tk.BooleanVar(value=self._base.llm_allow_content)
        ttk.Checkbutton(
            inner,
            text="允许把网页正文发给模型（抽取 / 分类需要；本地模型不出本机）",
            variable=self._llm_allow_var,
        ).pack(anchor="w", pady=(0, 6))
        self._llm_key_var = tk.StringVar(value=self._base.llm_api_key)
        self._llm_base_var = tk.StringVar(value=self._base.llm_base_url)
        self._llm_model_var = tk.StringVar(value=self._base.llm_model)
        self._llm_local_base_var = tk.StringVar(value=self._base.llm_local_base_url)
        self._llm_local_model_var = tk.StringVar(value=self._base.llm_local_model)
        self._entry_row(inner, "云端 Key", self._llm_key_var, show="*")
        self._entry_row(inner, "云端地址", self._llm_base_var)
        self._entry_row(inner, "云端模型", self._llm_model_var)
        self._entry_row(inner, "本地地址", self._llm_local_base_var)
        self._entry_row(inner, "本地模型", self._llm_local_model_var)

        llm_row = tk.Frame(inner, bg=CARD)
        llm_row.pack(fill="x", pady=(2, 0))
        self._llm_status_var = tk.StringVar(value=self._llm_status_text())
        tk.Label(
            llm_row,
            textvariable=self._llm_status_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=300,
        ).pack(side="left", fill="x", expand=True)
        link_button(llm_row, "测试连接", self._check_llm).pack(side="right")
        self._llm_queue: queue.Queue[str] = queue.Queue()

        inner = page("MySQL 输出", "DATABASE")
        tk.Label(
            inner,
            text="输出格式选 mysql 时使用；数据库和表不存在会自动创建。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(2, 8))

        self._mysql_host_var = tk.StringVar(value=self._base.mysql_host)
        self._mysql_port_var = tk.StringVar(value=str(self._base.mysql_port))
        self._mysql_user_var = tk.StringVar(value=self._base.mysql_user)
        self._mysql_password_var = tk.StringVar(value=self._base.mysql_password)
        self._mysql_database_var = tk.StringVar(value=self._base.mysql_database)
        self._mysql_table_var = tk.StringVar(value=self._base.mysql_table)
        self._entry_row(inner, "主机", self._mysql_host_var)
        self._entry_row(inner, "端口", self._mysql_port_var)
        self._entry_row(inner, "用户名", self._mysql_user_var)
        self._entry_row(inner, "密码", self._mysql_password_var, show="*")
        self._entry_row(inner, "数据库", self._mysql_database_var)
        self._entry_row(inner, "表名", self._mysql_table_var)

        mysql_row = tk.Frame(inner, bg=CARD)
        mysql_row.pack(fill="x", pady=(2, 0))
        self._mysql_status_var = tk.StringVar(value="")
        tk.Label(
            mysql_row,
            textvariable=self._mysql_status_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=300,
        ).pack(side="left", fill="x", expand=True)
        link_button(mysql_row, "测试连接", self._check_mysql).pack(side="right")
        self._mysql_queue: queue.Queue[str] = queue.Queue()

        inner = page("定时任务", "SCHEDULE")
        self._default_webhook_var = tk.StringVar(value=self._base.default_webhook)
        self._entry_row(inner, "默认 Webhook", self._default_webhook_var)
        tk.Label(
            inner,
            text="新建定时任务时预填这个地址；留空则不预填。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=300,
        ).pack(fill="x", pady=(0, 6))

        inner = page("更新检查", "UPDATES")
        self._update_url_var = tk.StringVar(value=self._base.update_url)
        self._entry_row(inner, "清单 URL", self._update_url_var)

        update_row = tk.Frame(inner, bg=CARD)
        update_row.pack(fill="x", pady=(6, 0))
        self._update_var = tk.StringVar(value="")
        tk.Label(
            update_row,
            textvariable=self._update_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=300,
        ).pack(side="left", fill="x", expand=True)
        link_button(update_row, "检查更新", self._check_update).pack(side="right")

        inner = page("本地 API", "API")
        tk.Label(
            inner,
            text="给脚本 / 其他程序调用：只监听 127.0.0.1，请求必须带 Bearer 令牌。"
            "抓取以子进程运行，不会卡住界面。关闭程序后自动停止。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(2, 8))

        api_row = tk.Frame(inner, bg=CARD)
        api_row.pack(fill="x", pady=(0, 6))
        self._api_enabled_var = tk.BooleanVar(value=bool(self._base.api_enabled))
        ttk.Checkbutton(
            api_row, text="随程序启动", variable=self._api_enabled_var
        ).pack(side="left")
        tk.Label(
            api_row, text="端口", font=FONT_SMALL, fg=MUTED, bg=CARD
        ).pack(side="left", padx=(14, 4))
        self._api_port_var = tk.StringVar(value=str(self._base.api_port))
        ttk.Entry(
            api_row, textvariable=self._api_port_var, font=FONT_SMALL, width=8
        ).pack(side="left")

        api_status_row = tk.Frame(inner, bg=CARD)
        api_status_row.pack(fill="x", pady=(4, 6))
        self._api_status_var = tk.StringVar(value="")
        tk.Label(
            api_status_row,
            textvariable=self._api_status_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=300,
        ).pack(side="left", fill="x", expand=True)
        link_button(api_status_row, "启动", self._start_api).pack(side="right")
        link_button(api_status_row, "停止", self._stop_api).pack(side="right", padx=(0, 10))
        link_button(api_status_row, "复制令牌", self._copy_api_token).pack(
            side="right", padx=(0, 10)
        )

        inner = page("站点配置迁移", "CONFIG")
        tk.Label(
            inner,
            text="导出一个 YAML 备份（defaults + sites，不含账号与抓取结果）；"
            "导入时默认按 key 合并，同名覆盖。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=430,
        ).pack(fill="x", pady=(2, 6))
        config_row = tk.Frame(inner, bg=CARD)
        config_row.pack(fill="x", pady=(0, 6))
        self._config_status_var = tk.StringVar(value="")
        tk.Label(
            config_row,
            textvariable=self._config_status_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=240,
        ).pack(side="left", fill="x", expand=True)
        link_button(config_row, "导出配置", self._export_config).pack(side="right")
        link_button(config_row, "导入配置", self._import_config).pack(
            side="right", padx=(0, 10)
        )
        self._refresh_api_status()

        def _wheel(event: tk.Event) -> None:
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        def _bind_wheel(widget: tk.Misc) -> None:
            widget.bind("<MouseWheel>", _wheel, add="+")
            for child in widget.winfo_children():
                _bind_wheel(child)

        _bind_wheel(host)
        self._select_section("外观与采集")
        canvas.bind("<MouseWheel>", _wheel)

        self.protocol("WM_DELETE_WINDOW", lambda: self.destroy())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.focus_set()
        style_window(self)
        animate_window(self)

    # ------------------------------------------------------------------

    def _select_section(self, title: str) -> None:
        for key, pane in self._sections.items():
            self._nav[key].select(key == title)
            pane.pack_forget()
        self._sections[title].pack(fill="x")
        self._canvas.update_idletasks()
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._canvas.yview_moveto(0)

    def _build_row(
        self,
        parent: tk.Frame,
        label: str,
        var: tk.StringVar,
        labels: tuple[tuple[str, object], ...],
    ) -> None:
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=(0, 8))
        tk.Label(
            row, text=label, font=FONT_SMALL, fg=MUTED, bg=CARD, width=10,
            anchor="w",
        ).pack(side="left")
        if len(labels) == 1:
            tk.Label(row, textvariable=var, font=FONT_SMALL, fg=TEXT,
                     bg=CARD, padx=5, pady=5, anchor="w").pack(side="left", fill="x", expand=True)
            return
        combo = ttk.Combobox(
            row,
            textvariable=var,
            values=[item[0] for item in labels],
            state="readonly",
            font=FONT_SMALL,
        )
        combo.pack(side="left", fill="x", expand=True)

    def _entry_row(
        self,
        parent: tk.Frame,
        label: str,
        var: tk.StringVar,
        show: Optional[str] = None,
    ) -> None:
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=(0, 6))
        tk.Label(
            row, text=label, font=FONT_SMALL, fg=MUTED, bg=CARD, width=10,
            anchor="w",
        ).pack(side="left")
        ttk.Entry(row, textvariable=var, font=FONT_SMALL, show=show or "").pack(
            side="left", fill="x", expand=True
        )

    def _text_row(self, parent: tk.Frame, label: str, value: str, height: int) -> tk.Text:
        tk.Label(
            parent, text=label, font=FONT_SMALL, fg=MUTED, bg=CARD, anchor="w"
        ).pack(fill="x", pady=(2, 4))
        text = tk.Text(
            parent,
            height=height,
            wrap="word",
            font=FONT_SMALL,
            bg=INPUT_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        text.pack(fill="x", pady=(0, 8))
        if value:
            text.insert("1.0", value)
        return text

    # ------------------------------------------------------------------

    def _save(self) -> None:
        agents = [
            line.strip()
            for line in self._ua_text.get("1.0", "end").splitlines()
            if line.strip()
        ][:10]
        cookie = " ".join(
            line.strip()
            for line in self._cookie_text.get("1.0", "end").splitlines()
            if line.strip()
        )
        proxies = [
            line.strip()
            for line in self._proxy_text.get("1.0", "end").splitlines()
            if line.strip()
        ][:10]
        mysql = self._mysql_values()
        api_port = self._api_port()
        settings = replace(
            self._base,
            theme=_value_of(_THEME_LABELS, self._theme_var.get()),
            ui_scale=_value_of(_SCALE_LABELS, self._scale_var.get()),
            font_weight=_value_of(_WEIGHT_LABELS, self._weight_var.get()),
            motion=_value_of(_MOTION_LABELS, self._motion_var.get()),
            effects=_value_of(_EFFECT_LABELS, self._effects_var.get()),
            background=_value_of(_BACKGROUND_LABELS, self._background_var.get()),
            frosted=_value_of(_FROSTED_LABELS, self._frosted_var.get()),
            auto_dedupe=self._auto_dedupe_var.get(),
            proxy=proxies[0] if proxies else "",
            proxies=proxies,
            user_agents=agents,
            cookie=cookie,
            default_webhook=self._default_webhook_var.get().strip(),
            update_url=self._update_url_var.get().strip(),
            video_qn=int(
                _value_of(_VIDEO_QUALITY_LABELS, self._video_qn_var.get())
            ),
            video_dir=self._video_dir_var.get().strip(),
            video_scan_pages=self._video_scan_var.get(),
            video_max_size_mb=self._video_max_size(),
            video_engine=str(
                _value_of(_VIDEO_ENGINE_LABELS, self._video_engine_var.get())
            ),
            video_ytdlp_path=self._video_ytdlp_var.get().strip(),
            mysql_host=mysql["host"],
            mysql_port=mysql["port"],
            mysql_user=mysql["user"],
            mysql_password=mysql["password"],
            mysql_database=mysql["database"],
            mysql_table=mysql["table"],
            llm_enabled=self._llm_enabled_var.get(),
            llm_api_key=self._llm_key_var.get().strip(),
            llm_base_url=self._llm_base_var.get().strip() or self._base.llm_base_url,
            llm_model=self._llm_model_var.get().strip() or self._base.llm_model,
            llm_profile=str(
                _value_of(_LLM_PROFILE_LABELS, self._llm_profile_var.get()) or ""
            ),
            llm_local_base_url=self._llm_local_base_var.get().strip(),
            llm_local_model=self._llm_local_model_var.get().strip(),
            llm_allow_content=self._llm_allow_var.get(),
            api_enabled=self._api_enabled_var.get(),
            api_port=api_port,
        )
        self._on_save(settings)
        self._sync_api(settings)
        self.destroy()

    def _api_port(self) -> int:
        try:
            return max(1024, min(65535, int(self._api_port_var.get().strip())))
        except (TypeError, ValueError):
            return self._base.api_port

    def _video_max_size(self) -> int:
        """单文件大小上限（MB）；留空表示不限制。"""
        text = self._video_max_var.get().strip()
        if not text:
            return 0
        try:
            return max(0, min(10240, int(text)))
        except (TypeError, ValueError):
            return self._base.video_max_size_mb

    def _pick_video_dir(self) -> None:
        current = self._video_dir_var.get().strip()
        initial = current if current and Path(current).is_dir() else str(self._base_dir)
        target = filedialog.askdirectory(
            parent=self, title="选择视频下载目录", initialdir=initial
        )
        if target:
            self._video_dir_var.set(target)

    # ----- 本地 API -----

    def _refresh_api_status(self) -> None:
        server = embedded_api()
        if server is None:
            self._api_status_var.set("未启动")
            return
        self._api_status_var.set(
            f"运行中：{server.url}（令牌保存在 data/api-token.txt）"
        )

    def _start_api(self) -> None:
        port = self._api_port()
        server = start_embedded_api(self._base_dir, self._config_path, port=port)
        if server is None:
            self._api_status_var.set("启动失败：端口被占用或没有权限，换个端口再试。")
            return
        self._api_enabled_var.set(True)
        self._api_port_var.set(str(server.port))
        self._refresh_api_status()

    def _stop_api(self) -> None:
        stop_embedded_api()
        self._api_enabled_var.set(False)
        self._refresh_api_status()

    def _copy_api_token(self) -> None:
        token = load_or_create_token(self._base_dir)
        try:
            self.clipboard_clear()
            self.clipboard_append(token)
        except tk.TclError:
            self._api_status_var.set(f"令牌：{token}")
            return
        self._api_status_var.set("令牌已复制到剪贴板。")

    def _sync_api(self, settings: Settings) -> None:
        """保存时应用「随程序启动」：勾上就启动，取消就停止。"""
        server = embedded_api()
        if settings.api_enabled and server is None:
            self._start_api()
        elif not settings.api_enabled and server is not None:
            stop_embedded_api()

    # ----- 站点配置迁移 -----

    def _export_config(self) -> None:
        target = filedialog.asksaveasfilename(
            parent=self,
            title="导出站点配置",
            defaultextension=".yaml",
            filetypes=[("YAML 配置", "*.yaml"), ("所有文件", "*.*")],
            initialfile="sites-export.yaml",
        )
        if not target:
            return
        try:
            summary = export_config(self._config_path, Path(target))
        except Exception as exc:  # noqa: BLE001 - 面板里展示可读错误
            messagebox.showerror("导出失败", str(exc), parent=self)
            return
        self._config_status_var.set(f"已导出 {summary['sites']} 个站点。")

    def _import_config(self) -> None:
        source = filedialog.askopenfilename(
            parent=self,
            title="导入站点配置",
            filetypes=[("YAML 配置", "*.yaml *.yml"), ("所有文件", "*.*")],
        )
        if not source:
            return
        if not messagebox.askyesno(
            "导入配置",
            "导入会先完整校验，校验通过才写回 sites.yaml。\n"
            "同名站点默认覆盖；继续吗？",
            parent=self,
        ):
            return
        try:
            summary = import_config(self._config_path, Path(source))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导入失败", str(exc), parent=self)
            return
        self._config_status_var.set(
            f"新增 {summary['added']}，覆盖 {summary['updated']}，"
            f"跳过 {summary['skipped']}。"
        )
        if self._on_config_changed is not None:
            self._on_config_changed()

    def _mysql_values(self) -> dict:
        """校验端口；非法时回退到原值，避免把坏配置写进 settings.json。"""
        try:
            port = max(1, min(65535, int(self._mysql_port_var.get().strip())))
        except ValueError:
            port = self._base.mysql_port
        return {
            "host": self._mysql_host_var.get().strip() or "127.0.0.1",
            "port": port,
            "user": self._mysql_user_var.get().strip() or "root",
            "password": self._mysql_password_var.get(),
            "database": self._mysql_database_var.get().strip() or "webcrawler",
            "table": self._mysql_table_var.get().strip() or "crawler_items",
        }

    # ------------------------------------------------------------------
    # MySQL 连接测试

    def _check_mysql(self) -> None:
        values = self._mysql_values()
        self._mysql_status_var.set("正在连接…")
        start_worker(threading.Thread(
            target=self._test_mysql, args=(values,), daemon=True
        ))
        self.after(200, self._poll_mysql)

    def _test_mysql(self, values: dict) -> None:
        try:
            from ..storage_mysql import MysqlStore

            store = MysqlStore(
                site="__connection_test__",
                unique_by=(),
                create_database=True,
                **values,
            )
            target = store.describe()
            store.close()
            message = f"连接成功：MySQL {target}"
        except Exception as exc:  # noqa: BLE001 - 面板里展示可读错误
            message = f"连接失败：{exc}"
        self._mysql_queue.put(message)

    def _poll_mysql(self) -> None:
        if not self.winfo_exists():
            return
        try:
            message = self._mysql_queue.get_nowait()
        except queue.Empty:
            self.after(200, self._poll_mysql)
            return
        self._mysql_status_var.set(message)

    # ------------------------------------------------------------------
    # AI 连接测试

    def _llm_status_text(self) -> str:
        info = ai_status(self._base, base_dir=self._base_dir)
        source = str(info.get("source", ""))
        if not info.get("enabled"):
            return f"当前未启用（来源：{source}）；勾选启用并保存后生效。"
        profile = "本地模型" if info.get("profile") == "local" else "在线 API"
        return (
            f"当前生效：{profile} · {info.get('model')} @ {info.get('base_url')}"
            f"（来源：{source}）"
        )

    def _llm_test_settings(self) -> Settings:
        profile = _value_of(_LLM_PROFILE_LABELS, self._llm_profile_var.get())
        return settings_for_llm(
            self._base,
            llm_profile=str(profile or ""),
            llm_enabled=self._llm_enabled_var.get(),
            llm_allow_content=self._llm_allow_var.get(),
            llm_api_key=self._llm_key_var.get().strip(),
            llm_base_url=self._llm_base_var.get().strip() or self._base.llm_base_url,
            llm_model=self._llm_model_var.get().strip() or self._base.llm_model,
            llm_local_base_url=self._llm_local_base_var.get().strip(),
            llm_local_model=self._llm_local_model_var.get().strip(),
        )

    def _check_llm(self) -> None:
        test = self._llm_test_settings()
        self._llm_status_var.set("正在连接…（本地模型可能需要几十秒启动）")
        start_worker(threading.Thread(target=self._test_llm, args=(test,), daemon=True))
        self.after(300, self._poll_llm)

    def _test_llm(self, settings: Settings) -> None:
        try:
            _ok, message = probe_llm(settings, base_dir=self._base_dir)
        except Exception as exc:  # noqa: BLE001 - 面板里展示可读错误
            message = f"连接失败：{exc}"
        self._llm_queue.put(message)

    def _poll_llm(self) -> None:
        if not self.winfo_exists():
            return
        try:
            message = self._llm_queue.get_nowait()
        except queue.Empty:
            self.after(300, self._poll_llm)
            return
        self._llm_status_var.set(message)

    # ------------------------------------------------------------------
    # 更新检查

    def _check_update(self) -> None:
        url = self._update_url_var.get().strip()
        if not url:
            self._update_var.set("未配置版本清单 URL。")
            return
        self._update_var.set("正在检查…")
        start_worker(threading.Thread(
            target=self._fetch_update, args=(url,), daemon=True
        ))
        self.after(150, self._poll_update)

    def _fetch_update(self, url: str) -> None:
        try:
            manifest = fetch_manifest(url)
            _newer, message = describe_manifest(manifest, __version__)
        except Exception as exc:  # noqa: BLE001 - 网络/JSON 错误都显示在面板里
            message = f"检查失败：{exc}"
        self._update_queue.put(message)

    def _poll_update(self) -> None:
        """Tk 控件只能在主线程改：worker 把结果放进队列，这里定时取。"""
        if not self.winfo_exists():
            return
        try:
            message = self._update_queue.get_nowait()
        except queue.Empty:
            self.after(150, self._poll_update)
            return
        self._update_var.set(message)
