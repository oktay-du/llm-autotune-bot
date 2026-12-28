"""Path-free terminal pages. Display synthetic examples or paired local measurements."""

import json
from math import isfinite
from pathlib import Path
from statistics import median

from rich import box
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

MINT = "#65f5c2"
BLUE = "#8bc5ff"
DIM = "#9cb1be"


def page(console, title, caption):
    console.print()
    head = Text("  LLM AUTOTUNE BOT", style="bold " + MINT)
    head.append("    /    ", style=DIM)
    head.append(title, style="bold white")
    console.print(head)
    console.print(Text("  " + caption, style=DIM))
    console.print()


def grid(*labels):
    table = Table(
        box=box.SIMPLE_HEAD,
        padding=(0, 1),
        expand=True,
        header_style="bold " + BLUE,
        border_style="#346575",
    )
    for idx, label in enumerate(labels):
        table.add_column(label, justify="left" if idx == 0 else "right", no_wrap=idx != 0, min_width=(11 if idx else 16))
    return table


def read_run(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError("Expected a results.json array.")
    result = {}
    for item in rows:
        if not isinstance(item, dict):
            raise ValueError("Each result row must be a JSON object.")
        k = item.get("fingerprint")
        if not k or k in result:
            raise ValueError("Each row needs a unique profile fingerprint.")
        result[k] = item
    return result


def compare_files(console, base, candidate):
    old, new = read_run(base), read_run(candidate)
    compared = 0
    for key in old.keys() & new.keys():
        x, y = old[key], new[key]
        if x.get("tensor_state","unknown") != y.get("tensor_state","unknown"):
            raise ValueError("Different Tensor states. Use benchmark.compare for matched lab runs.")
        if x.get("status") != "success" or y.get("status") != "success":
            continue
        if x.get("warmups", 0) != y.get("warmups", 0):
            continue
        for field in ("repeats", "generated", "prompt_sizes"):
            if x.get(field) is not None and y.get(field) is not None and x.get(field) != y.get(field):
                break
        else:
            pass
        if any(
            x.get(field) is not None and y.get(field) is not None and x.get(field) != y.get(field)
            for field in ("repeats", "generated", "prompt_sizes")
        ):
            continue
        if x.get("profile") != y.get("profile") or x.get("role") != y.get("role"):
            continue
        # Do not present hardware/runtime/quality changes as a pure profile gain.
        for field in ("runtime_version", "gpu_uuid", "device_state"):
            if x.get(field) is not None and y.get(field) is not None and x.get(field) != y.get(field):
                break
        else:
            quality_x = [(q.get("task"), q.get("correct")) for q in x.get("quality", [])]
            quality_y = [(q.get("task"), q.get("correct")) for q in y.get("quality", [])]
            if quality_x and quality_y and quality_x != quality_y:
                continue
            pairs = paired(x, y)
            if pairs:
                compare(console, str(x.get("label", "Profile")), pairs, False)
                compared += 1
            continue
        continue
    console.print(
        f"  Compared {compared} profiles. Unmatched or invalid: {len(old.keys() | new.keys()) - compared}."
    )
    if not compared:
        raise ValueError("No matching successful measurements found.")


def paired(old, new):
    def samples(x):
        out = {}
        for point in x.get("speed", []):
            if "prompt_tokens" not in point or "output_tokens" not in point:
                continue
            key = (point["prompt_tokens"], point["output_tokens"], point.get("cached", 0))
            out.setdefault(key, []).append(point)
        return out

    pairs = []

    def add(label, unit, a, b, direction):
        if all(type(t) in (float, int) and isfinite(t) and t > 0 for t in (a, b)):
            pairs.append((label, unit, a, b, direction))

    add("Model load", "s", old.get("load_s"), new.get("load_s"), -1)
    ttft = []
    for x in (old, new):
        values = [point.get("ttft_s") for point in x.get("speed", [])]
        ttft.append(median(values) if values and all(isinstance(v, (int, float)) for v in values) else None)
    add("Time to first token", "s", ttft[0], ttft[1], -1)
    for field, name, unit in [
        ("peak_vram_MiB", "Peak VRAM", "MiB"),
        ("mean_W", "Mean power", "W"),
        ("peak_W", "Peak power", "W"),
        ("peak_C", "Peak temperature", "°C"),
    ]:
        add(name, unit, (old.get("telemetry") or {}).get(field), (new.get("telemetry") or {}).get(field), 0)
    left, right = samples(old), samples(new)
    for k in sorted(left.keys() & right.keys()):
        for field, name, unit, sign in [
            ("prefill_tok_s", "Input", "tok/s", 1),
            ("decode_tok_s", "Output", "tok/s", 1),
            ("seconds_per_token", "Per token", "ms", -1),
            ("seconds", "Wall time", "s", -1),
            ("prefill_ms", "Input time", "ms", -1),
            ("decode_ms", "Output time", "ms", -1),
        ]:
            series = [[point.get(field) for point in values[k]] for values in (left, right)]
            if all(series) and all(
                type(t) in (int, float) and isfinite(t) for array in series for t in array
            ):
                scale = 1000 if field == "seconds_per_token" else 1
                add(
                    f"{name} · {k[0]} in / {k[1]} out / {k[2]} cached",
                    unit,
                    median(series[0]) * scale,
                    median(series[1]) * scale,
                    sign,
                )
    return pairs


def compare(console, name, pairs, demo):
    page(console, "COMPARED RUNS", ("Synthetic example   /   " if demo else "") + name)
    tab = grid("Measurement", "Unit", "Baseline", "Candidate", "Delta", "Gain")
    for label, unit, x, y, direction in pairs:
        gain = direction * (y - x) / x * 100
        tab.add_row(
            Text(label),
            unit,
            f"{x:,.2f}",
            f"{y:,.2f}",
            f"{y-x:+.3f}",
            Text("—" if not direction else f"{gain:+.1f}%", style=MINT if gain > 0 else "#ffad94" if gain < 0 else DIM),
        )
    console.print(tab)
    console.print(
        Text("  Positive means better. Rates and durations are scored separately.", style=DIM)
    )
    console.print()


def demo_overview(console):
    page(
        console,
        "PROFILE EXPLORER",
        "Synthetic example   /   Atlas 8B   /   4 profiles   /   No GPU required",
    )
    tab = grid("Profile", "Context", "K / V", "In tok/s", "Out tok/s", "Checks")
    for tag, ctx, kv, inp, out, hits in [
        ("Interactive", "8,192", "Q8 / Q8", "882.0", "44.1", "7/7"),
        ("Long context", "32,768", "Q8 / Q4", "735.0", "37.2", "7/7"),
        ("Reference", "8,192", "F16 / F16", "735.0", "39.0", "7/7"),
        ("Low memory", "16,384", "Q4 / Q4", "693.0", "41.2", "5/7"),
    ]:
        tab.add_row(tag, ctx, kv, inp, out, Text(hits, style=MINT if hits == "7/7" else "#ffad94"))
    console.print(tab)
    console.print(
        Panel(
            Text(
                "Interactive     8K context    •    Q8 cache    •    44.1 tok/s\n"
                "Long context    32K context   •    Q8 / Q4     •    37.2 tok/s"
            ),
            title="Example shortlist",
            title_align="left",
            border_style=MINT,
            padding=(0, 2),
        )
    )
    console.print(
        Text("  Example only. No models are loaded and no profiles are written.", style=DIM)
    )
    console.print()


def demo_comparison(console):
    compare(
        console,
        "Atlas 8B   /   Reference vs Interactive",
        [
            ("Model load", "s", 3.52, 3.83, -1),
            ("Input · 512 in / 128 out / 0 cached", "tok/s", 735, 882, 1),
            ("Output · 512 in / 128 out / 0 cached", "tok/s", 39, 44.1, 1),
            ("Per token · 512 in / 128 out / 0 cached", "ms", 1000 / 39, 1000 / 44.1, -1),
        ],
        True,
    )


def show_demo(console):
    demo_overview(console)
    demo_comparison(console)
