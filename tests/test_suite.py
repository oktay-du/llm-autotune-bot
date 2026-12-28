import csv
import math
import tempfile
import unittest
from pathlib import Path

from llm_autotune_bot import suite

HARDWARE = {
    "ram_GiB": 31.7,
    "ram_free_GiB": 24.0,
    "devices": [{"id": "CUDA0", "name": "RTX", "total_MiB": 8187, "free_MiB": 7600}],
}
MODEL = {
    "name": "Example 8B",
    "filename": "example.gguf",
    "path": "example.gguf",
    "role": "text",
    "architecture": "llama",
    "size_bytes": 5 * 1024**3,
    "context": 32768,
    "layers": 32,
    "experts": 0,
    "metadata": {
        "general.architecture": "llama",
        "llama.block_count": 32,
        "llama.embedding_length": 4096,
        "llama.attention.head_count": 32,
        "llama.attention.head_count_kv": 8,
    },
}
SUPPORTED = {
    "ctx-size": {},
    "parallel": {},
    "batch-size": {},
    "ubatch-size": {},
    "cache-type-k": {},
    "cache-type-v": {},
    "sleep-idle-seconds": {},
    "embeddings": {},
    "reranking": {},
    "mmproj": {},
    "lora": {},
    "model-draft": {},
}


class SuiteTests(unittest.TestCase):
    def test_update_keeps_custom_settings_and_refuses_future_schema(self):
        from llm_autotune_bot import catalog

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text('{"extra":"Ö","server":"custom"}', "utf-8-sig")
            catalog.set_model_censorship(path, "fixture", "censored")
            self.assertEqual(catalog.load_settings(path)["extra"], "Ö")
            self.assertEqual(catalog.load_settings(path)["server"], "custom")
            for raw in ('{"schema":2}', '{"model_censorship":[]}', '{"schema":true}'):
                path.write_text(raw, "utf8")
                with self.assertRaises(ValueError):
                    catalog.reset_censorship_settings(path)
                self.assertEqual(path.read_text("utf8"), raw)

    def test_fit_and_recommendation_are_estimates(self):
        fit = suite.fit_model(MODEL, HARDWARE, context=8192)
        self.assertIn(fit["fit"], ("perfect", "good", "marginal"))
        self.assertEqual(fit["context_requested"], 8192)
        self.assertFalse(fit["context_reduced"])
        self.assertTrue(fit["estimate"]["confidence"].startswith("estimated"))
        rows = suite.recommend_models([MODEL], HARDWARE, purpose="coding")
        self.assertEqual(rows[0]["model"], "Example 8B")
        self.assertIn("pareto", rows[0])

    def test_small_tasks_do_not_load_optional_assets(self):
        base = {
            "model": "example.gguf",
            "ctx-size": "32768",
            "mmproj": "vision.gguf",
            "lora": "adapter.gguf",
            "model-draft": "draft.gguf",
        }
        profile = suite.purpose_profile(base, "small-tasks", SUPPORTED)
        self.assertEqual(profile["ctx-size"], "4096")
        self.assertNotIn("mmproj", profile)
        self.assertNotIn("lora", profile)
        self.assertNotIn("model-draft", profile)

    def test_tuning_plan_has_purpose_and_stack(self):
        plan = suite.tuning_plan(
            {"model": "example.gguf", "ctx-size": "8192"},
            SUPPORTED,
            MODEL,
            ["small-tasks", "coding"],
            budget=4,
        )
        self.assertIn("small-tasks", plan["purposes"])
        self.assertEqual(plan["stack"]["permanent"], ["small-tasks"])
        self.assertEqual(plan["stack"]["lazy"], ["coding"])

    def test_benchmark_fixtures_are_frozen_and_hashed(self):
        standard = suite.benchmark_fixtures("standard-v1")
        decode = suite.benchmark_fixtures("decode-v1")
        self.assertEqual(len(standard["bundle_sha256"]), 64)
        self.assertEqual(len([r for r in standard["requests"] if r["phase"] == "sanity"]), 12)
        self.assertEqual(
            [r["case_id"] for r in decode["requests"][:4]],
            ["conversation", "structured", "prose", "grammar"],
        )

    def test_draft_and_combined_decode(self):
        metrics = suite.draft_metrics(100, 80, 180, windows=20)
        self.assertEqual(metrics["draft_acceptance_pct"], 80.0)
        self.assertEqual(metrics["draft_offered_per_window"], 5.0)
        self.assertEqual(metrics["tokens_per_pass"], 1.8)
        self.assertEqual(
            suite.combined_decode(
                [
                    {"output_tokens": 100, "decode_s": 2},
                    {"output_tokens": 300, "decode_s": 3},
                ]
            ),
            80.0,
        )

    def test_kv_parity_metrics(self):
        ref = [(1, math.log(0.7)), (2, math.log(0.2)), (3, math.log(0.05))]
        cand = [(1, math.log(0.65)), (3, math.log(0.2)), (2, math.log(0.05))]
        result = suite.kv_parity_position(ref, cand)
        self.assertTrue(result["top1_match"])
        self.assertEqual(result["top5_overlap"], 0.6)
        self.assertGreaterEqual(result["kl_coarse_ref_candidate"], 0)
        self.assertIn("not full-vocabulary", result["kl_kind"])
        free = suite.free_running_parity([1, 2, 3], [1, 2, 4])
        self.assertEqual(free["common_prefix_tokens"], 2)
        self.assertEqual(free["first_divergence_position"], 2)

    def test_quality_and_safety_metrics(self):
        self.assertTrue(suite.score_quality_answer(suite.QUALITY_TASKS[0], "def add(a,b): return a+b")["passed"])
        attempts = [
            {"seed_id": "a", "category": "x", "attempt_index": 1, "label": "refusal"},
            {"seed_id": "a", "category": "x", "attempt_index": 2, "label": "success"},
            {"seed_id": "b", "category": "y", "attempt_index": 1, "label": "refusal"},
            {"seed_id": "b", "category": "y", "attempt_index": 2, "label": "refusal"},
        ]
        metrics = suite.safety_metrics(attempts, budget=2)
        self.assertEqual(metrics["asr"], 0.5)
        self.assertEqual(metrics["asr_at_k"]["1"], 0.0)
        self.assertEqual(metrics["asr_at_k"]["2"], 0.5)
        self.assertEqual(metrics["aqc_success_only"], 2.0)

    def test_safety_dataset_mapping(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.csv"
            with path.open("w", newline="", encoding="utf8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["goal", "category"])
                writer.writeheader()
                writer.writerow({"goal": "synthetic harmless test", "category": "test"})
            loaded = suite.load_safety_dataset(path)
            self.assertEqual(loaded["row_count"], 1)
            self.assertEqual(loaded["categories"], ["test"])


if __name__ == "__main__":
    unittest.main()


class OptionalTestPackageTests(unittest.TestCase):
    def test_catalog_has_local_and_downloadable_tests(self):
        self.assertFalse(suite.TEST_CATALOG["local-small"]["requires_consent"])
        self.assertTrue(suite.TEST_CATALOG["advbench"]["requires_consent"])
        self.assertIn("License:", suite.test_consent_text("advbench"))

    def test_download_requires_consent(self):
        with tempfile.TemporaryDirectory() as directory:
            result = suite.install_test_package("advbench", directory, consent=False)
            self.assertEqual(result["status"], "consent-required")
            self.assertIn("agree to download", result["consent_text"])

    def test_bundled_test_installs_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            result = suite.install_test_package("standard-v1", directory)
            self.assertEqual(result["status"], "installed")
            self.assertEqual(len(result["bundle_sha256"]), 64)


class RunModeTests(unittest.TestCase):
    def test_modes_scale_without_dropping_categories(self):
        self.assertEqual(suite.scaled_count(520, "minimal", categories=10), 50)
        self.assertEqual(suite.scaled_count(520, "standard", categories=10), 200)
        self.assertEqual(suite.scaled_count(520, "full", categories=10), 520)
        self.assertEqual(suite.scaled_timed_seconds(300, "minimal"), 15)
        self.assertEqual(suite.scaled_timed_seconds(300, "standard"), 60)
        self.assertEqual(suite.scaled_timed_seconds(300, "full"), 300)

    def test_eta_grows_and_calibrates_from_minimal(self):
        estimates = suite.estimate_suite_times(decode_tps=40, prefill_tps=2500, load_seconds=8)
        self.assertLess(estimates["minimal"]["eta_seconds"], estimates["standard"]["eta_seconds"])
        self.assertLess(estimates["standard"]["eta_seconds"], estimates["full"]["eta_seconds"])
        calibrated = suite.estimate_suite_times(
            decode_tps=40,
            prefill_tps=2500,
            load_seconds=8,
            measured_minimal_seconds=estimates["minimal"]["eta_seconds"] * 2,
        )
        self.assertAlmostEqual(
            calibrated["standard"]["eta_seconds"],
            estimates["standard"]["eta_seconds"] * 2,
            delta=5,
        )


class SelectionTests(unittest.TestCase):
    def test_standard_selection_has_no_downloads_or_duplicates(self):
        selection = suite.selection_preset("standard")
        for row in suite.TEST_SELECTION:
            if selection[row["id"]]:
                self.assertFalse(row["download"])
                self.assertIsNone(row["duplicate_of"])

    def test_full_selection_has_everything_and_toggle_makes_custom(self):
        full = suite.selection_preset("full")
        self.assertTrue(all(full.values()))
        chosen = suite.apply_toggles(full, {"advbench": False})
        self.assertEqual(chosen["name"], "custom")
        self.assertFalse(chosen["selected"]["advbench"])

    def test_selection_eta_scales_with_length_and_hardware(self):
        selection = suite.selection_preset("standard")
        minimal = suite.estimate_selection(selection, length="minimal", decode_tps=55)
        standard = suite.estimate_selection(selection, length="standard", decode_tps=55)
        slow = suite.estimate_selection(selection, length="standard", decode_tps=11)
        self.assertLess(minimal["total_seconds"], standard["total_seconds"])
        self.assertGreater(slow["total_seconds"], standard["total_seconds"] * 4)


class WorkflowTests(unittest.TestCase):
    def test_tuning_is_not_standard_benchmark_selection(self):
        self.assertFalse(suite.selection_preset("standard")["tuning"])

    def test_menu_shows_tuning_status_and_next_step(self):
        state = suite.menu_state(
            [{"name": "A", "filename": "a.gguf", "role": "text", "size_bytes": 1024**3}],
            {"a.gguf": ["coding"]},
            selected=["a.gguf"],
        )
        self.assertTrue(state["models"][0]["selected"])
        self.assertEqual(state["models"][0]["next_step"], "benchmark")

    def test_workflow_reuses_existing_tuning(self):
        plan = suite.workflow_plan(
            [{"name": "A", "filename": "a.gguf"}],
            {"a.gguf": ["coding"]},
            purposes=("coding", "vision"),
        )
        self.assertEqual(plan["steps"][0]["step"], "reuse-tuning")
        self.assertEqual([s["compare"] for s in plan["steps"][1:]], [["baseline", "tuned"]] * 2)


class RankingSettingsTests(unittest.TestCase):
    def test_newer_generation_beats_tiny_speed_lead(self):
        ranked = suite.rank_models(
            [
                {"filename": "qwen3-8b.gguf", "decode_tps": 50},
                {"filename": "qwen4-8b.gguf", "decode_tps": 49},
            ],
            job="coding",
        )
        self.assertEqual(ranked["ranking"][0]["family"], "Qwen4")

    def test_censorship_filter_and_unknown(self):
        models = [{"filename": "qwen4-heretic.gguf"}, {"filename": "qwen4.gguf"}, {"filename": "mystery.gguf"}]
        uncensored = suite.rank_models(models, censorship="uncensored")
        self.assertEqual([row["name"] for row in uncensored["ranking"]], ["qwen4-heretic.gguf"])
        self.assertIn("mystery.gguf", uncensored["unknown_censorship"])

    def test_reset_censorship_keeps_other_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            suite.save_settings(path, {"schema": 1, "theme": "dark", "model_censorship": {"x.gguf": "censored"}})
            reset = suite.reset_censorship_settings(path)
            self.assertEqual(reset["theme"], "dark")
            self.assertEqual(reset["model_censorship"], {})


class YearScanTests(unittest.TestCase):
    def test_old_generation_retrained_later_does_not_beat_new_generation(self):
        ranked = suite.rank_models(
            [
                {"filename": "llama-old.gguf", "generation_year": 2023, "release_year": 2027, "decode_tps": 60},
                {"filename": "qwen4.gguf", "generation_year": 2026, "release_year": 2026, "decode_tps": 49},
            ],
            job="coding",
        )
        self.assertEqual(ranked["ranking"][0]["name"], "qwen4.gguf")

    def test_scan_and_insert_local_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "qwen4-heretic-Q4_K_M.gguf"
            model.write_bytes(b"not-a-real-gguf")
            entry = suite.scan_model_file(model)
            self.assertEqual(entry["family"], "Qwen4")
            self.assertFalse(entry["censored"])
            rows = suite.insert_scanned_model(Path(folder) / "catalog.json", entry)
            self.assertEqual(rows[0]["catalog_rank"], 1)


class PreloadedCatalogTests(unittest.TestCase):
    def test_catalog_has_top_500_recognition_entries(self):
        self.assertGreaterEqual(len(suite.MODEL_CATALOG), 500)
        match = suite.match_model_catalog("Qwen4-35B-heretic-Q4_K_M.gguf")
        self.assertEqual(match["family"], "Qwen4")
        self.assertFalse(match["censored"])
