"""Synthetic SharedSetup catalog checks. No external interpreter is launched."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from llm_autotune_bot import app_control_v1 as runtime


class SharedSetupTests(unittest.TestCase):
    def test_no_legacy_launch_for_environment_override(self):
        with (
            patch.object(runtime, "_v3_start", return_value=False),
            patch.object(runtime, "_fallback_reason", None),
            patch.object(runtime.sys, "platform", "win32"),
            patch.object(runtime.sys, "prefix", sys.base_prefix),
            patch.object(runtime.sys, "flags", SimpleNamespace(isolated=1)),
            patch.dict(os.environ, APP_CONTROL_SHARED_PYTHON="unapproved"),
            patch("subprocess.run") as probe,
            patch("subprocess.call") as launch,
        ):
            runtime.prefer_registered_python("agent", Path.cwd())
            probe.assert_not_called()
            launch.assert_not_called()
            self.assertIn("approval required", runtime._fallback_reason)

    def test_catalog_cannot_authorize_external_interpreter(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, LOCALAPPDATA=home):
            file = Path(home) / "App-Verbund/SharedSetup/inventory.json"
            file.parent.mkdir(parents=True)
            self.assertEqual(runtime.inventory_entries(), [])
            for text in ["{", "null", '{"environments":[{}]}', "[]" + " " * 1048576]:
                file.write_text(text)
                self.assertEqual(runtime.inventory_entries(), [])
            row = {"basePython": "3.14.11", "interpreter": str(Path(home) / "external/python.exe")}
            file.write_text(json.dumps({"environments": [row, dict(row, interpreter="../python.exe")]}))
            with patch("subprocess.Popen") as proc:
                self.assertEqual(runtime.current_environment(), {"candidates": 1, "state": "unverified"})
                proc.assert_not_called()

    def test_actual_interpreter_and_full_package_set(self):
        fake = SimpleNamespace(metadata={"Name": "Test_Package"}, version="1.0")
        expected = {"test-package": "1.0"}
        with patch("importlib.metadata.distributions", return_value=[fake]):
            report = runtime.verify_environment(expected)
            self.assertEqual(report["mismatches"], [])
            self.assertEqual(report["jitEnabled"], bool(getattr(sys, "_jit", None) and sys._jit.is_enabled()))
            self.assertFalse(runtime.verify_environment({"other": "1.0"})["compatible"])
            self.assertFalse(runtime.verify_environment({"test-package": "1.1"})["compatible"])
            self.assertFalse(runtime.verify_environment({})["compatible"])
            row = {"interpreter": sys.executable, "packages": expected}
            with patch.object(runtime, "inventory_entries", return_value=[row]):
                self.assertEqual(runtime.current_environment()["state"], "matching" if report["compatible"] else "mismatch")
            with patch.object(runtime, "inventory_entries", return_value=[row, row]):
                self.assertEqual(runtime.current_environment()["state"], "unverified")
        with patch("importlib.metadata.distributions", return_value=[fake, fake]), self.assertRaises(ValueError):
            runtime.verify_environment(expected)

    def test_qualified_references_are_data_only(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, LOCALAPPDATA=home), patch("subprocess.Popen") as proc:
            file = Path(home) / "App-Verbund/SharedSetup/inventory.json"
            file.parent.mkdir(parents=True)
            refs = ["one/" + "A" * 64, "two/" + "F" * 64, "../" + "A" * 64, "one/" + "A" * 64]
            file.write_text(json.dumps({"sharedSetupV1Paths": refs}))
            self.assertEqual(runtime.setup_references(), 2)
            proc.assert_not_called()

    def test_untrusted_or_inheriting_launcher_stays_untouched(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home).resolve(strict=True)
            base = folder / "python.exe"
            template = folder / "Lib/venv/scripts/nt/venvlauncher.exe"
            exe = folder / "shared/Scripts/python.exe"
            site = folder / "shared/Lib/site-packages"
            site.mkdir(parents=True)
            for path in (template, exe):
                path.parent.mkdir(parents=True)
                path.write_bytes(b"fixture")
            cfg = folder / "shared/pyvenv.cfg"
            cfg.write_text(f"home = {folder}\ninclude-system-site-packages = false\n")
            self.assertEqual(runtime.trusted_venv(str(exe), base), (exe, site))
            exe.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                runtime.trusted_venv(str(exe), base)
            exe.write_bytes(b"fixture")
            cfg.write_text(f"home = {folder}\ninclude-system-site-packages = true\n")
            with self.assertRaises(ValueError):
                runtime.trusted_venv(str(exe), base)
            self.assertIn("true", cfg.read_text())


class MachineApprovalTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "schema": 3,
            "python": "3.14.11",
            "gil": True,
            "jit": True,
            "base": {"exe": r"C:\Runtime\python.exe", "sha256": "a" * 64, "dll_sha256": "b" * 64},
            "ai": {
                "exe": r"C:\Inference\Scripts\python.exe",
                "sha256": "a" * 64,
                "cfg_sha256": "b" * 64,
                "torch": "2.17.0.dev20261228+cu135",
                "cuda": "13.5",
            },
            "training": {
                "exe": r"C:\Training\Scripts\python.exe",
                "sha256": "c" * 64,
                "cfg_sha256": "d" * 64,
                "torch": "2.14.1+cu132",
                "cuda": "13.2",
                "unsloth": "2026.12.17",
                "unsloth_zoo": "2026.12.14",
            },
        }
        previous = runtime._fallback_reason
        self.addCleanup(setattr, runtime, "_fallback_reason", previous)
        seen = patch.object(runtime, "_v3_seen", False)
        seen.start()
        self.addCleanup(seen.stop)

    def test_strict_schema(self):
        raw = json.dumps(self.doc)
        self.assertEqual(runtime._v3_document(raw), self.doc)
        for value in (
            "",
            "[]",
            "null",
            b"{}",
            " " * 32769,
            raw.replace('"schema": 3', '"schema": 3.0'),
            raw.replace('"gil": true', '"gil": 1'),
            raw.replace('"jit": true', '"jit": false'),
            raw.replace('"schema": 3', '"schema":3,"schema":3'),
            raw.replace('"ai": {', '"ai":{"torch":"wrong",'),
            raw.replace("13.2", "13.5"),
            raw.replace("3.14.11", "3.14.12"),
            raw.replace("2026.12.14", "2026.12.17"),
            raw.replace("a" * 64, "A" * 64),
            raw.replace("b" * 64, "b" * 63),
            json.dumps(dict(self.doc, roles=[])),
        ):
            with self.subTest(length=len(value)), self.assertRaises(ValueError):
                runtime._v3_document(value)

    def test_nonlocal_and_ambiguous_names(self):
        for value in (
            r"\\server\share\Scripts\python.exe",
            r"\\?\C:\ai\Scripts\python.exe",
            r"C:ai\Scripts\python.exe",
            r"C:\x\..\Scripts\python.exe",
            r"C:\x.\Scripts\python.exe",
            r"C:\aux\Scripts\python.exe",
            r"C:\Training\Scripts\python.exe",
            r"C:\x:ads\Scripts\python.exe",
            r"C:\x\python.exe",
            r"C:\x\Scripts\other.exe",
            "C:/ai/Scripts/python.exe",
            None,
            False,
        ):
            self.doc["ai"]["exe"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                runtime._v3_document(json.dumps(self.doc))

    def test_registry64_type_and_denial(self):
        from unittest.mock import MagicMock

        key = MagicMock()
        reg = SimpleNamespace(
            KEY_READ=0x20019,
            KEY_WOW64_64KEY=256,
            HKEY_LOCAL_MACHINE=object(),
            REG_SZ=1,
            OpenKey=MagicMock(return_value=key),
            QueryValueEx=MagicMock(return_value=(json.dumps(self.doc), 1)),
        )
        with patch.dict(sys.modules, winreg=reg), patch.object(sys, "platform", "win32"):
            self.assertEqual(runtime._v3_registry(), self.doc)
            reg.OpenKey.assert_called_once_with(reg.HKEY_LOCAL_MACHINE, r"SOFTWARE\App-Verbund\SharedSetup\v3", 0, 0x20119)
            reg.QueryValueEx.assert_called_once_with(key, "PythonApproval")
            reg.OpenKey.side_effect = FileNotFoundError()
            self.assertEqual(runtime._v3_binding(), ("missing", None))
            reg.OpenKey.side_effect = None
            reg.QueryValueEx.return_value = (json.dumps(self.doc), 2)
            self.assertEqual(runtime._v3_binding(), ("invalid", None))
            for problem in (FileNotFoundError(), PermissionError("private-path")):
                reg.QueryValueEx.side_effect = problem
                self.assertEqual(runtime._v3_binding(), ("invalid", None))
            reg.OpenKey.side_effect = PermissionError("private-path")
            with patch("subprocess.Popen") as proc:
                self.assertTrue(runtime._v3_start("agent", Path.cwd()))
                proc.assert_not_called()
            self.assertNotIn("private-path", json.dumps(runtime.shared_setup_v3()))

    def test_roles_no_execution_or_disclosure(self):
        with (
            patch.object(runtime, "_v3_binding", return_value=("approved", Path("private-path"))),
            patch.object(runtime, "_v3_current", return_value=False),
            patch("subprocess.Popen") as proc,
        ):
            self.assertEqual(
                runtime.shared_setup_v3(), {"schema": 3, "appId": "llm", "roles": ["base", "ai"], "approval": "approved", "verified": False}
            )
            proc.assert_not_called()
        with patch.object(runtime, "_v3_file") as read, self.assertRaises(ValueError):
            runtime._v3_check(self.doc, "training")
        read.assert_not_called()

    def test_approval_disappears_or_changes_during_probe(self):
        with (
            patch.object(sys, "platform", "win32"),
            patch.object(runtime, "_v3_registry", side_effect=[self.doc, None]),
            patch.object(runtime, "_v3_check", return_value=Path("binary")),
        ):
            self.assertEqual(runtime._v3_binding()[0], "approved")
            self.assertEqual(runtime._v3_binding(), ("invalid", None))
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "python.exe"
            binary.write_bytes(b"fixture")
            good = ("approved", binary)
            with (
                patch.dict(os.environ, APP_CONTROL_SHARED_PYTHON=""),
                patch.object(runtime, "_v3_binding", side_effect=[good, good, ("invalid", None)]),
                patch("subprocess.run", return_value=SimpleNamespace(returncode=0)) as probe,
                patch("subprocess.call") as start,
            ):
                self.assertTrue(runtime._v3_start("agent", Path(tmp)))
                self.assertIn("-S", probe.call_args.args[0])
                self.assertEqual(probe.call_args.kwargs["env"]["PYTHON_JIT"], "1")
                start.assert_not_called()

    def test_file_identity_hash_and_size(self):
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp).resolve() / "python.exe"
            p.write_bytes(b"synthetic")
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            runtime._v3_digest(p, h, 9)
            with self.assertRaises(ValueError):
                runtime._v3_digest(p, h, 8)
            p.write_bytes(b"Synthetic")
            with self.assertRaises(ValueError):
                runtime._v3_digest(p, h, 9)
            if os.name != "nt":
                alias = p.with_name("alias")
                alias.symlink_to(p)
                with self.assertRaises(ValueError):
                    runtime._v3_digest(alias, h, 9)

    def test_training_is_only_an_exact_metadata_match(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime, "env_root", return_value=Path(tmp)):
            root = Path(tmp) / "unsloth-torch-2.14.1-cu132-cp314-win64-v1"
            (root / "Scripts").mkdir(parents=True)
            (root / "Scripts/python.exe").touch()
            (root / "pyvenv.cfg").touch()
            rows = [
                SimpleNamespace(metadata={"Name": k}, version=v)
                for k, v in (("torch", "2.14.1+cu132"), ("unsloth", "2026.12.17"), ("unsloth-zoo", "2026.12.14"))
            ]
            with patch("importlib.metadata.distributions", return_value=rows):
                self.assertTrue(runtime.shared_profiles()[1]["installed"])
                rows[1].version = "2024.8"
                self.assertFalse(runtime.shared_profiles()[1]["installed"])
                rows[2].version = "secret/local/path"
                report = runtime.shared_profiles()[1]
                self.assertNotIn("secret", json.dumps(report))
                self.assertFalse(report["installed"])


class ApprovedWorkerTests(unittest.TestCase):
    def test_worker_must_not_probe_an_unapproved_file(self):
        from llm_autotune_bot import torch_env

        with (
            patch.object(runtime, "_v3_binding", return_value=("invalid", None)),
            patch.object(torch_env.runtime, "preflight") as preflight,
            patch("subprocess.Popen") as child,
        ):
            with self.assertRaises(ValueError):
                torch_env.run(Path("private/python.exe"), {})
            with self.assertRaises(ValueError):
                torch_env.selected()
            self.assertEqual(torch_env.discover(), [])
            preflight.assert_not_called()
            child.assert_not_called()

    def test_revocation_between_preflight_and_start(self):
        from llm_autotune_bot import torch_env

        exe = Path("private/Scripts/python.exe")
        with (
            patch.object(runtime, "_v3_binding", side_effect=[("approved", exe), ("invalid", None)]),
            patch.object(torch_env.runtime, "preflight"),
            patch("subprocess.Popen") as child,
        ):
            with self.assertRaises(ValueError):
                torch_env.run(exe, {"index": 0, "uuid": "synthetic"})
            child.assert_not_called()

    def test_public_ref_and_isolated_worker(self):
        from llm_autotune_bot import torch_env

        exe = Path("private/Scripts/python.exe")
        with (
            patch.object(runtime, "_v3_binding", return_value=("approved", exe)),
            patch.object(torch_env.runtime, "preflight"),
            patch.object(torch_env, "inventory_entries") as inventory,
            patch("subprocess.Popen") as child,
        ):
            visible = torch_env.discover()
            self.assertEqual(visible[0]["path"], "sharedsetup-v3:ai")
            self.assertNotIn("private", json.dumps(visible))
            with self.assertRaises(ValueError):
                torch_env.activate("other", {})
            child.assert_not_called()
            proc = child.return_value.__enter__.return_value
            proc.communicate.return_value = (b'{"result":{"fixture":true}}', b"")
            proc.returncode = 0
            self.assertEqual(torch_env.run(exe, {"index": 0, "uuid": "fixture"}), {"fixture": True})
            args = child.call_args.args[0]
            self.assertEqual(args[6:8], ["-S", "-c"])
            self.assertLess(args[8].index("shared_setup_v3"), args[8].index("sys.path.append"))
            self.assertEqual(child.call_args.kwargs["env"]["PYTHON_JIT"], "1")
            inventory.assert_not_called()

    def test_wrong_live_cuda_build_stops_before_device(self):
        from llm_autotune_bot import cuda_worker

        fake = SimpleNamespace(__version__="2.17.0.dev20261228+cu135", version=SimpleNamespace(cuda="13.2"))
        with (
            patch.dict(sys.modules, torch=fake),
            patch.dict(os.environ, APP_CONTROL_V3_CUDA="1"),
            self.assertRaisesRegex(RuntimeError, "machine approval"),
        ):
            cuda_worker.test(0, "fixture", False)

    def test_public_studio_status_omits_local_paths(self):
        from llm_autotune_bot import control, desktop

        with patch.object(desktop, "status", return_value={"report": "private/file", "folder": "private/dir", "server": "private/exe"}):
            result = control.studio_status()
            self.assertNotIn("private", json.dumps(result))
            self.assertTrue(result["folderConfigured"])
