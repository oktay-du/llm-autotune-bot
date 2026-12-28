"""Offline regression cases for the desktop and command adapters."""

import hashlib
import io
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from llm_autotune_bot import cli_suite, control, desktop_session, evaluations, lab, online, suite


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)

    def test_json_is_an_object_and_true(self):
        for text in ['{"ok":false}', '{"ok":', "ok", '[["ok",true]]', '{"ok":false,"ok":true}', '{"ok":true}']:
            result = suite.score_quality_answer(dict(id="json-1", category="json"), text)
            self.assertEqual(result["passed"], text == '{"ok":true}', text)

    def test_prefix_and_cache_confirmation(self):
        with (
            patch.object(evaluations.runtime, "encode", return_value=list(range(50))),
            patch.object(
                evaluations.runtime, "api", return_value={"completion_probabilities": [{"top_logprobs": [{"id": 3, "logprob": -0.1}]}]}
            ) as server,
        ):
            evaluations.position_rows(9071, Mock(), 3)
            self.assertEqual([len(c.args[2]["prompt"]) for c in server.call_args_list], [32, 33, 34])
        self.assertTrue(evaluations.confirmed_pair("K (f16) V (q8_0)", "f16", "q8_0"))
        self.assertFalse(evaluations.confirmed_pair("K (f16) V (f16)", "f16", "q8_0"))

    def test_every_fixture_gets_a_record(self):
        with (
            patch.object(evaluations.runtime, "encode", return_value=[3]),
            patch.object(evaluations.runtime, "chat", return_value=("example", {"predicted_n": 1})) as chat,
        ):
            rows = evaluations.execute_fixtures(9090, 1000000, Mock(), self.home)
            self.assertEqual(22, chat.call_count)
            self.assertEqual(rows, json.loads((self.home / "requests.json").read_text()))
            self.assertEqual(len({row["id"] for row in rows}), 22)
            self.assertTrue(all(r["status"] == "skipped" for r in evaluations.execute_fixtures(9090, 1, Mock(), self.home)))

    def test_security_dispatch_uses_answer(self):
        class Args:
            def __getattr__(self, k):
                return None

        args = Args()
        args.run_security = True
        args.mode = "minimal"
        args.target_port = 9080
        args.output = str(self.home)
        args.safety_dataset = self.home / "cases.json"
        args.safety_dataset.write_text('[{"prompt":"1+1"}]')
        with patch.object(cli_suite, "runtime_chat", return_value=("answer", {})), patch.object(cli_suite.runners, "run_security") as run:
            self.assertTrue(cli_suite.handle_suite_command(args, Mock(), Mock()))
            run.assert_called_once()
            self.assertEqual(run.call_args.args[1]("hello"), "answer")

    def test_resume_validated_bytes(self):
        raw = b"GGUF" + struct.pack("<IQQ", 3, 0, 0)
        sha = hashlib.sha256(raw).hexdigest()
        part = dict(filename="model.gguf", sha256=sha, size_bytes=len(raw))
        (self.home / (sha + ".part")).write_bytes(raw[:5])
        stream = io.BytesIO(raw[5:])
        stream.status = 206
        stream.headers = {"Content-Range": f"bytes 5-{len(raw) - 1}/{len(raw)}"}
        with patch.object(online, "request", return_value=stream) as read:
            online._transfer(self.home, "model/demo", "r", part)
            self.assertEqual(read.call_args.args[1], 5)
            self.assertEqual((self.home / part["filename"]).read_bytes(), raw)

    def test_pair_reuse_is_invalid(self):
        with self.assertRaises(ValueError):
            lab.series([["x", "y"], ["x", "z"]])

    def test_attached_navigation(self):
        with patch.dict(os.environ, LOCALAPPDATA=str(self.home), APP_CONTROL_NAVIGATION="desktop"):
            app = control.build()
            client = desktop_session.Navigation()
            client.poll("home", None, False)
            req = app.call("ui.navigate", dict(route="settings.update"))
            self.assertEqual(client.poll("home", None, False)["event_id"], req["event_id"])
            client.poll("settings", req["event_id"], False)
            self.assertEqual(app.call("ui.state", {})["events"][0]["status"], "applied")

    def test_cancel_at_next_step(self):
        def run(*args):
            active = evaluations.progress()
            evaluations.cancel(active["job_id"])
            args[-1]()

        with patch.dict(os.environ, LLM_LAB_HOME=str(self.home)), patch.object(evaluations, "_evaluate", side_effect=run):
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                evaluations.evaluate("quality", "model", confirm=True)
            self.assertEqual(evaluations.progress()["state"], "cancelled")

    def test_incomplete_has_no_winner(self):
        report = {"complete": False, "rows": [{"decode_tok_s": 120}]}
        self.assertIsNone(cli_suite.runners.compare_regression(report, report)["new_best_decode"])
