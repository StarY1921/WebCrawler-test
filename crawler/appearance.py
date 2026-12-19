"""启动和设置共同使用的主题选项。不导入 Tk 或访问设置文件。"""

THEME_ENV = "CRAWLER_THEME"
DEFAULT_THEME = "qingce"
DARK_THEME = "yehang"
THEME_CHOICES = (("晴册（浅色）", DEFAULT_THEME), ("夜航（深色）", DARK_THEME))
LEGACY_THEMES = ("orbital", "steel")
THEMES = (DEFAULT_THEME, DARK_THEME, *LEGACY_THEMES)


def active_theme(value: object) -> str:
    """旧主题与损坏值只回晴册，不再启用已淘汰的皮肤。"""
    return DARK_THEME if value == DARK_THEME else DEFAULT_THEME
