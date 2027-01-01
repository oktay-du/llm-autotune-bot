"""Exclusive short live llama.cpp probes with measured speed, context validation and resource telemetry."""

from __future__ import annotations

import ast
import base64
import contextlib
import http.client
import json
import os
import re
import secrets
import socket
import statistics
import subprocess
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import psutil

from .app_control_v1 import managed_gpu
from .core import PATH_KEYS, VOLATILE, atomic_json, nvidia_devices

GIB = 1024**3
OPENER = build_opener(ProxyHandler({}))
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_API_KEY = None


def _headers():
    headers = {"Content-Type": "application/json", "Connection": "close"}
    if _API_KEY:
        headers["Authorization"] = "Bearer " + _API_KEY
    return headers


_helpers = threading.local()


def _close_helper():
    conn = getattr(_helpers, "conn", None)
    if conn:
        conn.close()
        _helpers.conn = None
        _helpers.identity = None


def _helper(port, path, payload, timeout):
    identity = (port, _API_KEY, timeout)
    if getattr(_helpers, "identity", None) != identity:
        _close_helper()
        _helpers.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        _helpers.identity = identity
    try:
        conn = _helpers.conn
        conn.request("GET" if payload is None else "POST", path, payload, dict(_headers(), Connection="keep-alive"))
        with conn.getresponse() as response:
            if response.status >= 300:
                detail = response.read(2000).decode("utf8", "replace")
                raise RuntimeError(f"{path} returned HTTP {response.status}: {detail}")
            return json.load(response)
    except BaseException:
        _close_helper()
        raise


def api(port, path, body=None, timeout=100):
    url = f"http://127.0.0.1:{port}{path}"
    payload = None if body is None else json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    request = Request(url, data=payload, headers=_headers())
    # Retry only state-independent helpers and deterministic chat quality requests.
    # Completion throughput is retried at the whole-profile level, preserving timing semantics.
    attempts = 3 if path in ("/tokenize", "/detokenize", "/v1/chat/completions") else 1
    for attempt in range(attempts):
        try:
            if _API_KEY and path in ("/tokenize", "/detokenize"):
                return _helper(port, path, payload, timeout)
            with OPENER.open(request, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as error:
            detail = error.read(2000).decode("utf8", "replace").strip()
            raise RuntimeError(f"{path} returned HTTP {error.code}: {detail}") from error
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
                raise ConnectionError(f"{path} ({len(payload) if payload else 0} bytes): {error}") from error
            time.sleep(0.15 * (attempt + 1))


def api_stream(port, path, body, timeout=180):
    """Return (final event, seconds to first content event) for llama.cpp SSE."""
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    request = Request(f"http://127.0.0.1:{port}{path}", data=payload, headers=_headers())
    start = time.perf_counter()
    first_token_s = None
    final = None
    try:
        with OPENER.open(request, timeout=timeout) as response:
            for raw_line in response:
                line = raw_line.decode("utf8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                event = json.loads(data)
                if first_token_s is None and event.get("content"):
                    first_token_s = time.perf_counter() - start
                if event.get("stop") or event.get("timings"):
                    final = event
    except HTTPError as error:
        detail = error.read(2000).decode("utf8", "replace").strip()
        raise RuntimeError(f"{path} returned HTTP {error.code}: {detail}") from error
    if final is None or "timings" not in final:
        raise RuntimeError("Streaming completion ended without final timings")
    if first_token_s is None:
        raise RuntimeError("Streaming completion produced no content event")
    return final, first_token_s


def _battery_sensor():
    try:
        return psutil.sensors_battery()
    except (FileNotFoundError, NotImplementedError):
        # Some hosts expose no power-supply interface at all.
        return None


def battery():
    b = _battery_sensor()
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
            if isinstance(status, list) and status:
                status = status[0]
            if isinstance(status, dict):
                result.update(
                    capacity_mWh=status.get("RemainingCapacity"),
                    discharge_mW=status.get("DischargeRate"),
                )
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return result


_active = threading.local()


@contextlib.contextmanager
def exclusive():
    """Serialize cooperating Bot instances. This never grants a Suite reservation."""
    if managed_gpu("LLM"):
        raise RuntimeError("Managed GPU: external reservation required. No direct benchmark or server start.")
    if getattr(_active, "locked", False):
        yield
        return
    lock = Path.home() / ".llm-autotune-bot.lock"
    with lock.open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Cannot acquire local benchmark lock") from exc
        _active.locked = True
        try:
            yield
        finally:
            _active.locked = False


def preflight(gpu, required, *, port=None, exclusive_load=True):
    """Recheck live identity, free memory and service conflicts before dispatch."""
    if managed_gpu("LLM"):
        raise RuntimeError("Managed GPU: external reservation required")
    for proc in psutil.process_iter(["name"]):
        if (proc.info.get("name") or "").lower() in ("llama-server.exe", "llama-server"):
            raise RuntimeError("Another llama-server is present. No exclusive window confirmed.")
    if port is not None:
        with socket.socket() as sock:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1", port))
    if psutil.virtual_memory().available < 4 * GIB:
        raise RuntimeError("RAM reserve reached")
    if gpu is None:
        return
    live = next((d for d in nvidia_devices() if d["uuid"] == gpu["uuid"]), None)
    if not live or live["index"] != gpu["index"]:
        raise RuntimeError("GPU unavailable or device order changed")
    free, used = live.get("memory.free"), live.get("memory.used")
    if type(free) is not int or free < required or type(used) is not int or used < 0:
        raise RuntimeError(f"VRAM unknown or insufficient: {required} MiB free required")
    if exclusive_load and used > 900:
        raise RuntimeError("GPU already occupied, release existing work first")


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
        self.maximum_temp = min(maximum_temp, int(os.environ.get("LLM_MAX_C", maximum_temp)))
        self.power_cap = int(os.environ.get("LLM_MAX_W", "0"))
        if self.power_cap < 0 or self.maximum_temp <= 0:
            raise ValueError("Invalid temperature or power ceiling")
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
                batt = _battery_sensor()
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
                elif self.gpu and values.get("vram_free_MiB") is None:
                    failure = "VRAM telemetry unavailable"
                elif self.gpu and values["vram_free_MiB"] < self.minimum_vram:
                    failure = "VRAM reserve reached"
                elif values.get("temperature_C") is not None and values["temperature_C"] >= self.maximum_temp:
                    failure = "GPU temperature limit reached"
                elif self.gpu and self.power_cap and (values.get("power_W") is None or values["power_W"] >= self.power_cap):
                    failure = "GPU power limit reached or telemetry unavailable"
                elif values["ac"] is False and not self.allow_battery:
                    failure = "AC disconnected"
                if failure:
                    self.failure = failure
                    if self.child and self.child.poll() is None:
                        self.child.terminate()
                    break
        except Exception as error:
            if not self.stop.is_set():
                self.failure = str(error) or error.__class__.__name__
                if self.child and self.child.poll() is None:
                    self.child.terminate()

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
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)

    def summary(self):
        def measure(key, func):
            values = [r[key] for r in self.rows if r.get(key) is not None]
            return round(func(values), 4) if values else None

        disk = psutil.disk_io_counters()
        end = battery()
        return dict(
            samples=len(self.rows),
            energy_J=sum(
                (a["power_W"] + b["power_W"]) * 0.5 * (b["seconds"] - a["seconds"]) for a, b in zip(self.rows, self.rows[1:], strict=False)
            )
            if len(self.rows) > 1 and all(x.get("power_W") is not None for x in self.rows)
            else None,
            peak_vram_MiB=measure("vram_used_MiB", max),
            min_vram_free_MiB=measure("vram_free_MiB", min),
            min_ram_GiB=measure("ram_free_GiB", min),
            page_growth_GiB=measure("page_growth_GiB", max),
            mean_W=measure("power_W", statistics.mean),
            peak_W=measure("power_W", max),
            peak_C=measure("temperature_C", max),
            battery_start=self.battery_start,
            battery_end=end,
            ssd_read_MiB=(disk.read_bytes - self.disk_start.read_bytes) / 1048576 if disk and self.disk_start else None,
            ssd_write_MiB=(disk.write_bytes - self.disk_start.write_bytes) / 1048576 if disk and self.disk_start else None,
        )


def args_for(exe, port, profile, supported):
    args = [str(exe), "--host", "127.0.0.1", "--port", str(port), "--alias", "autotune"]
    aliases = {
        "spec-draft-model": "model-draft",
        "spec-draft-device": "device-draft",
        "spec-draft-type-k": "cache-type-k-draft",
        "spec-draft-type-v": "cache-type-v-draft",
    }
    normalized = {}
    for key, value in profile.items():
        if key in VOLATILE:
            continue
        canonical = aliases.get(key, key)
        if canonical in normalized and str(normalized[canonical]) != str(value):
            raise ValueError("Conflicting duplicate profile option: " + canonical)
        normalized[canonical] = value
    value_options = {
        "flash-attn",
        "fit",
        "lazy-mode",
        "load-mode",
        "spec-type",
        "split-mode",
    }
    for key, value in normalized.items():
        allowed_prefixes = (
            "cache-",
            "spec-",
            "draft-",
            "moe-",
            "cpu-moe",
            "n-cpu-moe",
            "threads",
            "gpu-layers",
            "n-gpu-layers",
            "fit",
            "kv-",
            "no-kv-",
            "temp",
            "top-",
            "min-p",
            "repeat-",
            "presence-",
            "frequency-",
            "reasoning",
        )
        allowed = {
            "model",
            "mmproj",
            "mmproj-device",
            "mmproj-offload",
            "no-mmproj-offload",
            "lora",
            "device",
            "device-draft",
            "model-draft",
            "ctx-size",
            "batch-size",
            "ubatch-size",
            "parallel",
            "flash-attn",
            "load-mode",
            "lazy-mode",
            "mmap",
            "no-mmap",
            "split-mode",
            "tensor-split",
            "main-gpu",
            "override-tensor",
            "embeddings",
            "embedding",
            "reranking",
            "rerank",
            "pooling",
            "seed",
            "jinja",
            "chat-template-kwargs",
            "grammar",
            "json-schema",
            "samplers",
            "sampler-seq",
            "ignore-eos",
            "n-predict",
            "predict",
        }
        if key not in allowed and not key.startswith(allowed_prefixes):
            raise ValueError("Unsupported profile option: " + key)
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
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*", key) or str(value).startswith("--") or "\n" in str(value) or "\r" in str(value):
            raise ValueError("Invalid argument in local profile")
        flag = key
        if key in PATH_KEYS and not Path(value).is_file():
            raise FileNotFoundError("Profile file not found: " + str(value))
        text = str(value).lower()
        if text in ("true", "false") and key not in value_options:
            if key == "mmap" and text == "false":
                flag = "no-mmap"
            elif key == "no-mmap" and text == "false":
                flag = "mmap"
            elif text == "false":
                continue
            if flag not in supported:
                raise ValueError("Runtime does not support --" + flag)
            args.append("--" + flag)
            continue
        if flag not in supported:
            raise ValueError("Runtime does not support --" + key)
        args.append("--" + flag)
        args.append(str(value))
    return args


def chat(port, text, attachment=None, limit=96, seed=42):
    content = text if attachment is None else [{"type": "text", "text": text}, attachment]
    data = api(
        port,
        "/v1/chat/completions",
        dict(
            model="autotune",
            messages=[dict(role="user", content=content)],
            temperature=0,
            seed=seed,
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
        try:
            output, _ = chat(port, prompt)
        except Exception as error:
            tests.append(dict(task=purpose, correct=None, answer="", error=str(error)))
            continue
        if purpose.startswith("coding"):
            try:
                cleaned = re.sub(r"^```(?:python)?\s*|\s*```$", "", output.strip(), flags=re.I)
                tree = ast.parse(cleaned)
                expected = ast.parse(answer)
                correct = ast.dump(tree, include_attributes=False) == ast.dump(expected, include_attributes=False)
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
            "image_url": {"url": f"data:{mime};base64," + base64.b64encode(image.read_bytes()).decode()},
        }
        try:
            output, _ = chat(port, vision_prompt, attachment, limit=128)
            tests.append(
                dict(
                    task="vision",
                    correct=all(w.casefold() in output.casefold() for w in vision_expected),
                    answer=output[:250],
                )
            )
        except Exception as error:
            tests.append(dict(task="vision", correct=None, answer="", error=str(error)))
    return tests


def encode(port, text):
    return api(port, "/tokenize", dict(content=text, add_special=False, parse_special=True))["tokens"]


def text_probe(port, size, generated, repeats, monitor):
    if size < 1 or generated < 1 or repeats < 1:
        raise ValueError("Prompt size, generated tokens and repeats must be positive")
    # Fixed length controlled corpus; generated token count is explicit and verified.
    raw = "".join(
        f"Line {i}: station {i % 47}, connecting trains {i % 7}, dwell time {1 + i % 4} minutes.\n" for i in range(max(500, size // 8))
    )
    suffix = encode(port, "\nWrite a technical explanation of railway timetable scheduling.\n")
    prefix = encode(port, "Reference timetable:\n")
    filler = encode(port, raw)
    ids = prefix + filler[: size - len(prefix) - len(suffix)] + suffix
    if len(ids) != size:
        raise ValueError(f"Cannot construct an exact {size}-token prompt")
    results = []
    for _i in range(repeats):
        start = time.perf_counter()
        data, ttft_s = api_stream(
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
                stream=True,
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
        prefill_rate = float(timing["prompt_per_second"])
        if not (rate > 0 and prefill_rate > 0) or rate == float("inf") or prefill_rate == float("inf"):
            raise RuntimeError("Invalid timing values returned by runtime")
        if pp != size or tg != generated or cached or data.get("truncated"):
            raise RuntimeError(f"Unmatched token workload: {pp}/{tg}/{cached}")
        results.append(
            dict(
                prompt_tokens=pp,
                output_tokens=tg,
                prefill_ms=timing.get("prompt_ms"),
                decode_ms=timing.get("predicted_ms"),
                prefill_tok_s=prefill_rate,
                decode_tok_s=rate,
                seconds_per_token=1 / rate,
                ttft_s=ttft_s,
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
            (f"{i % 97} {i % 53} {i % 31} a b c d e f g" if size >= 16384 else f"Shelf {i:04d} contains {i % 13} boxes of ceramic cups.")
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

        def message(n, requirement=requirement, suffix=suffix):
            lines = [f"# {i % 97} {i % 53} {i % 31} a b c d e f g" for i in range(n)]
            middle = n // 2 if not outcomes else n // 4
            return "\n".join(lines[:middle]) + "\n" + requirement + "\n".join(lines[middle:]) + suffix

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
        try:
            results.append(_specialist_once(port, role, monitor, audio, lines, start))
        except Exception as error:
            monitor.check()
            results.append(dict(seconds=time.perf_counter() - start, correct=False, answer="", error=str(error)))
    return results


def _specialist_once(port, role, monitor, audio, lines, start):
    if role == "embedding":
        d = api(port, "/v1/embeddings", dict(model="autotune", input=lines))
        embeddings = [r["embedding"] for r in d["data"]]
        correct = (
            len(embeddings) == 4
            and bool(embeddings[0])
            and all(len(vector) == len(embeddings[0]) for vector in embeddings)
            and all(
                isinstance(value, (int, float)) and value == value and abs(value) != float("inf")
                for vector in embeddings
                for value in vector
            )
        )
    elif role == "rerank":
        d = api(
            port,
            "/v1/rerank",
            dict(model="autotune", query="When does the station open?", documents=lines),
        )
        indices = [r["index"] for r in d["results"]]
        correct = indices[:1] == [0] and sorted(indices) == [0, 1, 2, 3]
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
        answer, _ = chat(port, "Transcribe this audio exactly. Language: English.", attachment, 96)
        correct = all(k in answer.casefold() for k in ("blue", "train", "station", "morning"))
    else:
        raise ValueError(role)
    monitor.check()
    return dict(
        seconds=time.perf_counter() - start,
        correct=correct,
        answer=answer[:250]
        if role == "asr"
        else str([x.get("index") for x in d["results"]])
        if role == "rerank"
        else str([len(x["embedding"]) for x in d["data"]]),
    )


@exclusive()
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
    runtime_version=None,
    gpu_uuid=None,
    device_state=None,
    probe=None,
):
    status = on_status or (lambda phase, **metrics: None)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    profile = candidate["profile"]
    if "lora" in profile:
        from .lab import guard_adapter

        guard_adapter(profile)
    if minimum_vram < 100 or not 0 <= warmups <= 5:
        raise ValueError("Invalid memory reserve or warmup count")
    if repeats < 1 or generated < 1 or any(size < 1 for size in prompt_sizes):
        raise ValueError("Prompt sizes, generated tokens and repeats must be positive")
    result = {
        **candidate,
        "warmups": warmups,
        "minimum_vram": minimum_vram,
        "repeats": repeats,
        "generated": generated,
        "prompt_sizes": list(prompt_sizes),
        "runtime_version": runtime_version,
        "gpu_uuid": gpu_uuid or (gpu or {}).get("uuid"),
        "device_state": device_state,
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
    global _API_KEY
    if "api-key" not in supported:
        raise ValueError("Runtime does not support --api-key; server identity cannot be verified")
    _API_KEY = secrets.token_urlsafe(32)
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
        preflight(gpu, minimum_vram + 512, port=port)
        with monitor:
            try:
                keep_env = {
                    "PATH",
                    "SYSTEMROOT",
                    "WINDIR",
                    "TEMP",
                    "TMP",
                    "LOCALAPPDATA",
                    "APPDATA",
                    "USERPROFILE",
                    "NUMBER_OF_PROCESSORS",
                    "PROCESSOR_ARCHITECTURE",
                    "PROCESSOR_IDENTIFIER",
                    "PROCESSOR_LEVEL",
                    "PROCESSOR_REVISION",
                }
                env = {
                    key: value
                    for key, value in os.environ.items()
                    if key.upper() in keep_env or key.upper().startswith(("CUDA_", "NVIDIA_", "GGML_"))
                }
                env.pop("SSLKEYLOGFILE", None)
                runtime_profile = dict(profile)
                if gpu and str(profile.get("device", "")).startswith("CUDA"):
                    for field in ("device", "mmproj-device", "spec-draft-device", "device-draft"):
                        if field in runtime_profile:
                            runtime_profile[field] = "CUDA0"
                args = args_for(exe, port, runtime_profile, supported) + [
                    "--api-key",
                    _API_KEY,
                ]
                # Restrict the backend to the selected physical NVIDIA UUID, not the current Vulkan order.
                if gpu and str(profile.get("device", "")).startswith("CUDA"):
                    env["CUDA_VISIBLE_DEVICES"] = gpu["uuid"]
                with (directory / "server.log").open("wb") as log:
                    monitor.check()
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
                                    # /health may bypass auth; /v1/models proves this is our server.
                                    models = api(port, "/v1/models", timeout=2)
                                    ids = [row.get("id") for row in models.get("data", [])]
                                    if "autotune" not in ids:
                                        raise RuntimeError("Loopback server identity mismatch")
                                    break
                            except OSError:
                                pass
                            except RuntimeError as error:
                                # llama.cpp returns HTTP 503 while the model is loading.
                                if "HTTP 503" not in str(error):
                                    raise
                            time.sleep(0.25)
                        result["load_s"] = time.perf_counter() - start
                        status("Model loaded", load=result["load_s"])
                        if probe is not None:
                            result["probe"] = probe(port, monitor)
                        elif role in ("embedding", "rerank", "asr"):
                            status("Specialist quality and latency")
                            result["special"] = specialist(port, role, monitor, audio)
                        else:
                            ctx = int(profile.get("ctx-size", "8192"))
                            if candidate.get("evaluate_fixtures"):
                                from .evaluations import execute_fixtures

                                result["requests"] = execute_fixtures(port, ctx, monitor, directory)
                            for size in prompt_sizes:
                                if size + generated < ctx:
                                    if warmups:
                                        status(f"Warm-up · {size} tokens")
                                        text_probe(port, size, generated, warmups, monitor)
                                    status(f"Prompt {size} tokens · generating {generated} tokens")
                                    result["speed"].extend(text_probe(port, size, generated, repeats, monitor))
                                    latest = result["speed"][-1]
                                    status(
                                        "Generation measured",
                                        decode=latest["decode_tok_s"],
                                        prefill=latest["prefill_tok_s"],
                                        output=latest["output_tokens"],
                                    )
                            if not result["speed"]:
                                raise RuntimeError("None of the configured prompt sizes fit the context")
                            status("Prefix cache test")
                            try:
                                result["cache"] = cache_probe(port, monitor)
                            except Exception as error:
                                monitor.check()
                                result["cache"] = []
                                result["cache_error"] = str(error)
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
                                    result["needle"] = needle_probe(port, min(needle_tokens, ctx - 64), monitor)
                                except (OSError, ValueError, KeyError) as error:
                                    monitor.check()
                                    result["needle"] = {
                                        "target_tokens": min(needle_tokens, ctx - 64),
                                        "correct": None,
                                        "error": str(error),
                                    }
                                if min(needle_tokens, ctx - 64) >= 17000 and result["needle"].get("correct") is not None:
                                    status("Long-context coding test")
                                    try:
                                        result["long_coding"] = long_coding_probe(port, min(needle_tokens, ctx - 64), monitor)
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
        IndexError,
        TypeError,
        AttributeError,
        ArithmeticError,
        subprocess.SubprocessError,
    ) as error:
        result.update(status="failed", error=str(error))
    finally:
        _close_helper()
        _API_KEY = None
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
        # Count actual device model buffers, never a requested device or a Torch build.
        allocations = re.findall(
            r"^.*?\b(CUDA\d+|Vulkan\d+|ROCm\d+|Metal|CPU)\s+model buffer size\s*=\s*([0-9]+(?:\.[0-9]+)?) MiB",
            log,
            re.MULTILINE,
        )
        result["llama_backend_buffers"] = sorted({dev for dev, size in allocations if float(size) > 0})
        result["resolved"] = {
            "context_slot": int(slots[-1]) if slots else None,
            "moe_cache_MiB": float(resolved_cache[-1]) if resolved_cache else None,
        }
        if result["status"] == "success" and slots and int(slots[-1]) < int(profile.get("ctx-size", "0")):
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

    def workload_key(x):
        return (x.get("prompt_tokens"), x.get("output_tokens"), x.get("cached", 0))

    def throughput(r, key):
        groups = {}
        for x in r.get("speed", []):
            groups.setdefault(workload_key(x), []).append(x[key])
        if not groups:
            return 0
        return statistics.median(statistics.median(values) for values in groups.values())

    def completeness(r):
        return len({workload_key(x) for x in r.get("speed", [])})

    def comfortable(r):
        t = r["telemetry"]
        return (
            (t["min_vram_free_MiB"] is not None and t["min_vram_free_MiB"] >= reserve)
            and t["min_ram_GiB"] >= 4
            and t.get("page_growth_GiB", 0) <= 0.5
        )

    baseline = next((r for r in rows if r.get("label") == "baseline"), rows[0])
    baseline_quality = {x["task"]: x["correct"] for x in baseline.get("quality", [])}
    comparable = [
        r
        for r in rows
        if not any(
            was and not next((k["correct"] for k in r.get("quality", []) if k["task"] == task), False)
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
                completeness(r),
                quality(r),
                throughput(r, "decode_tok_s"),
                throughput(r, "prefill_tok_s"),
            ),
            "speed": lambda r: (completeness(r), throughput(r, "decode_tok_s")),
            "coding": lambda r: (
                completeness(r),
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
                r.get("needle", {}).get("prompt_tokens", 0) if r.get("needle", {}).get("correct") else 0,
                int(r["profile"].get("ctx-size", 0)),
                throughput(r, "prefill_tok_s"),
            ),
        }
        if any(any(x["task"] == "vision" for x in r.get("quality", [])) for r in pool):
            scores["vision"] = lambda r: (
                any(x["task"] == "vision" for x in r.get("quality", [])),
                quality(r, "vision"),
                completeness(r),
                throughput(r, "decode_tok_s"),
            )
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
