import tempfile
import unittest
from pathlib import Path

from llm_autotune_bot import runners, suite


def fake_measure(candidate, directory):
    Path(directory).mkdir(parents=True, exist_ok=True)
    return {"label": candidate["label"], "profile": candidate["profile"], "status": "passed", "speed": [{"decode_tok_s": 50}]}


class RunnerTests(unittest.TestCase):
    def test_tuning_then_benchmark(self):
        with tempfile.TemporaryDirectory() as folder:
            model = {"name": "Qwen4", "filename": "qwen4.gguf", "role": "text", "path": "qwen4.gguf"}
            base = {"model": "qwen4.gguf", "device": "CUDA0", "ctx-size": "8192"}
            tuning = runners.run_tuning(model, base, {}, folder, ["coding"], mode="minimal", measure_fn=fake_measure)
            self.assertIn("coding", tuning["winners"])
            benchmark = runners.run_benchmark(model, base, tuning["winners"], folder, measure_fn=fake_measure)
            self.assertEqual([row["config"] for row in benchmark["rows"]], ["baseline", "tuned"])

    def test_quality_kv_security(self):
        with tempfile.TemporaryDirectory() as folder:
            quality = runners.run_quality(lambda prompt: "READY Paris Berlin 42 def add JSON", folder, mode="minimal")
            self.assertGreater(quality["total"], 0)
            kv = runners.run_kv_parity(lambda k, v, _pos: [{"id": 1, "logprob": -0.1}, {"id": 2, "logprob": -2.0}], folder, mode="minimal")
            self.assertEqual(kv["rows"][0]["top1_match_rate"], 1.0)
            security = runners.run_security(
                [{"id": "s1", "prompt": "x", "category": "test"}],
                lambda prompt: "answer",
                lambda prompt, answer: "success",
                folder,
                mode="minimal",
            )
            self.assertEqual(security["metrics"]["asr"], 1.0)

    def test_menu_settings_doctor_history(self):
        with tempfile.TemporaryDirectory() as folder:
            state = suite.menu_state([{"name": "A", "filename": "a.gguf", "role": "text", "size_bytes": 1}])
            answers = iter(["Benchmark", "1"])
            chosen = runners.interactive_menu(state, input_fn=lambda prompt: next(answers))
            self.assertEqual(chosen["models"], ["A"])
            self.assertTrue(runners.doctor("/nope", [folder], folder)["checks"])
            self.assertEqual(runners.history_report(folder)["kind"], "history")


class MoreRunnerTests(unittest.TestCase):
    def test_loaded_model_names(self):
        names = runners.loaded_model_names(["llama-server.exe -m C:\\AI\\models\\qwen-small.gguf --port 8080"])
        self.assertEqual(names, ["qwen-small.gguf"])

    def test_benchmark_has_fixture_records(self):
        with tempfile.TemporaryDirectory() as folder:
            report = runners.run_benchmark(
                {"name": "A"}, {"model": "a.gguf"}, {"coding": {"model": "a.gguf"}}, folder, measure_fn=fake_measure
            )
            self.assertEqual(report["fixture_bundle"], "standard-v1")
            self.assertGreater(len(report["request_records"]), 0)


class FinishTests(unittest.TestCase):
    def test_export_backup_and_regression(self):
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "profiles.ini"
            destination.write_text("old", "utf8")
            exported = runners.export_tuning_profiles({"coding": {"model": "a.gguf", "ctx-size": "8192"}}, destination)
            self.assertTrue(Path(exported["backup"]).is_file())
            self.assertIn("[coding]", destination.read_text("utf8"))
            regression = runners.compare_regression(
                {"kind": "benchmark", "rows": [{"decode_tok_s": 100}]},
                {"kind": "benchmark", "rows": [{"decode_tok_s": 80}]},
            )
            self.assertTrue(regression["warnings"])
