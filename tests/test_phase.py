"""相位盘：真实记录映射、系统减少动态与隔离选项，不依赖联网或图形桌面。"""
from __future__ import annotations

import ctypes
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from crawler.discovery import sample
from crawler.ui.phase import (
    ARC,
    DEMO_MS,
    TARGET_HZ,
    WAIT_MS,
    MotionChoice,
    PhaseStation,
    frame_slot,
    labelled_slots,
    pass_angles,
    point,
    positions,
    system_allows_motion,
    trend_geometry,
)
from tools.preview_station import Preparation


class PhaseTest(unittest.TestCase):
    def test_original_years_and_empty(self):
        rows = sample("data").rows
        slots, clock = positions(rows)
        self.assertFalse(clock)
        self.assertEqual(len(slots), 16)
        self.assertEqual((slots[0], slots[-1]), ((0, -ARC), (15, ARC)))
        self.assertEqual(positions(rows[:1]), ([(0, 0)], False))
        self.assertEqual(positions([]), ([], False))
        self.assertEqual(rows[slots[5][0]].date, "2015")

    def test_hit_targets_and_dense_order(self):
        for count in (1, 5, 16, 365, 4096):
            slots, clock = positions([None]*count)
            mock = SimpleNamespace(_targets=slots, _clock=clock, dial=(290, 290, 146))
            for i, ang in slots:
                x, y = point(*mock.dial, ang)
                self.assertEqual(PhaseStation.nearest(mock, x, y), i)
                if count in (5, 16):
                    sx, sy = point(*mock.dial, ang+math.degrees(11/mock.dial[2]))
                    self.assertEqual(PhaseStation.nearest(mock, sx, sy), i)
            self.assertIsNone(PhaseStation.nearest(mock, *point(*mock.dial, 180)))
            self.assertIsNone(PhaseStation.nearest(mock, 290, 290))

    def test_same_day_news_and_clock_fallback(self):
        rows = sample("news").rows
        slots, clock = positions(rows, news=True)
        self.assertTrue(clock)
        self.assertEqual(slots[1], (1, 215))
        mock = SimpleNamespace(_targets=slots, _clock=True, dial=(155, 155, 142))
        self.assertEqual(PhaseStation.nearest(mock, *point(*mock.dial, 215)), 1)
        for stamp in ("", "2020-01-04 10:00", rows[0].date):
            altered = (rows[0], replace(rows[1], date=stamp))
            self.assertFalse(positions(altered, news=True)[1])

    def test_nearby_story_targets_stay_separate(self):
        row = sample("news").rows[0]
        for times in ([f"11:{m:02}" for m in range(29,22,-1)], ["00:01","23:59"]):
            rows = [replace(row, date="2026-12-14 " + t) for t in times]
            slots, clock = positions(rows, news=True)
            self.assertFalse(clock)
            panel = SimpleNamespace(_targets=slots, _clock=False, dial=(155,155,112))
            for idx, angle in slots:
                pt = [round(v) for v in point(*panel.dial,angle)]
                self.assertEqual(PhaseStation.nearest(panel,*pt),idx)

    def test_dense_chart_preserves_points_and_extrema(self):
        from datetime import date, timedelta
        from decimal import Decimal

        row = sample("data").rows[0]
        rows = [replace(row,date=(date(2000,1,1)+timedelta(i)).isoformat(),value=Decimal(i%4))
                for i in range(5000)]
        points, series, polygon = trend_geometry(rows,10,0,610,40)
        self.assertEqual(len(points),5000)
        self.assertEqual(points[0],(10,40))
        self.assertEqual(points[-1],(610,0))
        self.assertEqual(len(series),50)
        self.assertEqual(len(polygon),100)
        self.assertTrue(all(abs(mean-20)<.001 for _,mean in series))
        self.assertEqual({y for x,y in polygon},{0,40})
        _, intervals, _ = trend_geometry(rows[:1201],37,0,643,40)
        # 每 24 天一组，只有最后一组含终点（第 1200 天）。
        self.assertTrue(all(abs(mean-20)<.001 for _,mean in intervals[:-1]))
        self.assertAlmostEqual(intervals[-1][1],20.8)
        for count in (1,10,125):
            points, series, polygon = trend_geometry(rows[:count],10,0,610,40)
            self.assertIs(points,series)
            self.assertEqual(polygon,[])

    def test_selected_label_survives_thinning(self):
        for cnt in (1,2,6,16,21,5000):
            slots,_ = positions([None]*cnt)
            for current in {0, cnt//2, cnt-1, min(2449,cnt-1)}:
                visible = labelled_slots(slots,current,112,True)
                self.assertIn(slots[current],visible)
                self.assertEqual(len(set(visible)),len(visible))
                for a,b in zip(sorted(visible),sorted(visible)[1:]):
                    self.assertGreaterEqual(math.radians(b[1]-a[1])*138,44)

    def test_motion_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            choice = MotionChoice(folder)
            self.assertTrue(choice.enabled)
            choice.toggle()
            second = MotionChoice(folder)
            self.assertFalse(second.enabled)
            second.toggle()
            self.assertTrue(MotionChoice(folder).enabled)

    def test_preferences_never_replace_unknown_files(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/"dial.still"
            f.write_bytes(b"testing")
            choice = MotionChoice(folder)
            choice.toggle()
            self.assertFalse(choice.writable)
            self.assertEqual(f.read_bytes(), b"testing")

    def test_read_client_motion_setting(self):
        for success, preference, allowed in [(1, 1, True), (1, 0, False), (0, 0, True)]:
            def consult(code, param, result, flags):
                self.assertEqual((code, param, flags), (0x1042, 0, 0))
                ctypes.cast(result, ctypes.POINTER(ctypes.c_int))[0] = preference
                return success
            fake = SimpleNamespace(user32=SimpleNamespace(SystemParametersInfoW=consult))
            with patch.object(ctypes, "windll", fake, create=True):
                self.assertIs(system_allows_motion(), allowed)

    def test_60hz_absolute_slots_drop_late_work(self):
        count = round(DEMO_MS * TARGET_HZ / 1000)
        self.assertEqual((TARGET_HZ, count), (60, 66))
        self.assertEqual([frame_slot(i / TARGET_HZ + 0.001, i, count)
                          for i in range(count+1)], list(range(count+1)))
        self.assertEqual(frame_slot(0.205, 3, count), 12)
        self.assertEqual(frame_slot(0.001, 1, count), 1)
        self.assertEqual(frame_slot(5., 1, count), count)

    def test_scan_lands_on_current_point_from_either_direction(self):
        for angle in (-ARC, -42, 0, 40, ARC):
            start, distance = pass_angles(angle, False)
            self.assertEqual(start+distance, angle)
            self.assertGreaterEqual(abs(distance), ARC)
            self.assertLessEqual(abs(start), ARC)
        for angle in (0, 115, 310, 359.9):
            start, distance = pass_angles(angle, True)
            self.assertAlmostEqual(start+distance, angle)
            self.assertEqual(distance, 360)

    def test_red_upgrade_preserves_previous_motion_preference(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p/"dial.seen").write_bytes(b"XUNJU-PHASE-1")
            (p/"dial.still").write_bytes(b"XUNJU-PHASE-1")
            choice = MotionChoice(p)
            self.assertFalse(choice.enabled)
            self.assertEqual((p/"dial.seen").read_bytes(), b"XUNJU-PHASE-1")
            self.assertFalse((p/"dial.red.seen").exists())

    def test_fast_startup_does_not_map_or_schedule_a_splash(self):
        root = Mock()
        with patch("tools.preview_station.tk.Toplevel") as window:
            with patch("tools.preview_station.time.perf_counter", return_value=1.099):
                guard = Preparation(root, started=1.)
                guard.step("准备资料", 0)
                guard.close()
            with patch("tools.preview_station.time.perf_counter", return_value=9.):
                guard.step("已取消", 1)
        window.assert_not_called()
        root.after.assert_not_called()

    def test_slow_startup_is_dismissed_immediately_even_when_still(self):
        root = Mock()
        with patch("tools.preview_station.tk.Toplevel") as new, patch(
                "tools.preview_station.tk.Canvas") as canvas:
            win = new.return_value
            win.winfo_screenwidth.return_value = 1220
            win.winfo_screenheight.return_value = 830
            guard = Preparation(root, started=0., still=True)
            with patch("tools.preview_station.time.perf_counter",return_value=.1601):
                guard.step("正在初始化采集工具",1)
                guard.close()
                guard.close()
            win.deiconify.assert_called_once()
            canvas.return_value.itemconfigure.assert_called_once_with(
                guard.line, text="正在初始化采集工具")
            win.destroy.assert_called_once()
        root.after.assert_not_called()

    def test_busy_job_replacement_and_end_do_not_leave_a_pulse(self):
        panel = Mock(_pending=None, _wait_job=None, _waiting=False)
        panel._end_wait = lambda: PhaseStation._end_wait(panel)
        panel.winfo_ismapped.return_value = True
        panel.winfo_exists.return_value = True
        panel.desk = SimpleNamespace(busy=True, _token=1)
        panel.after.side_effect = ["timer-1", "timer-2"]
        PhaseStation._sync_wait(panel)
        panel.after.assert_called_once_with(WAIT_MS,panel._show_wait)
        self.assertFalse(panel._waiting)
        panel.desk._token += 1
        self.assertFalse(PhaseStation._still_waiting(panel))
        PhaseStation._sync_wait(panel)
        panel.after_cancel.assert_called_with("timer-1")
        self.assertTrue(PhaseStation._still_waiting(panel))
        panel.desk.busy=False
        PhaseStation._sync_wait(panel)
        panel.after_cancel.assert_called_with("timer-2")
        self.assertIsNone(panel._wait_job)
        self.assertFalse(panel._waiting)

    def test_default_windows_launch_does_not_force_a_demo(self):
        launcher = (Path(__file__).resolve().parents[1]/"tools"/"preview_red.cmd").read_text()
        self.assertIn("preview_station.py",launcher)
        self.assertNotIn("--replay",launcher)

    def test_teardown_cancels_timer_without_calling_deleted_canvas(self):
        panel = Mock(_running="demo", _trace_job="after#42")
        panel.winfo_exists.return_value = False
        PhaseStation.stop(panel)
        panel.after_cancel.assert_called_once_with("after#42")
        panel.delete.assert_not_called()
        panel.request.assert_not_called()
        self.assertIsNone(panel._trace_job)
        self.assertIsNone(panel._running)
        self.assertEqual(panel._boot, 1.)
