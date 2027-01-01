import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from llm_autotune_bot import control, desktop, lab, torch_env


class PortableTests(unittest.TestCase):
    def test_interactive_and_navigation(self):
        with (
            patch("rich.prompt.Prompt.ask", side_effect=["1", "0"]),
            patch.object(control, "discover", return_value=[]),
            redirect_stdout(io.StringIO()) as out,
        ):
            control.studio()
        self.assertIn("No GGUF", out.getvalue())
        api = control.build()
        for route in ["models", "benchmark", "history"]:
            self.assertEqual(api.call("ui.navigate", {"route": route})["route"], route)
        for route in ["benchmark", "models", "home", "home"]:
            self.assertEqual(api.call("ui.back", {})["route"], route)

    def test_metric_units_and_incomplete_samples(self):
        sample = {"ttft_s": 0.24, "prefill_tok_s": 500, "decode_tok_s": 40}
        row = {"speed": [sample] * 3, "load_s": 3.25}
        metrics = lab.measurement_summary(row)
        self.assertEqual(metrics["decode_s_per_token"], 0.025)
        self.assertEqual(metrics["rates"]["ttft_s"], 0.24)
        self.assertEqual(metrics["load_s"], 3.25)
        for bad in [0, None, False, -1, float("nan"), float("inf")]:
            mixed = lab.measurement_summary({"speed": [sample, dict(sample, decode_tok_s=bad)]})
            self.assertIsNone(mixed["decode_s_per_token"])
            self.assertIsNone(mixed["rates"]["decode_tok_s"])
            self.assertIsNone(mixed["load_s"])

    def test_public_export_is_deterministic(self):
        rid = "locked-" + "a" * 32
        profile = {
            "model": "private/model.gguf",
            "api-key": "private",
            "ctx-size": "8192",
            "threads": "1\nprivate",
            "flash-attn": "on",
            "prompt": "private",
        }
        trial = {"profile": profile, "signature": "winner", "qualified": True}
        row = {
            "run": rid,
            "tensor": {"state": "locked", "report": "private"},
            "protocol": 1,
            "status": "complete",
            "llama": {"server_sha256": "a" * 64, "winner": "winner", "trials": [trial], "assets": {profile["model"]: "b" * 64}},
        }
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, LLM_LAB_HOME=home):
            file = Path(home) / rid / "measurement.json"
            file.parent.mkdir()
            file.write_text(json.dumps(row))
            api = control.build()
            params = {"run_id": rid}
            actual = desktop.dispatch("benchmark.export", params)
            self.assertEqual(actual["options"], {"ctx-size": 8192, "flash-attn": "on"})
            self.assertNotIn("private", json.dumps(actual))
            self.assertEqual(actual["assets"], {"model": "b" * 64})
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(api.cli(["call", "benchmark.export", json.dumps(params)], []), 0)
            self.assertEqual(json.loads(out.getvalue()), actual)
            self.assertEqual(api.call("benchmark.export", params, remote=True), actual)
            trial["qualified"] = False
            file.write_text(json.dumps(row))
            with self.assertRaises(ValueError):
                lab.portable_config(rid)
            with self.assertRaises(ValueError):
                lab.portable_config("../")

    def test_no_substitution_after_failed_selection(self):
        with (
            patch.dict(os.environ, {"APP_CONTROL_SHARED_PYTHON": "wrong"}, clear=True),
            patch.object(torch_env, "APPROVED", None),
            self.assertRaises(ValueError),
        ):
            torch_env.selected()

    def test_partial_service_record_is_unknown(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, LLM_LAB_HOME=home),
            patch.object(lab, "load", return_value={}),
            patch.object(lab.psutil, "Process") as process,
        ):
            file = Path(home) / "last-service.json"
            file.write_text(json.dumps({"pid": 1, "run_id": "synthetic"}))
            self.assertEqual(lab.service_status(), {"state": "unknown"})
            process.assert_not_called()

    def test_invalid_clock_is_rejected_before_benchmark(self):
        data = {"gpus": [{"index": 0}], "tensor": {"state": "unknown", "boot": 1, "time": float("nan")}}
        with (
            patch.object(lab.gs, "scan", return_value=data),
            patch.object(lab, "gpu_math") as gpu,
            self.assertRaisesRegex(ValueError, "timing"),
        ):
            lab.run(gemm=True)
        gpu.assert_not_called()
