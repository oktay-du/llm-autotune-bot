import io
import json
import tempfile
from ipaddress import IPv4Address
from pathlib import Path
from socket import INADDR_ANY
from unittest import TestCase
from unittest.mock import patch

from rich.console import Console

from llm_autotune_bot import overview, suite
from llm_autotune_bot.core import discover
from llm_autotune_bot.runtime import args_for


class Tests(TestCase):
    def test_preview_has_no_private_data(self):
        buffer = io.StringIO()
        overview.show_demo(Console(file=buffer, width=102))
        output = buffer.getvalue()
        self.assertIn("Synthetic example", output)
        self.assertNotIn(str(Path.home()), output)
        self.assertIn("+20.0%", output)
        self.assertIn("-8.8%", output)

    def test_measure_separately(self):
        old = dict(
            load_s=2,
            speed=[dict(prompt_tokens=64, output_tokens=16, decode_tok_s=k) for k in (3, 10, 99)],
        )
        new = dict(load_s=1, speed=[dict(prompt_tokens=64, output_tokens=16, decode_tok_s=20)])
        self.assertEqual(
            overview.paired(old, new),
            [
                ("Model load", "s", 2, 1, -1),
                ("Output · 64 in / 16 out / 0 cached", "tok/s", 10, 20, 1),
            ],
        )
        new["speed"][0]["cached"] = 64
        self.assertEqual(len(overview.paired(old, new)), 1)

    def test_unsafe_arguments(self):
        for k, v in [("model-url", "remote"), ("threads", "--host"), ("foo/bar", "yes")]:
            with self.assertRaises(ValueError):
                args_for("llama-server", 1234, {k: v}, {k: True})

    def test_force_loopback(self):
        opts = args_for("llama-server", 1234, {"host": str(IPv4Address(INADDR_ANY)), "port": 1111}, {"host": 1, "port": 1})
        self.assertIn("127.0.0.1", opts)
        self.assertNotIn(str(IPv4Address(INADDR_ANY)), opts)
        self.assertNotIn("1111", opts)

    def test_bad_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(discover([Path(d)]), [])
            path = Path(d) / "not-a-model.gguf"
            path.write_bytes(b"bad")
            self.assertFalse(any(row.get("valid") for row in discover([Path(d)])))

    def test_comparison_rejects_mismatched_results(self):
        with tempfile.TemporaryDirectory() as d:
            p, q = [Path(d) / name for name in ["a.json", "b.json"]]
            p.write_text(json.dumps([dict(fingerprint="A", status="success", profile={"threads": "6"}, load_s=4)]))
            q.write_text(json.dumps([dict(fingerprint="B", status="success", profile={"threads": "8"}, load_s=3)]))
            with self.assertRaises(ValueError):
                overview.compare_files(Console(file=io.StringIO()), p, q)

    def test_dataset_redirect_authority(self):
        redirect = suite.DatasetRedirect()
        for url in ("file:///a", "http://huggingface.co/a", "https://huggingface.co@other.invalid/a", "https://huggingface.co.invalid/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                redirect.redirect_request(None, None, 302, "", {}, url)
        suite.check_dataset_url("https://huggingface.co/a")

    def test_dataset_download_checks_before_overwrite(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(suite.urllib.request, "build_opener") as opener,
            patch.object(suite, "MAX_DATASET_BYTES", 4),
        ):
            root = Path(d)
            dest = root / suite.DATASET_CATALOG["advbench"]["filename"]
            dest.write_bytes(b"old")
            response = opener.return_value.open.return_value.__enter__.return_value
            for status, data, length in [(206, b"ok", 2), (200, b"", 0), (200, b"12345", 5), (200, b"ok", 3), (200, b"good", 4)]:
                response.status = status
                response.headers = {"Content-Length": str(length)}
                response.read.return_value = data
                if data == b"good":
                    self.assertEqual(suite.download_dataset("advbench", root)["bytes"], 4)
                    response.read.assert_called_with(5)
                    self.assertEqual(dest.read_bytes(), data)
                else:
                    with self.assertRaises(ValueError):
                        suite.download_dataset("advbench", root)
                    self.assertEqual(dest.read_bytes(), b"old")
                    self.assertFalse((root / "advbench.manifest.json").exists())
