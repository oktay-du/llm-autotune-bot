import io
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from rich.console import Console

from llm_autotune_bot import cli, core, overview, profile_report, runtime


def result(label, speed, quality=None, vram_free=1000):
    return {
        "label": label,
        "status": "success",
        "profile": {"ctx-size": "8192"},
        "fingerprint": label,
        "speed": speed,
        "quality": quality or [],
        "telemetry": {
            "min_vram_free_MiB": vram_free,
            "min_ram_GiB": 8,
            "page_growth_GiB": 0,
            "peak_vram_MiB": 1000,
        },
    }


def point(prompt, decode):
    return {
        "prompt_tokens": prompt,
        "output_tokens": 128,
        "cached": 0,
        "decode_tok_s": decode,
        "prefill_tok_s": decode * 10,
    }


class AuditTests(TestCase):
    def test_missing_battery_sensor_during_monitoring(self):
        with patch.object(runtime.psutil, "sensors_battery", side_effect=FileNotFoundError):
            monitor = runtime.Monitor(None, minimum_ram=0)
            self.assertEqual(monitor.battery_start, {"ac": None, "percent": None})
            monitor.on_telemetry = lambda row: monitor.stop.set()
            monitor.sample()
            self.assertIsNone(monitor.failure)
            self.assertIsNone(monitor.rows[0]["ac"])

    def test_empty_windows_battery_details_keep_ac_guard(self):
        sensor = Mock(power_plugged=False, percent=42)
        with (
            patch.object(runtime.psutil, "sensors_battery", return_value=sensor),
            patch.object(runtime.os, "name", "nt"),
            patch.object(runtime.subprocess, "check_output") as query,
        ):
            for raw in ("[]", "null", "[null]"):
                query.return_value = raw
                self.assertEqual(runtime.battery(), {"ac": False, "percent": 42})
            with self.assertRaisesRegex(RuntimeError, "AC power disconnected"):
                with runtime.Monitor(None):
                    self.fail("A battery-only run must be refused")

    def test_monitor_exception_terminates_child(self):
        monitor = runtime.Monitor(None)
        monitor.child = Mock()
        monitor.child.poll.return_value = None
        with patch.object(runtime.psutil, "virtual_memory", side_effect=RuntimeError("boom")):
            monitor.sample()
        self.assertEqual(monitor.failure, "boom")
        monitor.child.terminate.assert_called_once()

    def test_rank_requires_complete_workloads_and_vision_evidence(self):
        baseline = result(
            "baseline",
            [point(512, 100), point(2048, 40)],
            [{"task": "text", "correct": True}],
        )
        small_only = result("small-only", [point(512, 100)], [{"task": "text", "correct": True}])
        vision = result(
            "vision",
            [point(512, 50), point(2048, 50)],
            [
                {"task": "text", "correct": True},
                {"task": "vision", "correct": False},
            ],
        )
        recommendations = runtime.rank([baseline, small_only, vision], "model", "unknown")
        by_purpose = {row["purpose"]: row for row in recommendations}
        self.assertNotEqual(by_purpose["text"]["id"], "small-only")
        self.assertEqual(by_purpose["vision"]["id"], "vision")

    def test_unknown_vram_is_not_verified_live(self):
        row = result("baseline", [point(512, 50)], vram_free=None)
        recommendations = runtime.rank([row], "model", "unknown")
        self.assertTrue(all(r["status"] != "verified-live" for r in recommendations))

    def test_args_for_alias_conflicts_and_boolean_values(self):
        supported = {"flash-attn": True, "mmap": True, "no-mmap": True, "ctx-size": True}
        self.assertEqual(
            runtime.args_for("server", 1, {"flash-attn": "true", "ctx-size": "8192"}, supported)[-4:],
            ["--flash-attn", "true", "--ctx-size", "8192"],
        )
        self.assertIn("--no-mmap", runtime.args_for("server", 1, {"mmap": "false"}, supported))
        with self.assertRaises(ValueError):
            runtime.args_for(
                "server",
                1,
                {"spec-draft-model": "a.gguf", "model-draft": "b.gguf"},
                {"model-draft": True},
            )

    def test_text_probe_rejects_zero_rate_and_repeats(self):
        with self.assertRaises(ValueError):
            runtime.text_probe(1, 512, 128, 0, Mock())
        data = {
            "timings": {
                "prompt_n": 512,
                "predicted_n": 128,
                "cache_n": 0,
                "predicted_per_second": 0,
                "prompt_per_second": 100,
                "prompt_ms": 1,
                "predicted_ms": 1,
            }
        }
        with (
            patch.object(runtime, "encode", side_effect=[[1], [2], list(range(510))]),
            patch.object(runtime, "api_stream", return_value=(data, 0.1)),
            self.assertRaises(RuntimeError),
        ):
            runtime.text_probe(1, 512, 128, 1, Mock())

    def test_candidate_generation_avoids_contradictions(self):
        base = {
            "model": "model.gguf",
            "device": "CUDA0",
            "batch-size": "512",
            "ubatch-size": "512",
            "no-mmap": "true",
        }
        supported = {key: {"help": ""} for key in ("batch-size", "ubatch-size", "load-mode", "no-mmap", "model-url")}
        rows = core.candidate_profiles(base, supported, {"context": 8192}, limit=None)
        for row in rows:
            profile = row["profile"]
            self.assertLessEqual(int(profile.get("ubatch-size", 0)), int(profile["batch-size"]))
            self.assertFalse(profile.get("load-mode") == "mmap" and profile.get("no-mmap") == "true")
        with self.assertRaises(ValueError):
            core.candidate_profiles(
                base,
                supported,
                {"context": 8192},
                variations=[("model-url", ["https://example.invalid/model.gguf"])],
            )

    def test_ini_injection_is_rejected(self):
        text = core.profile_text("model\n[evil]", {"model": "x.gguf"}, "desc")
        self.assertNotIn("\n[evil]", text)
        with self.assertRaises(ValueError):
            core.profile_text("model", {"model": "x.gguf\n[evil]\nhost = 0.0.0.0"}, "desc")

    def test_catalog_missing_is_an_error(self):
        with self.assertRaises(ValueError):
            cli.read_catalog("definitely-missing-catalog.json")

    def test_csv_formula_cells_are_escaped(self):
        self.assertEqual(cli.csv_safe("=1+1"), "'=1+1")
        self.assertEqual(cli.csv_safe("normal"), "normal")

    def test_compare_rejects_quality_change(self):
        base = result("same", [point(512, 50)], [{"task": "text", "correct": True}])
        candidate = result("same", [point(512, 60)], [{"task": "text", "correct": False}])
        for row in (base, candidate):
            row.update(profile={"ctx-size": "8192"}, role="text", warmups=0, load_s=1)
        with tempfile.TemporaryDirectory() as directory:
            left = Path(directory) / "a.json"
            right = Path(directory) / "b.json"
            left.write_text(json.dumps([base]), encoding="utf8")
            right.write_text(json.dumps([candidate]), encoding="utf8")
            with self.assertRaises(ValueError):
                overview.compare_files(Console(file=io.StringIO()), left, right)

    def test_streaming_ttft_and_allowlist(self):
        lines = [
            b'data: {"content":"A","stop":false}\n',
            b'data: {"content":"B","stop":true,"timings":{"prompt_n":1}}\n',
        ]
        response = Mock()
        response.__enter__ = Mock(return_value=iter(lines))
        response.__exit__ = Mock(return_value=False)
        with patch.object(runtime.OPENER, "open", return_value=response):
            final, ttft = runtime.api_stream(1, "/completion", {})
        self.assertTrue(final["stop"])
        self.assertGreaterEqual(ttft, 0)
        with self.assertRaises(ValueError):
            runtime.args_for("server", 1, {"unknown-new-option": "x"}, {"unknown-new-option": True})

    def test_quality_error_is_partial(self):
        with patch.object(runtime, "chat", side_effect=RuntimeError("down")):
            tests = runtime.quality(1)
        self.assertEqual(len(tests), 4)
        self.assertTrue(all(row["correct"] is None for row in tests))

    def test_export_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "all-profiles.ini"
            target.write_text("old", encoding="utf8")
            profile_report.export_report(target, [])
            self.assertEqual((Path(directory) / "all-profiles.ini.bak").read_text(), "old")

    def test_quick_test_uses_session_inventory(self):
        args = Mock(model_dir=None, needle=0, max_candidates=3, output=".", plan_only=True)
        inventory = [dict(role="text", path="/models/small.gguf", size_bytes=1, context=8192)]
        with (
            patch.object(cli, "discover", side_effect=AssertionError("must reuse inventory")),
            patch.object(cli, "options", return_value=({"ctx-size": True}, "")),
            patch.object(cli, "seed_profile", return_value={"model": "/models/small.gguf"}),
            patch.object(cli, "candidate_profiles", return_value=[{"label": "baseline", "profile": {}}]),
            patch.object(cli, "create_plan", return_value={}),
            patch.object(cli, "settings", return_value={}),
            patch.object(cli, "atomic_json"),
        ):
            self.assertIsNone(cli.quick_test(args, "server", {"state": "unknown"}, {}, inventory=inventory, roots=[Path("/models")]))

    def test_health_503_is_loading_not_fatal(self):
        source = Path(runtime.__file__).read_text(encoding="utf8")
        self.assertIn('if "HTTP 503" not in str(error)', source)

    def test_replay_plan_only_validates_options(self):
        source = Path(cli.__file__).read_text(encoding="utf8")
        self.assertIn('args_for(exe, 0, candidate["profile"], supported)', source)

    def test_collect_separates_gpu_and_runtime(self):
        catalog = {
            "models": [
                {
                    "model": "model",
                    "profile": {"model": "model.gguf", "device": "CUDA0"},
                    "baseline": {"completed": True},
                }
            ]
        }
        rows = profile_report.collect(catalog, [])
        self.assertEqual(len(rows), 1)
