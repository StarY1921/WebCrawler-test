"""专题资料、证据与复查。持久化和网络访问均由内核负责。"""
from __future__ import annotations

import queue
import sqlite3
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .. import missions as m
from ..navigation import Trail, Visit
from ..reading import is_demo
from .record_ai import RecordAI
from .sunset import ACCENT, INK, LINE, PAGE, PAPER, QUIET, SIGNAL, SIGNAL_TEXT, dress_caption
from .workers import start_worker


class MissionHub(tk.Toplevel):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser, self._font = browser, browser._font
        self.graph_bindings = []
        self.lib = m.Library(browser.shelf.path.with_name("missions.sqlite3"))
        self.watches, self.jobs = {}, {}
        self.pending_changes = {}
        self.bind("<Destroy>", self.cleanup, add="+")
        self.docs, self.hits, self.key = [], [], None
        self.topic = tk.StringVar(self, "我的研究")
        self.query = tk.StringVar(self)
        self.notice = tk.StringVar(self)
        self.title("星 STARRY  /  研究专题")
        self.geometry("1080x700")
        self.minsize(890, 560)
        self.configure(bg=PAGE)
        dress_caption(self)
        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self.bind("<Escape>", lambda e: self.withdraw())
        header = self.bar(self, PAPER)
        self.label(header, "研究专题", 20, True)
        self.groups = ttk.Combobox(header, textvariable=self.topic, state="readonly", font=self._font(14), width=18)
        self.groups.pack(side="left", padx=12)
        self.groups.bind("<<ComboboxSelected>>", lambda e: self.invoke("reload"))
        self.btn(header, "＋ 新专题", self.create)
        self.btn(header, "网址试跑", self.trial, True, "right")
        self.btn(header, "保存标签组", lambda: self.save(True), side="right")
        self.btn(header, "存当前资料", self.save, side="right")
        footer = self.bar(self, PAPER, "bottom")
        self.btn(footer, "专题问答", self.ask, True, "right")
        self.btn(footer, "导出简报", self.export, side="right")
        self.btn(footer, "阅读所选", self.read, side="right")
        tk.Label(footer, textvariable=self.notice, bg=PAPER, fg=QUIET, anchor="w",
                 font=self._font(13)).pack(fill="x", expand=True)
        panes = tk.PanedWindow(self, bg=PAGE, sashwidth=10, bd=0, relief="flat")
        panes.pack(fill="both", expand=True, padx=14, pady=12)
        left, right = (tk.Frame(panes, bg=PAPER) for _ in range(2))
        panes.add(left, width=278, minsize=238, stretch="never")
        panes.add(right, minsize=540)
        heading = self.bar(left)
        self.stats = self.label(heading, "资料库", 16, True)
        self.btn(heading, "刷新", self.reload, side="right")
        for title, action in (("移出专题", self.remove), ("恢复标签组", self.restore_all)):
            self.btn(left, title, action, side="bottom")
        self.watch_btn = self.btn(left, "每 15 分钟复查", self.toggle, side="bottom")
        self.check_btn = self.btn(left, "立即复查", self.check, side="bottom")
        self.meta = tk.Label(left, bg=PAPER, fg=QUIET, justify="left", anchor="w", font=self._font(13))
        self.meta.pack(side="bottom", fill="x", padx=14, pady=12)
        self.files = self.listbox(left)
        self.files.bind("<<ListboxSelect>>", self.select)
        self.files.bind("<Double-1>", lambda e: self.invoke("restore"))
        top = self.bar(right)
        self.btn(top, "检索", self.search, True, "right")
        self.label(top, "专题检索", 14, True)
        self.entry = tk.Entry(top, textvariable=self.query, bg=PAGE, fg=INK, insertbackground=INK,
                              font=self._font(15), relief="flat", bd=7)
        self.entry.pack(fill="x", expand=True, padx=(0, 6))
        self.entry.bind("<Return>", lambda e: self.search())
        modes = self.bar(right)
        self.tabs = [self.btn(modes, title, action) for title, action in
                     (("证据", self.search), ("变更", self.diff), ("关系图", self.graph))]
        self.total = self.label(modes, "", 13)
        self.dashboard = tk.Label(right, bg=PAGE, fg=QUIET, font=self._font(13), anchor="w", padx=12, pady=7)
        self.dashboard.pack(fill="x", padx=12, pady=(0, 6))
        self.detail = tk.Text(right, bg=PAGE, fg=INK, wrap="char", bd=0, padx=14, pady=12,
                              font=self._font(14), height=5, width=4, state="disabled", spacing2=4)
        self.detail.pack(side="bottom", fill="x", padx=14, pady=12)
        self.body = tk.Frame(right, bg=PAPER)
        self.body.pack(fill="both", expand=True)
        self.results = self.listbox(self.body)
        self.results.bind("<<ListboxSelect>>", self.preview)
        self.results.bind("<Double-1>", lambda e: self.invoke("read"))
        self.canvas = tk.Canvas(self.body, bg=PAGE, highlightthickness=0, width=10, height=10)
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-int(e.delta/120), "units"))
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.invoke("reload")

    def cleanup(self, event):
        if event.widget is self:
            for key in list(self.watches):
                self.stop(key)
            self.jobs.clear()

    def bar(self, parent, bg=PAPER, side="top"):
        bar = tk.Frame(parent, bg=bg, padx=12, pady=9)
        bar.pack(side=side, fill="x")
        return bar

    def label(self, owner, title, size, bold=False):
        label = tk.Label(owner, text=title, bg=PAPER, fg=INK if bold else QUIET, font=self._font(size, bold))
        label.pack(side="left", padx=5)
        return label

    def btn(self, owner, title, action, primary=False, side="left"):
        btn = self.browser._button(owner, title, lambda: self.invoke(action),
                                   bg=SIGNAL if primary else PAGE, fg=SIGNAL_TEXT if primary else INK)
        btn.configure(pady=6)
        btn.pack(side=side, padx=4, pady=2, fill="x" if side == "bottom" else "none")
        return btn

    def listbox(self, parent):
        area = tk.Frame(parent, bg=PAPER)
        area.pack(fill="both", expand=True, padx=12)
        box = tk.Listbox(area, bg=PAPER, fg=INK, font=self._font(15), activestyle="none",
                         selectbackground=SIGNAL, selectforeground=SIGNAL_TEXT, exportselection=False,
                         highlightthickness=0, relief="flat", height=1, width=1)
        scroll = ttk.Scrollbar(area, command=box.yview)
        scroll.pack(side="right", fill="y")
        box.configure(yscrollcommand=scroll.set)
        box.pack(fill="both", expand=True)
        return box

    def invoke(self, action):
        try:
            (getattr(self, action) if isinstance(action, str) else action)()
        except ValueError as exc:
            self.notice.set(str(exc)[:88])
        except FileExistsError:
            self.notice.set("文件已存在，请换一个文件名。")
        except (OSError, sqlite3.Error):
            self.notice.set("读写失败，请检查本地文件权限或稍后重试。")

    def create(self):
        name = simpledialog.askstring("新专题", "输入专题名，收录第一份资料后保存", parent=self)
        if name and name.strip():
            self.topic.set(m.topic_name(name))
            self.reload()

    def reload(self, key=None):
        names = list(dict.fromkeys(t for _, t, _, _ in self.lib.list()))
        if not self.groups["values"] and names:
            self.topic.set(names[0])
        self.groups.configure(values=list(dict.fromkeys([self.topic.get(), *names])))
        self.docs = self.lib.documents(self.topic.get())
        self.files.delete(0, "end")
        for i, doc in enumerate(self.docs):
            self.files.insert("end", (" ●  " if doc.key in self.watches else "    ") + doc.edition.name)
            if doc.key == key or (not i and key is None):
                self.files.selection_set(i)
                self.files.see(i)
        for d in self.docs:
            self.pending_changes.pop(d.key, None)
        if not self.pending_changes:
            self.browser.mission_btn.configure(text="研究专题")
        self.stats.configure(text=f"资料库   {len(self.docs)}  /  12")
        self.select()
        self.query.set("")
        self.search()

    def metrics(self):
        records = sum(len(d.edition.rows) for d in self.docs)
        watched = sum(d.key in self.watches for d in self.docs)
        compared = sum(d.previous is not None for d in self.docs)
        self.dashboard.configure(text=f"专题记录   {records:,}     /     可对比来源   {compared}     /     正在复查   {watched}")

    def selected(self):
        return next((d for d in self.docs if d.key == self.key), None)

    def select(self, *_):
        self.metrics()
        indices = self.files.curselection()
        d = self.docs[indices[0]] if indices else None
        self.key = d.key if d else None
        self.meta.configure(text=(f"{len(d.edition.rows):,} 条  ·  {d.edition.label}\n{d.checked}"
                                  if d else "双击资料继续阅读"))
        state = "normal" if d and d.recipe else "disabled"
        self.watch_btn.configure(state=state, text="暂停复查" if self.key in self.watches else "每 15 分钟复查")
        self.check_btn.configure(state=state)
        if getattr(self, "mode", None) == 1:
            self.diff()

    def save(self, group=False):
        b = self.browser
        items = []
        for p in (b.tabs if group else [b._current]):
            if p.pending or (p.desk and (p.desk.busy or p.desk._filter_job)):
                raise ValueError("请等读取和筛选结束后再保存。")
            b._snapshot(p)
            v = p.trail.current
            if v.kind in ("data", "news"):
                ed, row = v.editions[0], v.selected
                pos = {k: getattr(v, k) for k in ("filter_text", "scope", "span", "first", "scroll", "anchor", "offset")}
            elif not group and b.current_evidence():
                ed, row = b.current_evidence()
                pos = {}
            else:
                continue
            if is_demo(ed) or b.omitted(ed):
                continue
            pos["index"] = ed.rows.index(row) if row else None
            recipe = next((d.recipe for d in self.docs if d.edition == ed), None)
            items.append((ed, recipe, pos))
        if not items:
            raise ValueError("请先打开真实资料。首页、演示和已移除的资料不会收录。")
        keys = self.lib.batch(self.topic.get(), items)
        self.reload(keys[0])
        self.notice.set(f"已收录 {len(keys)} 份资料，双击左侧继续阅读。")

    def visit(self, d):
        pos = d.position.copy()
        i = pos.pop("index", None)
        v = Visit.document(d.edition, d.edition.rows[i] if i is not None else None)
        for k in ("filter_text", "scope", "span", "first", "scroll", "anchor", "offset"):
            if k in pos:
                setattr(v, k, pos[k])
        return v

    def restore(self):
        if self.selected():
            self.browser.resume(self.visit(self.selected()))
            self.withdraw()

    def restore_all(self):
        b = self.browser
        space = b._limit - len(b.tabs)
        if not self.docs or not space:
            raise ValueError("没有可恢复的资料，或标签已满。")
        for i, d in enumerate(self.docs[:space]):
            b.new_tab(trail=Trail([self.visit(d)]), background=bool(i))
        self.withdraw()
        if len(self.docs) > space:
            b._tell(f"已恢复 {space} 份，其余资料仍在专题中。")

    def remove(self):
        if self.key and messagebox.askyesno("移出专题", "删除该资料的两版快照并停止复查？原文件保留。",
                                           parent=self, default="no"):
            self.lib.remove(self.key)
            self.stop(self.key)
            self.reload()

    def switch(self, mode):
        self.mode = mode
        for i, btn in enumerate(self.tabs):
            bg = SIGNAL if i == mode else PAGE
            btn.configure(fg=SIGNAL_TEXT if i == mode else INK, bg=bg, highlightbackground=bg)
        self.canvas.pack_forget()
        self.results.master.pack_forget()
        widget = self.canvas if mode == 2 else self.results.master
        widget.pack(fill="both", expand=True, padx=12)
        self.results.delete(0, "end")

    def display(self, text):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", text)
        self.detail.configure(state="disabled")

    def search(self):
        self.switch(0)
        self.hits = m.retrieve(self.docs, self.query.get(), 8)
        self.answer = self.question = ""
        self.total.configure(text=f"{len(self.hits)} 条入选  ·  每次最多 8 条")
        for i, h in enumerate(self.hits, 1):
            self.results.insert("end", f"  [{i}]   {h.row.title[:45]}     {h.row.date}    /    {h.doc.edition.name}")
        self.notice.set("输入关键词并回车。问答和简报使用入选证据。")
        if self.hits:
            self.results.selection_set(0)
            self.preview()
        else:
            self.display("没有匹配记录，请修改关键词。" if self.docs else
                         "从网址开始\n点右上角「网址试跑」，输入列表页和想要的字段，预览后再收录。\n\n"
                         "已有采集结果？在主窗口打开资料，再点「存当前资料」。")

    def preview(self, *_):
        indices = self.results.curselection()
        if indices and self.mode == 0:
            self.index = indices[0]
            h = self.hits[self.index]
            self.display(f"[{self.index+1}]  {h.row.title}\n{h.source}   {h.row.date}\n\n"
                         + m.describe(h.row) + "\n" + h.row.link)
        elif indices and self.mode == 1:
            self.display(self.results.get(indices[0]))

    def diff(self):
        self.switch(1)
        d = self.selected()
        lines = m.changes(d.previous, d.edition) if d else []
        self.total.configure(text=f"所选资料  ·  {len(lines)} 项变化")
        if lines:
            self.results.insert("end", *lines[:500])
        self.display("与上次不同快照相比，最多显示 500 项。移出仅指不再出现在本次结果中。"
                     if lines else "还没有变化。重新收录同名资料或复查网址后，在这里对比两版内容。")

    def graph(self):
        self.switch(2)
        self.total.configure(text="来源 → 证据  ·  虚线表示同标题")
        if self.hits:
            self.pick(self.index)
        else:
            self.display("当前没有匹配的证据。")

    def draw(self):
        if self.mode != 2:
            return
        c = self.canvas
        for tag, token in self.graph_bindings:
            c.tag_unbind(tag, "<Button-1>", token)
        self.graph_bindings.clear()
        c.delete("all")
        w, height = c.winfo_width(), max(c.winfo_height(), len(self.hits)*28)
        c.configure(scrollregion=(0, 0, w, height))
        groups = list(dict.fromkeys(h.doc.key for h in self.hits))
        titles = {}
        ordered = sorted(enumerate(self.hits), key=lambda pair: groups.index(pair[1].doc.key))
        for rank, (i, h) in enumerate(ordered):
            j = groups.index(h.doc.key)
            y0 = (j+.5)*height/len(groups)
            y = (rank+.5)*height/len(self.hits)
            c.create_line(w*.32, y0, w*.47, y, fill=ACCENT, width=2)
            name = h.row.title.strip().casefold()
            if i == self.index:
                c.create_rectangle(w*.46, y-12, w*.89, y+12, fill=SIGNAL, outline="")
            c.create_oval(w*.47-4, y-4, w*.47+4, y+4, fill=ACCENT, outline="", tags=f"hit{i}")
            tag = f"hit{i}"
            node = c.create_text(w*.49, y, anchor="w", text=f"[{i+1}] {h.row.title[:max(9,int(w/38)-3)]}",
                                 font=self._font(13), fill=SIGNAL_TEXT if i == self.index else INK, tags=tag)
            end = w*.89 if i == self.index else c.bbox(node)[2]+6
            if name in titles:
                prev, start, lane = titles[name]
                x = w - 10 - lane*5
                c.create_line(start, prev, x, prev, x, y, end, y, fill=ACCENT, dash=(3, 3))
            else:
                lane = len(titles)
            titles[name] = y, end, lane
            token = c.tag_bind(tag, "<Button-1>", lambda e, i=i: self.pick(i))
            self.graph_bindings.append((tag, token))
        for j, key in enumerate(groups):
            y = (j+.5)*height/len(groups)
            d = next(h.doc for h in self.hits if h.doc.key == key)
            c.create_rectangle(10, y-13, w*.32, y+13, fill=PAPER, outline=LINE)
            c.create_text(16, y, anchor="w", text=d.edition.name[:int(w/50)], font=self._font(13, True), fill=INK)

    def pick(self, i):
        self.index = i
        self.draw()
        h = self.hits[i]
        self.display(f"[{i+1}] {h.row.title}\n{h.source}\n\n{m.describe(h.row)}")

    def read(self):
        if self.mode == 1 or not self.hits:
            return self.restore()
        h = self.hits[self.index]
        self.browser.open(h.doc.edition.kind, edition=h.doc.edition, row=h.row)
        self.withdraw()

    def ask(self):
        if not self.hits:
            raise ValueError("请先检索证据。")
        hits = self.hits

        def accept(body, question):
            if self.hits is hits:
                self.answer, self.question = body, question
                self.notice.set("回答已加入简报，重新检索会清空草稿。")
                self.display(body)

        RecordAI(self, hits[0].row, self.browser._ai_prefs, hits=hits, on_answer=accept)

    def export(self):
        if not self.hits:
            raise ValueError("请先检索证据。")
        path = filedialog.asksaveasfilename(parent=self, title="导出入选证据、来源变更统计与本次回答",
                                            defaultextension=".html", filetypes=[("HTML", "*.html")])
        if path:
            m.report(Path(path), self.topic.get(), self.hits, self.answer, self.question)
            self.notice.set("已导出离线简报，可用浏览器打开或打印。")

    def trial(self):
        url = simpledialog.askstring("网址试跑", "公开列表页网址", parent=self)
        if not url:
            return
        prompt = simpledialog.askstring("采集需求", "描述需要的字段，本次只读取首屏",
                                       initialvalue="提取标题、链接、价格", parent=self)
        if prompt is None:
            return
        topic = self.topic.get()

        def confirm(result):
            ed, recipe, note = result
            preview = "\n".join(f"{r.title[:50]}  {m.describe(r)[:80]}" for r in ed.rows[:3])
            if messagebox.askyesno("首屏试跑", f"{note[:240]}\n\n{preview}\n\n将 {len(ed.rows)} 条与规则存入「{topic}」？",
                                   parent=self, default="no"):
                key = self.lib.save(topic, ed, recipe)
                self.topic.set(topic)
                self.reload(key)
            else:
                self.notice.set("已取消收录。")

        self.run("trial", lambda: m.trial(url, prompt), confirm)

    def run(self, key, task, done):
        if key in self.jobs:
            raise ValueError("正在读取该来源。")
        mailbox = self.jobs[key] = queue.Queue()
        self.notice.set("正在读取首屏…")

        def worker():
            try:
                mailbox.put((True, task()))
            except Exception:
                mailbox.put((False, "读取失败或规则没有命中，请核对网址、字段和访问权限。原记录保留。"))

        def poll():
            if self.jobs.get(key) is not mailbox:
                return
            try:
                ok, value = mailbox.get_nowait()
            except queue.Empty:
                self.after(100, poll)
                return
            del self.jobs[key]
            if ok:
                self.invoke(lambda: done(value))
            else:
                self.notice.set(value)

        start_worker(threading.Thread(target=worker, daemon=True))
        self.after(100, poll)

    def stop(self, key):
        if key in self.watches:
            self.after_cancel(self.watches.pop(key))
        self.jobs.pop(key, None)

    def schedule(self, key):
        def tick():
            self.schedule(key)
            if key not in self.jobs:
                self.invoke(lambda: self.check(key))
        self.watches[key] = self.after(900_000, tick)

    def toggle(self):
        d = self.selected()
        if not d or not d.recipe:
            return
        if d.key in self.watches:
            self.stop(d.key)
        else:
            self.schedule(d.key)
        index = self.docs.index(d)
        self.files.delete(index)
        self.files.insert(index, (" ●  " if d.key in self.watches else "    ") + d.edition.name)
        self.files.selection_set(index)
        self.select()
        self.notice.set(f"{len(self.watches)} 个网址每 15 分钟复查，退出程序后停止。")

    def check(self, key=None):
        d = self.lib.get(key or self.key)
        if not d.recipe:
            return

        def finish(ed):
            if self.lib.get(d.key) != d:
                return
            changes = m.changes(d.edition, ed)
            self.lib.update(d.key, ed)
            if key and changes:
                self.pending_changes[d.key] = d.topic
            if self.topic.get() == d.topic and (key is None or (changes and not self.answer and not self.query.get()
                                                               and not self.grab_current())):
                self.reload(d.key)
                if changes:
                    self.diff()
            if changes:
                self.bell()
                self.browser.mission_btn.configure(text="专题 ●")
            if d.key in self.pending_changes:
                self.notice.set(f"{d.topic} 有 {len(changes)} 项变化。请先导出当前草稿，再刷新资料库。")
                return
            self.notice.set(f"{d.topic}  /  {d.edition.name}   本次复查 {len(changes)} 项变化")

        self.run(d.key, lambda: m.refresh(d), finish)
