"""Exclusive short live llama.cpp probes with measured speed, context validation and resource telemetry."""

from __future__ import annotations

import ast
import base64
import contextlib
import json
import os
import re
import socket
import statistics
import subprocess
import threading
import time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request
import psutil
from .core import atomic_json, nvidia_devices, PATH_KEYS, VOLATILE

GIB = 1024**3
OPENER = build_opener(ProxyHandler({}))
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def api(port, path, body=None, timeout=100):
    url = f"http://127.0.0.1:{port}{path}"
    payload = (
        None
        if body is None
        else json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    request = Request(
        url, data=payload, headers={"Content-Type": "application/json", "Connection": "close"}
    )
    # Retry only state-independent helpers and deterministic chat quality requests.
    # Completion throughput is retried at the whole-profile level, preserving timing semantics.
    attempts = 3 if path in ("/tokenize", "/detokenize", "/v1/chat/completions") else 1
    for attempt in range(attempts):
        try:
            with OPENER.open(request, timeout=timeout) as response:
                return json.load(response)
        except OSError as error:
            text = str(error).lower()
            transient = any(
                x in text
                for x in (
                    "10054",
                    "connection reset",
                    "remote end closed",
                    "connection aborted",
                    "broken pipe",
                )
            )
            if not transient or attempt + 1 == attempts:
                raise ConnectionError(
                    f"{path} ({len(payload) if payload else 0} bytes): {error}"
                ) from error
            time.sleep(0.15 * (attempt + 1))


def battery():
    b = psutil.sensors_battery()
    result = {
        "ac": None if b is None else bool(b.power_plugged),
        "percent": None if b is None else b.percent,
    }
    if os.name == "nt" and b is not None:
        try:
            raw = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus | Select PowerOnline,RemainingCapacity,DischargeRate | ConvertTo-Json -Compress",
                ],
                text=True,
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            )
            status = json.loads(raw)
            status = status[0] if isinstance(status, list) else status
            result.update(
                capacity_mWh=status.get("RemainingCapacity"),
                discharge_mW=status.get("DischargeRate"),
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return result


@contextlib.contextmanager
def exclusive():
    """Only take a measurement when there is no existing llama.cpp service."""
    for proc in psutil.process_iter(["name"]):
        if (proc.info.get("name") or "").lower() in ("llama-server.exe", "llama-server"):
            raise RuntimeError("Another llama-server is running. Stop it before a live test.")
    yield


class Monitor:
    def __init__(
        self,
        gpu,
        minimum_ram=4,
        minimum_vram=256,
        maximum_temp=84,
        allow_battery=False,
        on_telemetry=None,
    ):
        self.gpu = gpu
        self.minimum_ram = minimum_ram
        self.minimum_vram = minimum_vram
        self.maximum_temp = maximum_temp
        self.allow_battery = allow_battery
        self.rows = []
        self.on_telemetry = on_telemetry
        self.failure = None
        self.child = None
        self.stop = threading.Event()
        self.started = time.monotonic()
        self.swap_start = psutil.swap_memory().used
        self.disk_start = psutil.disk_io_counters()
        self.battery_start = battery()
        self.thread = None
        self.proc = None

    def __enter__(self):
        if self.battery_start["ac"] is False and not self.allow_battery:
            raise RuntimeError("AC power disconnected")
        if self.gpu:
            args = [
                "nvidia-smi",
                "-i",
                self.gpu["uuid"],
                "--query-gpu=memory.used,memory.free,power.draw.instant,temperature.gpu,utilization.gpu",
                "--format=csv,noheader,nounits",
                "-lms",
                "500",
            ]
            self.proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                creationflags=CREATE_NO_WINDOW,
            )
        self.thread = threading.Thread(target=self.sample, daemon=True)
        self.thread.start()
        for _ in range(20):
            if self.rows:
                break
            if self.failure:
                break
            time.sleep(0.1)
        try:
            self.check()
        except Exception:
            self.__exit__()
            raise
        return self

    def sample(self):
        try:
            while not self.stop.is_set():
                values = {}
                if self.proc:
                    line = self.proc.stdout.readline()
                    if not line:
                        raise RuntimeError("GPU telemetry stopped")
                    used, free, power, temp, busy = [x.strip() for x in line.split(",")]

                    def number(x):
                        try:
                            return float(x)
                        except ValueError:
                            return None

                    values = dict(
                        vram_used_MiB=number(used),
                        vram_free_MiB=number(free),
                        power_W=number(power),
                        temperature_C=number(temp),
                        busy_pct=number(busy),
                    )
                else:
                    time.sleep(0.5)
                ram = psutil.virtual_memory()
                batt = psutil.sensors_battery()
                values.update(
                    seconds=time.monotonic() - self.started,
                    ram_free_GiB=ram.available / GIB,
                    page_growth_GiB=(psutil.swap_memory().used - self.swap_start) / GIB,
                    ac=None if batt is None else batt.power_plugged,
                )
                self.rows.append(values)
                if self.on_telemetry:
                    self.on_telemetry(values)
                failure = None
                if values["ram_free_GiB"] < self.minimum_ram:
                    failure = "system RAM reserve reached"
                elif values["page_growth_GiB"] > 0.5:
                    failure = "pagefile growth exceeded 512 MiB"
                elif (
                    self.gpu
                    and values.get("vram_free_MiB") is not None
                    and values["vram_free_MiB"] < self.minimum_vram
                ):
                    failure = "VRAM reserve reached"
                elif (
                    values.get("temperature_C") is not None
                    and values["temperature_C"] >= self.maximum_temp
                ):
                    failure = "GPU temperature limit reached"
                elif values["ac"] is False and not self.allow_battery:
                    failure = "AC disconnected"
                if failure:
                    self.failure = failure
                    if self.child and self.child.poll() is None:
                        self.child.terminate()
                    break
        except Exception as error:
            if not self.stop.is_set():
                self.failure = str(error)

    def check(self):
        if self.failure:
            raise RuntimeError(self.failure)
        if not self.rows or time.monotonic() - self.started - self.rows[-1]["seconds"] > 5:
            raise RuntimeError("No fresh telemetry")

    def __exit__(self, *args):
        self.stop.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        if self.thread:
            self.thread.join(3)
        if self.proc:
            self.proc.wait(timeout=5)

    def summary(self):
        def measure(key, func):
            values = [r[key] for r in self.rows if r.get(key) is not None]
            return round(func(values), 4) if values else None

        disk = psutil.disk_io_counters()
        end = battery()
        return dict(
            samples=len(self.rows),
            peak_vram_MiB=measure("vram_used_MiB", max),
            min_vram_free_MiB=measure("vram_free_MiB", min),
            min_ram_GiB=measure("ram_free_GiB", min),
            page_growth_GiB=measure("page_growth_GiB", max),
            mean_W=measure("power_W", statistics.mean),
            peak_W=measure("power_W", max),
            peak_C=measure("temperature_C", max),
            battery_start=self.battery_start,
            battery_end=end,
            ssd_read_MiB=(disk.read_bytes - self.disk_start.read_bytes) / 1048576
            if disk and self.disk_start
            else None,
            ssd_write_MiB=(disk.write_bytes - self.disk_start.write_bytes) / 1048576
            if disk and self.disk_start
            else None,
        )


def args_for(exe, port, profile, supported):
    args = [str(exe), "--host", "127.0.0.1", "--port", str(port), "--alias", "autotune"]
    aliases = {
        "spec-draft-model": "model-draft",
        "spec-draft-device": "device-draft",
        "spec-draft-type-k": "cache-type-k-draft",
        "spec-draft-type-v": "cache-type-v-draft",
    }
    for key, value in profile.items():
        if key in VOLATILE:
            continue
        if key in {
            "alias",
            "host",
            "port",
            "host-ip",
            "listen",
            "model-url",
            "hf-repo",
            "hf-file",
            "api-key",
            "api-key-file",
            "path",
            "rpc",
            "models-dir",
            "models-preset",
            "tools",
            "webui",
            "webui-config-file",
            "log-file",
            "ssl-key-file",
            "ssl-cert-file",
            "system-prompt-file",
            "completion-bash",
            "help",
            "version",
            "jinja-file",
            "chat-template-file",
            "model-repo",
            "model-url-draft",
        } or key.startswith(("hf-", "rpc-", "api-key", "ssl-", "webui-")):
            raise ValueError("Unsafe or unsupported profile option: " + key)
        if (
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*", key)
            or str(value).startswith("--")
            or "\n" in str(value)
            or "\r" in str(value)
        ):
            raise ValueError("Invalid argument in local profile")
        flag = key if key in supported else aliases.get(key, key)
        if key in PATH_KEYS and not Path(value).is_file():
            raise FileNotFoundError(value)
        if str(value).lower() == "false":
            continue
        if flag not in supported:
            raise ValueError("Runtime does not support --" + key)
        args.append("--" + flag)
        if str(value).lower() != "true":
            args.append(str(value))
    return args


def chat(port, text, attachment=None, limit=96):
    content = text if attachment is None else [{"type": "text", "text": text}, attachment]
    data = api(
        port,
        "/v1/chat/completions",
        dict(
            model="autotune",
            messages=[dict(role="user", content=content)],
            temperature=0,
            seed=42,
            cache_prompt=False,
            max_tokens=limit,
            chat_template_kwargs={"enable_thinking": False},
        ),
        timeout=90,
    )
    return (data["choices"][0]["message"].get("content") or "").strip(), data.get("timings", {})


def quality(port, vision_image=None, vision_prompt=None, vision_expected=None):
    tests = []
    cases = [
        ("text", "Reply only with the word railway.", "railway"),
        ("reasoning", "What is 17 plus 28? Reply only with the integer.", "45"),
        (
            "coding-add",
            "Return only this Python function: def add(a, b): return a + b. No explanations.",
            "def add(a,b):\n return a+b",
        ),
        (
            "coding-square",
            "Return only this Python function: def square(x): return x*x. No explanations.",
            "def square(x):\n return x*x",
        ),
    ]
    for purpose, prompt, answer in cases:
        output, _ = chat(port, prompt)
        if purpose.startswith("coding"):
            try:
                cleaned = re.sub(r"^```(?:python)?\s*|\s*```$", "", output.strip(), flags=re.I)
                tree = ast.parse(cleaned)
                expected = ast.parse(answer)
                correct = ast.dump(tree, include_attributes=False) == ast.dump(
                    expected, include_attributes=False
                )
            except SyntaxError:
                correct = False
        else:
            correct = output.strip().casefold().rstrip(".") == answer
        tests.append(dict(task=purpose, correct=correct, answer=output[:250]))
    if vision_image and vision_prompt and vision_expected:
        image = Path(vision_image)
        mime = "image/png" if image.suffix.lower() == ".png" else "image/jpeg"
        attachment = {
            "type": "image_url",
            "image_url": {
                "url": f"data:{mime};base64," + base64.b64encode(image.read_bytes()).decode()
            },
        }
        output, _ = chat(port, vision_prompt, attachment, limit=128)
        tests.append(
            dict(
                task="vision",
                correct=all(w.casefold() in output.casefold() for w in vision_expected),
                answer=output[:250],
            )
        )
    return tests


def encode(port, text):
    return api(port, "/tokenize", dict(content=text, add_special=False, parse_special=True))[
        "tokens"
    ]


def text_probe(port, size, generated, repeats, monitor):
    # Fixed length controlled corpus; generated token count is explicit and verified.
    raw = "".join(
        f"Line {i}: station {i % 47}, connecting trains {i % 7}, dwell time {1 + i % 4} minutes.\n"
        for i in range(max(500, size // 8))
    )
    suffix = encode(port, "\nWrite a technical explanation of railway timetable scheduling.\n")
    prefix = encode(port, "Reference timetable:\n")
    filler = encode(port, raw)
    ids = prefix + filler[: size - len(prefix) - len(suffix)] + suffix
    if len(ids) != size:
        raise ValueError(f"Cannot construct an exact {size}-token prompt")
    results = []
    for i in range(repeats):
        start = time.perf_counter()
        data = api(
            port,
            "/completion",
            dict(
                prompt=ids,
                temperature=0,
                top_k=1,
                n_predict=generated,
                seed=42,
                ignore_eos=True,
                cache_prompt=False,
            ),
            timeout=180,
        )
        elapsed = time.perf_counter() - start
        timing = data["timings"]
        monitor.check()
        pp = int(timing["prompt_n"])
        tg = int(timing["predicted_n"])
        cached = int(timing.get("cache_n", 0))
        rate = float(timing["predicted_per_second"])
        if pp != size or tg != generated or cached or data.get("truncated"):
            raise RuntimeError(f"Unmatched token workload: {pp}/{tg}/{cached}")
        results.append(
            dict(
                prompt_tokens=pp,
                output_tokens=tg,
                prefill_ms=timing.get("prompt_ms"),
                decode_ms=timing.get("predicted_ms"),
                prefill_tok_s=float(timing["prompt_per_second"]),
                decode_tok_s=rate,
                seconds_per_token=1 / rate,
                seconds=elapsed,
                cached=cached,
                draft=timing.get("draft_n", 0),
                accepted=timing.get("draft_n_accepted", 0),
            )
        )
    return results


def cache_probe(port, monitor):
    prompt = (
        "Inventory report.\n"
        + "".join(f"Line {i}: shelf contains {i % 13} boxes.\n" for i in range(128))
        + "\nReturn the number of records."
    )
    output = []
    for i in range(2):
        start = time.perf_counter()
        d = api(
            port,
            "/completion",
            dict(
                prompt=prompt + f" Query {i}.",
                temperature=0,
                n_predict=32,
                seed=42,
                ignore_eos=True,
                cache_prompt=True,
            ),
            timeout=120,
        )
        monitor.check()
        t = d["timings"]
        output.append(
            dict(
                cached=t.get("cache_n", 0),
                prompt_tokens=t["prompt_n"],
                prefill_ms=t.get("prompt_ms"),
                seconds=time.perf_counter() - start,
            )
        )
    return output


def needle_probe(port, size, monitor):
    # Use the model's real chat template. Raw continuation prompts can make chat-tuned models repeat the reference corpus.
    prefix = "Reference notes:\n"
    needle = "\nSpecial dispatch reference is SUN-73921.\n"
    tail = "\nReturn only the special dispatch reference. No commentary."
    target = max(256, size - 32)

    def message(count):
        rows = [
            (
                f"{i % 97} {i % 53} {i % 31} a b c d e f g"
                if size >= 16384
                else f"Shelf {i:04d} contains {i % 13} boxes of ceramic cups."
            )
            for i in range(count)
        ]
        half = len(rows) // 2
        return prefix + "\n".join(rows[:half]) + needle + "\n".join(rows[half:]) + tail

    low, high = 1, max(16, size // 8 + 128 if size >= 16384 else size // 3)
    while low < high:
        middle = (low + high + 1) // 2
        if len(encode(port, message(middle))) <= target:
            low = middle
        else:
            high = middle - 1
    text = message(low)
    start = time.perf_counter()
    answer, t = chat(port, text, limit=32)
    monitor.check()
    actual = int(t.get("prompt_n", 0))
    cached = int(t.get("cache_n", 0))
    actual_total = actual + cached
    matched = abs(actual_total - size) <= 96
    return dict(
        target_tokens=size,
        prompt_tokens=actual_total,
        correct="SUN-73921" in answer and matched,
        exact=answer.strip() == "SUN-73921" and matched,
        answer=answer[:120],
        seconds=time.perf_counter() - start,
    )


def long_coding_probe(port, size, monitor):
    """Two independent repo-context tasks with distinct buried requirements."""
    target = max(256, size - 160)
    outcomes = []
    for symbol, number in (("adjust_cost", 731), ("adjust_total", 419)):
        requirement = f"Authoritative requirement: implement Python function {symbol}(x) returning x + {number}.\n"
        suffix = f"\nReturn only the Python definition of {symbol}, using the authoritative requirement above."

        def message(n):
            lines = [f"# {i % 97} {i % 53} {i % 31} a b c d e f g" for i in range(n)]
            middle = n // 2 if not outcomes else n // 4
            return (
                "\n".join(lines[:middle]) + "\n" + requirement + "\n".join(lines[middle:]) + suffix
            )

        low, high = 1, max(16, size // 8 + 128)
        while low < high:
            middle = (low + high + 1) // 2
            if len(encode(port, message(middle))) <= target:
                low = middle
            else:
                high = middle - 1
        prompt = message(low)
        answer, t = chat(port, prompt, limit=96)
        monitor.check()
        actual = int(t.get("prompt_n", 0)) + int(t.get("cache_n", 0))
        try:
            cleaned = re.sub(r"^```(?:python)?\s*|\s*```$", "", answer.strip(), flags=re.I)
            valid = ast.dump(ast.parse(cleaned), include_attributes=False) == ast.dump(
                ast.parse(f"def {symbol}(x): return x + {number}"), include_attributes=False
            )
        except SyntaxError:
            valid = False
        outcomes.append(
            dict(
                correct=valid and actual >= 16384 and abs(actual - target) <= 96,
                tokens=actual,
                answer=answer[:240],
            )
        )
    return {
        "correct": sum(x["correct"] for x in outcomes),
        "total": len(outcomes),
        "tokens": min(x["tokens"] for x in outcomes),
        "tests": outcomes,
    }


def specialist(port, role, monitor, audio=None):
    lines = [
        "The station opens at nine.",
        "Red and blue are colours.",
        "Trains use the railway.",
        "A tree has green leaves.",
    ]
    results = []
    for _ in range(3):
        start = time.perf_counter()
        if role == "embedding":
            d = api(port, "/v1/embeddings", dict(model="autotune", input=lines))
            correct = len(d["data"]) == 4 and all(
                len(r["embedding"]) == len(d["data"][0]["embedding"]) for r in d["data"]
            )
        elif role == "rerank":
            d = api(
                port,
                "/v1/rerank",
                dict(model="autotune", query="When does the station open?", documents=lines),
            )
            correct = d["results"][0]["index"] == 0
        elif role == "asr":
            if not audio:
                raise ValueError("ASR requires a WAV fixture")
            attachment = {
                "type": "input_audio",
                "input_audio": {
                    "data": base64.b64encode(Path(audio).read_bytes()).decode(),
                    "format": "wav",
                },
            }
            answer, _ = chat(
                port, "Transcribe this audio exactly. Language: English.", attachment, 96
            )
            correct = all(k in answer.casefold() for k in ("blue", "train", "station", "morning"))
        else:
            raise ValueError(role)
        monitor.check()
        results.append(
            dict(
                seconds=time.perf_counter() - start,
                correct=correct,
                answer=answer[:250]
                if role == "asr"
                else str([x.get("index") for x in d["results"]])
                if role == "rerank"
                else str([len(x["embedding"]) for x in d["data"]]),
            )
        )
    return results


def measure(
    exe,
    candidate,
    role,
    supported,
    gpu,
    directory,
    prompt_sizes=(512, 2048),
    generated=128,
    repeats=1,
    needle_tokens=0,
    vision_image=None,
    vision_prompt=None,
    vision_expected=None,
    audio=None,
    minimum_vram=256,
    on_status=None,
    warmups=0,
):
    status = on_status or (lambda phase, **metrics: None)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    profile = candidate["profile"]
    if minimum_vram < 100 or not 0 <= warmups <= 5:
        raise ValueError("Invalid memory reserve or warmup count")
    result = {
        "warmups": warmups,
        "minimum_vram": minimum_vram,
        **candidate,
        "role": role,
        "status": "failed",
        "quality": [],
        "speed": [],
        "cache": [],
    }
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = None
    monitor = Monitor(
        gpu,
        minimum_vram=minimum_vram,
        on_telemetry=lambda x: status(
            None,
            vram_now=x.get("vram_used_MiB"),
            free_now=x.get("vram_free_MiB"),
            watts=x.get("power_W"),
            ram=x.get("ram_free_GiB"),
        ),
    )
    try:
        if (
            gpu
            and next(d for d in nvidia_devices() if d["uuid"] == gpu["uuid"])["memory.used"] > 900
        ):
            raise RuntimeError("GPU already occupied, release existing work first")
        with monitor:
            try:
                env = os.environ.copy()
                env.pop("SSLKEYLOGFILE", None)
                runtime_profile = dict(profile)
                if gpu and str(profile.get("device", "")).startswith("CUDA"):
                    for field in ("device", "mmproj-device", "spec-draft-device", "device-draft"):
                        if field in runtime_profile:
                            runtime_profile[field] = "CUDA0"
                args = args_for(exe, port, runtime_profile, supported)
                # Restrict the backend to the selected physical NVIDIA UUID, not the current Vulkan order.
                if gpu and str(profile.get("device", "")).startswith("CUDA"):
                    env["CUDA_VISIBLE_DEVICES"] = gpu["uuid"]
                with (directory / "server.log").open("wb") as log:
                    start = time.perf_counter()
                    process = subprocess.Popen(
                        args,
                        cwd=Path(exe).resolve().parent,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        env=env,
                        creationflags=CREATE_NO_WINDOW,
                    )
                    monitor.child = process
                    try:
                        while True:
                            monitor.check()
                            if process.poll() is not None:
                                raise RuntimeError("server exited during load")
                            if time.perf_counter() - start > 180:
                                raise TimeoutError("model loading timeout")
                            try:
                                if api(port, "/health", timeout=1).get("status") == "ok":
                                    break
                            except OSError:
                                pass
                            time.sleep(0.25)
                        result["load_s"] = time.perf_counter() - start
                        status("Model loaded", load=result["load_s"])
                        if role in ("embedding", "rerank", "asr"):
                            status("Specialist quality and latency")
                            result["special"] = specialist(port, role, monitor, audio)
                        else:
                            ctx = int(profile.get("ctx-size", "8192"))
                            for size in prompt_sizes:
                                if size + generated < ctx:
                                    if warmups:
                                        status(f"Warm-up · {size} tokens")
                                        text_probe(port, size, generated, warmups, monitor)
                                    status(f"Prompt {size} tokens · generating {generated} tokens")
                                    result["speed"].extend(
                                        text_probe(port, size, generated, repeats, monitor)
                                    )
                                    latest = result["speed"][-1]
                                    status(
                                        "Generation measured",
                                        decode=latest["decode_tok_s"],
                                        prefill=latest["prefill_tok_s"],
                                        output=latest["output_tokens"],
                                    )
                            if not result["speed"]:
                                raise RuntimeError(
                                    "None of the configured prompt sizes fit the context"
                                )
                            status("Prefix cache test")
                            result["cache"] = cache_probe(port, monitor)
                            status("Task accuracy tests")
                            result["quality"] = quality(
                                port,
                                vision_image if "mmproj" in profile else None,
                                vision_prompt,
                                vision_expected,
                            )
                            if needle_tokens:
                                status("Context retention test")
                                try:
                                    result["needle"] = needle_probe(
                                        port, min(needle_tokens, ctx - 64), monitor
                                    )
                                except (OSError, ValueError, KeyError) as error:
                                    monitor.check()
                                    result["needle"] = {
                                        "target_tokens": min(needle_tokens, ctx - 64),
                                        "correct": None,
                                        "error": str(error),
                                    }
                                if (
                                    min(needle_tokens, ctx - 64) >= 17000
                                    and result["needle"].get("correct") is not None
                                ):
                                    status("Long-context coding test")
                                    try:
                                        result["long_coding"] = long_coding_probe(
                                            port, min(needle_tokens, ctx - 64), monitor
                                        )
                                    except (OSError, ValueError, KeyError) as error:
                                        monitor.check()
                                        result["long_coding"] = {
                                            "correct": 0,
                                            "total": 0,
                                            "error": str(error),
                                        }
                        result["status"] = "success"
                    finally:
                        if process.poll() is None:
                            process.terminate()
                        try:
                            process.wait(timeout=15)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)
                        monitor.child = None
            finally:
                monitor.check()
    except (
        OSError,
        ValueError,
        RuntimeError,
        TimeoutError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        result.update(status="failed", error=str(error))
    result["telemetry"] = monitor.summary()
    log_path = directory / "server.log"
    if log_path.is_file():
        log = log_path.read_text("utf8", errors="replace")
        slots = re.findall(r"n_ctx_slot = (\d+)", log)
        resolved_cache = re.findall(r"CUDA\d+ MoE cache size\s*=\s*([\d.]+) MiB", log)
        auto = re.findall(r"common_moe_cache_fit:\s+--moe-cache-mib\s+: (\d+)", log)
        if not resolved_cache and auto:
            resolved_cache = auto
        if "CUDA error: out of memory" in log and result["status"] == "failed":
            result["transport_error"] = result.get("error")
            result["error"] = "CUDA out of memory"
        result["resolved"] = {
            "context_slot": int(slots[-1]) if slots else None,
            "moe_cache_MiB": float(resolved_cache[-1]) if resolved_cache else None,
        }
        if (
            result["status"] == "success"
            and slots
            and int(slots[-1]) < int(profile.get("ctx-size", "0"))
        ):
            result.update(status="failed", error="Runtime reduced the requested context")
    atomic_json(directory / "result.json", result)
    return result


def rank(results, model, state, reserve=384):
    rows = [r for r in results if r["status"] == "success"]
    if not rows:
        return []

    def quality(r, task=None):
        tests = [x for x in r.get("quality", []) if task is None or x["task"].startswith(task)]
        return sum(x["correct"] is True for x in tests) / len(tests) if tests else 0

    def throughput(r, key):
        return statistics.median(x[key] for x in r["speed"]) if r.get("speed") else 0

    def comfortable(r):
        t = r["telemetry"]
        return (
            (t["min_vram_free_MiB"] is None or t["min_vram_free_MiB"] >= reserve)
            and t["min_ram_GiB"] >= 4
            and t.get("page_growth_GiB", 0) <= 0.5
        )

    baseline = next((r for r in rows if r.get("label") == "baseline"), rows[0])
    baseline_quality = {x["task"]: x["correct"] for x in baseline.get("quality", [])}
    comparable = [
        r
        for r in rows
        if not any(
            was
            and not next((k["correct"] for k in r.get("quality", []) if k["task"] == task), False)
            for task, was in baseline_quality.items()
        )
    ]
    if baseline.get("special"):
        comparable = [r for r in rows if all(x["correct"] for x in r.get("special", []))]
    if baseline.get("needle", {}).get("correct"):
        comparable = [r for r in comparable if r.get("needle", {}).get("correct")]
    pool = [r for r in comparable if comfortable(r)] or comparable or rows
    if pool[0].get("special"):
        scores = {
            "specialist": lambda r: (
                sum(x["correct"] for x in r["special"]),
                -statistics.median(x["seconds"] for x in r["special"]),
            )
        }
    else:
        scores = {
            "text": lambda r: (
                quality(r),
                throughput(r, "decode_tok_s"),
                throughput(r, "prefill_tok_s"),
            ),
            "speed": lambda r: throughput(r, "decode_tok_s"),
            "coding": lambda r: (
                quality(r, "coding"),
                throughput(r, "prefill_tok_s"),
                throughput(r, "decode_tok_s"),
            ),
            "low-memory": lambda r: (
                -(r["telemetry"]["peak_vram_MiB"] or 0),
                r["telemetry"]["min_ram_GiB"],
                throughput(r, "decode_tok_s"),
            ),
            "long-context": lambda r: (
                r.get("needle", {}).get("prompt_tokens", 0)
                if r.get("needle", {}).get("correct")
                else 0,
                int(r["profile"].get("ctx-size", 0)),
                throughput(r, "prefill_tok_s"),
            ),
        }
        if any(any(x["task"] == "vision" for x in r.get("quality", [])) for r in pool):
            scores["vision"] = lambda r: (quality(r, "vision"), throughput(r, "decode_tok_s"))
    recommendations = []
    for purpose, scorer in scores.items():
        best = max(pool, key=scorer)
        t = best["telemetry"]
        recommendations.append(
            dict(
                model=model,
                purpose=purpose,
                device_state=state,
                status="allocated-context-only"
                if purpose == "long-context" and not best.get("needle", {}).get("correct")
                else ("verified-live" if comfortable(best) else "measured-tight"),
                profile=best["profile"],
                id=best["fingerprint"],
                description=f"{best['label']}; {throughput(best, 'decode_tok_s'):.2f} tok/s; quality {quality(best):.2f}; VRAM peak {t['peak_vram_MiB']} MiB; ctx allocated {best['profile'].get('ctx-size')}; needle {best.get('needle', {}).get('prompt_tokens', 0)} checked ({best.get('needle', {}).get('correct', 'not tested')})",
                metrics=best,
            )
        )
    return recommendations
