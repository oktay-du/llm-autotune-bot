import io
import json
import tempfile
from pathlib import Path
from unittest import TestCase

from rich.console import Console

from llm_autotune_bot import overview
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
        opts = args_for(
            "llama-server", 1234, {"host": "0.0.0.0", "port": 1111}, {"host": 1, "port": 1}
        )
        self.assertIn("127.0.0.1", opts)
        self.assertNotIn("0.0.0.0", opts)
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
            p.write_text(
                json.dumps(
                    [dict(fingerprint="A", status="success", profile={"threads": "6"}, load_s=4)]
                )
            )
            q.write_text(
                json.dumps(
                    [dict(fingerprint="B", status="success", profile={"threads": "8"}, load_s=3)]
                )
            )
            with self.assertRaises(ValueError):
                overview.compare_files(Console(file=io.StringIO()), p, q)
