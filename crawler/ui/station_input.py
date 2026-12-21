"""Open the requested panel on the Tk thread, leaving active edits intact."""
import json
import os
import queue
import sys
import threading

from .workers import start_worker


def listen(app):
    inbox = queue.Queue()
    root = app.root

    def read():
        try:
            with os.fdopen(os.dup(sys.stdin.fileno()), "rb") as stream:
                for raw in stream:
                    inbox.put(json.loads(raw))
        except (OSError, ValueError, TypeError):
            pass
        finally:
            inbox.put(None)

    def poll():
        if not inbox.empty() and not root.grab_current():
            msg = inbox.get_nowait()
            if msg is None:
                return
            if isinstance(msg, dict):
                navigate(msg)
        root.after(160, poll)

    def navigate(msg):
        root.deiconify()
        root.lift()
        panel = msg.get("panel")
        browser = app.browser
        hub = browser.hub
        if panel == "collector":
            if hub:
                hub.withdraw()
            app._switch_view("collect")
            return
        app.show_discovery()
        if not app._in_discovery:
            return
        if panel == "reader":
            if hub:
                hub.withdraw()
            return
        if panel not in ("research", "assistant"):
            return
        browser.missions()
        hub = browser.hub
        topic = msg.get("topic")
        if not hub.answer and topic:
            hub.topic.set(topic)
            hub.invoke("reload")
            hub.query.set(msg.get("query", ""))
            hub.invoke("search")
        if panel == "assistant" and not hub.answer:
            hub.invoke("ask")

    start_worker(threading.Thread(target=read, daemon=True))
    poll()
