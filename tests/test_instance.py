import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_autotune_bot import app_control_v1 as runtime


class InstanceTests(unittest.TestCase):
    def test_exact_profile_and_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp).resolve()

            def metadata(name, version):
                folder = site / f"{name}-{version}.dist-info"
                folder.mkdir()
                (folder / "METADATA").write_text(f"Name: {name}\nVersion: {version}\n", encoding="utf-8")
                # Refresh the metadata cache even on coarse timestamp filesystems.
                stamp = int(site.stat().st_mtime) + len(list(site.iterdir())) * 2
                os.utime(site, (stamp, stamp))
                return folder

            (site / "torch").mkdir()
            (site / "torch/__init__.py").write_text("raise AssertionError()", encoding="utf-8")
            self.assertEqual(runtime.ai_profile(site), "torch-version")
            torch = metadata("torch", "2.17.0.dev20261228+cu135")
            self.assertEqual(runtime.ai_profile(site), "eligible")
            metadata("unsloth", "2024.8")
            self.assertEqual(runtime.ai_profile(site), "mixed-profile")
            (torch / "METADATA").write_text("Name: torch\nVersion: 2.14.1+cu132\n")
            metadata("unsloth_zoo", "2026.12.14")
            self.assertEqual(runtime.ai_profile(site), "training-profile")
            metadata("unsloth", "2026.12.17")
            self.assertEqual(runtime.ai_profile(site), "invalid-metadata")

    def test_pin_cannot_follow_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            expected = root / "approved"
            duplicate = root / "duplicate"
            for folder in (expected, duplicate):
                (folder / "Scripts").mkdir(parents=True)
                (folder / "Scripts/python.exe").write_bytes(b"identical")
            self.assertEqual(runtime.pinned_root(str(expected / "Scripts/python.exe"), str(expected)), expected)
            for pin in (None, "relative", str(duplicate)):
                with self.assertRaises(ValueError):
                    runtime.pinned_root(str(expected / "Scripts/python.exe"), pin)

    def test_private_fields_are_opt_in(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(runtime.local_instance()["matchesSelectedAI"])
            self.assertIn("prefix", runtime.local_instance())
            self.assertTrue(set(runtime.runtime_status()).isdisjoint({"executable", "baseExecutable", "prefix", "basePrefix"}))

    def test_worker_checks_pin_again_and_skips_site_initialization(self):
        import sys

        from llm_autotune_bot import torch_env

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            exe = root / "Scripts/python.exe"
            site = root / "Lib/site-packages"
            (site / "torch").mkdir(parents=True)
            (site / "torch/__init__.py").write_bytes(b"raise AssertionError()")
            meta = site / "torch-2.17.0.dev20261228+cu135.dist-info"
            meta.mkdir()
            (meta / "METADATA").write_text("Name: torch\nVersion: 2.17.0.dev20261228+cu135\n")
            with (
                patch.object(sys, "executable", str(exe)),
                patch.object(sys, "prefix", str(root)),
                patch.dict(
                    os.environ,
                    {
                        "APP_CONTROL_SHARED_PYTHON": str(exe),
                        "APP_CONTROL_AI_ROOT": str(root),
                        "PYTHONPATH": "injected",
                        "__PYVENV_LAUNCHER__": "unexpected",
                    },
                ),
                patch.object(torch_env.runtime, "preflight"),
                patch.object(torch_env, "expected_packages", return_value=None),
                patch.object(torch_env.subprocess, "Popen") as start,
            ):
                proc = start.return_value.__enter__.return_value
                proc.communicate.return_value = (b'{"result":{"fixture":true}}', b"")
                proc.returncode = 0
                gpu = {"index": 0, "uuid": "fixture"}
                self.assertEqual(torch_env.run(exe, gpu), {"fixture": True})
                cmd = start.call_args.args[0]
                self.assertEqual(cmd[6:8], ["-S", "-c"])
                self.assertEqual(cmd[9], str(root))
                self.assertTrue(cmd[10].endswith("cuda_worker.py"))
                self.assertNotIn("PYTHONPATH", start.call_args.kwargs["env"])
                self.assertNotIn("__PYVENV_LAUNCHER__", start.call_args.kwargs["env"])
                start.reset_mock()
                os.environ["APP_CONTROL_AI_ROOT"] = str(root / "other")
                with self.assertRaises(ValueError):
                    torch_env.run(exe, gpu)
                start.assert_not_called()
