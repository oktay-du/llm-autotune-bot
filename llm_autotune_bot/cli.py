"""LLM Autotune Bot: discover models and test local llama.cpp settings."""

from __future__ import annotations

import argparse
import copy
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import psutil
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from . import suite
from .benchmark_display import BenchmarkDisplay
from .cli_suite import handle_suite_command
from .core import (
    PATH_KEYS,
    atomic_json,
    candidate_profiles,
    classify,
    command,
    default_roots,
    device_list,
    discover,
    fingerprint,
    gguf_header,
    nvidia_devices,
    options,
    read_ini,
    seed_profile,
)
from .profile_report import (
    CATEGORIES,
    categories_text,
    collect,
    config_values,
    explain,
    export_report,
    model_groups,
    model_table,
    review_result,
    run_table,
    top_table,
    top_three,
)
from .runtime import args_for, exclusive, measure, rank

HERE = Path(__file__).parent.resolve()
CONSOLE = Console(
    theme=Theme(
        {
            "prompt": "bright_green",
            "prompt.choices": "green",
            "prompt.default": "white",
            "repr.number": "bright_green",
            "repr.str": "white",
        }
    )
)
REPORT_PATH = HERE / "all-profiles.ini"
REPORT_CATALOG = {}
REPORT_DIRS = []


class SafetyStop(RuntimeError):
    """A safety limit stopped the current plan; do not continue with more models."""


def csv_safe(value):
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def workload_median(speed, key):
    import statistics

    groups = {}
    for point in speed:
        workload = (point.get("prompt_tokens"), point.get("output_tokens"), point.get("cached", 0))
        groups.setdefault(workload, []).append(point[key])
    if not groups:
        return None
    return statistics.median(statistics.median(values) for values in groups.values())


def now():
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def executable_default():
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    values = [os.environ.get("LLAMA_SERVER"), shutil.which(exe)]
    return next((str(Path(v).resolve()) for v in values if v and Path(v).is_file()), None)


def state_summary(exe, state):
    ram = psutil.virtual_memory()
    nvidia = nvidia_devices()
    probes = []
    for _ in range(3):
        devices = device_list(exe)
        probes.append(devices)
        if not nvidia or any(d["id"].startswith("CUDA") for d in devices):
            break
        time.sleep(0.5)
    intel = [d for d in devices if "intel" in d["name"].lower()]
    return dict(
        state=state,
        executable=str(Path(exe).resolve()),
        boot=psutil.boot_time(),
        ram_GiB=round(ram.total / 1024**3, 2),
        ram_free_GiB=round(ram.available / 1024**3, 2),
        cpu_physical=psutil.cpu_count(logical=False),
        cpu_logical=psutil.cpu_count(),
        devices=devices,
        device_probes=probes,
        nvidia=nvidia,
        intel=intel,
        runtime_version=command(exe, ["--version"]).strip(),
    )


def display_hardware(snapshot):
    table = Table(box=None, show_header=False, pad_edge=False)
    table.add_column(style="bright_green", width=19)
    table.add_column()
    table.add_row(
        "System RAM", f"{snapshot['ram_free_GiB']:.1f} / {snapshot['ram_GiB']:.1f} GiB available"
    )
    table.add_row(
        "CPU", f"{snapshot['cpu_physical']} physical · {snapshot['cpu_logical']} logical cores"
    )
    for d in snapshot["devices"]:
        table.add_row(d["id"], f"{d['name']}  · {d['total_MiB']} MiB  · {d['free_MiB']} free")
    table.add_row("llama-server", snapshot.get("executable", "unknown"))
    table.add_row("Run label", str(snapshot["state"]))
    CONSOLE.print(Panel(table, title="Hardware & runtime", border_style="bright_green"))


def model_row(path):
    path = Path(path).resolve()
    meta = gguf_header(path)
    arch = meta.get("general.architecture", "")
    if not isinstance(arch, str):
        arch = ""
    prefix = arch + "."
    display_name = meta.get("general.name")
    return dict(
        path=str(path),
        name=display_name if isinstance(display_name, str) and display_name else path.stem,
        filename=path.name,
        role=classify(path, meta),
        architecture=arch,
        size_bytes=path.stat().st_size,
        context=meta.get(prefix + "context_length"),
        layers=meta.get(prefix + "block_count"),
        experts=meta.get(prefix + "expert_count"),
    )


def read_catalog(path):
    if not path:
        return {"models": [], "recommendations": []}
    path = Path(path).expanduser()
    if not path.is_file():
        raise ValueError(f"Catalog not found: {path}")
    catalog = json.loads(path.read_text("utf8"))
    if not isinstance(catalog, dict):
        raise ValueError("Catalog must be a JSON object")
    for key in ("models", "recommendations"):
        if key in catalog and not isinstance(catalog[key], list):
            raise ValueError(f"Catalog field {key} must be a list")
    catalog.setdefault("models", [])
    catalog.setdefault("recommendations", [])
    return catalog


def choose_table(items, title, fields):
    page = 0
    page_size = 14
    while True:
        start = page * page_size
        table = Table(
            title=f"{title} · {len(items)} · page {page + 1}/{max(1, (len(items) + page_size - 1) // page_size)}",
            border_style="bright_green",
            header_style="bold bright_green",
        )
        table.add_column("#", justify="right", style="bright_green")
        for name, _ in fields:
            table.add_column(name, overflow="fold")
        for i, row in enumerate(items[start : start + page_size], start + 1):
            table.add_row(str(i), *[Text(str(get(row))) for _, get in fields])
        CONSOLE.print(table)
        choice = (
            Prompt.ask("Number selects · N next · P previous · Q back", default="q").strip().lower()
        )
        if choice == "q":
            return None
        if choice == "n":
            page = min(page + 1, max(0, (len(items) - 1) // page_size))
            continue
        if choice == "p":
            page = max(0, page - 1)
            continue
        if choice.isdigit() and 1 <= int(choice) <= len(items):
            return items[int(choice) - 1]
        CONSOLE.print("[yellow]Choose one of the displayed numbers.[/]")


def select_models(inventory, devices=False):
    eligible = (
        inventory
        if devices
        else [r for r in inventory if r["role"] in ("text", "embedding", "rerank", "asr")]
    )
    if not eligible:
        return []
    enabled = set(range(len(eligible)))
    cursor = 0

    def table():
        screen = Table(
            title=f"Select {'GPUs' if devices else 'models'} · {len(enabled)}/{len(eligible)} enabled",
            border_style="green",
            header_style="bold bright_green",
        )
        for column in (
            ("On", "GPU", "Backend", "GiB") if devices else ("On", "Model", "Folder", "Role", "GiB")
        ):
            screen.add_column(column, overflow="fold")
        size = max(5, min(14, CONSOLE.height - 10))
        first = max(0, min(cursor - size // 2, len(eligible) - size))
        for index, row in enumerate(eligible[first : first + size], first):
            selected = index in enabled
            mark = "[x]" if selected else "[ ]"
            style = "bold bright_green" if index == cursor else "white" if selected else "dim"
            cells = [Text(("› " if index == cursor else "  ") + mark), row["filename"]]
            if not devices:
                cells.append(str(Path(row["path"]).parent))
            cells += [row["role"], f"{row['size_bytes'] / 1024**3:.2f}"]
            screen.add_row(*cells, style=style)
        return Panel(
            screen,
            title="GPU selection" if devices else "Model selection",
            subtitle="↑ ↓ navigate · Enter/Space toggle · A all · N none · S start · Q cancel",
            border_style="green",
        )

    if os.name == "nt" and CONSOLE.is_terminal and sys.stdin.isatty():
        import msvcrt

        with Live(
            get_renderable=table, console=CONSOLE, auto_refresh=False, transient=True
        ) as live:
            live.refresh()
            while True:
                key = msvcrt.getwch()
                if key in ("\x00", "\xe0"):
                    arrow = msvcrt.getwch()
                    if arrow == "H":
                        cursor = max(0, cursor - 1)
                    elif arrow == "P":
                        cursor = min(len(eligible) - 1, cursor + 1)
                elif key in ("\r", " "):
                    if cursor in enabled:
                        enabled.remove(cursor)
                    else:
                        enabled.add(cursor)
                elif key.lower() == "a":
                    enabled = set(range(len(eligible)))
                elif key.lower() == "n":
                    enabled.clear()
                elif key.lower() == "s":
                    break
                elif key.lower() == "q":
                    return []
                live.refresh()
    else:
        for i, row in enumerate(eligible, 1):
            CONSOLE.print(f"[green]{i:3}[/]  [x] {row['filename']} ({row['role']})")
        raw = (
            Prompt.ask(
                "Enter = all; or enter numbers separated by commas; Q cancels", default="all"
            )
            .strip()
            .lower()
        )
        if raw == "q":
            return []
        if raw != "all":
            values = [v.strip() for v in raw.split(",") if v.strip()]
            invalid = [
                v for v in values if not v.isdigit() or not 1 <= int(v) <= len(eligible)
            ]
            if invalid or not values:
                raise ValueError("Invalid selection: " + ", ".join(invalid or [raw]))
            enabled = {int(v) - 1 for v in values}
    return [r for i, r in enumerate(eligible) if i in enabled]


def quick_test(args, exe, snapshot, catalog, inventory=None, roots=None):
    searched = [Path(x) for x in (roots or args.model_dir or [])]
    if not searched:
        searched = [p for p in default_roots() if p.is_dir()]
    if inventory is None:
        with CONSOLE.status("Finding one small text model…"):
            inventory = discover(searched)
    models = [r for r in inventory if r["role"] == "text"]
    if not models:
        where = "; ".join(str(p) for p in searched) or "no model folder"
        raise ValueError(f"No local text GGUF model found in: {where}")
    model = min(models, key=lambda r: r["size_bytes"])
    ids = [
        r
        for r in catalog.get("models", [])
        if Path(r["profile"]["model"]) == Path(model["path"]) and "mmproj" not in r["profile"]
    ]
    if ids:
        name = ids[0]["model"]
        base = import_profile(catalog, name, "text", snapshot["state"])
    else:
        name = Path(model["path"]).stem
        base = seed_profile(model, options(exe)[0], "CUDA0")
    base["device"] = "CUDA0"
    requested = max(4096, ((args.needle + 512 + 1023) // 1024) * 1024) if args.needle else 4096
    if model.get("context") and requested > int(model["context"]):
        raise ValueError("Selected small model does not support requested context")
    base["ctx-size"] = str(requested)
    args.generated = 64
    args.prompt_sizes = [512, 1024]
    args.repeats = 1
    CONSOLE.print(f"[bright_green]Quick test[/] · {name} · up to three short cache configurations")
    candidates = [
        c
        for c in candidate_profiles(base, options(exe)[0], model, limit=None)
        if c["label"] in ("baseline", "KV q4_0", "KV q8_0", "KV f16")
    ][: min(3, args.max_candidates or 3)]
    plan = create_plan(exe, snapshot, model, name, candidates, settings(args))
    target = Path(args.output) / f"quick-{name}-{snapshot['state']}-{now()}"
    if args.plan_only:
        atomic_json(Path(str(target) + ".json"), plan)
        return None
    return run_plan(exe, snapshot, plan, target)


def gpu_targets(snapshot):
    targets = []
    cuda_names = {d["name"] for d in snapshot["devices"] if d["id"].startswith("CUDA")}
    for device in snapshot["devices"]:
        if device["id"].startswith("Vulkan") and device["name"] in cuda_names:
            continue
        target = dict(device)
        if device["id"].startswith("CUDA"):
            index = int(device["id"][4:])
            gpu = next(
                (
                    x
                    for x in snapshot["nvidia"]
                    if x["index"] == index and x["name"] == device["name"]
                ),
                None,
            )
            if not gpu:
                continue
            target["uuid"] = gpu["uuid"]
        targets.append(target)
    return targets


def choose_devices(args, snapshot):
    targets = gpu_targets(snapshot)
    if args.gpu:
        if len(set(args.gpu)) != len(args.gpu):
            raise ValueError("Duplicate GPU selection")
        if "all" in args.gpu and len(args.gpu) > 1:
            raise ValueError("Use --gpu all on its own")
        selected = (
            targets
            if "all" in args.gpu
            else [x for x in targets if x["id"] in args.gpu or x.get("uuid") in args.gpu]
        )
        if len(selected) != (len(targets) if "all" in args.gpu else len(args.gpu)):
            raise ValueError("Selected GPU is unavailable")
    else:
        display = [
            dict(
                x,
                filename=f"{x['id']}  {x['name']}",
                role="CUDA" if x.get("uuid") else "Vulkan / shared RAM telemetry",
                size_bytes=x["total_MiB"] * 1024**2,
            )
            for x in targets
        ]
        selected = select_models(display, devices=True)
    args.gpu_selection = [{k: x[k] for k in ("id", "name", "uuid") if k in x} for x in selected]
    return bool(selected)


def select_gpu(snapshot, index=0, expected_uuid=None):
    if not snapshot["nvidia"]:
        raise RuntimeError(
            "Live CUDA trials require NVIDIA telemetry. Other llama.cpp devices are listed but need a backend-specific telemetry adapter."
        )
    gpu = next(
        (
            x
            for x in snapshot["nvidia"]
            if (x["uuid"] == expected_uuid if expected_uuid else x["index"] == index)
        ),
        None,
    )
    if not gpu:
        raise ValueError("NVIDIA GPU index unavailable")
    if not any(
        d["name"] == gpu["name"] and d["id"].startswith("CUDA") for d in snapshot["devices"]
    ):
        raise RuntimeError("No matching CUDA runtime device")
    return gpu


def import_profile(catalog, model_id, purpose, state):
    recs = [
        r
        for r in catalog.get("recommendations", [])
        if r["model"] == model_id and r["purpose"] == purpose and r["device_state"] == state
    ]
    if recs:
        return dict(recs[0]["profile"])
    matches = [
        r for r in catalog.get("models", []) if r["id"] == model_id or r["model"] == model_id
    ]
    if matches:
        return dict(matches[0]["profile"])
    raise ValueError(f"No measured profile for {model_id}")


def asset_stat(path):
    path = Path(path)
    path.stat()
    # Record split shards, not only the first GGUF file.
    import re

    match = re.search(r"-00001-of-(\d{5})\.gguf$", path.name, re.I)
    if match:
        total = int(match.group(1))
        paths = [
            path.parent / (path.name[: match.start()] + f"-{index:05d}-of-{match.group(1)}.gguf")
            for index in range(1, total + 1)
        ]
        missing = [str(p) for p in paths if not p.is_file()]
        if missing:
            raise FileNotFoundError("Missing GGUF shard: " + missing[0])
    else:
        paths = [path]
    return {str(p): dict(size=p.stat().st_size, mtime_ns=p.stat().st_mtime_ns) for p in paths}


def create_plan(exe, snapshot, model, model_id, candidates, settings):
    assets = {}
    for candidate in candidates:
        for k, v in candidate["profile"].items():
            if k in PATH_KEYS:
                assets.update(asset_stat(v))
    for fixture in (settings.get("vision_image"), settings.get("audio")):
        if fixture:
            assets.update(asset_stat(fixture))
    with Path(exe).open("rb") as f:
        binary = hashlib.file_digest(f, "sha256").hexdigest()
    protocol = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (
            HERE / "core.py",
            HERE / "runtime.py",
            HERE / "cli.py",
            HERE / "profile_report.py",
            HERE / "benchmark_display.py",
        )
    }
    runtime_assets = {}
    for component in (
        "llama-server-impl.dll",
        "llama.dll",
        "ggml.dll",
        "ggml-cuda.dll",
        "libllama.so",
        "libggml-cuda.so",
    ):
        component_path = Path(exe).resolve().parent / component
        if component_path.is_file():
            runtime_assets[component] = dict(
                size=component_path.stat().st_size, mtime_ns=component_path.stat().st_mtime_ns
            )
    return dict(
        schema=1,
        protocol=protocol,
        runtime_assets=runtime_assets,
        created=now(),
        model=model,
        model_id=model_id,
        hardware=snapshot,
        settings=settings,
        candidates=candidates,
        assets=assets,
        exe_sha256=binary,
    )


def verify_plan(plan, exe):
    for name, digest in plan.get("protocol", {}).items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError("Benchmark source changed: " + name)
    with Path(exe).open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != plan["exe_sha256"]:
            raise RuntimeError("Runtime executable changed since plan creation")
    for name, s in plan.get("runtime_assets", {}).items():
        p = Path(exe).resolve().parent / name
        actual = p.stat()
        if actual.st_size != s["size"] or actual.st_mtime_ns != s["mtime_ns"]:
            raise RuntimeError("Runtime component changed: " + name)
    for p, s in plan["assets"].items():
        actual = Path(p).stat()
        if actual.st_size != s["size"] or actual.st_mtime_ns != s["mtime_ns"]:
            raise RuntimeError("Model asset changed: " + p)


def run_plan(exe, snapshot, plan, output, refine=0):
    verify_plan(plan, exe)
    supported, help_text = options(exe)
    selected = plan["settings"].get("gpu_selection") or []
    if len(selected) > 1:
        for entry in selected:
            child = copy.deepcopy(plan)
            child["settings"]["gpu_selection"] = [entry]
            run_plan(exe, snapshot, child, Path(str(output) + "-" + entry["id"]), refine)
        return output
    if selected:
        requested = selected[0]
        options_now = gpu_targets(snapshot)
        target = next(
            (
                x
                for x in options_now
                if x.get("uuid") == requested.get("uuid")
                and requested.get("uuid")
                or not requested.get("uuid")
                and x["id"] == requested["id"]
                and x["name"] == requested["name"]
            ),
            None,
        )
        if target is None and not requested.get("uuid"):
            same = [x for x in options_now if x["name"] == requested["name"] and not x.get("uuid")]
            if len(same) == 1:
                target = same[0]
        if target is None:
            raise RuntimeError("Selected physical GPU unavailable")
        gpu = next((x for x in snapshot["nvidia"] if x["uuid"] == target.get("uuid")), None)
        device = target["id"]
    else:
        expected = next(
            (
                d["uuid"]
                for d in plan["hardware"]["nvidia"]
                if d["index"] == plan["settings"].get("gpu_index", 0)
            ),
            None,
        )
        gpu = select_gpu(snapshot, plan["settings"].get("gpu_index", 0), expected_uuid=expected)
        device = f"CUDA{gpu['index']}"
    from .gpu_state import scan

    tensor = scan(gpu["index"])["tensor"] if gpu else {"state":"unknown"}
    snapshot = dict(snapshot, tensor=tensor)
    settings = plan["settings"]
    state = snapshot["state"]
    if tensor["state"] in ("locked", "unlocked"):
        state += " / tensor-" + tensor["state"]
    role = plan["model"]["role"]
    model_id = plan["model_id"]
    out = Path(output)
    out.mkdir(parents=True, exist_ok=False)
    atomic_json(out / "plan.json", plan)
    atomic_json(out / "hardware.json", snapshot)
    atomic_json(out / "llama-options.json", supported)
    (out / "llama-help.txt").write_text(help_text, "utf8")
    frozen = out / "protocol-source"
    frozen.mkdir(exist_ok=True)
    for name in ("cli.py", "core.py", "runtime.py", "profile_report.py", "benchmark_display.py"):
        shutil.copy2(HERE / name, frozen / name)
    results = []
    safety_error = None
    candidates = plan["candidates"]
    completed = set()
    realized = []
    with exclusive(), BenchmarkDisplay(CONSOLE, f"{model_id} · {device}", len(candidates), state) as display:
        rounds = [candidates]
        for round_number, group in enumerate(rounds):
            for candidate in group:
                profile = dict(candidate["profile"], device=device)
                for field in ("mmproj-device", "spec-draft-device", "device-draft"):
                    if field in profile:
                        profile[field] = device
                candidate = {
                    **candidate,
                    "profile": profile,
                    "fingerprint": fingerprint(profile),
                }
                if candidate["fingerprint"] in completed:
                    continue
                completed.add(candidate["fingerprint"])
                display.begin(candidate["label"], candidate["profile"])
                result = measure(
                    exe,
                    candidate,
                    role,
                    supported,
                    gpu,
                    out / f"{len(results) + 1:03d}-{candidate['fingerprint']}",
                    prompt_sizes=settings["prompt_sizes"],
                    generated=settings["generated"],
                    repeats=settings["repeats"],
                    needle_tokens=settings.get("needle_tokens", 0),
                    vision_image=settings.get("vision_image"),
                    vision_prompt=settings.get("vision_prompt"),
                    vision_expected=settings.get("vision_expected"),
                    audio=settings.get("audio"),
                    warmups=settings.get("warmups", 0),
                    minimum_vram=settings.get("minimum_vram", 256),
                    on_status=display.status,
                    runtime_version=snapshot.get("runtime_version"),
                    gpu_uuid=(gpu or {}).get("uuid"),
                    device_state=state,
                )
                if result["status"] == "failed" and any(
                    x in str(result.get("error", "")).lower()
                    for x in (
                        "10054",
                        "connection reset",
                        "remote end closed",
                        "connection aborted",
                    )
                ):
                    first_error = result["error"]
                    results.append(result)
                    atomic_json(out / "results.json", results)
                    display.status("Transient local connection reset; retrying")
                    result = measure(
                        exe,
                        candidate,
                        role,
                        supported,
                        gpu,
                        out / f"{len(results) + 1:03d}-{candidate['fingerprint']}-retry",
                        prompt_sizes=settings["prompt_sizes"],
                        generated=settings["generated"],
                        repeats=settings["repeats"],
                        needle_tokens=settings.get("needle_tokens", 0),
                        vision_image=settings.get("vision_image"),
                        vision_prompt=settings.get("vision_prompt"),
                        vision_expected=settings.get("vision_expected"),
                        audio=settings.get("audio"),
                        warmups=settings.get("warmups", 0),
                        minimum_vram=settings.get("minimum_vram", 256),
                        on_status=display.status,
                        runtime_version=snapshot.get("runtime_version"),
                        gpu_uuid=(gpu or {}).get("uuid"),
                        device_state=state,
                    )
                    result["previous_attempt_error"] = first_error
                    result["attempt"] = 2
                result["tensor_state"] = tensor["state"]
                result = review_result(result, settings.get("vision_expected"))
                results.append(result)
                realized.append(candidate)
                atomic_json(out / "results.json", results)
                atomic_json(out / "replay-plan.json", dict(plan, candidates=realized))
                display.finish(result)
                if result.get("error") in (
                    "AC disconnected",
                    "system RAM reserve reached",
                    "pagefile growth exceeded 512 MiB",
                    "GPU temperature limit reached",
                    "GPU power limit reached or telemetry unavailable",
                    "VRAM reserve reached",
                    "VRAM telemetry unavailable",
                    "GPU already occupied, release existing work first",
                ):
                    safety_error = result["error"]
                    break
            else:
                if round_number == 0 and refine:
                    choices = rank(
                        results, model_id, state, reserve=settings.get("minimum_vram", 256)
                    )
                    best = next((x for x in choices if x["purpose"] == "text"), None)
                    if best:
                        next_round = [
                            c
                            for c in candidate_profiles(
                                best["profile"], supported, plan["model"], limit=None
                            )
                            if c["fingerprint"] not in completed
                        ][:refine]
                        if next_round:
                            rounds.append(next_round)
                            display.total = len(candidates) + len(next_round)
                continue
            break
    with (out / "run-summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        fields = [
            "candidate",
            "note",
            "answer_errors",
            "profile_json",
            "settings_help_json",
            "status",
            "error",
            "prefill_tok_s",
            "decode_tok_s",
            "ttft_s",
            "seconds_per_token",
            "quality_correct",
            "quality_total",
            "allocated_context",
            "resolved_context",
            "resolved_moe_MiB",
            "needle_correct",
            "needle_tokens",
            "needle_error",
            "long_coding_correct",
            "long_coding_total",
            "long_coding_tokens",
            "peak_vram_MiB",
            "min_vram_free_MiB",
            "min_ram_GiB",
            "peak_W",
            "mean_W",
            "page_growth_GiB",
        ]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in results:
            speed = r.get("speed", [])
            quality = r.get("quality", [])
            telemetry = r["telemetry"]
            resolved = r.get("resolved", {})
            needle = r.get("needle", {})
            avg = lambda k, speed=speed: round(workload_median(speed, k), 5) if speed else ""
            writer.writerow(
                dict(
                    candidate=csv_safe(r["label"]),
                    note=csv_safe(r.get("note", "")),
                    answer_errors=json.dumps(r.get("answer_errors", []), ensure_ascii=False),
                    profile_json=json.dumps(config_values(r["profile"]), ensure_ascii=False),
                    settings_help_json=json.dumps(
                        {k: explain(k) for k in config_values(r["profile"])}, ensure_ascii=False
                    ),
                    status=r["status"],
                    error=csv_safe(r.get("error", "")),
                    prefill_tok_s=avg("prefill_tok_s"),
                    decode_tok_s=avg("decode_tok_s"),
                    ttft_s=avg("ttft_s") if speed and "ttft_s" in speed[0] else "",
                    seconds_per_token=avg("seconds_per_token"),
                    quality_correct=sum(x["correct"] for x in quality),
                    quality_total=len(quality),
                    allocated_context=r["profile"].get("ctx-size"),
                    resolved_context=resolved.get("context_slot"),
                    resolved_moe_MiB=resolved.get("moe_cache_MiB"),
                    needle_correct=needle.get("correct"),
                    needle_tokens=needle.get("prompt_tokens"),
                    needle_error=needle.get("error"),
                    long_coding_correct=r.get("long_coding", {}).get("correct"),
                    long_coding_total=r.get("long_coding", {}).get("total"),
                    long_coding_tokens=r.get("long_coding", {}).get("tokens"),
                    **{
                        k: telemetry.get(k)
                        for k in (
                            "peak_vram_MiB",
                            "min_vram_free_MiB",
                            "min_ram_GiB",
                            "peak_W",
                            "mean_W",
                            "page_growth_GiB",
                        )
                    },
                )
            )
    recommended = rank(
        results, model_id, state, reserve=plan["settings"].get("minimum_vram", 256)
    )
    atomic_json(
        out / "summary.json",
        {
            "tensor": tensor,
            "completed": len(results),
            "successful": sum(r["status"] == "success" for r in results),
            "safety_error": safety_error,
            "recommendations": recommended,
        },
    )
    rows = collect(REPORT_CATALOG, [*REPORT_DIRS, out.parent])
    CONSOLE.print(run_table(results))
    if rows:
        CONSOLE.print(top_table(rows, model_id, state))
        CONSOLE.print(f"Combined configuration: {export_report(REPORT_PATH, rows)}")
    CONSOLE.print(
        Panel(
            f"[bright_green]{sum(r['status'] == 'success' for r in results)} successful[/]  /  {len(results)} attempted\n[white]{REPORT_PATH}[/]\nRaw measurements: {out}",
            title="[bold bright_green]BENCHMARK FINISHED[/]",
            border_style="green",
        )
    )
    if safety_error:
        raise SafetyStop(safety_error)
    return out


def settings(args):
    return dict(
        gpu_index=args.gpu_index,
        gpu_selection=getattr(args, "gpu_selection", None),
        warmups=args.warmups,
        minimum_vram=args.vram_reserve,
        prompt_sizes=args.prompt_sizes,
        generated=args.generated,
        repeats=args.repeats,
        needle_tokens=args.needle,
        vision_image=args.vision_image,
        vision_prompt=args.vision_prompt,
        vision_expected=args.vision_expected,
        audio=args.audio,
    )


def prepared_candidates(base, supported, model, args, drafts):
    variations = []
    for item in args.vary:
        key, values = item.split("=", 1)
        variations.append((key.removeprefix("--"), values.split(";")))
    result = candidate_profiles(
        base,
        supported,
        model,
        drafts=drafts,
        contexts=args.contexts or [],
        limit=None,
        variations=variations,
    )
    if getattr(args, "screen", False):
        from .core import screening_profiles
        result = screening_profiles(result, supported, model, args.contexts)
    if args.select:
        required = set(args.select)
        result = [r for r in result if r["label"] in required]
        missing = required - {r["label"] for r in result}
        if missing:
            raise ValueError("Unavailable candidates: " + str(missing))
    elif args.max_candidates:
        result = result[: args.max_candidates]
    if not result:
        raise ValueError("No candidates")
    return result


def drafts_from_catalog(catalog, model):
    found = {}
    for row in catalog.get("models", []):
        if row.get("model") != model:
            continue
        p = row["profile"]
        kind = str(p.get("spec-type", "")).removeprefix("draft-")
        draft = p.get("spec-draft-model") or p.get("model-draft")
        if kind in ("mtp", "dflash", "dflash2") and draft and Path(draft).is_file():
            found.setdefault((kind, draft), (kind, draft, dict(p)))
    return list(found.values())


def tune_all(args, exe, snapshot, catalog, inventory):
    supported, _ = options(exe)
    work = []
    seen = set()
    discovered_paths = {
        str(Path(row["path"]).resolve()).casefold()
        for row in inventory
        if row["role"] in ("text", "embedding", "rerank", "asr")
    }

    def add(model_id, base, model):
        key = (
            str(Path(base["model"]).resolve()).casefold(),
            str(base.get("mmproj", "")).casefold(),
            model["role"],
        )
        if key in seen:
            return
        seen.add(key)
        work.append((model_id, base, model))

    for r in catalog.get("recommendations", []):
        if r["device_state"] != snapshot["state"] or r["purpose"] not in (
            "text",
            "vision",
            "specialist",
        ):
            continue
        base = dict(r["profile"])
        if (
            not Path(base["model"]).is_file()
            or str(Path(base["model"]).resolve()).casefold() not in discovered_paths
        ):
            continue
        model = model_row(base["model"])
        add(r["model"], base, model)
    for model in inventory:
        if model["role"] not in ("text", "embedding", "rerank", "asr"):
            continue
        add(Path(model["path"]).stem, seed_profile(model, supported, "CUDA0"), model)
    CONSOLE.print(
        f"{len(work)} executable model/role combinations selected. Incompatible, adapter, draft and projector files remain in inventory."
    )
    for name, base, model in work:
        if model["role"] == "asr" and not args.audio:
            CONSOLE.print(
                f"[yellow]ASR {name}: WAV fixture required; skipped live trials (prior evidence retained).[/]"
            )
            continue
        local = copy.copy(args)
        base["device"] = "CUDA0"
        drafts = drafts_from_catalog(catalog, name) + [tuple(x.split("=", 1)) for x in args.draft]
        if "mmproj" in base and not args.vision_image:
            CONSOLE.print(
                f"[yellow]{name}: vision projector will load, but provide an image fixture to verify vision quality.[/]"
            )
        try:
            candidates = prepared_candidates(base, supported, model, local, drafts)
            plan = create_plan(exe, snapshot, model, name, candidates, settings(local))
            target = Path(args.output) / f"auto-{name}-{snapshot['state']}-{now()}"
            if args.plan_only:
                atomic_json(Path(str(target) + ".json"), plan)
            else:
                run_plan(exe, snapshot, plan, target, args.refine)
        except SafetyStop as error:
            CONSOLE.print(f"[red]Safety stop: {error}. Remaining models were not started.[/]")
            break
        except (OSError, ValueError, RuntimeError) as error:
            CONSOLE.print(f"[yellow]{name}: {error}[/]")


def merged_recommendations(catalog, directories):
    historical = list(catalog.get("recommendations", []))
    latest = {}
    for directory in directories:
        if not Path(directory).is_dir():
            continue
        for path in sorted(Path(directory).glob("*/summary.json"), key=lambda p: p.stat().st_mtime):
            try:
                for row in json.loads(path.read_text("utf8")).get("recommendations", []):
                    row = dict(row, evidence_source=str(path), protocol="live screening")
                    latest[(row["model"], row["purpose"], row["device_state"])] = row
            except (OSError, ValueError, KeyError):
                continue
    return [dict(row, protocol="matched A/B archive") for row in historical] + list(latest.values())


def recommendation_score(row, purpose):
    metrics = row.get("metrics", {})
    speed = metrics.get("speed", [])
    if speed:
        decode = workload_median(speed, "decode_tok_s")
        prefill = workload_median(speed, "prefill_tok_s")
        tests = metrics.get("quality", [])
        relevant = [
            x for x in tests if purpose not in ("coding", "vision") or x["task"].startswith(purpose)
        ]
        accuracy = sum(x["correct"] for x in relevant) / len(relevant) if relevant else 0
        context = (
            metrics.get("needle", {}).get("prompt_tokens", 0)
            if metrics.get("needle", {}).get("correct")
            else 0
        )
        peak = metrics.get("telemetry", {}).get("peak_vram_MiB") or 0
    else:
        decode = metrics.get("text_decode") or 0
        prefill = metrics.get("text_prefill") or 0
        relevant = metrics.get(
            purpose if purpose in ("coding", "vision") else "verified_quality", {}
        )
        accuracy = relevant.get("correct", 0) / max(1, relevant.get("total", 0))
        context = metrics.get("full_context_verified", 0)
        peak = metrics.get("peak_vram_MiB") or 0
    if purpose == "speed":
        return (decode, prefill, accuracy)
    if purpose == "low-memory":
        return (-peak, accuracy, decode)
    if purpose == "long-context":
        return (context, accuracy, decode)
    if purpose == "specialist":
        return (accuracy, -(metrics.get("special_s") or 0))
    return (accuracy, decode, prefill)


def display_decode(row):
    metrics = row.get("metrics", {})
    speed = metrics.get("speed", [])
    value = workload_median(speed, "decode_tok_s") if speed else metrics.get("text_decode")
    return round(value, 2) if value is not None else "—"


def finish_menu():
    CONSOLE.print(
        Panel(
            "[bright_green]1[/]  Back to model selection menu     [bright_green]0[/]  Close application",
            title="Benchmark report",
            border_style="green",
        )
    )
    return Prompt.ask("Next action", choices=["1", "0"], default="1") == "0"


def interactive(args, exe, snapshot, catalog):
    supported, help_text = options(exe)
    inventory = []
    roots = None
    while True:
        display_hardware(snapshot)
        menu = Table.grid(expand=True, padding=(0, 2))
        menu.add_column(ratio=1)
        menu.add_column(ratio=1)
        menu.add_row(
            "[bold bright_green]DISCOVER & ANALYZE[/]", "[bold bright_green]BENCHMARK & EXPORT[/]"
        )
        menu.add_row(
            "[bright_green]01[/bright_green]  Measured recommendations",
            "[bright_green]03[/bright_green]  Tune selected model",
        )
        menu.add_row(
            "[bright_green]02[/bright_green]  Discover local GGUF models",
            "[bright_green]04[/bright_green]  Replay saved A/B plan",
        )
        menu.add_row(
            "[bright_green]05[/bright_green]  Runtime option catalogue",
            "[bright_green]07[/bright_green]  Tune all discovered models",
        )
        menu.add_row(
            "[bright_green]08[/bright_green]  Model capabilities & top 3",
            "[bright_green]06[/bright_green]  Export combined INI",
        )
        menu.add_row(
            "[bright_green]09[/bright_green]  Quick test: one small model", "[dim]00  Exit[/dim]"
        )
        CONSOLE.print(
            Panel(
                menu,
                title="[bold bright_green]LLM AUTOTUNE BOT[/]",
                subtitle="[green]MODEL FINDER / TUNING / BENCHMARK / QUALITY / KV / SECURITY / COMPARE / HISTORY[/]",
                border_style="green",
            )
        )
        choice = Prompt.ask(
            "Action", choices=["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"], default="2" if not inventory else "3"
        )
        if choice == "0":
            return
        if choice == "1":
            state = Prompt.ask(
                "Evidence state", choices=["baseline", "candidate"], default="baseline"
            )
            purpose = Prompt.ask(
                "Purpose",
                choices=[
                    "text",
                    "coding",
                    "vision",
                    "long-context",
                    "speed",
                    "low-memory",
                    "specialist",
                ],
                default="text",
            )
            records = [
                r
                for r in merged_recommendations(catalog, [Path(args.output)])
                if r["device_state"] == state and r["purpose"] == purpose
            ]
            records.sort(
                key=lambda r: recommendation_score(r, purpose),
                reverse=True,
            )
            selected = choose_table(
                records,
                "Measured A/B profiles",
                [
                    ("Model", lambda r: r["model"]),
                    ("Context", lambda r: r["profile"].get("ctx-size", "—")),
                    ("Decode t/s", display_decode),
                    ("Evidence", lambda r: r.get("protocol", "")),
                    ("Details", lambda r: r["description"]),
                ],
            )
            if selected:
                CONSOLE.print_json(data=selected["profile"])
                Prompt.ask("Enter to return", default="")
        elif choice == "2":
            defaults = [str(p) for p in default_roots() if p.is_dir()]
            text = Prompt.ask(
                "Model folders separated by ; (Enter = standard paths)",
                default=";".join(defaults) or ".",
            )
            roots = [Path(v.strip(' "')) for v in text.split(";") if v.strip()]
            with CONSOLE.status("Reading GGUF headers…") as status:
                inventory = discover(
                    roots, lambda n, name: status.update(f"Reading GGUF headers · {n} · {name}")
                )
            atomic_json(Path(args.output) / "inventory.json", inventory)
            role = Prompt.ask(
                "Role filter",
                choices=[
                    "all",
                    "text",
                    "embedding",
                    "rerank",
                    "asr",
                    "projector",
                    "draft",
                    "adapter",
                    "other",
                ],
                default="all",
            )
            choose_table(
                [r for r in inventory if role == "all" or r["role"] == role],
                "Discovered models",
                [
                    ("Name", lambda r: r["name"]),
                    ("Folder", lambda r: Path(r["path"]).parent.name),
                    ("Role", lambda r: r["role"]),
                    ("Arch", lambda r: r.get("architecture", "—")),
                    ("GiB", lambda r: f"{r.get('size_bytes', 0) / 1024**3:.2f}"),
                    ("Context", lambda r: r.get("context", "—")),
                ],
            )
        elif choice == "3":
            kind = Prompt.ask(
                "Choose baseline",
                choices=["measured", "discovered", "manual"],
                default="measured" if catalog.get("models") else "discovered",
            )
            drafts = []
            if kind == "measured":
                selected = choose_table(
                    catalog.get("recommendations", []),
                    "Verified profile seeds",
                    [
                        ("Model", lambda r: r["model"]),
                        ("Purpose", lambda r: r["purpose"]),
                        ("State", lambda r: r["device_state"]),
                        ("Context", lambda r: r["profile"].get("ctx-size", "—")),
                    ],
                )
                if not selected:
                    continue
                base = dict(selected["profile"])
                model_id = selected["model"]
                model = model_row(base["model"])
                drafts = drafts_from_catalog(catalog, model_id)
                if "embeddings" in base or "embedding" in base:
                    model["role"] = "embedding"
                elif "reranking" in base or "rerank" in base:
                    model["role"] = "rerank"
                elif "asr" in model_id:
                    model["role"] = "asr"
            else:
                if kind == "manual":
                    path = Prompt.ask("GGUF file path").strip(' "')
                    model = model_row(path)
                else:
                    if not inventory:
                        inventory = discover(roots or [p for p in default_roots() if p.is_dir()])
                    model = choose_table(
                        [
                            r
                            for r in inventory
                            if r["role"] in ("text", "embedding", "rerank", "asr")
                        ],
                        "Choose discovered model",
                        [
                            ("File", lambda r: r["filename"]),
                            ("Role", lambda r: r["role"]),
                            ("Architecture", lambda r: r["architecture"]),
                            ("GiB", lambda r: round(r["size_bytes"] / 1024**3, 2)),
                        ],
                    )
                    if not model:
                        continue
                model_id = Path(model["path"]).stem
                base = seed_profile(model, supported, "CUDA0")
                if model["role"] == "text":
                    projector = Prompt.ask(
                        "Compatible mmproj path for vision (Enter = text only)", default=""
                    ).strip(' "')
                    if projector:
                        base["mmproj"] = projector
                        base["mmproj-device"] = "CUDA0"
                    for kind in ("mtp", "dflash2"):
                        path = Prompt.ask(
                            f"Compatible {kind} draft path (optional)", default=""
                        ).strip(' "')
                        if path:
                            drafts.append((kind, path))
            base["device"] = "CUDA0"
            ctx = IntPrompt.ask("Allocated context tokens", default=int(base.get("ctx-size", 8192)))
            if ctx < 1:
                CONSOLE.print("Context must be positive.")
                continue
            base["ctx-size"] = str(ctx)
            extra_context = Prompt.ask(
                "Additional contexts separated by comma (optional)", default=""
            ).strip()
            try:
                ctxs = [int(v.strip()) for v in extra_context.split(",") if v.strip()]
            except ValueError:
                CONSOLE.print("Additional contexts must be integers.")
                continue
            if any(value < 1 for value in ctxs):
                CONSOLE.print("Additional contexts must be positive.")
                continue
            custom = Prompt.ask(
                "Advanced variation KEY=VALUE1;VALUE2 (optional)", default=""
            ).strip()
            variations = []
            if custom:
                if "=" not in custom:
                    CONSOLE.print("Variation must use KEY=VALUE1;VALUE2.")
                    continue
                key, values = custom.split("=", 1)
                variations.append((key.removeprefix("--"), values.split(";")))
            candidates = candidate_profiles(
                base,
                supported,
                model,
                drafts=drafts,
                contexts=ctxs,
                limit=None,
                variations=variations,
            )
            args.screen = Confirm.ask("Prioritize cache, microbatch and draft tests?", default=True)
            if args.screen:
                from .core import screening_profiles
                candidates = screening_profiles(candidates, supported, model, ctxs)
            args.warmups = IntPrompt.ask("Warm-up runs per text size (0-5)", default=1)
            args.repeats = IntPrompt.ask("Measured runs per size", default=3)
            args.vram_reserve = IntPrompt.ask("Minimum free VRAM (MiB, 100 or more)", default=256)
            if not 0 <= args.warmups <= 5 or args.repeats < 1 or args.vram_reserve < 100:
                CONSOLE.print("Invalid warm-up, repeat count or memory reserve.")
                continue
            count = IntPrompt.ask(
                f"{len(candidates)} supported candidate variants. Max initial trials (0 = all)",
                default=min(16, len(candidates)),
            )
            if count < 0:
                CONSOLE.print("Candidate count must not be negative.")
                continue
            candidates = candidates[:count] if count else candidates
            args.needle = IntPrompt.ask("Needle test tokens (0 = fast scan)", default=0)
            if args.needle < 0:
                CONSOLE.print("Needle tokens must not be negative.")
                continue
            if "mmproj" in base:
                args.vision_image = (
                    Prompt.ask("Vision test image path (optional)", default="").strip(' "') or None
                )
                if args.vision_image:
                    args.vision_prompt = Prompt.ask(
                        "Vision prompt", default="Return the printed reference number."
                    )
                    args.vision_expected = [
                        x.strip()
                        for x in Prompt.ask("Expected substrings separated by comma").split(",")
                    ]
            if model["role"] == "asr":
                args.audio = Prompt.ask(
                    "WAV fixture (blue/train/station/morning transcript)"
                ).strip(' "')
            confirmed = Confirm.ask(
                f"Run {len(candidates)} exclusive sequential CUDA benchmarks?", default=True
            )
            if confirmed and choose_devices(args, snapshot):
                plan = create_plan(exe, snapshot, model, model_id, candidates, settings(args))
                run_plan(
                    exe,
                    snapshot,
                    plan,
                    Path(args.output) / f"{model_id}-{snapshot['state']}-{now()}",
                    args.refine,
                )
                if finish_menu():
                    return
        elif choice == "4":
            plan = json.loads(Path(Prompt.ask("Saved plan.json").strip(' "')).read_text("utf8"))
            if Confirm.ask(
                f"Replay {len(plan['candidates'])} exact configurations in state {snapshot['state']}?",
                default=False,
            ):
                run_plan(
                    exe,
                    snapshot,
                    plan,
                    Path(args.output) / f"{plan['model_id']}-{snapshot['state']}-{now()}",
                )
                if finish_menu():
                    return
        elif choice == "5":
            text = Prompt.ask("Filter option name (e.g. moe / spec / cache)", default="")
            items = [
                dict(name=k, **v) for k, v in supported.items() if text.casefold() in k.casefold()
            ]
            selected = choose_table(
                items,
                f"{len(supported)} detected runtime options",
                [
                    ("Flag", lambda r: "--" + r["name"]),
                    ("Group", lambda r: r["section"]),
                    ("Runtime help", lambda r: r["help"]),
                ],
            )
            if selected:
                CONSOLE.print(selected["help"])
        elif choice == "7":
            if not inventory:
                defaults = [str(p) for p in default_roots() if p.is_dir()]
                text = Prompt.ask(
                    "Model folders separated by ; (Enter = standard paths)",
                    default=";".join(defaults) or ".",
                )
                roots = [Path(v.strip(' "')) for v in text.split(";") if v.strip()]
                with CONSOLE.status("Reading GGUF headers…"):
                    inventory = discover(roots)
            selected = select_models(inventory)
            if not selected or not choose_devices(args, snapshot):
                continue
            args.max_candidates = IntPrompt.ask(
                "Candidate budget per model (0 = all generated variants)", default=3
            )
            if args.max_candidates < 0:
                CONSOLE.print("Candidate budget must not be negative.")
                continue
            if Confirm.ask(
                f"Start sequential trials for {len(selected)} selected models?", default=False
            ):
                tune_all(args, exe, snapshot, catalog, selected)
                if finish_menu():
                    return
        elif choice == "6":
            rows = collect(catalog, REPORT_DIRS)
            if rows:
                CONSOLE.print(f"Combined configuration: {export_report(REPORT_PATH, rows)}")
            else:
                CONSOLE.print("[yellow]No completed measurements to export.[/]")
        elif choice == "9":
            if Confirm.ask(
                "Run one small-model test (up to three quick configurations)?", default=True
            ) and choose_devices(args, snapshot):
                args.needle = (
                    17000
                    if Confirm.ask(
                        "Also verify long text and long coding at 17k tokens?", default=False
                    )
                    else 0
                )
                if not inventory:
                    defaults = [str(p) for p in (roots or default_roots()) if Path(p).is_dir()]
                    text = Prompt.ask(
                        "Model folders separated by ; (Enter = standard paths)",
                        default=";".join(defaults) or ".",
                    )
                    roots = [Path(v.strip(' "')) for v in text.split(";") if v.strip()]
                    with CONSOLE.status("Reading GGUF headers…"):
                        inventory = discover(roots)
                quick_test(args, exe, snapshot, catalog, inventory=inventory, roots=roots)
                if finish_menu():
                    return
        elif choice == "8":
            rows = collect(catalog, REPORT_DIRS)
            state = Prompt.ask(
                "Evidence state",
                choices=["baseline", "candidate", "unknown"],
                default=snapshot["state"],
            )
            CONSOLE.print(model_table(rows, state))
            models = [
                {"name": model, "profiles": group}
                for (model, side), group in model_groups(rows).items()
                if side == state
            ]
            selected = choose_table(
                models,
                "Choose model",
                [
                    ("Model", lambda r: r["name"]),
                    ("Profiles", lambda r: len(r["profiles"])),
                    ("Passed probes", lambda r: categories_text(top_three(r["profiles"])[0])),
                ],
            )
            if selected:
                purpose = Prompt.ask(
                    "Ranking purpose", choices=["overall", *CATEGORIES], default="overall"
                )
                CONSOLE.print(
                    top_table(
                        rows, selected["name"], state, None if purpose == "overall" else purpose
                    )
                )
                Prompt.ask("Enter to return", default="")


def fail(message):
    raise ValueError(message)


def main():
    global REPORT_PATH, REPORT_CATALOG, REPORT_DIRS
    ap = argparse.ArgumentParser(
        prog="llm-autotune-bot", description="LLM Autotune Bot | local llama.cpp benchmarks"
    )
    ap.add_argument("--exe", default=executable_default())
    ap.add_argument("--model-dir", action="append")
    ap.add_argument("--catalog")
    ap.add_argument("--output", default=str(Path.cwd() / "runs"))
    ap.add_argument("--state", choices=["baseline", "candidate", "unknown"])
    ap.add_argument("--gpu-index", type=int, default=0)
    ap.add_argument(
        "--gpu", action="append", help="Device alias, UUID, or all; repeat to select multiple GPUs"
    )
    ap.add_argument("--export-dir", default=str(Path.cwd()))
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--quick-test", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--inventory", action="store_true")
    ap.add_argument("--hardware", action="store_true")
    ap.add_argument("--model-id")
    ap.add_argument("--model-path")
    ap.add_argument("--purpose", default="text")
    ap.add_argument("--base-profile")
    ap.add_argument("--section", help="Section name when importing an INI profile")
    ap.add_argument("--draft", action="append", default=[], help="mtp=path or dflash2=path")
    ap.add_argument("--contexts", nargs="+", type=int, default=[])
    ap.add_argument("--select", action="append")
    ap.add_argument(
        "--vary",
        action="append",
        default=[],
        help="Any supported runtime flag with semicolon-separated values, e.g. threads=4;6;8",
    )
    ap.add_argument("--max-candidates", type=int, default=16)
    ap.add_argument("--refine", type=int, default=0)
    ap.add_argument("--prompt-sizes", nargs="+", type=int, default=[512, 2048])
    ap.add_argument("--generated", type=int, default=128)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--needle", type=int, default=0)
    ap.add_argument("--vision-image")
    ap.add_argument("--vision-prompt")
    ap.add_argument("--vision-expected", nargs="+")
    ap.add_argument("--audio")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--replay")
    ap.add_argument(
        "--demo", action="store_true", help="Open an offline example with synthetic data"
    )
    ap.add_argument(
        "--compare", nargs=2, metavar=("BASE", "NEW"), help="Compare two local results.json files"
    )
    ap.add_argument("--warmups", type=int, default=0, help="Untimed text runs before each workload (0-5)")
    ap.add_argument("--vram-reserve", type=int, default=256, help="Free VRAM stop threshold in MiB (minimum 100)")
    ap.add_argument("--screen", action="store_true", help="Prioritize cache, microbatch and draft candidates")
    ap.add_argument("--areas", action="store_true", help="Show the eight suite areas")
    ap.add_argument("--model-finder", action="store_true", help="Rank installed GGUF models by fit for a purpose")
    ap.add_argument("--tuning-plan", action="store_true", help="Create per-purpose tuning candidates and a stack plan")
    ap.add_argument("--purposes", nargs="+", choices=sorted(suite.PURPOSES), default=["small-tasks", "coding", "long-context"])
    ap.add_argument("--benchmark-plan", choices=["standard-v1", "decode-v1"], help="Write a frozen benchmark fixture bundle")
    ap.add_argument("--quality-plan", action="store_true", help="Write the built-in quality-eval task plan")
    ap.add_argument("--kv-parity-plan", action="store_true", help="Write a KV parity plan against f16/f16")
    ap.add_argument("--kv-candidates", nargs="+", default=["q8_0/q8_0", "q8_0/q4_0", "q4_0/q4_0"])
    ap.add_argument("--security-datasets", action="store_true", help="List optional safety-eval datasets")
    ap.add_argument("--download-dataset", choices=sorted(suite.DATASET_CATALOG), help="Download one official safety dataset after confirmation")
    ap.add_argument("--confirm-download", action="store_true", help="Confirm the selected dataset download")
    ap.add_argument("--safety-dataset", help="Validate a local safety-eval dataset without sending prompts")
    ap.add_argument("--history", action="store_true", help="List previous benchmark/eval results")
    ap.add_argument("--tests", action="store_true", help="List local and optional downloadable tests")
    ap.add_argument("--install-test", choices=sorted(suite.TEST_CATALOG), help="Install one optional test package")
    ap.add_argument("--confirm-consent", action="store_true", help="Confirm license/source consent for an optional test download")
    ap.add_argument("--run-modes", action="store_true", help="Show Minimal/Standard/Full scaling and ETA")
    ap.add_argument("--mode", choices=sorted(suite.RUN_MODES), default="standard", help="Test length mode")
    ap.add_argument("--decode-tps", type=float, default=40.0, help="Estimated or measured decode tok/s for ETA")
    ap.add_argument("--prefill-tps", type=float, default=2500.0, help="Estimated or measured prefill tok/s for ETA")
    ap.add_argument("--load-seconds", type=float, default=8.0, help="Estimated model load seconds for ETA")
    ap.add_argument("--measured-minimal-seconds", type=float, help="Measured Minimal wall time used to calibrate Standard/Full ETA")
    ap.add_argument("--test-selection", choices=["standard", "full"], default="standard", help="Which tests run: standard has no downloads/duplicates, full has every test")
    ap.add_argument("--toggle", action="append", default=[], metavar="TEST=on|off", help="Checkbox toggle; any change switches selection to custom")
    ap.add_argument("--show-selection", action="store_true", help="Show test checkboxes with per-test ETA")
    ap.add_argument("--menu", action="store_true", help="Show start-menu model/tuning state")
    ap.add_argument("--workflow-plan", action="store_true", help="Show tuning-first then benchmark workflow")
    ap.add_argument("--models", nargs="+", default=[], help="Selected model names/files for menu/workflow")
    ap.add_argument("--rank-models", action="store_true", help="Rank installed models for a job")
    ap.add_argument("--job", default="coding", help="Job for model ranking")
    ap.add_argument("--censorship", choices=["any", "censored", "uncensored"], default="any", help="Benchmark censorship filter")
    ap.add_argument("--settings", action="store_true", help="Show permanent settings")
    ap.add_argument("--set-model-censorship", metavar="MODEL=censored|uncensored", help="Save one model censorship answer")
    ap.add_argument("--reset-censored-settings", action="store_true", help="Reset only model censorship answers")
    ap.add_argument("--scan-model", metavar="PATH", help="Scan one model file and insert it into the local catalog")
    ap.add_argument("--model-catalog", action="store_true", help="Show local scanned model catalog")
    ap.add_argument("--run-tuning", action="store_true", help="Run live purpose tuning for --model-path")
    ap.add_argument("--run-benchmark", action="store_true", help="Run baseline vs tuned benchmark")
    ap.add_argument("--run-quality", action="store_true", help="Run quality eval against --target-port")
    ap.add_argument("--run-kv-parity", action="store_true", help="Run KV parity with --model-path and verified cache configurations")
    ap.add_argument("--run-security", action="store_true", help="Run security eval from --safety-dataset against --target-port")
    ap.add_argument("--run-suite", action="store_true", help="Run tuning then benchmark")
    ap.add_argument("--interactive-menu", action="store_true", help="Interactive start menu")
    ap.add_argument("--doctor", action="store_true", help="Check exe/model folders/output")
    ap.add_argument("--settings-menu", action="store_true", help="Interactive permanent settings menu")
    ap.add_argument("--compare-reports", nargs=2, metavar=("BASE", "NEW"), help="Compare suite reports")
    ap.add_argument("--history-report", action="store_true", help="Write history report")
    ap.add_argument("--target-port", type=int, help="Local llama-server port for quality/KV/security")
    ap.add_argument("--judge-port", type=int, help="Local judge llama-server port")
    ap.add_argument("--json", action="store_true", help="Print machine-readable JSON for suite modes")
    args = ap.parse_args()
    if not 0 <= args.warmups <= 5 or args.vram_reserve < 100:
        ap.error("Use 0–5 warmups and at least 100 MiB free VRAM.")
    if args.gpu_index < 0 or args.refine < 0 or args.needle < 0:
        ap.error("GPU index, refine count and needle tokens must not be negative.")
    primary_modes = [
        name
        for name, enabled in (
            ("--demo", args.demo),
            ("--compare", bool(args.compare)),
            ("--inventory", args.inventory),
            ("--hardware", args.hardware),
            ("--report-only", args.report_only),
            ("--quick-test", args.quick_test),
            ("--all", args.all),
            ("--replay", bool(args.replay)),
            ("--model-id/--model-path/--base-profile", bool((args.model_id or args.model_path or args.base_profile) and not (args.run_tuning or args.run_benchmark or args.run_suite or args.run_kv_parity or args.tuning_plan))),
            ("suite mode", bool(args.areas or args.model_finder or args.tuning_plan or args.benchmark_plan or args.quality_plan or args.kv_parity_plan or args.security_datasets or args.download_dataset or args.safety_dataset or args.history or args.tests or args.install_test or args.run_modes or args.show_selection or args.menu or args.workflow_plan or args.rank_models or args.settings or args.set_model_censorship or args.reset_censored_settings or args.scan_model or args.model_catalog or args.run_tuning or args.run_benchmark or args.run_quality or args.run_kv_parity or args.run_security or args.run_suite or args.interactive_menu or args.doctor or args.settings_menu or args.compare_reports or args.history_report)),
        )
        if enabled
    ]
    if len(primary_modes) > 1:
        ap.error("Choose only one primary mode: " + ", ".join(primary_modes))
    for draft in args.draft:
        if "=" not in draft or not all(draft.split("=", 1)):
            ap.error("Draft must use KIND=PATH.")
    for variation in args.vary:
        if "=" not in variation or not all(variation.split("=", 1)):
            ap.error("Variation must use KEY=VALUE1;VALUE2.")
    from .overview import compare_files, show_demo

    if args.demo:
        return show_demo(CONSOLE)
    if args.compare:
        return compare_files(CONSOLE, *args.compare)
    if handle_suite_command(args, CONSOLE, model_row):
        return
    if (
        args.repeats < 1
        or args.generated < 1
        or args.max_candidates < 1
        or any(n < 1 for n in args.prompt_sizes + args.contexts)
    ):
        raise ValueError("Counts must be positive")
    if args.inventory:
        roots = (
            [Path(v).expanduser() for v in args.model_dir]
            if args.model_dir
            else [p for p in default_roots() if p.is_dir()]
        )
        out = Path(args.output)
        out.mkdir(exist_ok=True, parents=True)
        inventory = discover(roots)
        atomic_json(out / "inventory.json", inventory)
        CONSOLE.print(f"Discovered {len(inventory)} GGUF entries.")
        return
    if not args.exe:
        args.exe = Prompt.ask("llama-server executable path").strip(' "')
    exe = Path(args.exe).resolve()
    exe.is_file() or fail("No llama-server found. Use --exe with a trusted binary.")
    if not args.state:
        args.state = "unknown"
    snapshot = state_summary(exe, args.state)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    atomic_json(out / f"hardware-{args.state}-{now()}.json", snapshot)
    if args.hardware:
        display_hardware(snapshot)
        return
    catalog = read_catalog(args.catalog)
    REPORT_PATH = Path(args.export_dir) / "all-profiles.ini"
    REPORT_CATALOG = catalog
    REPORT_DIRS = [out]
    if args.model_finder or args.tuning_plan:
        roots = [Path(v).expanduser() for v in args.model_dir] if args.model_dir else [p for p in default_roots() if p.is_dir()]
        inventory = discover(roots)
        if args.model_finder:
            rows = suite.recommend_models(inventory, snapshot, purpose=args.purposes[0], limit=args.max_candidates)
            from .gpu_state import guidance

            tensor = guidance(args.gpu_index)
            path = Path(args.output) / "model-finder.json"
            atomic_json(path, {"schema": 1, "kind": "model-finder", "purpose": args.purposes[0], "hardware": snapshot, "tensor": tensor, "recommendations": rows})
            if args.json:
                CONSOLE.print_json(data={"path": str(path), "tensor": tensor, "recommendations": rows})
            else:
                CONSOLE.print("Tensor A/B ·", tensor["state"], tensor["project_references"][0], "· review device evidence with gpu.releases")
                table = Table(title=f"Model Finder · {args.purposes[0]}", border_style="bright_green", header_style="bold bright_green")
                for column in ("Fit", "Model", "Folder", "Mode", "Ctx", "Decode", "Confidence", "Score"):
                    table.add_column(column)
                for row in rows:
                    table.add_row(row["fit"], Text(str(row["model"])), Text(str(Path(str(row.get("path", ""))).parent.name)), (row["placement"] or {}).get("mode", "—"), str(row["context_served"] or "—"), ("~" + str(row["estimate"]["decode_tok_s"])) if row["estimate"]["decode_tok_s"] else "unknown", row["estimate"]["confidence"], str(row["score"]))
                CONSOLE.print(table)
                CONSOLE.print(f"Saved: {path}")
            return
        if not args.model_path:
            raise ValueError("Tuning plan needs --model-path")
        model = model_row(args.model_path)
        supported, _ = options(exe)
        base = seed_profile(model, supported, "CUDA0")
        plan = suite.tuning_plan(base, supported, model, args.purposes, budget=args.max_candidates)
        path = Path(args.output) / "tuning-plan.json"
        atomic_json(path, plan)
        CONSOLE.print_json(data={"path": str(path), "purposes": list(plan["purposes"]), "stack": plan["stack"]})
        return
    if args.report_only:
        rows = collect(catalog, REPORT_DIRS)
        if not rows:
            raise ValueError("No completed benchmark profiles")
        CONSOLE.print(model_table(rows, args.state))
        if args.model_id:
            CONSOLE.print(top_table(rows, args.model_id, args.state))
        CONSOLE.print(f"Combined configuration: {export_report(REPORT_PATH, rows)}")
        return
    if args.gpu and not choose_devices(args, snapshot):
        return
    if args.quick_test:
        if not args.gpu and sys.stdin.isatty() and not choose_devices(args, snapshot):
            return
        quick_test(args, exe, snapshot, catalog)
        if not args.plan_only and sys.stdin.isatty() and not finish_menu():
            interactive(args, exe, snapshot, catalog)
        return
    if args.all:
        roots = (
            [Path(x) for x in args.model_dir]
            if args.model_dir
            else [p for p in default_roots() if p.is_dir()]
        )
        with CONSOLE.status("Reading GGUF headers…"):
            inventory = discover(roots)
        atomic_json(out / "inventory.json", inventory)
        tune_all(args, exe, snapshot, catalog, inventory)
        return
    if args.replay:
        plan = json.loads(Path(args.replay).read_text("utf8"))
        if not isinstance(plan, dict) or not isinstance(plan.get("candidates"), list):
            raise ValueError("Replay plan must be a JSON object with a candidates list")
        if not plan.get("model_id") or not plan["candidates"]:
            raise ValueError("Replay plan needs model_id and at least one candidate")
        supported, _ = options(exe)
        for candidate in plan["candidates"]:
            if not isinstance(candidate, dict) or not isinstance(candidate.get("profile"), dict):
                raise ValueError("Replay candidate needs a profile object")
            args_for(exe, 0, candidate["profile"], supported)
        if args.plan_only:
            CONSOLE.print(
                f"Replay plan: {plan.get('model_id', 'unknown')} · {len(plan['candidates'])} variants · plan only, nothing was executed"
            )
            return
        run_plan(exe, snapshot, plan, out / f"{plan['model_id']}-{args.state}-{now()}")
        return
    if args.model_id or args.model_path or args.base_profile:
        supported, _ = options(exe)
        if args.base_profile:
            if Path(args.base_profile).suffix.lower() == ".ini":
                sections = read_ini(args.base_profile)
                section = args.section or args.model_id
                if not section:
                    if len(sections) != 1:
                        raise ValueError("Specify --section for a multi-profile INI")
                    section = next(iter(sections))
                base = sections[section]
                model_id = section
            else:
                base = json.loads(Path(args.base_profile).read_text("utf8"))
                base = base.get("profile", base)
                model_id = args.model_id or Path(base["model"]).stem
        elif args.model_id:
            base = import_profile(catalog, args.model_id, args.purpose, args.state)
            model_id = next(
                (x["model"] for x in catalog.get("models", []) if x["id"] == args.model_id),
                args.model_id,
            )
        else:
            model = model_row(args.model_path)
            base = seed_profile(model, supported, "CUDA0")
            model_id = Path(args.model_path).stem
        model = model_row(base["model"])
        base["device"] = "CUDA0"
        if "embeddings" in base or "embedding" in base:
            model["role"] = "embedding"
        elif "reranking" in base or "rerank" in base:
            model["role"] = "rerank"
        elif "asr" in model_id:
            model["role"] = "asr"
        drafts = drafts_from_catalog(catalog, model_id) + [
            tuple(x.split("=", 1)) for x in args.draft
        ]
        candidates = prepared_candidates(base, supported, model, args, drafts)
        plan = create_plan(exe, snapshot, model, model_id, candidates, settings(args))
        plan_path = out / f"{model_id}-{args.state}-{now()}-plan.json"
        atomic_json(plan_path, plan)
        CONSOLE.print(f"Plan: {plan_path} · {len(candidates)} variants")
        if not args.plan_only:
            run_plan(exe, snapshot, plan, out / f"{model_id}-{args.state}-{now()}", args.refine)
        return
    interactive(args, exe, snapshot, catalog)
