import hashlib
import io
import json
import os
import socket
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_autotune_bot import control, gpu_state, lab, online, runners

GPU = {
    "index": 0,
    "uuid": "GPU-test",
    "pci_id": "10de:5678",
    "pci.bus_id": "00000000:03:00.0",
    "driver_version": "demo",
    "subsystem": "test",
    "power_limit": "45",
}
HEADER = "GPU 1 PCI: 10de:5678 SUBSYS 12345678 BDF 03:00.0\nVERDICT [ada]: "
MINI = b"GGUF" + struct.pack("<IQQ", 3, 0, 0)


class LabTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.report = self.path / "ssdiag.txt"
        self.model = self.path / "model.gguf"
        self.model.write_bytes(MINI)
        for ctx in (
            patch.dict(
                os.environ,
                LLM_LAB_HOME=folder.name,
                LLM_MODEL_HOME=folder.name,
                LLM_USB_ROOT=folder.name,
                LLM_SERVER="",
                LLM_SSDIAG_REPORT="",
                LLM_ALLOW="",
            ),
            patch.object(gpu_state, "inventory", return_value=[GPU]),
            patch.object(gpu_state, "last_resume", return_value=0),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_launch_rejects_48_mib_and_occupied_port_before_spawn(self):
        profile = {"device": "CUDA0"}
        signature = lab.protocol_hash(profile)
        best = dict(profile=profile, qualified=True, signature=signature, telemetry={"peak_vram_MiB": 3200})
        record = dict(
            llama=dict(trials=[best], winner=signature, server_sha256=gpu_state.digest(self.model)),
            tensor={"state": "unknown"},
            device=GPU,
        )
        run_id = "unknown-" + "b" * 32
        (self.path / run_id).mkdir()
        live = {**GPU, "memory.free": 48, "memory.used": 8144}
        with (
            patch.object(lab, "load", return_value=record),
            patch("llm_autotune_bot.cli.executable_default", return_value=self.model),
            patch.object(lab, "options", return_value=({}, None)),
            patch.object(lab.runtime, "args_for", return_value=["fixture"]),
            patch.object(lab.runtime.psutil, "process_iter", return_value=[]),
            patch.object(lab.runtime.psutil, "virtual_memory") as ram,
            patch.object(lab.runtime, "nvidia_devices", return_value=[live]),
            patch.object(lab.subprocess, "Popen") as spawn,
            socket.socket() as listener,
        ):
            ram.return_value.available = 8 * lab.runtime.GIB
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            with self.assertRaises(OSError):
                lab.launch(run_id, port)
            listener.close()
            with self.assertRaisesRegex(RuntimeError, "3712 MiB"):
                lab.launch(run_id, port)
            spawn.assert_not_called()

    def write_report(self, label):
        self.report.write_text(HEADER + label)
        # Windows filesystems and the process clock can differ by a tick.
        stamp = int(gpu_state.time.time()) - 1
        os.utime(self.report, (stamp, stamp))

    def test_evidence(self):
        (self.path / "loader.log").write_text("FINAL OK")
        (self.path / "tx.ini").write_text("example")
        self.assertEqual(gpu_state.scan()["tensor"]["state"], "unknown")
        for label, state in [
            ("UNLOCKED (override values live)", "unlocked"),
            ("NOT_UNLOCKED", "locked"),
            ("LOCKED", "locked"),
            ("INCONCLUSIVE", "unknown"),
        ]:
            self.write_report(label)
            self.assertEqual(gpu_state.scan()["tensor"]["state"], state)
        self.write_report("UNLOCKED")
        with patch.object(gpu_state, "last_resume", return_value=self.report.stat().st_mtime + 1):
            self.assertEqual(gpu_state.scan()["tensor"]["state"], "unknown")
        os.utime(self.report, (1, 1))
        self.assertEqual(gpu_state.scan()["tensor"]["state"], "unknown")
        self.assertEqual(gpu_state.verdict(HEADER.replace("03:", "02:") + "UNLOCKED", GPU), "unknown")
        self.assertEqual(gpu_state.verdict(HEADER + "UNLOCKED\nVERDICT [ada]: LOCKED", GPU), "unknown")

    def test_pair(self):
        def fake_measure(*args, **_kwargs):
            speed = 100 if "unlocked-" in str(args[5]) else 80
            return dict(status="success", quality=[{"correct": True}], speed=[dict(decode_tok_s=speed, prefill_tok_s=300, ttft_s=0.1)] * 3)

        with (
            patch("llm_autotune_bot.cli.model_row", return_value=dict(role="text", path=str(self.model))),
            patch("llm_autotune_bot.cli.executable_default", return_value=self.model),
            patch.object(lab, "options", return_value=({"device", "model"}, None)),
            patch.object(lab.runtime, "measure", side_effect=fake_measure),
            patch.object(lab.runtime, "exclusive"),
        ):
            self.write_report("NOT_UNLOCKED")
            a = lab.run("model.gguf")
            self.write_report("UNLOCKED")
            b = lab.run("model.gguf")
            self.assertEqual((a["tensor"]["state"], b["tensor"]["state"]), ("locked", "unlocked"))
            self.assertTrue(a["llama"]["winner"])
            result = lab.compare(a["run"], b["run"])
            self.assertEqual(result["deltas"][1]["change_pct"], 25)
            self.assertEqual(len(lab.recommend("model.gguf")["measurements"]["locked"]), 1)
            with self.assertRaises(ValueError):
                lab.compare(a["run"], a["run"])
            b["device"]["driver_version"] = "other"
            (self.path / b["run"] / "measurement.json").write_text(json.dumps(b))
            with self.assertRaises(ValueError):
                lab.compare(a["run"], b["run"])

    def test_download(self):
        sha = hashlib.sha256(MINI).hexdigest()
        meta = dict(
            sha="0" * 40,
            siblings=[
                dict(rfilename=n, lfs=dict(sha256=sha), size=len(MINI))
                for n in ("uncensored.gguf", "lora.gguf", "a-00001-of-00002.gguf", "../file.gguf")
            ],
        )
        with patch.object(online, "get", return_value=json.dumps(meta)):
            self.assertEqual(len(online.files("test/models")), 1)
            args = ("test/models", meta["sha"], "uncensored.gguf", sha, self.path)
            with patch.object(online, "request", return_value=io.BytesIO(b"bad")):
                with self.assertRaises(ValueError):
                    online.download(*args)
            with patch.object(online, "request", return_value=io.BytesIO(MINI)):
                self.assertTrue(Path(online.download(*args)["path"]).is_file())
                with self.assertRaises(FileExistsError):
                    online.download(*args)

    def test_comfy(self):
        nodes = ["EmptyLatentImage", "KSampler", "VAEDecode", "CLIPTextEncode", "CheckpointLoaderSimple", "PreviewImage"]
        graph = {n: dict(class_type=n, inputs={}) for n in nodes}
        graph["CheckpointLoaderSimple"]["inputs"]["ckpt_name"] = "test.safetensors"
        path = self.path / "graph.json"
        path.write_text(json.dumps(graph))
        self.assertEqual(lab.comfy_graph(path)["KSampler"]["inputs"]["seed"], 42)
        graph["other"] = dict(class_type="LoraLoader", inputs={})
        path.write_text(json.dumps(graph))
        with self.assertRaises(ValueError):
            lab.comfy_graph(path)

    def test_exclusion(self):
        self.assertFalse(runners.eligible({"status": "failed", "speed": [{"decode_tok_s": 300}]}))
        lab.guard_adapter({"lora": self.model})
        other = self.path / "alternative.gguf"
        other.write_bytes(MINI)
        lab.guard_adapter({"lora": other})
        other.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            lab.guard_adapter({"lora": other})

    def test_combination_metrics(self):
        base = dict(label="baseline", qualified=True, rates={"decode_tok_s": 80}, telemetry={"peak_vram_MiB": 500})
        extra = dict(
            label="addons",
            qualified=True,
            rates={"decode_tok_s": 100},
            telemetry={"peak_vram_MiB": 700},
            samples=[dict(accepted=2, draft=4), dict(accepted=1, draft=1)],
        )
        effect = lab.addon_effect([base, extra])
        self.assertEqual(effect["change_pct"]["decode_tok_s"], 25)
        self.assertEqual(effect["peak_vram_delta_MiB"], 200)
        self.assertEqual(effect["draft_acceptance_pct"], 60)
        extra["qualified"] = False
        self.assertIsNone(lab.addon_effect([base, extra]))

    def test_studio_addons(self):
        with (
            patch("rich.prompt.Prompt.ask", side_effect=["5", "text.gguf", "draft.gguf", "proj.gguf", "", "0"]),
            patch("rich.prompt.IntPrompt.ask", side_effect=[0, 2]),
            patch("rich.prompt.Confirm.ask", side_effect=[True, False, False]),
            patch("rich.console.Console.print"),
            patch.object(lab, "run") as run,
        ):
            control.studio()
        run.assert_called_once_with(
            "text.gguf", gpu=0, rounds=2, gemm=False, image=False, mmproj="proj.gguf", **{"model-draft": "draft.gguf"}
        )

    def test_mcp(self):
        app = control.build()

        def call(name, **args):
            return app.respond(dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name="llm_" + name, arguments=args)))["result"]

        self.assertFalse(call("ui__navigate", route="benchmark")["isError"])
        self.assertEqual(json.loads(call("ui__back")["content"][0]["text"])["route"], "home")
        self.assertTrue(call("benchmark__run", model="model.gguf", confirm=True)["isError"])
        self.assertTrue(call("gpu__scan", gpu=True)["isError"])
        self.assertIsNone(app.respond(dict(jsonrpc="2.0", method="notifications/initialized")))

    def test_release_evidence(self):
        releases = [
            dict(draft=False, prerelease=b, published_at=d, tag_name=d, body="", html_url="https://github.com/")
            for b, d in [(True, "1"), (True, "2"), (False, "0")]
        ]
        with patch.object(gpu_state, "get", side_effect=[json.dumps(releases), b"10de:56789", b"10de:5678"]):
            result = gpu_state.releases("10de:5678", project=gpu_state.PROJECTS[1])
            channels = result["projects"][0]["channels"]
            self.assertEqual([(c["tag"], c["exact_id_mentioned"]) for c in channels], [("0", False), ("2", True)])

    def test_device_scope_and_tiers(self):
        table = "| AD107 | 4060 2882 / 4060 Laptop 28a0 / 4050M 28e1 | ✅ 28a0/2882; 🟢 28e1 |"
        self.assertEqual(gpu_state.matrix_entry(table, "10de:28a0")["evidence"], "hardware_evidence")
        self.assertEqual(gpu_state.matrix_entry(table, "10de:28e1")["evidence"], "community_evidence")
        self.assertEqual(gpu_state.matrix_entry(table, "10de:28e0")["evidence"], "not_listed")

    def test_project_directory_is_never_activation(self):
        (self.path / "nv-uefi-unlocker-v1").mkdir()
        state = gpu_state.scan()
        self.assertIn(gpu_state.WINDOWS[0], state["signals"])
        self.assertEqual(state["tensor"]["state"], "unknown")


class AdmissionTests(unittest.TestCase):
    def test_preflight_rechecks_memory_and_identity(self):
        from llm_autotune_bot import runtime

        live = {**GPU, "memory.used": 250, "memory.free": 7000}
        with (
            patch.object(runtime.psutil, "process_iter", return_value=[]),
            patch.object(runtime.psutil, "virtual_memory", return_value=type("RAM", (), {"available": 8 * runtime.GIB})),
            patch.object(runtime, "nvidia_devices", return_value=[live]),
        ):
            runtime.preflight(GPU, 7000)
            for key, value in [("memory.free", 48), ("memory.free", None), ("uuid", "other"), ("index", 1), ("memory.used", 901)]:
                with patch.dict(live, {key: value}), self.assertRaises(RuntimeError):
                    runtime.preflight(GPU, 7000)

    def test_managed_gemm_and_model_never_start(self):
        with patch.dict(os.environ, LLM_V1_MODEL_PORT="8091"), patch.object(lab.subprocess, "Popen") as proc:
            with self.assertRaisesRegex(RuntimeError, "reservation"):
                lab.gpu_math(0, GPU)
            with self.assertRaisesRegex(RuntimeError, "reservation"):
                lab.runtime.measure("server", {}, "text", {}, GPU, "unused")
            proc.assert_not_called()

    def test_interrupted_run_cannot_be_reused(self):
        evidence = {"state": "unknown", "boot": lab.psutil.boot_time(), "time": lab.time.time()}
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, LLM_LAB_HOME=folder),
            patch.object(gpu_state, "scan", return_value={"gpus": [GPU], "tensor": evidence, "signals": []}),
            patch.object(lab, "gpu_math", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            try:
                lab.run(gemm=True)
            finally:
                row = json.loads(next(Path(folder).glob("*/measurement.json")).read_text())
                self.assertEqual(row["status"], "cancelled")
                with self.assertRaises(ValueError):
                    lab.load(row["run"])

    def test_lock_released_on_exception_and_busy_for_second_worker(self):
        from concurrent.futures import ThreadPoolExecutor

        with tempfile.TemporaryDirectory() as folder, patch.object(Path, "home", return_value=Path(folder)):
            with ThreadPoolExecutor(max_workers=1) as pool:

                def worker():
                    with lab.runtime.exclusive():
                        return True

                with self.assertRaises(KeyboardInterrupt), lab.runtime.exclusive():
                    with lab.runtime.exclusive(), self.assertRaises(RuntimeError):
                        pool.submit(worker).result()
                    raise KeyboardInterrupt
                self.assertTrue(pool.submit(worker).result())
