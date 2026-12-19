"""Tk 主线程的工作线程启动边界，不接管任务本身或消息队列。"""
from __future__ import annotations

import gc
import threading


def start_worker(thread: threading.Thread) -> None:
    """避开 Thread.start 等待子线程就绪时的 Tk 析构互锁。

    CPython 在 start() 内等待子线程登记完成。若新线程在登记前恰好触发
    循环回收，遗留的 tkinter.Variable.__del__ 会向 Tcl 创建线程发同步
    请求，此刻双方互等。只在主线程的这个极短窗口暂停自动循环回收；
    无论启动成功/失败均恢复。引用计数不受影响，不等任务结束、不 join。
    已关闭 GC 的调用方和在其他线程里派发的任务都保持原有 GC 策略。
    """
    if threading.current_thread() is not threading.main_thread() or not gc.isenabled():
        thread.start()
        return
    gc.disable()
    try:
        thread.start()
    finally:
        gc.enable()
