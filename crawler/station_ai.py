"""Per-user llama.cpp registration, independent of shared application data."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path
from threading import RLock, Timer
from urllib.parse import urlsplit

import requests

from .llm_client.client import LlmError
from .llm_client.config import LlmConfig
from .llm_client.local_server import LocalModelManager


def gpu_memory():
    if os.name != "nt":
        return ""
    tool = Path(os.environ["SystemRoot"]) / "System32" / "nvidia-smi.exe"
    try:
        output = subprocess.check_output(
            [str(tool), "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            timeout=3, creationflags=subprocess.CREATE_NO_WINDOW, stderr=subprocess.DEVNULL)
        used, total = map(int, output.splitlines()[0].split(b","))
        return f"显存 {used / 1024:.1f} / {total / 1024:.1f} GB"
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return ""


def healthy(url, timeout, alias):
    try:
        # A closed Windows loopback port can take seconds to reject a request.
        with socket.create_connection(("127.0.0.1", urlsplit(url).port), timeout=0.12):
            pass
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(url, timeout=timeout, allow_redirects=False)
            return response.status_code == 200 and any(
                row.get("id") == alias for row in response.json().get("data", []))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def discover():
    """Only launch a registered executable, never a path provided by a page or a share."""
    if os.name != "nt" or not os.getenv("LOCALAPPDATA"):
        return None
    path = Path(os.environ["LOCALAPPDATA"]) / "STARRY" / "llama.json"
    try:
        item = json.loads(path.read_text("utf-8-sig"))
        exe, model = Path(item["server"]), Path(item["weights"])
        if (not exe.is_absolute() or not model.is_absolute() or exe.name != "llama-server.exe"
                or model.suffix != ".gguf" or not model.is_file()
                or hashlib.sha256(exe.read_bytes()).hexdigest() != item["sha256"]):
            return None
        port, alias = int(item["port"]), item["alias"]
        if not 1024 <= port <= 65535 or not isinstance(alias, str) or not alias:
            return None
        args = ("-m", str(model), "--host", "127.0.0.1", "--port", str(port),
                "--alias", alias, "-c", str(int(item["context"])), "-t", str(int(item["threads"])),
                "--n-cpu-moe", str(int(item["cpu_moe"])), "-ngl", "99", "-np", "1", "-fa", "on",
                "-ctk", "q4_0", "-ctv", "q4_0", "--load-mode", "mmap", "--lazy-mode", "on",
                "-ot", "per_layer_token_embd=CPU", "--spec-type", "draft-mtp",
                "--spec-draft-n-max", "1", "--reasoning-format", "deepseek", "--reasoning", "off")
        return LocalAI(LlmConfig(profile="local", model=alias, base_url=f"http://127.0.0.1:{port}/v1",
                                 autostart=True, server_cmd=str(exe), server_args=args, server_start_timeout=90))
    except (OSError, KeyError, ValueError, TypeError):
        return None


class LocalAI:
    def __init__(self, config):
        self.defaults = dict(endpoint=config.base_url, model=config.model, key="")
        self.manager = LocalModelManager(
            config, health_check=lambda url, timeout: healthy(url, timeout, config.model),
            terminate=lambda proc: proc.terminate())
        self.lock = RLock()
        self.timer = None
        self.generation = 0

    def matches(self, endpoint, model):
        return endpoint == self.defaults["endpoint"] and model == self.defaults["model"]

    def close(self):
        with self.lock:
            self.generation += 1
            if self.timer:
                self.timer.cancel()
                self.timer = None
            self.manager.stop()

    @contextmanager
    def use(self, req, progress):
        if req.profile != "local" or not self.matches(req.endpoint, req.model):
            yield
            return
        with self.lock:
            self.generation += 1
            generation = self.generation
            if self.timer:
                self.timer.cancel()

            def expire():
                with self.lock:
                    if generation == self.generation:
                        self.close()

            try:
                progress("ai-start")
                try:
                    self.manager.ensure_started()
                except (LlmError, OSError) as exc:
                    raise ValueError("本机模型启动失败，请检查可用显存、模型文件和服务端口。") from exc
                progress("ai-generate")
                yield
            finally:
                self.timer = Timer(600, expire)
                self.timer.daemon = True
                self.timer.start()
