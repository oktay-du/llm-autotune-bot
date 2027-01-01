from unittest import TestCase
from unittest.mock import Mock, patch

from llm_autotune_bot import core, overview, runtime


class ScreeningTests(TestCase):
    def test_screen_respects_runtime_and_limits(self):
        base = {"ctx-size": "4096", "batch-size": "256", "moe-cache-mib": "2048", "moe-cache-fit": "true"}
        flags = {"ctx-size", "ubatch-size", "moe-cache-mib"}
        rows = core.screening_profiles([{"profile": base, "label": "baseline"}], flags, {"context": 8192}, [8192, 32768])
        self.assertEqual(len(rows), len({r["fingerprint"] for r in rows}))
        self.assertEqual(rows[0]["profile"], base)
        self.assertEqual(rows[1]["profile"]["ctx-size"], "8192")
        self.assertTrue(any(r["profile"].get("moe-cache-mib") == "1920" for r in rows))
        for row in rows:
            profile = row["profile"]
            self.assertLessEqual(int(profile.get("ubatch-size", 0)), 256)
            self.assertNotIn("cache-type-k", profile)
            if profile.get("moe-cache-mib") != "2048":
                self.assertNotIn("moe-cache-fit", profile)

    def test_durations_and_token_cost(self):
        def sample(ms):
            return {"speed": [dict(prompt_tokens=64, output_tokens=16, decode_ms=ms, seconds_per_token=ms / 16000)]}

        pairs = overview.paired(sample(160), sample(80))
        self.assertEqual(sorted(t[2:] for t in pairs), [(10, 5, -1), (160, 80, -1)])

    def test_runtime_timing(self):
        data = {
            "timings": dict(prompt_n=64, predicted_n=16, prompt_per_second=320, predicted_per_second=20, prompt_ms=200, predicted_ms=800)
        }
        with (
            patch.object(runtime, "encode", side_effect=[[22], [24], list(range(90))]),
            patch.object(runtime, "api_stream", return_value=(data, 0.25)),
        ):
            sample = runtime.text_probe(1010, 64, 16, 1, Mock())[0]
        self.assertEqual((sample["prefill_ms"], sample["decode_ms"], sample["ttft_s"]), (200, 800, 0.25))
