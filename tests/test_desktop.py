import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_autotune_bot import __main__, desktop


class DesktopTests(unittest.TestCase):
    def test_default_and_fallback(self):
        for args in ([], ["studio"]):
            with patch("sys.argv", ["app", *args]), patch.object(desktop, "run") as run:
                __main__.run()
                run.assert_called_once()
        with patch("sys.argv", ["app", "studio", "--text"]), patch.object(desktop.control, "studio") as menu:
            __main__.run()
            menu.assert_called_once()

    def test_settings(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, LLM_LAB_HOME=d):
            chosen = Path(d) / "Modelle Ä"
            chosen.mkdir()
            desktop.configure("models", str(chosen))
            os.environ.pop("LLM_MODEL_HOME")
            desktop.restore()
            self.assertEqual(desktop.status()["folder"], str(chosen.resolve()))
            self.assertEqual(desktop.dispatch("models.local", {}), [])
            with self.assertRaises(ValueError):
                desktop.configure("server", str(chosen))
            (chosen / "bad.gguf").write_bytes(b"bad")
            self.assertEqual(desktop.dispatch("models.local", {})[0]["role"], "invalid")

    def test_gemm_without_torch(self):
        with patch("importlib.util.find_spec", return_value=None), patch.object(desktop.lab, "run") as run:
            with self.assertRaisesRegex(ValueError, "PyTorch"):
                desktop.dispatch("benchmark.run", dict(gemm=True, confirm=True))
            run.assert_not_called()

    def test_local_api(self):
        with desktop.Studio() as app:
            worker = threading.Thread(target=app.serve_forever, daemon=True)
            worker.start()
            try:
                c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=4)
                c.request("GET", "/")
                page = c.getresponse()
                self.assertIn("frame-ancestors 'none'", page.headers["Content-Security-Policy"])
                content = page.read().decode()
                self.assertNotIn(app.secret, content)
                for key, *_ in desktop.SECTIONS:
                    self.assertIn(f'<section id="{key}"', content)
                for origin, secret, status in [
                    (app.origin, "", 403),
                    ("https://invalid.example", app.secret, 403),
                    (app.origin, app.secret, 200),
                ]:
                    c.request(
                        "POST",
                        "/api",
                        json.dumps({"action": "status"}),
                        {"Origin": origin, "Authorization": "Bearer " + secret, "Content-Type": "application/json"},
                    )
                    response = c.getresponse()
                    self.assertEqual(response.status, status)
                    response.read()
                c.close()
            finally:
                app.shutdown()
                worker.join(4)
