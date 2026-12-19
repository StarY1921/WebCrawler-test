"""浏览器预览离线回归。WEBCRAWLER_TK_TESTS=1 时启用隔离真实窗口。"""
from __future__ import annotations

import csv
import gc
import os
from pathlib import Path
import random
import tempfile
import threading
import time
import tkinter as tk
import unittest
import weakref
from unittest.mock import patch

from crawler.discovery import sample
from crawler.navigation import Trail, Visit, destination


class NavigationTests(unittest.TestCase):
    def test_history_branches_and_snapshots(self):
        a, b = Trail(), Trail()
        a.push(Visit("search","工业设计",index=1,first=1))
        news=sample("news")
        a.push(Visit.document(news,news.rows[-1]))
        self.assertTrue(a.step(-1))
        self.assertEqual(a.current.index,1)
        self.assertEqual(a.current.first,1)
        self.assertEqual(b.current.kind,"home")
        a.push(Visit("search","202"))
        self.assertFalse(a.can(1))
        self.assertFalse(a.step(1))
        self.assertEqual(a.current.query,"202")

    def test_random_walk_cap(self):
        rng=random.Random(20261214)
        trail=Trail(limit=12)
        history=[""]
        n=0
        for i in range(1500):
            op=rng.choice((-1,1,0))
            if not op:
                history=(history[:n+1]+[str(i)])[-12:]
                n=len(history)-1
                trail.push(Visit("search",str(i)))
            else:
                ok=0<=n+op<len(history)
                self.assertEqual(trail.step(op),ok)
                if ok:
                    n+=op
            self.assertEqual(trail.current.query,history[n])
            self.assertEqual(len(trail.nodes),len(history))

    def test_local_search_and_order(self):
        editions=(sample("data"),sample("news"))
        for term,count in (("202",12),("2015",1),("工业设计",2),("不存在的例子",0)):
            self.assertEqual(len(list(Visit("search",term,editions).matches())),count)
        dates=[r.date for _,r in Visit("search","人口",editions).matches()]
        self.assertEqual((dates[0],dates[-1]),("2025","2010"))

    def test_explicit_addresses(self):
        for address in ("https://www.example.org/a?x=1","HTTP://8.8.8.8:80/","https://例子.中国/测试"):
            self.assertEqual(destination(address),"external",address)
        for text in ("工业设计","2015","Hong Kong","14:20","人口 202"):
            self.assertEqual(destination(text),"search")
        self.assertEqual(destination("   "),"home")

    def test_import_text_is_not_an_external_address(self):
        from dataclasses import replace
        news=sample("news")
        for title in ("https://example.org/from-file","file:///not-a-command"):
            fake=replace(news.rows[0],title=title)
            self.assertEqual(destination(Visit.document(news,fake).address),"search")

    def test_address_blocks(self):
        for address in ("file:///x","javascript:alert(1)","ftp://test.org","data:text/html,test",
                        "//bad.net","www.example.org","http://","http://user:a@foo.org",
                        "http://192.168.2.3","http://localhost:8080","http://127.0.0.1",
                        "http://[::1]","http://127.1","http://server.local","https://a.lan",
                        "https://123456","https://example.org:70000","https://example.org:0",
                        "https://example.org\nfoo","https://example.org\\evil","http://[",
                        "https://example.org\u202ehidden","http://xn--/"):
            self.assertEqual(destination(address),"blocked",address)


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS")=="1","需要 Tk 桌面")
class BrowserUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root=tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)
        cls.root.geometry("960x640+6000+8000")
        cls.root.attributes("-alpha",0.)
        cls.root.tk.call("tk","scaling",1.6*96/72)
        # 其他测试模块导入时会建/销毁自己的 Tk 探测窗。消化遗留的 Map / FocusOut 事件后再装载被测页。
        cls.root.deiconify()
        cls.root.update()
        cls.root.withdraw()
        cls.root.update()

    def setUp(self):
        from crawler.ui.navigator import Navigator

        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.errors=[]
        self.root.report_callback_exception=lambda a,b,c:self.errors.append(str(b))
        self.addCleanup(self.close)
        self.b=Navigator(self.root,workspace=self.folder,still=True,research_dir=self.folder/"research",
                         on_search=lambda:None,on_collect=lambda:None)
        self.b.pack(fill="both",expand=True)
        self.root.deiconify()
        self.root.update()
        self.b.focus_bar()
        # Windows 可能在首个 Map 后一拍才把焦点交给隐藏测试窗；不抢用户桌面焦点。
        self.wait_for(lambda: self.root.focus_get() is self.b.entry)

    def close(self):
        self.root.update_idletasks()
        self.b.destroy()
        self.root.update_idletasks()
        self.assertEqual(self.errors,[])

    def key(self,seq):
        control=self.root.focus_get()
        self.assertIsNotNone(control,seq)
        control.event_generate(seq)
        self.root.update()

    def search(self,text):
        self.b.address.set(text)
        self.b.go_btn.invoke()
        self.root.update()

    def click(self,key,*,control=False):
        page=self.b._current.panel
        x,y,u,v,_=page.actions[key]
        pos=dict(x=round((x+u)/2),y=round((y+v)/2),state=4 if control else 0)
        page.event_generate("<ButtonPress-1>",**pos)
        self.root.update_idletasks()
        page.event_generate("<ButtonRelease-1>",**pos)
        self.root.update()

    def test_search_open_back_tab(self):
        self.search("工业设计")
        self.click(1)
        self.assertTrue(self.b.active._selected.date.endswith("08:00"))
        self.b.nav["back"].invoke()
        self.root.update()
        self.assertEqual(self.b._current.trail.current.index,1)
        self.assertEqual(self.b.address.get(),"工业设计")
        self.b.nav["forward"].invoke()
        self.root.update()
        self.b.add_tab.invoke()
        self.search("2015")
        self.click(0)
        self.assertEqual(self.b.active._selected.date,"2015")
        self.b.tab_controls[0][0].invoke()
        self.root.update()
        self.assertTrue(self.b.active._selected.date.endswith("08:00"))
        self.assertEqual(len(self.b.tabs),2)

    def test_background_tab_and_new_branch(self):
        self.search("202")
        self.click(0,control=True)
        self.assertEqual(len(self.b.tabs),2)
        self.assertIs(self.b.tabs[0],self.b._current)
        self.assertIsNone(self.b.active)
        self.b.cycle(1)
        self.root.update()
        self.assertEqual(self.b.active._selected.date,"2025")
        self.b.home()
        self.b.back()
        self.root.update()
        self.assertEqual(self.b.active._selected.date,"2025")
        self.search("2015")
        self.assertFalse(self.b._current.trail.can(1))
        self.b.close_tab()
        self.b.restore()
        self.root.update()
        self.assertEqual(self.b.address.get(),"2015")

    def test_paging_and_return(self):
        self.search("人口")
        p=self.b._current.panel
        n=p.batch
        self.click(-2)
        self.click(-2)
        self.assertEqual(p.visit.first,n*2)
        self.click(-1)
        self.assertEqual(p.visit.first,n)
        self.click(n+1)
        self.b.back()
        self.root.update()
        v=self.b._current.trail.current
        self.assertEqual((v.first,v.index),(n,n+1))

    def test_tab_drafts_no_navigation(self):
        self.search("建模")
        p=self.b._current
        self.b.address.set("尚未提交的输入")
        self.b.new_tab()
        self.search("2015")
        self.b.show(p)
        self.root.update()
        self.assertEqual(self.b.address.get(),"尚未提交的输入")
        self.b.discard()
        self.assertEqual(self.b.address.get(),"建模")
        self.assertEqual(len(p.trail.nodes),2)

    def test_only_explicit_external_handoff(self):
        with patch("crawler.ui.navigator.webbrowser.open",return_value=True) as spy:
            self.b.address.set("https://example.org/only-on-enter")
            self.root.update()
            spy.assert_not_called()
            self.b.go_btn.invoke()
            self.root.update()
            spy.assert_called_once_with("https://example.org/only-on-enter",new=2)
            self.search("file:///C:/example")
            self.search("http://127.0.0.1/")
            self.search("工业设计")
            self.b.reload()
            self.assertEqual(spy.call_count,1)

    def test_key_paths(self):
        self.b.entry.insert(0,"工业设计")
        self.key("<Return>")
        self.key("<Down>")
        self.key("<Return>")
        self.assertTrue(self.b.active._selected.date.endswith("08:00"))
        self.key("<Control-f>")
        self.assertIs(self.root.focus_get(),self.b._current.panel.filter_entry)
        self.key("<Alt-Left>")
        self.assertIsNone(self.b.active)
        self.key("<Alt-Right>")
        self.assertTrue(self.b.active._selected.date.endswith("08:00"))
        self.key("<Control-l>")
        self.assertIs(self.root.focus_get(),self.b.entry)
        self.key("<Control-t>")
        self.assertEqual(len(self.b.tabs),2)
        self.key("<Control-Tab>")
        self.assertIs(self.b._current,self.b.tabs[0])
        self.key("<Control-w>")
        self.assertEqual(len(self.b.tabs),1)
        self.key("<Control-Shift-T>")
        self.assertTrue(self.b.active._selected.date.endswith("08:00"))
        self.key("<Alt-Home>")
        self.assertEqual(self.b._current.trail.current.kind,"home")
        self.key("<Control-Key-1>")
        self.assertIs(self.b._current,self.b.tabs[0])

    def fixture_csv(self):
        path=self.folder/"生产.csv"
        path.write_text("时间,产量,销量,单位,来源\n2022,35,60,件,实训\n"
                        "2023,38,61,件,实训\n2024,40,62,件,实训\n",encoding="utf8")
        return path

    def wait_for(self,test,*,seconds=3):
        # 等 Tk 自身的完成信号，不能不断 update 空转，也不能让读文件线程操作 Tk。
        done=tk.BooleanVar(self.root)
        deadline=time.monotonic()+seconds
        def check():
            if test() or time.monotonic()>=deadline:
                done.set(True)
            else:
                self.root.after(8,check)
        check()
        if not done.get():
            self.root.wait_variable(done)
        del check
        self.root.update()
        self.assertTrue(test(),self.errors)

    def select_path(self,path):
        with patch("crawler.ui.navigator.filedialog.askopenfilename",return_value=str(path)) as choose:
            self.key("<Control-o>")
            choose.assert_called_once()

    def test_import_success_only_one_visit(self):
        self.select_path(self.fixture_csv())
        self.wait_for(lambda:self.b.active and self.b.active._selected.title=="产量")
        self.assertEqual([v.kind for v in self.b._current.trail.nodes],["home","data"])
        self.key("<Alt-Left>")
        self.assertIsNone(self.b.active)
        self.key("<Alt-Right>")
        self.assertEqual(self.b.active._selected.value,40)

    def test_import_back_restores_filter_period_record(self):
        d=self.b.open("data")
        d.query.set("201")
        d._window(10)
        d._choose(next(i for i,r in enumerate(d.rows) if r.date=="2016"))
        d._select_record()
        self.root.update()
        self.select_path(self.fixture_csv())
        self.wait_for(lambda:self.b.active and self.b.active._selected.title=="产量")
        self.key("<Alt-Left>")
        d=self.b.active
        self.assertEqual((d.query.get(),d._range,d._selected.date),("201",10,"2016"))

    def test_failed_import_does_not_navigate(self):
        self.search("城市")
        p=self.b._current
        before=p.trail.current
        self.select_path(self.folder/"不存在.csv")
        self.wait_for(lambda:not getattr(p,"pending",None) and not (p.desk and p.desk.busy))
        self.assertIs(p.trail.current,before)
        self.assertIn("失败",self.b.message.get())
        self.assertIn("城市",self.b.address.get())

    def test_import_background_keeps_other_tab_intact(self):
        from crawler.discovery import read_file

        ready=threading.Event()
        self.addCleanup(ready.set)
        with patch("crawler.ui.navigator.read_file",side_effect=lambda k,f:(ready.wait(3),read_file(k,f))[1]):
            p=self.b._current
            self.select_path(self.fixture_csv())
            self.wait_for(lambda:p.pending and p.pending.delayed)
            self.assertIn("按 Esc",self.b.message.get())
            self.key("<Control-t>")
            self.search("工业设计")
            other=self.b._current
            self.assertEqual(len(other.panel.results),2)
            ready.set()
            self.wait_for(lambda:not p.pending)
            self.assertIs(self.b._current,other)
            self.assertEqual(self.b.address.get(),"工业设计")
            self.assertIs(self.root.focus_get(),other.panel)
            self.assertEqual(len(other.trail.nodes),2)
            self.b.show(p)
            self.root.update()
            self.assertEqual(self.b.active._selected.value,40)
            self.assertEqual(len(p.trail.nodes),2)

    def check_pending_draft(self, background):
        from crawler.discovery import read_file

        p = self.b._current
        ready = threading.Event()
        self.addCleanup(ready.set)
        with patch("crawler.ui.navigator.read_file", side_effect=lambda k,f:(ready.wait(3),read_file(k,f))[1]):
            self.select_path(self.fixture_csv())
            self.key("<Control-l>")
            self.b.address.set("未提交的 2023 草稿")
            self.b.entry.icursor(8)
            self.b.entry.selection_range(5, 8)
            if background:
                self.key("<Control-t>")
                self.search("工业设计")
            ready.set()
            self.wait_for(lambda: p.pending is None)
            if background:
                self.assertEqual(self.b.address.get(), "工业设计")
                self.assertIs(self.root.focus_get(), self.b._current.panel)
                self.b.show(p)
            self.root.update()
            self.assertEqual(self.b.active._selected.value, 40)
            self.assertEqual(self.b.address.get(), "未提交的 2023 草稿")
            self.assertIs(self.root.focus_get(), self.b.entry)
            self.assertEqual(self.b.entry.index("insert"), 8)
            self.assertEqual(self.b.entry.index("sel.first"), 5)
            self.assertEqual(self.b.entry.index("sel.last"), 8)
            self.key("<Escape>")
            self.assertEqual(self.b.address.get(), "产量 2024")

    def test_reverse_list_paging_matches_record_numbers(self):
        self.b.open("data")
        self.root.update()
        panel = self.b._current.panel
        desk = self.b.active
        count = len(desk.rows)
        size = panel.capacity
        seen = []
        starts = list(range(0,count,size))
        for start in starts:
            if start:
                panel.targets["down"][-1]()
                self.root.update()
            self.assertEqual(panel._first["data"],start)
            page = [int(name[3:]) for name in panel.targets if name.startswith("row")]
            self.assertEqual(page[0],count-start-1)
            self.assertEqual(desk.rows[page[0]],desk._selected)
            values = [panel.itemcget(i,"text") for i in panel.find_withtag("ink") if panel.type(i)=="text"]
            self.assertIn(f"{count-start:02d}/{count:02d}",values)
            seen.extend(page)
        self.assertEqual(seen,list(reversed(range(count))))
        for start in reversed(starts[:-1]):
            panel.targets["up"][-1]()
            self.root.update()
            self.assertEqual(panel._first["data"],start)

    def test_wide_short_news_has_clickable_other_headlines(self):
        self.addCleanup(self.root.geometry, "960x640+6000+8000")
        self.b.open("news")
        self.root.update()
        p = self.b._current
        self.assertFalse(any(k.startswith("related") for k in p.panel.targets))
        self.root.geometry("1220x830+6000+8000")
        self.root.update()
        small = [k for k in p.panel.targets if k.startswith("related")]
        self.assertIn(len(small), (2,3))
        self.assertFalse(p.panel.story_bar.winfo_ismapped())
        self.root.geometry("1920x1080+6000+8000")
        self.root.update()
        links = [k for k in p.panel.targets if k.startswith("related")]
        self.assertGreaterEqual(len(links), 3)
        self.assertFalse(p.panel.story_bar.winfo_ismapped())
        target = links[0]
        index = int(target.removeprefix("related"))
        expected = self.b.active.rows[index]
        x,y,u,v,_ = p.panel.targets[target]
        pos = dict(x=int((x+u)/2), y=int((y+v)/2))
        p.panel.event_generate("<ButtonPress-1>", **pos)
        self.root.update()
        p.panel.event_generate("<ButtonRelease-1>", **pos)
        self.root.update()
        self.assertEqual(self.b.active._selected, expected)
        self.assertNotIn(target, p.panel.targets)
        self.assertIn(expected.title, p.panel.story.get("1.0","end"))
        self.assertEqual(p.address, expected.title)

    def test_full_width_exposes_every_available_record_after_resize(self):
        self.addCleanup(self.root.geometry, "960x640+6000+8000")
        self.search("2015")
        self.click(0)
        p = self.b._current
        self.assertEqual(p.desk._selected.date,"2015")
        self.assertGreater(p.panel._first["data"],0)
        self.root.geometry("1920x1080+6000+8000")
        self.root.update()
        self.assertGreaterEqual(p.panel.capacity, len(p.desk.rows))
        self.assertEqual(p.panel._first["data"],0)
        self.assertEqual({k for k in p.panel.targets if k.startswith("row")},
                         {f"row{i}" for i in range(len(p.desk.rows))})
        self.assertEqual(p.desk._selected.date,"2015")

    def test_legacy_shell_and_standalone_reader_still_build(self):
        from crawler.discovery import read_file
        from crawler.ui.browser import BrowserShell
        from crawler.ui.discovery import DiscoveryDesk

        callbacks = dict(on_search=lambda:None, on_collect=lambda:None)
        legacy = BrowserShell(self.root, research_dir=self.folder/"legacy", **callbacks)
        self.addCleanup(legacy.destroy)
        standalone = DiscoveryDesk(self.root, **callbacks)
        self.addCleanup(standalone.destroy)
        self.root.update()
        ed = read_file("data", self.fixture_csv())
        desk = legacy.open("data", edition=ed, group=ed.groups[1])
        self.root.update()
        self.assertEqual(desk._selected.value, 62)
        self.assertEqual(len(desk.tree.get_children()), 3)
        self.assertEqual(desk._selected.title, "销量")
        standalone.select("news")
        self.root.update()
        self.assertEqual(len(standalone.tree.get_children()),len(sample("news").rows))
        self.assertEqual(standalone._selected, sample("news").rows[0])

    def test_filtered_export_and_protected_existing_file(self):
        self.b.open("data")
        self.root.update()
        d = self.b.active
        out = self.folder/"result.csv"
        d.query.set("2015")
        self.assertIsNotNone(d._filter_job)
        with patch("crawler.ui.discovery.filedialog.asksaveasfilename", return_value=str(out)):
            d.export()
            self.root.update()
            data = out.read_bytes()
            with out.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r["时间"] for r in rows], ["2015"])
            self.assertEqual(rows[0]["数值"], str(d._selected.value))
            self.assertEqual(rows[0]["来源"], d._selected.source)
            d.query.set("2020")
            d.export()
            self.root.update()
            self.assertIn("导出失败", d.status.get())
            self.assertEqual(out.read_bytes(), data)

    def test_selected_record_to_shelf_ai_and_copy(self):
        self.search("工业设计")
        self.click(1)
        d = self.b.active
        expected = d._selected
        self.key("<Control-d>")
        self.assertTrue(d.status.get().startswith("已收录"))
        self.key("<Control-d>")
        self.assertTrue(d.status.get().startswith("已在研究夹"))
        with patch("crawler.ui.record_ai.RecordAI") as ai:
            self.b.ai()
            ai.assert_called_once_with(self.b, expected, self.b._ai_prefs)
            d.query.set("筛选尚未处理")
            self.b.ai()
            self.assertEqual(ai.call_count, 1)
            d.query.set("")
            d._render()
        with patch.object(d, "clipboard_clear"), patch.object(d, "clipboard_append") as put:
            d.copy()
            self.assertIn(d._selected.title, put.call_args.args[0])
            self.assertIn(d._selected.source, put.call_args.args[0])
        self.assertTrue((self.folder/"research"/"journal.sqlite3").is_file())

    def test_fixture_collection_is_local_and_history_restores(self):
        from crawler.discovery import read_file

        self.b.open("data")
        self.root.update()
        p = self.b._current
        old = self.b.active._selected
        book = read_file("data", self.fixture_csv())
        with patch("crawler.ui.discovery.fetch_official", return_value=book) as fetch:
            p.panel.call(self.b.active.fetch)
            self.wait_for(lambda: not self.b.active.busy)
            fetch.assert_called_once_with("data")
        self.assertEqual(self.b.active._selected.value, 40)
        self.assertEqual(len(p.trail.nodes), 3)
        self.b.back()
        self.root.update()
        self.assertEqual(self.b.active._selected, old)
        self.b.forward()
        self.root.update()
        self.assertEqual(self.b.active._selected.value, 40)

    def test_pending_import_keeps_foreground_draft(self):
        self.check_pending_draft(False)

    def test_pending_import_keeps_hidden_page_draft(self):
        self.b.open("news")
        self.root.update()
        self.check_pending_draft(True)

    def test_cancel_or_leave_import_ignores_late_reply(self):
        for action in ("escape","back","navigate","close"):
            with self.subTest(action):
                self.b.home()
                self.b.open("news")
                self.root.update()
                p=self.b._current
                ready=threading.Event()
                self.addCleanup(ready.set)
                with patch("crawler.ui.navigator.read_file",side_effect=lambda *args:(ready.wait(3),sample("data"))[1]):
                    self.select_path(self.fixture_csv())
                    job=p.pending
                    self.assertTrue(p.desk.busy)
                    if action=="escape":
                        self.key("<Escape>")
                        self.assertFalse(p.desk.busy)
                    elif action=="back":
                        self.key("<Alt-Left>")
                    elif action=="navigate":
                        self.search("工业设计")
                    else:
                        self.key("<Control-w>")
                    self.assertIsNone(p.pending)
                    self.assertIsNone(job.timer)
                    expected=self.b._current.trail.current
                    ready.set()
                    self.wait_for(lambda:not job.replies.empty())
                    self.assertIs(self.b._current.trail.current,expected)
                    self.assertNotEqual(expected.kind,"data")

    def test_import_in_document_and_restore_demo(self):
        self.b.open("news")
        self.root.update()
        p=self.b._current
        with patch("crawler.ui.navigator.filedialog.askopenfilename",return_value=str(self.fixture_csv())):
            p.panel.call(p.panel.targets["import"][-1])
        self.wait_for(lambda:not p.pending)
        self.assertEqual([v.kind for v in p.trail.nodes],["home","news","data"])
        self.assertEqual(p.desk._selected.title,"产量")
        p.desk.query.set("2022")
        p.desk._render()
        self.root.update()
        p.panel.call(p.panel.targets["restore"][-1])
        self.root.update()
        self.assertEqual(p.desk._selected.date,"2025")
        self.key("<Alt-Left>")
        self.assertEqual((p.desk.query.get(),p.desk._selected.value),("2022",35))
        self.key("<Alt-Left>")
        self.assertEqual(p.desk.kind,"news")

    def test_replaced_documents_release_callbacks(self):
        observed=[]
        for kind in ("data","news","news","data"):
            self.b.open(kind)
            self.root.update()
            observed.extend((weakref.ref(self.b.active),weakref.ref(self.b._current.panel)))
            self.b.home()
            self.root.update()
        gc.collect()
        self.assertTrue(all(ref() is None for ref in observed))
        self.assertFalse(self.root.tk.call("info","commands","*queue_filter"))

    def test_displayed_numbers_search_and_local_filter(self):
        for q in ("1,379,860,000 人","1379860000","1，379，860，000"):
            self.search(q)
            self.assertEqual([row.date for _,row in self.b._current.panel.results],["2015"],q)
        self.click(0)
        self.b._current.panel.filter_entry.insert(0,"1,379,860,000 人")
        self.b.active._render()
        self.assertEqual([r.date for r in self.b.active.rows],["2015"])

    def test_activate_without_waiting_for_paint(self):
        self.search("202")
        page=self.b._current.panel
        self.wait_for(lambda:self.root.focus_get() is page)
        page.event_generate("<Left>")
        page.event_generate("<Return>")
        self.root.update()
        self.assertEqual(self.b.active.kind,"news")
        self.search("人口")
        page=self.b._current.panel
        expected=page.results[page.batch][1]
        page.event_generate("<Next>")
        page.event_generate("<Return>")
        self.root.update()
        self.assertEqual(self.b.active._selected,expected)

    def test_result_excerpt_source_and_day(self):
        from crawler.discovery import parse_data, parse_news
        data=parse_data("时间,产值,单位,来源\n2026-12-12,1983.102,万元,样本\n2026-12-13,2020.6,万元,样本\n".encode(),"日报.csv")
        rss=("<rss><channel><title>实训通报</title><item><title>"+"研究进展"*19+
             "钢材工程</title><description>课堂用例</description></item></channel></rss>")
        news=parse_news(rss.encode(),"长标题.xml")
        for ed in (data,news):
            self.b._remember(ed)
        for keyword,seen in (("产值","2026-12-13"),("钢材工程","钢材工程"),("校园快讯","校园快讯")):
            self.search(keyword)
            panel=self.b._current.panel
            lines=[panel.itemcget(i,"text") for i in panel.find_all() if panel.type(i)=="text" and panel.coords(i)[1]>82]
            self.assertTrue(any(seen in line for line in lines),(keyword,lines[:8]))

    def test_reading_anchor_reload_restore_and_repeated_news_times(self):
        from crawler.discovery import parse_news

        xml="<rss><channel><title>工程资料</title>"
        for i in range(7):
            xml+=("<item><title>工艺研究"+str(i)+"</title><description>"+
                  "本地长内容。"*218+"</description><pubDate>2026-12-13T08:00:00+08:00</pubDate></item>")
        ed=parse_news((xml+"</channel></rss>").encode(),"新闻.xml")
        self.b._remember(ed)
        self.search("工艺研究")
        self.click(0)
        p=self.b._current
        self.wait_for(lambda:p.panel.story_bar.winfo_ismapped())
        lines=[p.panel.itemcget(i,"text") for i in p.panel.find_withtag("ink") if p.panel.type(i)=="text"]
        self.assertTrue(all(f"#{i}" in lines for i in range(1,8)))
        p.panel.story.yview_moveto(.45)
        self.root.update()
        before=p.panel.story.index("@0,0")
        offset=p.panel.story.dlineinfo(before)[1]
        self.assertNotEqual(before,"1.0")
        self.key("<Alt-Left>")
        self.key("<Alt-Right>")
        self.assertEqual(p.panel.story.index("@0,0"),before)
        self.assertEqual(p.panel.story.dlineinfo(before)[1],offset)
        self.key("<Control-t>")
        self.b.show(p)
        self.root.update()
        self.assertEqual(p.panel.story.index("@0,0"),before)
        self.key("<F5>")
        self.assertEqual(p.panel.story.index("@0,0"),before)
        self.key("<Control-w>")
        self.key("<Control-Shift-T>")
        self.assertEqual(self.b._current.panel.story.index("@0,0"),before)

    def test_copy_source_excludes_summary(self):
        self.b.open("news")
        self.root.update()
        panel=self.b._current.panel
        row=self.b.active._selected
        with patch.object(panel,"clipboard_clear") as clear,patch.object(panel,"clipboard_append") as append:
            panel.copy_source()
        clear.assert_called_once()
        text=append.call_args.args[0]
        self.assertIn(row.title,text)
        self.assertIn(row.source,text)
        self.assertNotIn(row.summary,text)

    def test_claimed_source_local_csv_never_earns_badge(self):
        from crawler.discovery import parse_data

        raw="日期,产量,单位,来源\n2026-12-12,1983.102,万元,世界银行 WDI\n2026-12-13,2020.6,万元,世界银行 WDI\n"
        ed=parse_data(raw.encode(),"日报.csv")
        self.b.open("data",edition=ed)
        self.root.update()
        p=self.b._current.panel
        lines=[p.itemcget(i,"text") for i in p.find_withtag("ink") if p.type(i)=="text"]
        self.assertFalse(set(lines)&{"SP.POP.TOTL","CC BY 4.0"})
        self.assertIn("本地文件",lines)
        self.assertIn("2026-12-13",lines)
        self.assertIn("万元",lines)
        self.assertTrue(any(line.endswith("+37.498") for line in lines),lines)
        self.b.open("data",edition=sample("data"))
        self.root.update()
        p=self.b._current.panel
        lines=[p.itemcget(i,"text") for i in p.find_withtag("ink") if p.type(i)=="text"]
        self.assertTrue({"演示快照","SP.POP.TOTL","CC BY 4.0"}<=set(lines))

    def test_pending_file_cancelled_by_classic_switch(self):
        ready=threading.Event()
        self.addCleanup(ready.set)
        with patch("crawler.ui.navigator.read_file",side_effect=lambda *args:(ready.wait(3),sample("data"))[1]):
            page=self.b._current
            self.select_path(self.fixture_csv())
            job=page.pending
            self.b.cancel()
            self.b.pack_forget()
            self.root.title("通用采集")
            ready.set()
            self.wait_for(lambda:not job.replies.empty())
            self.assertIsNone(page.pending)
            self.assertEqual(page.trail.current.kind,"home")
            self.assertEqual(self.root.title(),"通用采集")

    def test_labels_show_indicators_and_widgets_survive_switch(self):
        from crawler.discovery import read_file
        edition=read_file("data",self.fixture_csv())
        rows=[r for r in edition.rows if r.date=="2024"]
        self.b.open("data",edition=edition,row=rows[0])
        self.b.open("data",edition=edition,row=rows[1],background=True)
        for _ in range(3):
            self.b.new_tab(background=True)
        self.root.update()
        before=self.b.tab_controls.copy()
        captions=[btn["text"] for btn,_ in before[:2]]
        self.assertNotEqual(*captions)
        self.assertTrue(all(r.title in c and "2024" in c for r,c in zip(rows,captions)),captions)
        for _ in range(3):
            for tab,row in zip(self.b.tabs,rows):
                self.b.show(tab)
                self.root.update()
                self.assertEqual(self.b.address.get(),f"{row.title} 2024")
                self.assertEqual(self.b.tab_controls,before)
        self.b.active._choose(0)
        self.root.update()
        self.assertEqual(self.b.tab_controls,before)
        self.assertTrue(self.b.address.get().endswith("2022"))

    def test_similar_indicator_titles_stay_distinct_in_five_tabs(self):
        from crawler.discovery import read_file
        src = self.folder/"long.csv"
        src.write_text("时间,广东省 生产量,广东省 销售量,单位,来源\n2026-12-13,40,60,件,实训\n",
                       encoding="utf8")
        book = read_file("data",src)
        for i, row in enumerate(book.rows):
            self.b.open("data",edition=book,row=row,background=bool(i))
        for _ in range(3):
            self.b.new_tab(background=True)
        self.root.update()
        for tab in self.b.tabs[:2]:
            self.b.show(tab)
            self.root.update()
            titles = [btn["text"] for btn,_ in self.b.tab_controls[:2]]
            self.assertNotEqual(*titles)
            self.assertTrue(all("12-13" in t for t in titles),titles)

    def test_truncated_ambiguous_labels_use_the_distinct_part_or_number(self):
        from crawler.discovery import read_file

        src = self.folder/"long.csv"
        for first,second in (("广东省 工业生产总值", "广东省 工业销售总额"),
                             ("智能制造加工产量", "智能制造销售金额"),
                             ("·"*30,"·"*32)):
            src.write_text(f"时间,{first},{second},单位,来源\n2026-12-13,40,60,件,实训\n",
                           encoding="utf8")
            book=read_file("data",src)
            titles=[]
            for row in book.rows:
                self.b.open("data",edition=book,row=row)
                self.root.update()
                titles.append(self.b._caption(self.b._current,136))
            self.assertNotEqual(*titles)
            self.assertTrue(all("12-13" in t for t in titles),titles)

    def test_same_title_different_unit_and_same_day_different_year(self):
        from dataclasses import replace

        base = sample("data")
        a = replace(base.rows[-1], title="产量", date="2025-12-13", source="甲", unit="件")
        for b in (replace(a,unit="吨"),replace(a,source="乙"),replace(a,date="2026-12-13")):
            ed = replace(base,rows=(a,b))
            results = {width:[] for width in (136,205)}
            for row in ed.rows:
                self.b.open("data",edition=ed,row=row)
                self.root.update()
                for width, names in results.items():
                    names.append(self.b._caption(self.b._current,width))
            for names in results.values():
                self.assertNotEqual(*names)

    def test_inactive_tenth_series_keeps_the_day_in_a_small_tab(self):
        from dataclasses import replace

        base = sample("data")
        rows = tuple(replace(base.rows[-1],title="产量",unit="单位"+str(i),date=day)
                     for i in range(10) for day in ("2025-12-13","2026-12-13"))
        self.b.open("data",edition=replace(base,rows=rows),row=rows[-2])
        first = self.b._current
        self.b.new_tab()
        self.root.update()
        title = self.b._caption(first,122)
        self.assertIn("10",title)
        self.assertIn("251213",title.replace("-",""))
        self.assertLessEqual(self.b._font(13).measure(title),81)

    def test_result_amount_does_not_shift_when_selected(self):
        self.search("202")
        page = self.b._current.panel
        def amounts():
            return [(page.coords(i),page.itemcget(i,"font")) for i in page.find_all()
                    if page.type(i)=="text" and "人" in page.itemcget(i,"text")
                    and "," in page.itemcget(i,"text")]
        initial = amounts()
        self.assertGreaterEqual(len(initial), 5)
        self.key("<Down>")
        self.assertEqual(initial,amounts())

    def test_help_respects_input_draft_and_focus(self):
        self.b.address.set("https://www.example.org/path")
        self.b.entry.icursor("end")
        self.key("<KeyPress-question>")
        self.assertIsNone(self.b._help)
        self.assertIn("?",self.b.address.get())
        draft=self.b.address.get()
        self.b.help_btn.invoke()
        self.root.update()
        self.assertTrue(self.b._help.winfo_ismapped())
        self.assertEqual(len(self.b.tabs),1)
        self.key("<Escape>")
        self.assertIsNone(self.b._help)
        self.assertIs(self.root.focus_get(),self.b.entry)
        self.assertEqual(self.b.address.get(),draft)
        self.search("工业设计")
        previous=self.root.focus_get()
        self.key("<KeyPress-question>")
        self.assertIsNotNone(self.b._help)
        self.key("<Escape>")
        self.assertIs(self.root.focus_get(),previous)
        self.key("<KeyPress-question>")
        self.key("<Control-l>")
        self.assertIsNone(self.b._help)
        self.assertIs(self.root.focus_get(),self.b.entry)

    def test_resume_existing_closed_and_historical(self):
        self.assertEqual(self.b.recent_readings(),[])
        self.search("工业设计")
        self.click(1)
        paper=self.b._current
        item=self.b.active._selected
        self.b.new_tab()
        self.root.update()
        self.click(8)
        self.assertIs(self.b._current,paper)
        self.assertEqual(len(self.b.tabs),2)
        self.assertEqual(self.b.active._selected,item)
        self.key("<Control-w>")
        self.click(8)
        self.assertEqual(len(self.b.tabs),1)
        self.assertEqual(self.b.active._selected,item)
        self.key("<Alt-Home>")
        trail=self.b._current.trail
        visits=len(trail.nodes)
        self.click(8)
        self.assertEqual(len(trail.nodes),visits)
        self.assertTrue(trail.can(1))
        self.assertEqual(self.b.active._selected,item)

    def test_two_tabs_same_story_keep_the_most_recent_anchor(self):
        from crawler.discovery import parse_news

        xml = ("<rss><channel><title>课堂</title><item><title>文章</title>"
               "<description>" + "无需访问外部网站。" * 220 + "</description></item></channel></rss>")
        book = parse_news(xml.encode(), "课堂.xml")
        pages = []
        for fraction in (.11, .67):
            if pages:
                self.b.new_tab()
            self.b.open("news", edition=book)
            self.root.update()
            p = self.b._current
            self.wait_for(lambda: p.panel.story_bar.winfo_ismapped())
            p.panel.story.yview_moveto(fraction)
            self.root.update()
            pages.append(p)
        first, last = pages
        last_anchor = last.panel.story.index("@0,0")
        self.assertIs(first.panel.motion, last.panel.motion)
        self.key("<Control-t>")
        self.click(8)
        self.assertIs(self.b._current, last)
        self.assertEqual(last.panel.story.index("@0,0"), last_anchor)
        self.key("<Control-w>")
        self.assertEqual(self.b._current.trail.current.kind, "home")
        self.click(8)
        self.assertIsNot(self.b._current, first)
        self.assertEqual(self.b._current.panel.story.index("@0,0"), last_anchor)

    def test_home_recent_controls_keyboard_order(self):
        self.b.open("data")
        self.b.new_tab()
        self.root.update()
        panel=self.b._current.panel
        panel.focus_set()
        self.root.update()
        ids=list(panel.actions)
        self.assertIn(8,ids)
        panel.visit.index=ids[0]
        for i in ids[1:]:
            self.key("<Right>")
            self.assertEqual(panel.visit.index,i)
        self.key("<Home>")
        self.assertEqual(panel.visit.index,ids[0])

    def test_address_notice_does_not_stick_or_hide_source_error(self):
        self.b.open("data")
        self.root.update()
        panel=self.b._current.panel
        for action in ("edit","escape","clear","switch"):
            self.b.focus_bar()
            self.search("file:///discard")
            self.assertIn("HTTP",panel._notice)
            if action=="edit":
                self.b.address.set("2015")
            elif action=="escape":
                self.key("<Escape>")
            elif action=="clear":
                self.b.clear()
            else:
                self.b.new_tab()
                self.b.show(self.b.tabs[0])
            self.assertEqual(panel._notice,"")
        self.search("file:///wrong")
        panel._notice="已导出 3 条。"
        self.b.clear()
        self.assertEqual(panel._notice,"已导出 3 条。")

    def test_imported_second_series_click_and_return(self):
        from crawler.discovery import parse_data
        raw="时间,产量,销量,单位,来源\n2022,35,60,件,实训\n2023,38,61,件,实训\n2024,40,62,件,实训\n"
        ed=parse_data(raw.encode("utf8"),"生产.csv")
        self.b._remember(ed)
        self.search("销量 2023")
        self.click(0)
        d=self.b.active
        self.assertEqual((d._selected.title,d._selected.date,d._selected.value),("销量","2023",61))
        self.b.back()
        self.b.forward()
        self.root.update()
        self.assertEqual(self.b.active._selected.value,61)
        self.b.home()
        self.root.update()
        self.click(3)
        self.assertEqual(self.b.active._selected,ed.rows[-1])

    def test_result_categories_and_return(self):
        self.search("202")
        self.assertEqual(self.b._current.panel.counts,{"all":12,"data":6,"news":6})
        self.click(-5)
        p=self.b._current.panel
        self.assertEqual(len(p.results),6)
        self.assertTrue(all(ed.kind=="news" for ed,_ in p.results))
        self.click(1)
        self.b.back()
        self.root.update()
        self.assertEqual(self.b._current.trail.current.category,"news")
        self.assertEqual(self.b._current.trail.current.index,1)
        self.click(-3)
        self.assertEqual(len(self.b._current.panel.results),12)

    def test_sheet_filter_not_address(self):
        self.b.open("news")
        self.root.update()
        self.b.find()
        self.b._current.panel.filter_entry.insert(0,"工业设计")
        self.b.active._render()
        self.root.update()
        self.assertEqual(len(self.b.active.rows),2)
        self.b.address.set("2015")
        self.root.update()
        self.assertEqual(len(self.b.active.rows),2)
        self.b.go()
        self.b.back()
        self.root.update()
        self.assertEqual(len(self.b.active.rows),2)
        self.assertEqual(self.b._current.panel.filter_entry.get(),"工业设计")


if __name__=="__main__":
    unittest.main()
