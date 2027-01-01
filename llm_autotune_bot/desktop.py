"""Single-user studio on an ephemeral loopback port. No external web assets."""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, control, desktop_update, lab, suite, torch_env
from .gpu_state import windows_powershell
from .ui_language import MESSAGES, language, t
from .ui_language import select as select_language


def executable_default():
    from .cli import executable_default as find

    return find()


def choose(kind):
    """Native STA dialog. No paths or user strings are evaluated by the shell."""
    if os.name != "nt":
        raise ValueError(t("Enter the local path directly."))
    forms = {
        "torch": "$d=New-Object Windows.Forms.OpenFileDialog; $d.Filter='Python|python.exe'; $p='FileName'",
        "models": "$d=New-Object Windows.Forms.FolderBrowserDialog; $p='SelectedPath'",
        "server": "$d=New-Object Windows.Forms.OpenFileDialog; $d.Filter='llama-server|llama-server.exe'; $p='FileName'",
        "report": "$d=New-Object Windows.Forms.OpenFileDialog; $d.Filter='ssdiag|*.txt;*.log'; $p='FileName'",
    }
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; [Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
        + forms[kind]
        + "; if($d.ShowDialog() -eq 'OK'){[Console]::Write($d.$p)}"
    )
    exe = windows_powershell()
    return subprocess.check_output(
        [str(exe), "-NoProfile", "-STA", "-Command", script], encoding="utf-8-sig", timeout=180, creationflags=subprocess.CREATE_NO_WINDOW
    )


def settings():
    return lab.root() / "studio.json"


def restore():
    try:
        saved = json.loads(settings().read_text("utf8"))["models"]
        if isinstance(saved, str) and Path(saved).is_absolute() and Path(saved).is_dir():
            os.environ.setdefault("LLM_MODEL_HOME", saved)
    except (KeyError, TypeError, ValueError, OSError):
        pass


def configure(kind, path):
    if kind not in ("models", "server", "report") or not isinstance(path, str):
        raise ValueError(t("Invalid selection."))
    path = path.strip().strip('"')
    if not path:
        return
    target = Path(path).expanduser().resolve(strict=True)
    if kind == "models":
        if not target.is_dir() or target.parent == target:
            raise ValueError(t("Choose a subfolder on the drive."))
        file = settings()
        file.parent.mkdir(parents=True, exist_ok=True)
        lab.atomic_json(file, {"models": str(target)})
        os.environ["LLM_MODEL_HOME"] = str(target)
    elif kind == "server":
        if not target.is_file() or target.name.lower() not in ("llama-server.exe", "llama-server"):
            raise ValueError(t("Choose a trusted llama-server.exe."))
        os.environ["LLAMA_SERVER"] = str(target)
    else:
        if not target.is_file() or target.suffix.lower() not in (".txt", ".log"):
            raise ValueError(t("Select an ssdiag text report."))
        os.environ["LLM_SSDIAG_REPORT"] = str(target)


def matrix_setting(enabled=None):
    path = lab.root() / "matrix.json"
    if enabled is not None:
        if not isinstance(enabled, bool):
            raise ValueError("Expected true or false")
        path.parent.mkdir(parents=True, exist_ok=True)
        lab.atomic_json(path, enabled)
        return enabled
    try:
        return json.loads(path.read_text("utf8")) is not False
    except (ValueError, OSError):
        return True


def access(zoom=None, contrast=None, reduce=None):
    file = lab.root() / "accessibility.json"
    default = dict(zoom=100, contrast=False, reduce=False)
    if zoom is None:
        try:
            return json.loads(file.read_text("utf8"))
        except (OSError, ValueError):
            return default
    if zoom not in (100, 125, 150, 175, 200) or type(contrast) is not bool or type(reduce) is not bool:
        raise ValueError(t("Invalid display option"))
    value = dict(zoom=zoom, contrast=contrast, reduce=reduce)
    file.parent.mkdir(parents=True, exist_ok=True)
    lab.atomic_json(file, value)
    return value


def status():
    from .app_control_v1 import runtime_status, shared_setup_v3
    from .desktop_ui import SECTIONS

    return dict(
        version=__version__,
        language=language(),
        installation=desktop_update.installation(),
        service=lab.service_status(),
        navigation=os.getenv("APP_CONTROL_NAVIGATION") == "desktop",
        matrix=matrix_setting(),
        access=access(),
        report=os.getenv("LLM_SSDIAG_REPORT"),
        folder=str(control.models()),
        server=executable_default(),
        pythonRuntime=runtime_status(),
        sharedSetupV3=shared_setup_v3(),
        torch=bool(torch_env.APPROVED),
        profile=torch_env.PROFILE,
        comfy=bool(os.getenv("LLM_COMFY_WORKFLOW")),
        sections=SECTIONS,
        windows=os.name == "nt",
        purposes={k: v["label"] for k, v in suite.PURPOSES.items()},
    )


def dispatch(action, params):
    if action == "appearance.language-set":
        if params.get("confirm") is not True:
            raise ValueError(t("Confirmation required."))
        return select_language(params.get("language"))
    if action == "update.check":
        return desktop_update.update("check")
    if action == "update.install":
        return desktop_update.update(
            "install", target=params.get("target"), review_id=params.get("review_id"), confirmed=params.get("confirmed")
        )
    if action == "accessibility":
        return access(**params)
    if action == "benchmark.series":
        if params.get("confirm") is not True:
            raise ValueError(t("Confirmation required."))
        return lab.series(json.loads(params["pairs"]))
    if action == "matrix":
        return matrix_setting(params["enabled"])
    if action == "status":
        return status()
    if action == "env.list":
        return torch_env.discover()
    if action == "env.pick":
        return choose("torch")
    if action in ("env.probe", "env.install"):
        if params.get("confirm") is not True:
            raise ValueError(t("Confirmation required."))
        gpu = control.gs.device(params["gpu"])
        if action == "env.install":
            torch_env.runtime.preflight(gpu, 1024)
            path = torch_env.install()
        else:
            path = params["path"]
        return torch_env.activate(path, gpu)
    if action == "configure":
        kind = params["kind"]
        configure(kind, choose(kind) if params.get("picker") else params["path"])
        return status()
    if action == "runs":
        result = []
        for name in control.build().call("benchmark.list", {}):
            try:
                row = lab.load(name)
                result.append(
                    dict(
                        run=name, state=row["tensor"]["state"], time=row.get("finished", 0), winner=bool(row.get("llama", {}).get("winner"))
                    )
                )
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return sorted(result, key=lambda r: r["time"], reverse=True)
    if action == "benchmark.evaluate":
        from .evaluations import evaluate

        return evaluate(**params)
    if action == "benchmark.run":
        if params.get("gemm") and not torch_env.APPROVED:
            raise ValueError(t("First verify a CUDA-enabled PyTorch environment in Settings."))
        if params.get("model") and not executable_default():
            raise ValueError(t("First choose a trusted llama-server.exe in Settings."))
    if not action.startswith(("models.", "gpu.", "benchmark.")):
        raise ValueError(t("Unknown action."))
    data = control.build().call(action, params)
    if action == "models.local":
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise ValueError("Invalid local model inventory")
        return [
            {k: v for k, v in r.items() if k in ("name", "path", "filename", "role", "size_bytes", "architecture", "context")}
            for r in data
            if Path(r["path"]).resolve().is_relative_to(control.models())
        ]
    return data


class Studio(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.secret = secrets.token_urlsafe(32)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.last = time.monotonic()
        from concurrent.futures import ThreadPoolExecutor

        self.reads = ThreadPoolExecutor(max_workers=1, thread_name_prefix="studio-read")
        self.busy = threading.Lock()
        from .desktop_session import Navigation

        self.navigation = Navigation()
        self.done = False
        self.timeout = 1

    def server_close(self):
        if hasattr(self, "reads"):
            self.reads.shutdown(wait=True, cancel_futures=True)
        super().server_close()

    def get_request(self):
        connection, addr = super().get_request()
        connection.settimeout(12)
        return connection, addr


class Handler(BaseHTTPRequestHandler):
    disable_nagle_algorithm = True

    def log_message(self, format, *args):
        pass

    def reply(self, data, code=200, nonce=""):
        body = data.encode() if nonce else json.dumps(data, ensure_ascii=True, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8" if nonce else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        # Use bounded writes for the full, localized UI on Windows loopback.
        for offset in range(0, len(body), 16384):
            self.wfile.write(body[offset : offset + 16384])
        self.wfile.flush()

    def do_GET(self):
        from .desktop_ui import PAGE

        if not isinstance(self.server, Studio) or self.path != "/" or "http://" + self.headers.get("Host", "") != self.server.origin:
            return self.reply({}, 404)
        nonce = secrets.token_urlsafe(20)
        catalog = json.dumps([language(), MESSAGES], ensure_ascii=True).replace("<", r"\u003c")
        self.reply(PAGE.replace("__NONCE__", nonce).replace("__UI_CATALOG__", catalog), nonce=nonce)

    def do_POST(self):
        s = self.server
        if (
            not isinstance(s, Studio)
            or self.path != "/api"
            or self.headers.get("Origin") != s.origin
            or "http://" + self.headers.get("Host", "") != s.origin
            or self.headers.get("Content-Type") != "application/json"
            or not secrets.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + s.secret).encode())
        ):
            self.reply({}, 403)
            # Finish the response before closing with unread bytes on Windows.
            # Discard at most one bounded buffer, without parsing untrusted JSON.
            try:
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(0.1)
                self.rfile.read1(65536)
            except OSError:
                pass
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 65536:
                return self.reply({}, 413)
            request = json.loads(self.rfile.read(size))
            key = request["action"]
            args = request.get("args", {})
            if not isinstance(key, str) or not isinstance(args, dict):
                raise ValueError(t("Invalid input."))
            s.last = time.monotonic()
            if key == "navigation.poll":
                return self.reply({"result": s.navigation.poll(args["route"], args.get("ack"), s.busy.locked())})
            if key in ("benchmark.progress", "benchmark.cancel"):
                return self.reply({"result": control.build().call(key, args)})
            if key == "ping":
                return self.reply({"result": True})
            if not s.busy.acquire(False):
                return self.reply({"error": t("A job is already running.")}, 409)
            try:
                if key == "quit":
                    s.done = True
                    result = True
                else:
                    if key in ("models.local", "benchmark.list", "benchmark.compare", "models.recommend"):
                        from contextvars import copy_context

                        result = s.reads.submit(copy_context().run, dispatch, key, args).result()
                    else:
                        result = dispatch(key, args)
                    if key == "update.install" and result.get("state") == "handoff":
                        s.done = True
            finally:
                s.last = time.monotonic()
                s.busy.release()
            return self.reply({"result": result})
        except Exception as exc:
            return self.reply({"error": str(exc) or type(exc).__name__}, 400)


def run():
    restore()
    with Studio() as app:
        url = app.origin + "/#" + app.secret
        print(t("Model studio · Local session. Keep this window open while using the studio."), flush=True)
        try:
            opened = webbrowser.open(url)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened and os.name == "nt":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, (t("Open the private link in your local browser:") + " ") + url, "LLM Autotune Bot", 0)
        elif not opened:
            print(t("Open private link in local browser:"), url, flush=True)
        while not app.done and (app.busy.locked() or time.monotonic() - app.last < 180):
            app.handle_request()


def __getattr__(name):
    # Preserve the module-level view API without loading HTML for CLI calls.
    if name in ("PAGE", "SECTIONS"):
        from . import desktop_ui

        return getattr(desktop_ui, name)
    raise AttributeError(name)
