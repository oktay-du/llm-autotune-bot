"""Offline checks for the single-file PowerShell launcher."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parents[1] / "Start.ps1"
SHELL = shutil.which("powershell.exe") or shutil.which("pwsh")


@unittest.skipUnless(SHELL, "PowerShell required")
class WindowsSetupTests(unittest.TestCase):
    def test_recover_interrupted_extraction_and_reuse_installation(self):
        with tempfile.TemporaryDirectory(prefix="bot setup ") as directory:
            root = Path(directory)
            # Use this test interpreter and isolate all writes from the user's cache.
            script = root / "Start.ps1"
            source = LAUNCHER.read_text(encoding="utf-8-sig")
            source = source.replace("[Environment]::GetFolderPath('LocalApplicationData')", "$PSScriptRoot")
            source = source.replace(r"Join-Path $root 'env314\Scripts\python.exe'", "$env:TEST_PYTHON")
            self.assertIn("$root = Join-Path ($PSScriptRoot)", source)
            self.assertIn("$python = $env:TEST_PYTHON", source)
            # The cache recovery fixture uses the CI interpreter, independently of the production runtime pin.
            if sys.version_info[:3] != (3, 14, 11):
                self.assertIn("sys.version_info[:3] != (3,14,11)", source)
                source = source.replace("sys.version_info[:3] != (3,14,11)", "sys.version_info[:3] != " + str(sys.version_info[:3]))
                if not hasattr(sys, "_is_gil_enabled"):
                    source = source.replace("not sys._is_gil_enabled()", "False")
            script.write_text(source, encoding="utf-8-sig")

            def run_demo():
                return subprocess.run(
                    [SHELL, "-NoProfile", "-NonInteractive", "-File", str(script), "--demo"],
                    env={**os.environ, "OS": "Windows_NT", "TEST_PYTHON": sys.executable},
                    cwd=root,
                    capture_output=True,
                    timeout=30,
                )

            # A truncated marker must not require winget or a system-wide Python.
            version = source.split("$version = '")[1].split("'")[0]
            cache = root / "LLM-Autotune-Bot" / version
            cache.mkdir(parents=True)
            ready = cache / "standalone.ready"
            ready.touch()
            demo = run_demo()
            self.assertEqual(demo.returncode, 0, demo.stderr)
            self.assertIn(b"Synthetic example", demo.stdout)
            stamp = ready.read_bytes()
            self.assertTrue(stamp.startswith(f"{version}:".encode()))

            # Fail partway through writing sources, then retry with the lock released.
            module = cache / "app" / "llm_autotune_bot" / "cli.py"
            module.unlink()
            module.mkdir()
            self.assertNotEqual(run_demo().returncode, 0)
            self.assertFalse(ready.exists())
            module.rmdir()
            repaired = run_demo()
            self.assertEqual(repaired.returncode, 0, repaired.stderr)
            self.assertEqual(ready.read_bytes(), stamp)
            modified = module.stat().st_mtime_ns
            again = run_demo()
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertEqual(module.stat().st_mtime_ns, modified)
