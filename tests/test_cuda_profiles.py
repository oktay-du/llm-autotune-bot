import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from llm_autotune_bot import control, cuda_worker, torch_env


class CudaProfiles(unittest.TestCase):
    def test_scan_is_static(self):
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "Scripts/python.exe"
            exe.parent.mkdir()
            exe.touch()
            (Path(temp) / "Lib/site-packages/torch-2.9.1+cu128.dist-info").mkdir(parents=True)
            with patch.object(torch_env, "candidates", return_value=[exe, exe]), patch("subprocess.Popen") as start:
                rows = torch_env.discover()
                self.assertEqual([r["torch"] for r in rows], ["2.9.1+cu128"])
                start.assert_not_called()

    def test_wrong_devices(self):
        fake = SimpleNamespace(version=SimpleNamespace(cuda=None))
        with patch.dict(sys.modules, torch=fake):
            with self.assertRaisesRegex(RuntimeError, "CPU-only"):
                cuda_worker.test(0, "GPU-1", False)
            fake.version.cuda = "12.8"
            fake.cuda = SimpleNamespace(is_available=lambda: False)
            with self.assertRaisesRegex(RuntimeError, "driver"):
                cuda_worker.test(0, "GPU-1", False)
            fake.cuda = SimpleNamespace(is_available=lambda: True, get_device_properties=lambda dev: SimpleNamespace(uuid="other"))
            fake.device = lambda *args: 0
            with self.assertRaisesRegex(RuntimeError, "UUID"):
                cuda_worker.test(0, "GPU-1", False)

    def test_policy(self):
        api = control.build()
        with patch.dict(os.environ, LLM_ALLOW="", APP_CONTROL_GPU_POLICY="managed"), patch("subprocess.Popen") as child:
            for action in ("env.probe", "env.install"):
                with self.assertRaises(ValueError):
                    api.call(action, {}, False)
                with self.assertRaises(ValueError):
                    api.call(action, {"confirm": True}, True)
            with self.assertRaisesRegex(RuntimeError, "reservation"):
                torch_env.run(Path(sys.executable), {"index": 0, "uuid": "fixture"})
            child.assert_not_called()

    def test_no_implicit_switch(self):
        with patch.object(torch_env, "APPROVED", None), patch.object(torch_env, "run", side_effect=RuntimeError("CPU")):
            with self.assertRaisesRegex(RuntimeError, "CPU"):
                torch_env.activate(sys.executable, {"index": 0})
            self.assertIsNone(torch_env.APPROVED)

    def test_profile_root_contract(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, APP_CONTROL_ENV_HOME=d, APP_CONTROL_TORCH_PYTHON="managed"):
            path = torch_env.profile_exe()
            path.parent.mkdir(parents=True)
            path.touch()
            self.assertEqual(torch_env.selected(), path)
            profile = control.build().v1.capabilities()["runtimeProfiles"][0]
            self.assertFalse(profile["installed"])
            (path.parent.parent / "profile.lock").touch()
            self.assertTrue(control.build().v1.capabilities()["runtimeProfiles"][0]["installed"])

    def test_managed_inventory_and_mismatch(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, APP_CONTROL_ENV_HOME=d):
            exe = torch_env.profile_exe()
            lock = exe.parent.parent / "profile.lock"
            lock.parent.mkdir(parents=True)
            lock.write_text(torch_env.LOCK, encoding="ascii")
            packages = torch_env.expected_packages(exe)
            self.assertEqual(packages["torch"], "2.17.0.dev20261228+cu135")
            self.assertEqual(packages["torchvision"], "0.30.0.dev20261228+cu135")
            self.assertEqual(packages["torchaudio"], "2.11.0.dev20261228+cu135")
            lock.write_text("modified")
            with self.assertRaises(ValueError):
                torch_env.expected_packages(exe)

    def test_shared_mismatch_aborts_before_worker(self):
        exe = Path(sys.executable)
        row = {"interpreter": str(exe), "packages": {"nonexistent-fixture": "1"}}
        with patch.object(torch_env, "inventory_entries", return_value=[row]), patch.object(torch_env.runtime, "preflight"):
            with self.assertRaisesRegex(RuntimeError, "inventory mismatch"):
                torch_env.run(exe, {"uuid": "test", "index": 0})
