"""STARRY's local tools. Only the host can grant access to a selected file."""
from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
from pathlib import Path

import yaml

from . import config_io, scheduler
from .config import load_config
from .missions import checked_url
from .paths import resolve_config
from .quick_site import site_config_from_dict
from .templates import load_templates

# Fixed positional arguments and explicit option lists. Never pass renderer argv.
RUN = "keyword max-pages limit format delay jitter concurrency auto-dedupe no-cache dry-run account var llm-expand llm-expand-max llm-profile llm-fields llm-allow-content no-llm extract"
TOOLS = {
    "run": ("run", "site", RUN),
    "batch": ("run", "site", RUN),
    "check": ("check", "site", "keyword show var account"),
    "retry": ("retry", "site", "limit delay account"),
    "health": ("check-config", "", ""),
    "tasks": ("tasks", "", "check-system"),
    "history": ("", "", "site"),
    "schedule": ("", "site", "kind name frequency time weekdays days_of_month interval_hours keyword max_pages format"),
    "unschedule": ("", "task", ""),
    "login": ("login", "site", ""),
    "cookies": ("cookies", "site", ""),
    "refresh": ("refresh", "site", "account"),
    "accounts": ("accounts list", "site", ""),
    "primary": ("accounts use", "site name", ""),
    "forget": ("accounts remove", "site name", ""),
    "session": ("accounts import", "site name", "cookie-file primary"),
    "import": ("config import", "file", "keep-existing"),
    "export": ("config export", "", ""),
    "pack": ("templates export-pack", "site", "fixtures"),
    "unpack": ("templates import-pack", "file", "key keep-existing"),
    "templateIn": ("templates import", "file", ""),
    "templateOut": ("templates export", "site", ""),
    "har": ("har", "file", "filter limit index write"),
    "probe": ("probe", "url", "wait filter limit index write"),
    "search": ("search", "file query", "limit fields rebuild"),
    "dedupe": ("dedupe", "file", "fields threshold max-items"),
    "suggest": ("suggest", "url", "profile max-chars"),
    "expand": ("llm-query", "query", "profile context max"),
    "download": ("download", "url", "limit qn max-size-mb dry-run no-scan"),
    "pick": ("", "url", "container mode"),
    "detect": ("", "url", "demand render"),
}
FLAGS = set("extract auto-dedupe no-cache dry-run no-llm llm-expand llm-allow-content no-scan check-system primary keep-existing rebuild render".split())
EXPORTS = {"export": ".yaml", "pack": ".zip", "templateOut": ".template.yaml"}


def _yaml(raw):
    try:
        obj = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ValueError("YAML 语法错误，请检查缩进和引号。") from exc
    if not isinstance(obj, dict):
        raise ValueError("请填写一个站点的映射。")
    return obj


def _revision(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Studio:
    def __init__(self, home, bundle):
        self.home, self.bundle = home, bundle
        self.files = {}
        self.stop = threading.Event()
        self.child = None
        self.thread = None
        self.log = ""
        self.ok = False
        self.result = None
        self.login = False

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive())

    def grant(self, path):
        token = secrets.token_hex(16)
        self.files[token] = Path(path)
        return {"token": token, "name": Path(path).name}

    def close(self):
        self.stop.set()
        proc = self.child
        if proc and proc.poll() is None:
            proc.terminate()

    def handle(self, msg):
        action = msg["action"]
        if action == "poll":
            return {"running": self.running, "ok": self.ok, "log": self.log,
                    "result": self.result, "login": self.login}
        if action == "stop":
            self.close()
            return {}
        if action == "continue" and self.login and self.child:
            self.child.stdin.write("\n")
            self.child.stdin.flush()
            self.login = False
            return {}
        if self.running:
            raise ValueError("请等待当前操作完成，或先停止任务。")
        self.path = resolve_config(self.home, self.bundle)
        revision = _revision(self.path)
        doc = config_io._load_doc(self.path)
        sites = doc["sites"]
        key = msg.get("site", "")
        if action == "catalog":
            templates, _ = load_templates(self.home)
            tasks = self._settings().get("scheduled_tasks", [])
            return {"tools": {k: (p + " " + f).split() for k, (_, p, f) in TOOLS.items()},
                    "flags": sorted(FLAGS), "sites": {k: v.get("name", k) for k, v in sites.items() if isinstance(v, dict)},
                    "templates": {t.id: t.name for t in templates},
                    "tasks": {t["task_name"]: t.get("name", t["task_name"]) for t in tasks
                              if isinstance(t, dict) and t.get("task_name")}, "revision": revision}
        if action == "start":
            if msg.get("approved") is not True:
                raise ValueError("请确认本次操作。")
            tool = msg["tool"]
            fields = msg["fields"]
            jobs = self._jobs(tool, fields, sites)
            self.stop.clear()
            self.log, self.ok, self.result, self.login = "", False, None, False
            self.thread = threading.Thread(target=self._work, args=(tool, fields, jobs), daemon=True)
            self.thread.start()
            return {}
        if action == "load":
            if key not in sites:
                raise ValueError("站点不存在。")
            rule = sites[key]
        elif action == "template":
            template = next((t for t in load_templates(self.home)[0] if t.id == key), None)
            if template is None:
                raise ValueError("找不到模板。")
            rule = template.site
        elif action in ("format", "validate", "save", "delete"):
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}", key):
                raise ValueError("标识请用英文、数字、下划线、点或短横线。")
            rule = _yaml(msg["yaml"]) if "yaml" in msg else msg["rule"]
            if action not in ("delete", "format"):
                site_config_from_dict(key, rule, doc["defaults"])
            if action in ("delete", "save"):
                if msg.get("approved") is not True or msg.get("revision") != revision:
                    raise ValueError("配置已变动或未确认，请重新加载。")
                if action == "delete":
                    if key not in sites or key != msg.get("source") or len(sites) <= 1:
                        raise ValueError("无法删除此站点，请至少保留一个站点。")
                    del sites[key]
                else:
                    if key in sites and key != msg.get("source"):
                        raise ValueError("标识已存在，请换一个，或先打开该站点编辑。")
                    sites[key] = rule
                config_io._validate(doc)
                self._backup()
                if _revision(self.path) != revision:
                    raise ValueError("配置刚刚被修改，请重新打开。")
                config_io._atomic_write(self.path, config_io._dump_doc(doc))
                return {"revision": _revision(self.path)}
        else:
            raise ValueError("未知操作。")
        return {"rule": rule, "revision": revision,
                "yaml": yaml.safe_dump(rule, allow_unicode=True, sort_keys=False)}

    def _backup(self):
        backup = self.path.parent / "backups"
        backup.mkdir(exist_ok=True)
        dest = backup / ("sites-" + _revision(self.path)[:20] + ".yaml")
        if not dest.exists():
            with dest.open("xb") as stream:
                stream.write(self.path.read_bytes())

    def _settings(self):
        path = self.home / "settings.json"
        if not path.exists():
            return {}
        data = json.loads(path.read_text("utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("scheduled_tasks", []), list):
            raise ValueError("请检查 settings.json 的计划任务格式。")
        return data

    def _jobs(self, tool, fields, sites):
        if tool not in TOOLS or not isinstance(fields, dict):
            raise ValueError("无法识别该工具。")
        command, positions, flags = TOOLS[tool]
        if set(fields) - set((positions + " " + flags).split()):
            raise ValueError("存在不支持的参数。")
        for field in positions.split():
            if not fields.get(field):
                raise ValueError("请补全必填项。")
        keys = fields.get("site", "") if tool == "batch" else [fields.get("site", "")]
        if not isinstance(keys, list) or not 1 <= len(keys) <= 30:
            raise ValueError("每批请选择 1 到 30 个站点。")
        if tool == "session" and not fields.get("cookie-file"):
            raise ValueError("请选择自己的登录态文件。")
        if fields.get("write") and (fields["write"] in sites or not re.fullmatch(r"[a-zA-Z0-9_]{1,60}", fields["write"])):
            raise ValueError("请填写一个未使用的英文站点标识。")
        jobs = []
        for key in keys:
            if key and (key not in sites or key.startswith("-")):
                raise ValueError("请选择已配置的站点。")
            args = command.split()
            for field in (positions + " " + flags).split():
                value = key if field == "site" else fields.get(field)
                if field in FLAGS:
                    if value is True:
                        args.append("--" + field)
                    continue
                if not value:
                    continue
                if not isinstance(value, str) or len(value) > 4096 or "\0" in value:
                    raise ValueError("参数格式错误。")
                if field in ("file", "fixtures", "cookie-file"):
                    path = self.files.get(value)
                    if not path or not (path.is_dir() if field == "fixtures" else path.is_file()):
                        raise ValueError("请通过文件选择器选择本机文件。")
                    value = str(path)
                if field == "url":
                    checked_url(value)
                if field in positions.split():
                    if value.startswith("-"):
                        raise ValueError("请检查输入开头的短横线。")
                    args.append(value)
                elif field == "var":
                    args.extend("--var=" + line for line in value.splitlines() if line.strip())
                else:
                    args.append("--" + field + "=" + value)
            if tool in EXPORTS:
                folder = self.home / "ResearchData" / "Exports"
                folder.mkdir(parents=True, exist_ok=True)
                args.insert(len(command.split()) + len(positions.split()),
                            str(folder / ("STARRY-" + secrets.token_hex(5) + EXPORTS[tool])))
            if tool in ("run", "batch", "retry", "refresh"):
                args.append("--run-source=gui")
            if tool == "dedupe":
                args.append("--no-llm")
            jobs.append(args)
        return jobs

    def _write(self, text):
        self.log = (self.log + text + "\n")[-32000:]

    def _work(self, tool, fields, jobs):
        try:
            if tool == "history":
                from .history import read_history
                rows = read_history(self.home, site=fields.get("site", ""))
                self._write("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) or "暂无运行记录。")
            elif tool in ("schedule", "unschedule"):
                self._schedule(tool, fields)
            elif tool == "pick":
                self._pick(fields)
            elif tool == "detect":
                from .url_plan import discover
                draft = discover(fields["url"], fields.get("demand", ""), set(), render=fields.get("render") is True)
                self.result = {"list": draft.listing}
                if draft.plan.site.next_rule:
                    self.result["next"] = {"selector": draft.plan.site.next_rule.selector, "attr": "href"}
                self._write(f"命中 {draft.hits} 条。{draft.warning}")
            else:
                if tool in ("unpack", "import") or fields.get("write"):
                    self._backup()
                failures = 0
                for i, args in enumerate(jobs, 1):
                    if self.stop.is_set():
                        break
                    if len(jobs) > 1:
                        self._write(f"{i} / {len(jobs)}　{args[1]}")
                    if not self._cli(args, tool):
                        failures += 1
                if failures:
                    self._write(f"{failures} 个任务未完成，请检查上方信息。")
                    return
            self.ok = not self.stop.is_set()
        except (ValueError, OSError, RuntimeError) as exc:
            self._write(str(exc)[:500])
        except Exception:
            self._write("未能完成，请检查输入和本机运行环境。")
        finally:
            if self.stop.is_set():
                self._write("已停止。")
            self.login = False
            self.child = None

    def _cli(self, args, tool):
        frozen = getattr(sys, "frozen", False)
        cmd = [sys.executable, "--cli"] if frozen else [sys.executable, "-u", "-m", "crawler"]
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        if not frozen:
            env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        with subprocess.Popen([*cmd, "--config", str(self.path), *args], cwd=self.home, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf8", errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            self.child = proc
            if self.stop.is_set():
                proc.terminate()
            self.login = tool == "login"
            if not self.login:
                proc.stdin.close()
            for line in proc.stdout:
                self._write(line.rstrip())
            return proc.wait() == 0

    def _pick(self, fields):
        from .page_picker import run_picker
        outer = self

        class Sink(queue.Queue):
            def put(self, event):
                kind, data = event
                if kind == "pick" and data.get("selector"):
                    outer.result = {"selector": str(data["selector"])[:1024]}
                    outer._write(outer.result["selector"])
                    outer.stop.set()
                elif kind == "error":
                    outer._write(data)
        run_picker(fields["url"], fields.get("container", ""), Sink(), self.stop,
                   mode="pattern" if fields.get("mode") == "pattern" else "unique")
        if not self.result:
            raise ValueError("未选取元素。")
        self.stop.clear()

    def _schedule(self, tool, fields):
        settings = self._settings()
        tasks = settings.setdefault("scheduled_tasks", [])
        if tool == "unschedule":
            name = fields["task"]
            if not re.fullmatch(r"WebCrawler_[a-zA-Z0-9_-]+", name) or not any(
                    t.get("task_name") == name for t in tasks):
                raise ValueError("请从本应用保存的任务中选择。")
            ok, note = scheduler.delete_task(name)
            settings["scheduled_tasks"] = [t for t in tasks if t.get("task_name") != name]
        else:
            task = dict(fields, id=secrets.token_hex(8))
            task["task_name"] = scheduler.TASK_PREFIX + task["id"]
            if scheduler.task_exists(task["task_name"]):
                raise ValueError("任务已存在，请重试。")
            if task.get("weekdays"):
                task["weekdays"] = task["weekdays"].upper().split(",")
            sites = load_config(self.path).sites
            errors = scheduler.validate_task(task, sites)
            if errors:
                raise ValueError("；".join(errors))
            ok, note = scheduler.create_task(task, executable=sys.executable,
                                             frozen=getattr(sys, "frozen", False),
                                             working_dir=str(self.home), sites=sites)
            tasks.append(task)
        if not ok:
            raise ValueError(note)
        config_io._atomic_write(self.home / "settings.json", json.dumps(settings, ensure_ascii=False, indent=2))
        self._write("计划任务已更新。")
