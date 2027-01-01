import importlib.metadata
import json
import unittest
from unittest.mock import patch

from llm_autotune_bot import app_control_v1 as runtime


class CapabilityContract(unittest.TestCase):
    def test_metadata_is_not_execution_or_consent(self):
        def fake(name):
            if name == "torch":
                return "2.17.0.dev20261228+cu135"
            if name == "unsloth":
                return "2024.8"
            if name == "triton-windows":
                return "3.9.0.post30"
            if name == "numpy":
                raise PermissionError("private-location")
            if name == "torchvision":
                return "1.2+private-location"
            raise importlib.metadata.PackageNotFoundError(name)

        with (
            patch.object(importlib.metadata, "version", side_effect=fake),
            patch("subprocess.Popen") as proc,
            patch("socket.socket.connect") as network,
        ):
            result = runtime.system_capabilities()
            proc.assert_not_called()
            network.assert_not_called()
        self.assertEqual(result["cuda"], "not-tested")
        self.assertEqual(result["workerJit"], "not-tested")
        self.assertEqual(result["gpuPermission"], "not-requested")
        self.assertEqual(result["packages"]["torch"], "2.17.0.dev20261228+cu135")
        self.assertEqual(result["packages"]["triton-windows"], "3.9.0.post30")
        self.assertEqual(result["packages"]["numpy"], "unverified")
        self.assertIsNone(result["packages"]["unsloth-zoo"])
        self.assertNotIn("private-location", json.dumps(result))

    def test_duplicate_header_and_truncated_string_array(self):
        import struct
        import tempfile
        from pathlib import Path

        from llm_autotune_bot.core import gguf_header

        key = b"general.name"
        field = struct.pack("<Q", len(key)) + key
        entry = field + struct.pack("<IQ", 8, 1) + b"x"
        with tempfile.TemporaryDirectory() as root:
            for index, (count, body, reason) in enumerate(
                [(2, entry * 2, "duplicate"), (1, field + struct.pack("<IIQ", 9, 8, 2**60), "truncated")]
            ):
                file = Path(root) / f"case{index}.gguf"
                file.write_bytes(struct.pack("<4sIQQ", b"GGUF", 3, 0, count) + body)
                with self.assertRaisesRegex(ValueError, reason):
                    gguf_header(file)

    def test_incomplete_measurements_are_not_comparable(self):
        from llm_autotune_bot import lab

        def row(state, value):
            return dict(
                device=dict(uuid="synthetic"),
                tensor=dict(state=state),
                gemm=None,
                comfy=None,
                llama=dict(server_sha256="same", trials=[dict(signature="match", qualified=True, rates=value)]),
            )

        for rates in ({}, {"decode": True}):
            with (
                patch.object(lab, "load", side_effect=[row("locked", {"decode": 2}), row("unlocked", rates)]),
                self.assertRaisesRegex(ValueError, "No matching"),
            ):
                lab.compare("left", "right")
