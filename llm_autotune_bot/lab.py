"""Matched, evidence-separated Tensor, llama.cpp and ComfyUI measurements."""

import hashlib
import http.client
import json
import math
import os
import re
import statistics
import subprocess
import time
import uuid
from pathlib import Path
from typing import TypedDict

import psutil

from . import gpu_state as gs
from . import runtime
from .core import PATH_KEYS, atomic_json, candidate_profiles, fingerprint, options, seed_profile
from .runners import export_tuning_profiles


def root():
    return Path(os.environ.get("LLM_LAB_HOME", "./llm-lab")).resolve()


def model_file(value):
    base = Path(os.environ.get("LLM_MODEL_HOME", root() / "models")).resolve()
    path = (base / value).resolve(strict=True)
    if not path.is_relative_to(base) or not path.is_file() or path.suffix.lower() != ".gguf":
        raise ValueError("Expected GGUF under LLM_MODEL_HOME")
    return path


def guard_adapter(profile):
    """Validate a selected file without inferring compatibility from its name."""
    if "lora" in profile:
        path = Path(profile["lora"])
        if not path.is_file() or path.suffix.lower() != ".gguf":
            raise ValueError("Select a local GGUF adapter")
        with path.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                raise ValueError("Invalid GGUF adapter")


def protocol_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def gpu_math(index, gpu):
    """Run the matrix test in a separate interpreter with live host telemetry."""
    from . import torch_env

    if index != gpu["index"]:
        raise ValueError("GPU index mismatch")
    return torch_env.run(torch_env.selected(), gpu, measure=True)


def comfy_request(endpoint, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", 8188, timeout=15)
    try:
        conn.request(
            "GET" if body is None else "POST",
            endpoint,
            None if body is None else json.dumps(body),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"ComfyUI HTTP {response.status}")
        return json.loads(response.read(4_194_304))
    finally:
        conn.close()


def comfy_graph(path):
    graph = json.loads(Path(path).read_text("utf-8-sig"))
    allowed = {
        "CheckpointLoaderSimple",
        "CLIPTextEncode",
        "EmptyLatentImage",
        "KSampler",
        "VAEDecode",
        "PreviewImage",
    }
    if not isinstance(graph, dict) or not graph or len(graph) > 32:
        raise ValueError("Expected a basic ComfyUI API workflow")
    kinds = []
    for node in graph.values():
        kind = node["class_type"]
        if kind not in allowed | {"LoraLoader", "LoraLoaderModelOnly"}:
            raise ValueError("Expected a standard text-to-image workflow with PreviewImage")
        if kind.startswith("LoraLoader"):
            if not re.fullmatch(r"[\w. -]+\.safetensors", node["inputs"].get("lora_name", ""), re.I):
                raise ValueError("Expected a local safetensors adapter")
            continue
        kinds.append(kind)
        if kind == "KSampler":
            node["inputs"]["seed"] = 42
        if kind == "CheckpointLoaderSimple":
            file = node["inputs"]["ckpt_name"]
            if not re.fullmatch(r"[\w. -]+\.safetensors", file, re.I):
                raise ValueError("Expected a local safetensors checkpoint")
    if set(kinds) != allowed or kinds.count("KSampler") != 1:
        raise ValueError("Expected one KSampler and a complete preview graph")
    return graph


def comfy(gpu):
    path = os.environ.get("LLM_COMFY_WORKFLOW")
    if not path:
        raise ValueError("Set LLM_COMFY_WORKFLOW to a reviewed API workflow on the operator host")
    graph = comfy_graph(path)
    assets = {}
    for node in graph.values():
        kind = node["class_type"]
        if kind == "CheckpointLoaderSimple" or kind.startswith("LoraLoader"):
            key, env = ("ckpt_name", "LLM_COMFY_CHECKPOINTS") if kind == "CheckpointLoaderSimple" else ("lora_name", "LLM_COMFY_LORAS")
            name = node["inputs"][key]
            if not os.getenv(env):
                raise ValueError(f"Configure {env} to verify the local model files")
            base = Path(os.environ[env]).resolve()
            path = (base / name).resolve(strict=True)
            if path.parent != base or not path.is_file():
                raise ValueError("Invalid workflow model path")
            assets[key + "/" + name] = gs.digest(path)
    devices = comfy_request("/system_stats")["devices"]
    if len(devices) != 1 or devices[0]["index"] != gpu["index"] or gpu["name"] not in devices[0]["name"]:
        raise ValueError("ComfyUI device not confirmed")
    queue = comfy_request("/queue")
    if queue["queue_pending"] or queue["queue_running"]:
        raise ValueError("ComfyUI queue busy")
    runtime.preflight(gpu, 1024, exclusive_load=False)
    with runtime.Monitor(gpu) as monitor:
        monitor.check()
        start = time.perf_counter()
        pid = str(uuid.UUID(comfy_request("/prompt", dict(prompt=graph))["prompt_id"]))
        while time.perf_counter() - start < 600:
            time.sleep(0.25)
            monitor.check()
            record = comfy_request("/history/" + pid).get(pid)
            if not record:
                continue
            status = record["status"]
            if not status["completed"] or status["status_str"] != "success":
                raise RuntimeError("ComfyUI execution failed")
            cached = [node for event, data in status["messages"] if event == "execution_cached" for node in data.get("nodes", [])]
            if any(graph[str(k)]["class_type"] == "KSampler" for k in cached):
                raise ValueError("Cached KSampler cannot be benchmarked")
            events = {kind: msg.get("timestamp") for kind, msg in status["messages"] if isinstance(msg, dict)}
            elapsed = time.perf_counter() - start
            duration = None
            end, begin = events.get("execution_success"), events.get("execution_start")
            if isinstance(end, (int, float)) and isinstance(begin, (int, float)) and begin > 0 and end > 0:
                seconds = (end - begin) / 1000
                if 0 <= seconds <= elapsed:
                    duration = seconds
            return dict(
                assets=assets,
                execution_s=duration,
                queue_and_transport_s=elapsed - duration if duration is not None else None,
                workflow_sha256=protocol_hash(graph),
                seed=42,
                elapsed_s=time.perf_counter() - start,
                cached=sorted(cached),
                telemetry=monitor.summary(),
            )
    raise TimeoutError("ComfyUI timeout, check external queue")


def addon_effect(trials):
    """Compare the combined trial with its unmodified seed within a single run."""
    by_label = {row["label"]: row for row in trials if row["qualified"]}
    if not {"baseline", "addons"} <= by_label.keys():
        return None
    base, extra = by_label["baseline"], by_label["addons"]
    change = {k: round((extra["rates"][k] / v - 1) * 100, 2) for k, v in base["rates"].items()}
    proposed = sum(r.get("draft") or 0 for r in extra["samples"])
    accepted = sum(r.get("accepted") or 0 for r in extra["samples"])
    before, after = [(r.get("telemetry") or {}).get("peak_vram_MiB") for r in (base, extra)]
    return dict(
        change_pct=change,
        draft_acceptance_pct=round(100 * accepted / proposed, 2) if proposed and 0 <= accepted <= proposed else None,
        peak_vram_delta_MiB=after - before if before is not None and after is not None else None,
        lower_is_better=["ttft_s", "peak_vram_delta_MiB"],
    )


class Measurements(TypedDict):
    rates: dict[str, float | None]
    decode_s_per_token: float | None
    load_s: float | None


def measurement_summary(result) -> Measurements:
    """Retain missing observations and distinguish latency from throughput."""
    speed = result.get("speed", [])

    def median(key):
        numbers = [sample.get(key) for sample in speed]
        if not numbers or not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in numbers):
            return None
        return statistics.median(numbers)

    rates = {k: median(k) for k in ("prefill_tok_s", "decode_tok_s", "ttft_s")}
    load_s = result.get("load_s")
    if type(load_s) not in (int, float) or not math.isfinite(load_s) or load_s < 0:
        load_s = None
    decode = rates["decode_tok_s"]
    return Measurements(rates=rates, decode_s_per_token=1 / decode if decode else None, load_s=load_s)


def portable_config(run_id):
    """Export a stable, strictly typed subset. File references use content hashes."""
    row = load(run_id)
    measured = row.get("llama") or {}
    winner = measured.get("winner")
    trial = next((x for x in measured.get("trials", []) if x.get("qualified") and winner and x.get("signature") == winner), None)
    if not trial:
        raise ValueError("No qualified configuration.")

    def digest(value):
        if not isinstance(value, str) or not re.fullmatch("[0-9a-fA-F]{64}", value):
            raise ValueError("Missing or invalid asset fingerprint.")
        return value.lower()

    profile = trial["profile"]
    assets = {k: digest(measured["assets"].get(profile[k])) for k in ("model", "model-draft", "mmproj", "lora") if k in profile}
    if "model" not in assets:
        raise ValueError("Missing model fingerprint.")
    options = {}
    for key in (
        "ctx-size",
        "batch-size",
        "ubatch-size",
        "threads",
        "threads-batch",
        "n-gpu-layers",
        "gpu-layers",
        "parallel",
        "seed",
        "draft-max",
        "draft-min",
        "n-predict",
    ):
        if key in profile and re.fullmatch(r"-?[0-9]{1,10}", str(profile[key])):
            options[key] = int(profile[key])
    for key in ("flash-attn", "cache-type-k", "cache-type-v", "split-mode", "no-mmap", "mlock"):
        value = profile.get(key)
        if isinstance(value, bool) or (
            isinstance(value, str)
            and value
            in ("on", "off", "auto", "none", "layer", "row", "f32", "f16", "bf16", "q8_0", "q4_0", "q4_1", "q5_0", "q5_1", "iq4_nl")
        ):
            options[key] = value
    state = row["tensor"]["state"]
    return {
        "schema": 1,
        "server_sha256": digest(measured["server_sha256"]),
        "assets": assets,
        "options": options,
        "tensor": state if state in ("locked", "unlocked") else "unknown",
        "parametersOmitted": len(profile) - len(options) - len(assets),
        "benchmark": {"prompt_tokens": 512, "generated_tokens": 128, "repeats": 3, "warmups": 1},
    }


def tests(model, gpu, context, rounds, addons, folder):
    from .cli import executable_default, model_row

    exe = executable_default()
    if not exe:
        raise ValueError("Set LLAMA_SERVER to the trusted executable")
    supported, _ = options(exe)
    model = model_row(model_file(model))
    base = seed_profile(model, supported, "CUDA" + str(gpu["index"]), context)
    if model["role"] != "text":
        raise ValueError("This protocol compares text generation")
    candidates = candidate_profiles(base, supported, model, limit=rounds)
    if addons:
        extra = {k: str(model_file(v)) for k, v in addons.items()}
        if "model-draft" in extra and "model-draft" not in supported and "spec-draft-model" in supported:
            extra["spec-draft-model"] = extra.pop("model-draft")
        guard_adapter(extra)
        for key, path in extra.items():
            if key != "lora" and model_row(path)["role"] == "adapter":
                raise ValueError("An adapter cannot be used as a draft or a projector")
        merged = {**base, **extra}
        runtime.args_for(exe, 0, merged, supported)
        candidates.append(dict(label="addons", fingerprint=fingerprint(merged), profile=merged))
    runtime_hash = gs.digest(exe)
    hashes = {p: gs.digest(p) for c in candidates for k, p in c["profile"].items() if k in PATH_KEYS}
    samples = []
    for i, c in enumerate(candidates):
        result = runtime.measure(
            exe,
            c,
            model["role"],
            supported,
            gpu,
            folder / f"trial-{i}",
            prompt_sizes=(512,),
            generated=128,
            repeats=3,
            warmups=1,
            minimum_vram=512,
            gpu_uuid=gpu["uuid"],
        )
        speed = result.get("speed", [])
        quality = result.get("quality", [])
        metrics = measurement_summary(result)
        rates = metrics["rates"]
        valid = (
            result["status"] == "success"
            and len(speed) >= 3
            and bool(quality)
            and all(x.get("correct") is True for x in quality)
            and all(n is not None for n in rates.values())
        )
        profile = {k: hashes[v] if k in PATH_KEYS else v for k, v in c["profile"].items()}
        samples.append(
            dict(
                profile=c["profile"],
                signature=protocol_hash(profile),
                status=result["status"],
                qualified=valid,
                **metrics,
                samples=[{k: sample.get(k) for k in ("decode_tok_s", "prefill_tok_s", "ttft_s", "accepted", "draft")} for sample in speed],
                quality=[dict(task=q.get("task"), correct=q.get("correct")) for q in quality],
                telemetry=result.get("telemetry"),
                label=c["label"],
                error=result.get("error"),
            )
        )
        atomic_json(folder / "trials.json", samples)
        if result["status"] != "success":
            raise RuntimeError("Trial stopped: " + str(result.get("error", "failed")))
    best = max((s for s in samples if s["qualified"]), key=lambda s: s["rates"]["decode_tok_s"], default=None)
    if best:
        export_tuning_profiles({"measured": best["profile"]}, folder / "measured.ini")
    return dict(
        server_sha256=runtime_hash,
        assets=hashes,
        trials=samples,
        winner=best["signature"] if best else None,
        addon_effect=addon_effect(samples),
    )


def run(
    model="",
    gpu=0,
    context=4096,
    rounds=1,
    gemm=False,
    image=False,
    report=None,
    usb=None,
    project=None,
    **addons,
):
    if not 1 <= rounds <= 24 or not 1024 <= context <= 131072 or not (model or gemm or image):
        raise ValueError("Choose model, gemm or image and valid bounds")
    if addons and (not model or not set(addons) <= {"model-draft", "mmproj", "lora"}):
        raise ValueError("Add-ons require a text model")
    data = gs.scan(gpu, report, usb, project)
    cards = data["gpus"]
    if not isinstance(cards, list):
        raise ValueError("Invalid GPU inventory")
    card = next((d for d in cards if d["index"] == gpu), None)
    if not card:
        raise ValueError("Selected NVIDIA device unavailable")
    evidence = data["tensor"]
    if not isinstance(evidence, dict) or evidence.get("state") not in ("locked", "unlocked", "unknown"):
        raise ValueError("Invalid Tensor evidence")
    clock = time.monotonic()
    boot, started = evidence.get("boot"), evidence.get("time")
    if not isinstance(boot, (int, float)) or not isinstance(started, (int, float)) or not math.isfinite(boot) or not math.isfinite(started):
        raise ValueError("Missing or invalid timing evidence")
    run_id = str(evidence["state"]) + "-" + uuid.uuid4().hex
    folder = root() / run_id
    folder.mkdir(parents=True, exist_ok=False)
    target = folder / "measurement.json"
    pair = {k: card.get(k) for k in ("uuid", "pci_id", "driver_version", "power_limit", "subsystem")}
    result: dict[str, object] = dict(protocol=1, run=run_id, device=pair, tensor=evidence, signals=data["signals"], status="running")
    atomic_json(target, result)
    try:
        with runtime.exclusive():
            if model:
                result["llama"] = tests(model, card, context, rounds, addons, folder)
                atomic_json(target, result)
            if gemm:
                result["gemm"] = gpu_math(gpu, card)
                atomic_json(target, result)
            if image:
                result["comfy"] = comfy(card)
        if abs(psutil.boot_time() - boot) > 2 or abs((time.time() - started) - (time.monotonic() - clock)) > 5:
            raise RuntimeError("Clock or boot changed during measurement")
        result["status"] = "complete"
        return result
    except KeyboardInterrupt:
        result.update(status="cancelled", failure="KeyboardInterrupt")
        raise
    except Exception as err:
        result.update(status="failed", failure=type(err).__name__)
        raise
    finally:
        result["finished"] = time.time()
        atomic_json(target, result)


def load(run_id):
    if not re.fullmatch("(?:locked|unlocked|unknown)-[a-f0-9]{32}", run_id):
        raise ValueError("Expected run ID")
    row = json.loads((root() / run_id / "measurement.json").read_text("utf8"))
    if row["status"] != "complete" or row["run"] != run_id or row["protocol"] != 1:
        raise ValueError("Incomplete or different protocol")
    return row


def compare(locked, unlocked):
    a, b = load(locked), load(unlocked)
    if [r["tensor"]["state"] for r in [a, b]] != ["locked", "unlocked"]:
        raise ValueError("Two distinct, reported locked and unlocked states required")
    if a["device"] != b["device"] or not a["device"].get("uuid"):
        raise ValueError("GPU, driver or power limit changed")
    rows = []

    def add(key, x, y, lower=False):
        if all(isinstance(v, (float, int)) and not isinstance(v, bool) and v > 0 and math.isfinite(v) for v in (x, y)):
            rows.append(
                dict(
                    metric=key,
                    locked=x,
                    unlocked=y,
                    change_pct=round(100 * (y / x - 1), 2),
                    lower_is_better=lower,
                )
            )

    la, lb = a.get("llama", {}), b.get("llama", {})
    if la and lb and la.get("server_sha256") and la["server_sha256"] == lb.get("server_sha256"):
        for x in la["trials"]:
            for y in lb["trials"]:
                if x["qualified"] and y["qualified"] and x["signature"] == y["signature"]:
                    for k in x["rates"]:
                        add(x["signature"][:12] + "/" + k, x["rates"][k], y["rates"].get(k), k == "ttft_s")
    ga, gb = a.get("gemm", {}), b.get("gemm", {})
    if ga and gb and all(ga[k] == gb.get(k) for k in ["torch", "cuda", "n", "seed"]):
        for k, v in ga["results"].items():
            add(k + "_tflops", v.get("tflops"), gb["results"].get(k, {}).get("tflops"))
    ca, cb = a.get("comfy", {}), b.get("comfy", {})
    if ca and cb and ca.get("assets") and all(ca[k] == cb.get(k) for k in ("workflow_sha256", "cached", "seed", "assets")):
        add("comfy_s", ca["elapsed_s"], cb["elapsed_s"], True)
        add("comfy_execution_s", ca.get("execution_s"), cb.get("execution_s"), True)
    if not rows:
        raise ValueError("No matching qualified workloads")
    for item in rows:
        change = item["change_pct"]
        item["faster_observation"] = "equal" if change == 0 else "unlocked" if (change < 0) == item["lower_is_better"] else "locked"
    comparison = dict(
        locked=a,
        unlocked=b,
        deltas=rows,
        interpretation="Paired observations only. No causal claim or cross-workload score.",
    )
    atomic_json(root() / f"pair-{locked}-{unlocked}.json", comparison)
    return comparison


def service_status():
    path = root() / "last-service.json"
    try:
        previous = json.loads(path.read_text("utf-8"))
        run_id = previous["run_id"]
        load(run_id)
        port = previous["port"]
        if type(port) is not int or not 1024 <= port <= 65535:
            return {"state": "unknown"}
        try:
            proc = psutil.Process(previous["pid"])
            active = proc.create_time() == previous["created"] and protocol_hash(proc.cmdline()) == previous["command"]
        except psutil.NoSuchProcess:
            active = False
    except (ValueError, OSError, TypeError, KeyError, psutil.Error):
        return {"state": "unknown"}
    return dict(state="running" if active else "stopped", run_id=run_id, port=port)


def launch(run_id, port=8080):
    from .cli import executable_default

    data = load(run_id)
    result = data["llama"]
    exe = executable_default()
    if not exe or gs.digest(exe) != result["server_sha256"] or not 1024 <= port <= 65535:
        raise ValueError("Server changed or invalid port")
    best = next((r for r in result["trials"] if r["qualified"] and r["signature"] == result["winner"]), None)
    if not best:
        raise ValueError("No qualifying winner")
    profile = dict(best["profile"])
    guard_adapter(profile)
    for k, v in profile.items():
        if k in PATH_KEYS and gs.digest(model_file(v)) != result["assets"][v]:
            raise ValueError("Asset changed")
    index = int(profile["device"].removeprefix("CUDA"))
    card = gs.device(index)
    if any(card.get(k) != v for k, v in data["device"].items()):
        raise ValueError("Hardware or driver changed")
    live = gs.scan(index)["tensor"]
    if (
        not isinstance(live, dict)
        or live.get("state") != data["tensor"]["state"]
        or live.get("state") not in ("locked", "unlocked", "unknown")
    ):
        raise ValueError("Different Tensor state")
    hashed = {k: result["assets"][v] if k in PATH_KEYS else v for k, v in profile.items()}
    if protocol_hash(hashed) != best["signature"]:
        raise ValueError("Measured profile changed")
    profile["device"] = "CUDA0"
    args = runtime.args_for(exe, port, profile, options(exe)[0])
    with runtime.exclusive(), (root() / run_id / "service.log").open("ab") as log:
        peak = (best.get("telemetry") or {}).get("peak_vram_MiB")
        if not isinstance(peak, (int, float)) or isinstance(peak, bool) or not math.isfinite(peak) or peak <= 0:
            raise RuntimeError("Missing measured peak VRAM. Measure again before launch.")
        runtime.preflight(card, math.ceil(peak) + 512, port=port)
        proc = subprocess.Popen(
            args,
            env=dict(os.environ, CUDA_VISIBLE_DEVICES=card["uuid"]),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("Server exited")
                conn = None
                try:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                    conn.request("GET", "/v1/models")
                    models = json.loads(conn.getresponse().read(100000))
                    if any(r.get("id") == "autotune" for r in models.get("data", [])) and proc.poll() is None:
                        owned = psutil.Process(proc.pid)
                        atomic_json(
                            root() / "last-service.json",
                            dict(
                                run_id=run_id, port=port, pid=proc.pid, created=owned.create_time(), command=protocol_hash(owned.cmdline())
                            ),
                        )
                        return dict(pid=proc.pid, url=f"http://127.0.0.1:{port}/v1", model="autotune")
                except (OSError, ValueError, http.client.HTTPException):
                    pass
                finally:
                    if conn is not None:
                        conn.close()
                time.sleep(1)
            raise TimeoutError("Server not ready")
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
            raise


def recommend(model, gpu=0):
    """Return per-state winners on this machine, never promote an unmatched estimate."""
    path = model_file(model)
    card = gs.device(gpu)
    from .cli import executable_default

    exe = executable_default()
    runtime_hash = gs.digest(exe) if exe else None
    expected = gs.digest(path)
    groups = {"locked": [], "unlocked": [], "unknown": []}
    for file in root().glob("*/measurement.json"):
        try:
            row = load(file.parent.name)
            measured = row["llama"]
            if measured["server_sha256"] != runtime_hash or any(card.get(k) != v for k, v in row["device"].items()):
                continue
            for trial in measured["trials"]:
                profile = trial["profile"]
                if trial["qualified"] and measured["assets"][profile["model"]] == expected:
                    energy = (trial.get("telemetry") or {}).get("energy_J")
                    correct = sum(q.get("correct") is True for q in trial.get("quality", []))
                    speeds = [s["decode_tok_s"] for s in trial.get("samples", []) if s.get("decode_tok_s")]
                    groups[row["tensor"]["state"]].append(
                        dict(
                            run=row["run"],
                            label=trial["label"],
                            signature=trial["signature"],
                            rates=trial["rates"],
                            estimated_trial_J_per_correct=energy / correct if energy and correct else None,
                            variability=statistics.pstdev(speeds) / statistics.mean(speeds) if len(speeds) >= 3 else None,
                            mean_W=(trial.get("telemetry") or {}).get("mean_W"),
                            project=row["tensor"].get("project"),
                        )
                    )
        except (OSError, KeyError, ValueError, TypeError):
            continue
    for entries in groups.values():
        entries.sort(key=lambda r: -r["rates"]["decode_tok_s"])
    objectives = {}
    for state, entries in groups.items():
        if not entries:
            continue
        objectives[state] = {
            key: min(entries, key=lambda e: e["rates"][key] * (1 if key == "ttft_s" else -1))
            for key in ("decode_tok_s", "prefill_tok_s", "ttft_s")
        }
        for field in ("estimated_trial_J_per_correct", "variability"):
            scored = [r for r in entries if r.get(field) is not None]
            if scored:
                objectives[state][field] = min(scored, key=lambda r: r[field])
    return dict(
        objectives=objectives,
        guidance=gs.guidance(gpu),
        measurements=groups,
        policy="Compare exact signatures only. Unknown remains separate.",
    )


def series(pairs):
    """Aggregate independent pairs for one device and one workload per metric."""
    if not 2 <= len(pairs) <= 100 or any(len(row) != 2 for row in pairs):
        raise ValueError("Select 2 to 100 pairs")
    if len({k for pair in pairs for k in pair}) != 2 * len(pairs):
        raise ValueError("Use each run only once")
    identity = None
    metrics = {}
    for a, b in pairs:
        comparison = compare(a, b)
        row = comparison["locked"]
        stamp = protocol_hash(
            [
                row["device"],
                row.get("llama", {}).get("server_sha256"),
                {k: row.get("gemm", {}).get(k) for k in ("n", "torch", "cuda", "seed")},
                {k: row.get("comfy", {}).get(k) for k in ("workflow_sha256", "assets", "cached", "seed")},
            ]
        )
        if identity and identity != stamp:
            raise ValueError("Different device or measurement protocol")
        identity = stamp
        for item in comparison["deltas"]:
            metrics.setdefault(item["metric"], []).append(item["change_pct"])
    rows = [
        dict(metric=key, observations=values, median_pct=statistics.median(values), stdev_pct=statistics.stdev(values))
        for key, values in metrics.items()
        if len(values) == len(pairs)
    ]
    if not rows:
        raise ValueError("No common measurements")
    return rows
