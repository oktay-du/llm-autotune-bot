"""Exercise the regular llama.cpp measurement path with a local HTTP fixture."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_autotune_bot import runtime

FAKE = """
import sys, json
from http.server import BaseHTTPRequestHandler, HTTPServer
args = sys.argv
port = int(args[args.index('--port') + 1])
token = args[args.index('--api-key') + 1]
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Authorization') != 'Bearer ' + token:
            self.send_error(401)
            return
        payload = {'status':'ok'} if self.path == '/health' else {'data':[{'id':'autotune'}]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())
print('llama_model_load: CPU model buffer size = 12.5 MiB', flush=True)
print('llama_model_load: CUDA0 model buffer size = 0.0 MiB', flush=True)
HTTPServer(('127.0.0.1', port), Handler).serve_forever()
"""


class ServerSmoke(unittest.TestCase):
    def test_local_backend_and_export(self):
        original = runtime.args_for

        def args(*a):
            return [sys.executable, "-I", "-u", "-c", FAKE, *original(*a)[1:]]

        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            target = Path(tmp) / "run"
            with patch.object(runtime, "args_for", args), patch.dict(os.environ, APP_CONTROL_GPU_POLICY="standalone"):
                report = runtime.measure(
                    sys.executable,
                    {"profile": {}},
                    "text",
                    {"api-key"},
                    None,
                    target,
                    probe=lambda port, monitor: runtime.api(port, "/v1/models", timeout=2),
                )
            self.assertEqual(report["status"], "success", report.get("error"))
            self.assertEqual(report["probe"]["data"], [{"id": "autotune"}])
            self.assertEqual(json.loads((target / "result.json").read_text())["llama_backend_buffers"], ["CPU"])
            self.assertIsNone(runtime._API_KEY)


class InventoryTests(unittest.TestCase):
    def test_refresh_split_duplicate_corrupt_and_cache(self):
        import struct

        from llm_autotune_bot import core

        data = b"GGUF" + struct.pack("<IQQ", 3, 0, 0)
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, "_read_header", wraps=core._read_header) as read:
            root = Path(tmp)
            part = root / "Unit-00002-of-00002.gguf"
            part.write_bytes(data)
            self.assertEqual(core.discover([root])[0]["role"], "incomplete")
            first = root / "Unit-00001-of-00002.gguf"
            first.write_bytes(data)
            rows = core.discover([root, root])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["size_bytes"], len(data) * 2)
            rows[0]["metadata"]["bad"] = True
            self.assertEqual(core.discover([root])[0]["metadata"], {})
            self.assertEqual(read.call_count, 2)
            first.write_bytes(b"GGUF")
            self.assertEqual(core.discover([root])[0]["role"], "invalid")
            part.unlink()
            first.rename(root / "changed.gguf")
            self.assertEqual(core.discover([root])[0]["filename"], "changed.gguf")

    def test_helper_pool_reconnects_and_forgets_identity(self):
        import io
        from unittest.mock import MagicMock

        runtime._close_helper()
        self.addCleanup(runtime._close_helper)
        with (
            patch.object(runtime, "_API_KEY", "session-one"),
            patch.object(runtime.http.client, "HTTPConnection") as make,
            patch.object(runtime.time, "sleep"),
        ):

            def response():
                stream = io.BytesIO(b'{"tokens":[13]}')
                stream.status = 200
                return stream

            bad = MagicMock()
            bad.request.side_effect = ConnectionResetError("connection reset")
            ok = MagicMock()
            ok.getresponse.side_effect = response
            make.side_effect = [bad, ok, ok]
            for _ in range(2):
                self.assertEqual(runtime.api(14321, "/tokenize", {})["tokens"], [13])
            bad.close.assert_called_once()
            self.assertEqual(make.call_count, 2)
            runtime._API_KEY = "session-two"
            runtime.api(14321, "/tokenize", {})
            self.assertEqual(make.call_count, 3)
            self.assertEqual(ok.request.call_args.args[3]["Authorization"], "Bearer session-two")

    def test_triton_presence_is_not_active_execution(self):
        import importlib.metadata
        from types import SimpleNamespace

        from llm_autotune_bot import cuda_worker

        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(sys.modules, triton=SimpleNamespace(__version__="3.9.0")),
            patch.object(importlib.metadata, "version", return_value="3.9.0.post30"),
        ):
            info = cuda_worker.backend_info()
            self.assertFalse(info["tritonActive"])
            self.assertEqual(info["tritonImport"], "3.9.0")
            self.assertEqual(info["tritonDistribution"], "3.9.0.post30")

    def test_atomic_ini_retains_live_file_on_publish_error(self):
        from llm_autotune_bot import core

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "profiles.ini"
            path.write_bytes(b"old")
            replace = os.replace

            def fail(source, target):
                if target == path:
                    raise PermissionError("locked")
                replace(source, target)

            with patch.object(os, "replace", side_effect=fail), self.assertRaises(PermissionError):
                core.atomic_ini(path, "new", True)
            self.assertEqual(path.read_bytes(), b"old")
            self.assertEqual(path.with_suffix(".ini.bak").read_bytes(), b"old")
            self.assertFalse(list(Path(root).glob(".ini-*")))
