"""Windows 工作台磨砂效果，无需截屏或改变窗口透明度。"""
from __future__ import annotations

import sys
import tkinter as tk


def apply_frost(root: tk.Tk, enabled: bool) -> bool:
    """由系统合成背景。接口不可用时保持普通 Tk 窗口。"""
    if sys.platform != "win32" or sys.getwindowsversion().build < 17134:
        return False
    import ctypes as ct
    from ctypes import wintypes as wt

    class AccentPolicy(ct.Structure):
        _fields_ = [
            ("state", wt.DWORD), ("flags", wt.DWORD),
            ("tint", wt.DWORD), ("animation", wt.DWORD),
        ]

    class CompositionData(ct.Structure):
        _fields_ = [
            ("attribute", wt.DWORD), ("policy", ct.POINTER(AccentPolicy)), ("size", ct.c_size_t),
        ]

    try:
        user = ct.WinDLL("user32")
        # Tk 的绘图区是子窗口，效果加到外层 HWND 才能覆盖整个工作台。
        user.GetAncestor.argtypes = (wt.HWND, wt.UINT)
        user.GetAncestor.restype = wt.HWND
        hwnd = user.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
        if not hwnd:
            return False
        set_composition = user.SetWindowCompositionAttribute
        set_composition.argtypes = (wt.HWND, ct.POINTER(CompositionData))
        set_composition.restype = wt.BOOL
        # ACCENT_ENABLE_ACRYLICBLURBEHIND。AABBGGRR 深色遮罩压低浅色背景的亮度。
        policy = AccentPolicy(4, 2, 0xD5120E0C, 0) if enabled else AccentPolicy()
        data = CompositionData(19, ct.pointer(policy), ct.sizeof(policy))  # WCA_ACCENT_POLICY
        if not set_composition(hwnd, ct.byref(data)):
            return False
        # 显式让边框与子控件失效，避免等到切换焦点时才重绘。
        redraw = user.RedrawWindow
        redraw.argtypes = (wt.HWND, ct.c_void_p, wt.HANDLE, wt.UINT)
        redraw(hwnd, None, None, 0x0001 | 0x0080 | 0x0400)  # INVALIDATE | ALLCHILDREN | FRAME
        return True
    except (AttributeError, OSError, tk.TclError):
        return False
