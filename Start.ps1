#Requires -Version 5.1
# LLM Autotune Bot 1.0.2 | PolyForm Noncommercial 1.0.0
# Accept CLI flags exactly as supplied; no flags opens the guided menu.
$ErrorActionPreference = 'Stop'
$flags = @($args)
$version = '1.0.2'
$sourceStamp = '4fa31f211e99e2cceddf81b43077d9cbad2c1bf54ed4836e782ce3af47aec22a'
$root = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) "LLM-Autotune-Bot\$version"
$python = Join-Path $root 'env\Scripts\python.exe'
$app = Join-Path $root 'app'
$ready = Join-Path $root 'standalone.ready'
function Invoke-Checked {
    param([string]$File, [string[]]$Arguments)
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command exited with code $LASTEXITCODE." }
}
function Confirm-Step([string]$Question) {
    $reply = (Read-Host "$Question [Y/n]").Trim().ToLowerInvariant()
    if ($reply -notin @('', 'y', 'yes', 'j', 'ja')) { throw 'Cancelled.' }
}
$expectedModules = @('__init__.py','__main__.py','benchmark_display.py','cli.py','core.py','overview.py','profile_report.py','runtime.py')
$installed = (Test-Path -LiteralPath $python) -and (Test-Path -LiteralPath $ready) -and ((Get-Content -LiteralPath $ready -Raw).Trim() -eq "$version`:$sourceStamp")
if ($installed) {
    foreach ($module in $expectedModules) {
        if (!(Test-Path -LiteralPath (Join-Path $app "llm_autotune_bot\$module"))) { $installed = $false; break }
    }
}
if ($installed) {
    & $python -I -B -c 'import rich, psutil' 2>$null
    if ($LASTEXITCODE -ne 0) { $installed = $false }
}
if (!$installed -and ($flags -contains '--help' -or $flags -contains '-h')) {
    Write-Host "LLM Autotune Bot $version"
    Write-Host 'Run without --help once to confirm the isolated setup, then use --help for the full CLI reference.'
    Write-Host 'Common options: --demo, --inventory, --exe PATH, --model-path PATH, --plan-only, --replay PLAN, --compare BASE NEW'
    return
}
if ($env:OS -ne 'Windows_NT') { throw 'Use the Python entry point on this platform.' }
if (!$installed) {
    Write-Host "LLM AUTOTUNE BOT  /  $version" -ForegroundColor Green
    function Find-Python {
        $candidates = @()
        $py = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($py) {
            foreach ($selector in @('-3.12','-3.11','-3.10','-3')) {
                $candidates += @{ Source = $py.Source; Prefix = @($selector) }
            }
        }
        $plain = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notmatch '\\WindowsApps\\python.exe$' } |
            Select-Object -First 1
        if ($plain) { $candidates += @{ Source = $plain.Source; Prefix = @() } }
        foreach ($minor in @(312,311,310)) {
            $known = "$env:LOCALAPPDATA\Programs\Python\Python$minor\python.exe"
            if (Test-Path -LiteralPath $known) { $candidates += @{ Source = $known; Prefix = @() } }
        }
        foreach ($candidate in $candidates) {
            $arguments = @($candidate.Prefix) + @('-I','-c','import sys; sys.exit(int(sys.version_info < (3,10)))')
            & $candidate.Source @arguments 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        }
        return $null
    }
    $foundPython = Find-Python
    if (!$foundPython) {
        Confirm-Step 'Install Python 3.12 with Windows Package Manager?'
        Invoke-Checked 'winget.exe' @('install','--id','Python.Python.3.12','--exact','--source','winget','--scope','user','--accept-package-agreements','--accept-source-agreements')
        $foundPython = Find-Python
        if (!$foundPython) { throw 'Python 3.10 or newer was not found after installation.' }
    }
    $launcher = [pscustomobject]@{ Source = $foundPython.Source }
    $prefix = @($foundPython.Prefix)
    Confirm-Step 'Set up an isolated environment with Rich and psutil from PyPI?'
    [void][IO.Directory]::CreateDirectory($root)
    $setupLock = $null
    for ($attempt = 0; $attempt -lt 240 -and !$setupLock; $attempt++) {
        try {
            $setupLock = [IO.File]::Open((Join-Path $root 'setup.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        } catch [IO.IOException] {
            Start-Sleep -Milliseconds 500
        }
    }
    if (!$setupLock) { throw 'Another setup is still running.' }
    try {
    if (!(Test-Path -LiteralPath $python)) { Invoke-Checked $launcher.Source ($prefix + @('-I','-m','venv',(Join-Path $root 'env'))) }
    & $python -I -B -c 'import rich, psutil' 2>$null
    if ($LASTEXITCODE -ne 0) { Invoke-Checked $python @('-I','-m','pip','install','--only-binary=:all:','--disable-pip-version-check','rich==15.0.0','psutil==7.2.2') }
    $sources = @{
    '__init__.py' = @'
"""LLM Autotune Bot."""

__version__ = "1.0.2"

'@
    '__main__.py' = @'
from .cli import main
from rich.console import Console


def run():
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        return 130
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, IndexError) as exc:
        Console(stderr=True).print(str(exc), markup=False, style="red")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())

'@
    'benchmark_display.py' = @'
"""Live benchmark display: animated terminal rain with measured benchmark status."""

from __future__ import annotations

from .profile_report import config_values, config_summary, explain, brief
import random
import statistics
import time
from rich.console import Group
from rich.cells import cell_len
from rich.live import Live
from rich.text import Text


class BenchmarkDisplay:
    def __init__(self, console, model, total, state):
        self.console = console
        self.model = model
        self.total = total
        self.state = state
        self.completed = 0
        self.candidate = "Preparing"
        self.phase = "Allocating resources"
        self.last = []
        self.latest = {}
        self.streams = []
        self.grid_size = None
        self.rng = random.Random(42)
        self.frame = 0
        self.config = {}
        self.base = None
        self.closing = None
        self.live = None
        self.started = time.monotonic()

    def __enter__(self):
        if self.console.is_terminal:
            self.live = Live(
                get_renderable=self.render,
                console=self.console,
                refresh_per_second=10,
                transient=False,
                vertical_overflow="crop",
            )
            self.live.start(refresh=True)
        else:
            self.console.print(
                f"[bright_green]{self.model} · {self.total} profiles · {self.state}[/]"
            )
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.live:
            if exc_type is None:
                for height in range(min(18, max(4, self.console.height // 2)), 0, -2):
                    self.closing = height
                    self.live.refresh()
                    time.sleep(0.035)
                self.closing = 0
                self.live.refresh()
                time.sleep(0.12)
                self.closing = -1
                self.phase = "Completed" if self.completed == self.total else "Stopped early"
                self.live.refresh()
            self.live.stop()
        return False

    def begin(self, label, profile=None):
        values = config_values(profile or {})
        if self.base is None:
            self.base = values
        self.changed_at = time.monotonic()
        self.config = values
        self.candidate = label
        self.phase = "Loading model"
        self.latest = {}
        if not self.live:
            self.console.print(Text(label, "bold bright_green"))
            for k, v in values.items():
                self.console.print(Text(f"{k}={v} · {explain(k)}"))

    def config_lines(self, width):
        p = self.config
        if not p:
            return []
        lines = []
        line = Text("PROFILE  ", "bold bright_green")
        for part in config_summary(p):
            if line and line.cell_len + cell_len(part) + 3 > width:
                lines.append(line)
                line = Text()
            if line and not line.plain.endswith("  "):
                line.append(" · ", "green")
            line.append(part, "bold #e8f4eb")
        if line:
            lines.append(line)
        changes = [k for k in dict.fromkeys([*p, *self.base]) if p.get(k) != self.base.get(k)]
        keys = changes + [k for k in p if k not in changes and k not in ("device", "model")]
        if changes:
            delta = Text("Δ vs profile 1  ", "bold bright_green")
            delta.append(
                " · ".join(k + "=" + brief(k, p.get(k, "–")) for k in changes), "bold white"
            )
            lines.append(delta)
        if keys:
            k = keys[int((time.monotonic() - self.changed_at) // 4) % len(keys)]
            hint = Text(k + "=" + brief(k, p.get(k, "–")) + "  ", "bright_green")
            hint.append(explain(k), "#b2d8be")
            lines.append(hint)
        for line in lines:
            line.truncate(width, overflow="ellipsis")
        return lines

    def status(self, phase, **metrics):
        if phase is not None:
            self.phase = phase
        self.latest = {**self.latest, **metrics}

    def finish(self, result):
        self.completed += 1
        telemetry = result.get("telemetry", {})
        speed = result.get("speed", [])
        if speed:
            def workload_median(key):
                groups = {}
                for point in speed:
                    workload = (
                        point.get("prompt_tokens"),
                        point.get("output_tokens"),
                        point.get("cached", 0),
                    )
                    groups.setdefault(workload, []).append(point[key])
                return statistics.median(
                    statistics.median(values) for values in groups.values()
                )

            self.latest = {
                **self.latest,
                "decode": workload_median("decode_tok_s"),
                "prefill": workload_median("prefill_tok_s"),
            }
        self.latest = {
            **self.latest,
            "load": result.get("load_s"),
            "vram": telemetry.get("peak_vram_MiB"),
            "free": telemetry.get("min_vram_free_MiB"),
        }
        if result["status"] == "success":
            verdict = "OK"
        else:
            verdict = "FAILED: " + str(result.get("error", "unknown error"))
        self.last = (self.last + [(self.candidate, verdict)])[-3:]
        self.phase = verdict
        if not self.live:
            self.console.print(Text(f"{self.candidate}: {verdict}"))

    # Observed film-like glyph inventory, using Unicode substitutes for mirrored shapes.
    KANA = "ﾊﾋｼﾂｳｰﾅﾐﾓﾆｻﾜｵﾘﾎﾏｴｷﾑﾃｹﾒｶﾕﾗｾﾈｽﾀﾇ"
    GLYPHS = KANA * 3 + '01ƧƐ4Ƽ6798Z*+:=.<>"|¦_日'
    TAIL_COLORS = ("#48ff7c", "#2af25d", "#18bd48", "#0d9636", "#0a6f2a", "#07501e", "#043815")

    def new_stream(self, height, start=False):
        length = self.rng.randint(8, 23)
        head = (
            self.rng.randint(-height, height + length)
            if start
            else -self.rng.randint(1, height // 2 + 2)
        )
        return {
            "head": head,
            "length": length,
            "period": self.rng.randint(1, 4),
            "offset": self.rng.randint(0, 6),
            "highlight": self.rng.random() < 0.22,
            "glyphs": [self.rng.choice(self.GLYPHS) for _ in range(height)],
        }

    def rain_grid(self, width, height):
        if self.grid_size != (width, height):
            self.grid_size = (width, height)
            self.streams = {
                x: self.new_stream(height, True)
                for x in range(0, width - 1, 2)
                if self.rng.random() < 0.87
            }
        self.frame += 1
        grid = {}
        for x, stream in self.streams.items():
            if (self.frame + stream["offset"]) % stream["period"] == 0:
                stream["head"] += 1
                head = stream["head"]
                if 0 <= head < height:
                    stream["glyphs"][head] = self.rng.choice(self.GLYPHS)
                if head > height + stream["length"] + 3:
                    stream = self.new_stream(height)
                    self.streams[x] = stream
            for y in range(
                max(0, stream["head"] - stream["length"] + 1), min(height, stream["head"] + 1)
            ):
                age = stream["head"] - y
                if self.frame % 3 == 0 and self.rng.random() < 0.07:
                    stream["glyphs"][y] = self.rng.choice(self.GLYPHS)
                glyph = stream["glyphs"][y]
                color = (
                    "#e8ffed"
                    if age == 0 and stream["highlight"]
                    else self.TAIL_COLORS[
                        min(
                            len(self.TAIL_COLORS) - 1,
                            age * len(self.TAIL_COLORS) // stream["length"],
                        )
                    ]
                )
                grid[(y, x)] = (glyph, color, age, stream["highlight"])
        return grid

    def value(self, key, unit):
        number = self.latest.get(key)
        return f"{number:.2f} {unit}" if isinstance(number, (int, float)) else "—"

    def status_lines(self, width):
        columns = [
            ("DECODE", self.value("decode", "tok/s")),
            ("PREFILL", self.value("prefill", "tok/s")),
            ("LOAD", self.value("load", "s")),
            ("VRAM", self.value("vram_now", "MiB")),
            ("FREE", self.value("free_now", "MiB")),
            ("POWER", self.value("watts", "W")),
            ("PEAK", self.value("vram", "MiB")),
            ("RAM FREE", self.value("ram", "GiB")),
            ("OUTPUT", self.value("output", "tokens")),
        ]
        count = 3 if width >= 75 else 2
        span = width // count
        lines = []
        for start in range(0, len(columns), count):
            line = Text()
            for label, value in columns[start : start + count]:
                cell = Text(label + "  ", style="#37d865")
                cell.append(value, style="bold #e8f4eb")
                cell.truncate(span - 1)
                cell.pad_right(span - cell.cell_len)
                line.append_text(cell)
            lines.append(line)
        for name, status in self.last[-2:]:
            line = Text(name + "  ·  ", style="#37d865")
            line.append(status, style="#e8f4eb")
            line.truncate(width)
            lines.append(line)
        return lines

    def canvas(self, width, height, status):
        if self.closing == -1:
            return Group(*status)
        grid = self.rain_grid(width, height + len(status))
        body = Text()
        for y in range(height + len(status)):
            if self.closing == 0 and y == height // 2:
                body.append("━" * width, style="bold #bbffcf")
            elif y < height:
                active = (
                    self.closing is None
                    or self.closing > 0
                    and abs(y - height // 2) < self.closing / 2
                )
                x = 0
                while x < width:
                    entry = grid.get((y, x)) if active else None
                    if entry:
                        glyph, color, _, _ = entry
                        body.append(glyph, style=color)
                        x += cell_len(glyph)
                    else:
                        body.append(" ")
                        x += 1
            else:
                line = status[y - height]
                # Let only occasional leading glyphs cross the real status text.
                # The underlying measured value is retained and reappears on the next frames.
                x = 0
                while x < width:
                    entry = grid.get((y, x)) if self.closing is None else None
                    original = line[x : x + 1] if x < len(line) else Text(" ")
                    if (
                        entry
                        and cell_len(entry[0]) == 1
                        and (
                            original.plain == " "
                            or entry[2] == 0
                            and entry[3]
                            and self.frame % 4 == 0
                        )
                    ):
                        body.append(entry[0], style=entry[1])
                        x += 1
                    else:
                        body.append_text(original)
                        x += 1
            if y + 1 < height + len(status):
                body.append("\n")
        return body

    def render(self):
        width = max(16, self.console.width - 1)
        height = max(4, self.console.height // 2)
        ratio = self.completed / max(1, self.total)
        bar_width = min(36, max(10, width // 3))
        filled = int(bar_width * ratio)
        top = Text()
        top.append("LLM AUTOTUNE BOT  /  LIVE BENCHMARK\n", "bold #37f66e")
        top.append(f"{self.model}  |  {self.state}\n", "bold #e8f4eb")
        top.append(f"{self.completed}/{self.total}  ")
        top.append("━" * filled, "#37f66e")
        top.append("─" * (bar_width - filled), "#14552e")
        top.append(f"  {ratio:.0%}  ·  {time.monotonic() - self.started:.1f}s\n", style="#e8f4eb")
        top.append(f"{self.candidate} · {self.phase}", style="#e8f4eb")
        status = self.status_lines(width)
        config = self.config_lines(width)
        header_rows = len(top.wrap(self.console, width))
        available = self.console.height - header_rows - len(config) - 1
        status = status[: max(1, available - 1)]
        height = max(1, min(height, available - len(status)))
        return Group(top, *config, self.canvas(width, height, status))

'@
    'cli.py' = @'
"""LLM Autotune Bot: discover models and test local llama.cpp settings."""

from __future__ import annotations

import argparse
import csv
import copy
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
from rich.text import Text
from rich.theme import Theme
from rich.panel import Panel
from rich.live import Live
from rich.table import Table
from rich.prompt import Prompt, IntPrompt, Confirm
from .core import (
    atomic_json,
    read_ini,
    candidate_profiles,
    default_roots,
    device_list,
    discover,
    fingerprint,
    gguf_header,
    nvidia_devices,
    options,
    seed_profile,
    classify,
    PATH_KEYS,
    command,
)
from .runtime import args_for, exclusive, measure, rank
from .benchmark_display import BenchmarkDisplay
from .profile_report import (
    review_result,
    run_table,
    config_values,
    explain,
    CATEGORIES,
    collect,
    export_report,
    model_groups,
    model_table,
    top_table,
    categories_text,
    top_three,
)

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
        device = "CUDA0"
    settings = plan["settings"]
    state = snapshot["state"]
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
    with exclusive():
        with BenchmarkDisplay(CONSOLE, f"{model_id} · {device}", len(candidates), state) as display:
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
            avg = lambda k: round(workload_median(speed, k), 5) if speed else ""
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
                subtitle="[green]MODEL DISCOVERY  /  BENCHMARK  /  PROFILES[/]",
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
            ("--model-id/--model-path/--base-profile", bool(args.model_id or args.model_path or args.base_profile)),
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
    from .overview import show_demo, compare_files

    if args.demo:
        return show_demo(CONSOLE)
    if args.compare:
        return compare_files(CONSOLE, *args.compare)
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

'@
    'core.py' = @'
"""Portable model discovery, capability-aware candidate generation and profile export."""

from __future__ import annotations

import configparser
import csv
import io
import hashlib
import json
import os
import re
import struct
import subprocess
from pathlib import Path

PATH_KEYS = {"model", "mmproj", "lora", "spec-draft-model", "model-draft", "chat-template-file"}
VOLATILE = {
    "alias",
    "port",
    "host",
    "verbosity",
    "log-colors",
    "load-on-startup",
    "sleep-idle-seconds",
}
ALIASES = {
    "spec-draft-model": "model-draft",
    "spec-draft-device": "device-draft",
    "spec-draft-type-k": "cache-type-k-draft",
    "spec-draft-type-v": "cache-type-v-draft",
}


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
    os.replace(temp, path)


def fingerprint(profile):
    values = {ALIASES.get(k, k): str(v) for k, v in profile.items() if k not in VOLATILE}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:16]


def read_ini(path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string("[header]\n" + Path(path).read_text("utf-8-sig"))
    return {section: dict(cfg[section]) for section in cfg.sections() if section != "header"}


def command(exe, args):
    result = subprocess.run(
        [str(exe), *args],
        capture_output=True,
        text=True,
        encoding="utf8",
        errors="replace",
        timeout=30,
        cwd=Path(exe).resolve().parent,
    )
    output = result.stdout + "\n" + result.stderr
    if result.returncode:
        raise RuntimeError(
            f"Runtime command failed ({result.returncode}): " + output.strip()[-500:]
        )
    return output


def options(exe):
    help_text = command(exe, ["--help"])
    catalog = {}
    group = "general"
    current = []
    for line in help_text.splitlines():
        if line.startswith("-----") and line.rstrip("- ").strip():
            group = line.strip("- ")
            current = []
        flags = (
            re.findall(r"(?<![\w-])--([a-z][a-z0-9-]*)", line.split("  ", 1)[0])
            if line.startswith("--")
            else []
        )
        if not flags and re.match(r"^\s*-(?:\w|-)\S*", line):
            flags = re.findall(r"(?<![\w-])--([a-z][a-z0-9-]*)", line.split("   ", 1)[0])
            if not flags:
                flags = re.findall(r"(?<![\w-])--([a-z][a-z0-9-]*)", line[:43])
        if flags:
            current = flags
            for key in flags:
                catalog[key] = {"section": group, "help": line.strip()}
        elif current and line.strip() and line.startswith(" "):
            for key in current:
                catalog[key]["help"] += " " + line.strip()
    # Every detected option is catalogued; only relevant, compatible performance controls enter the default search.
    for key, entry in catalog.items():
        if key.startswith(
            (
                "moe-cache",
                "cpu-moe",
                "n-cpu-moe",
                "spec-",
                "cache-type",
                "cache-ram",
                "fit",
                "gpu-layers",
                "n-gpu-layers",
                "threads",
                "ctx-size",
                "batch-size",
                "ubatch-size",
                "flash-attn",
                "load-mode",
                "lazy-mode",
                "mmap",
                "no-mmap",
                "no-kv-offload",
                "split-mode",
                "tensor-split",
                "parallel",
                "main-gpu",
                "override-tensor",
            )
        ):
            entry["category"] = "performance / memory; candidate when compatible"
        elif key in PATH_KEYS or key in (
            "model-draft",
            "device",
            "mmproj-device",
            "spec-draft-device",
            "device-draft",
            "hf-repo",
            "hf-file",
        ):
            entry["category"] = "model assets or device binding; preserve compatibility"
        elif key.startswith(
            (
                "temp",
                "top-",
                "min-p",
                "seed",
                "repeat",
                "presence",
                "frequency",
                "sampler",
                "grammar",
                "json-schema",
                "reasoning",
                "jinja",
                "chat-template",
            )
        ):
            entry["category"] = (
                "sampling, quality or chat semantics; fixed during performance comparison"
            )
        else:
            entry["category"] = "runtime / ancillary; recorded, not blindly varied"
    return catalog, help_text


def device_list(exe):
    text = command(exe, ["--list-devices"])
    return [
        dict(
            id=m.group(1),
            name=m.group(2).strip(),
            total_MiB=int(m.group(3)),
            free_MiB=int(m.group(4)),
        )
        for m in re.finditer(r"^\s*(\w+\d+):\s*(.*?)\s*\((\d+) MiB,\s*(\d+) MiB free\)", text, re.M)
    ]


def nvidia_devices():
    fields = [
        "index",
        "name",
        "uuid",
        "pci.bus_id",
        "memory.total",
        "memory.free",
        "memory.used",
        "driver_version",
    ]
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=" + ",".join(fields), "--format=csv,noheader,nounits"],
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    result = []
    for row in csv.reader(io.StringIO(out.strip())):
        if len(row) != len(fields):
            continue
        item = dict(zip(fields, [x.strip() for x in row]))
        try:
            for k in ("index", "memory.total", "memory.free", "memory.used"):
                item[k] = int(float(item[k]))
        except ValueError:
            continue
        result.append(item)
    return result


def default_roots():
    home = Path.home()
    if os.name == "nt":
        paths = [
            home / "models",
            home / ".lmstudio/models",
            home / ".cache/huggingface/hub",
            home / ".cache/llama.cpp",
        ]
    else:
        paths = [
            home / "models",
            home / ".cache/huggingface/hub",
            home / ".cache/llama.cpp",
            home / ".lmstudio/models",
        ]
    if os.environ.get("HF_HOME"):
        paths.append(Path(os.environ["HF_HOME"]) / "hub")
    return list(dict.fromkeys(paths))


# Read only the GGUF metadata header, without loading model tensors. Fixed-length arrays are skipped.
FIXED = {
    0: ("B", 1),
    1: ("b", 1),
    2: ("H", 2),
    3: ("h", 2),
    4: ("I", 4),
    5: ("i", 4),
    6: ("f", 4),
    7: ("?", 1),
    10: ("Q", 8),
    11: ("q", 8),
    12: ("d", 8),
}


def gguf_header(path):
    limit = path.stat().st_size
    with path.open("rb") as f:

        def n(fmt):
            size = struct.calcsize("<" + fmt)
            raw = f.read(size)
            if len(raw) != size:
                raise ValueError("truncated GGUF")
            return struct.unpack("<" + fmt, raw)[0]

        def skip(size):
            if size < 0 or f.tell() + size > limit:
                raise ValueError("invalid GGUF field length")
            f.seek(size, 1)

        def string(keep=True):
            size = n("Q")
            if not keep or size > 1024 * 1024:
                skip(size)
                return None
            data = f.read(size)
            if len(data) != size:
                raise ValueError("truncated GGUF string")
            return data.decode("utf8", "replace")

        def value(kind, keep):
            if kind in FIXED:
                fmt, size = FIXED[kind]
                if keep:
                    return n(fmt)
                skip(size)
                return None
            if kind == 8:
                return string(keep)
            if kind == 9:
                kind, count = n("I"), n("Q")
                if kind in FIXED:
                    skip(count * FIXED[kind][1])
                elif kind == 8:
                    for _ in range(count):
                        string(False)
                else:
                    raise ValueError("unsupported nested GGUF array")
                return None
            raise ValueError(f"unknown GGUF value type {kind}")

        if f.read(4) != b"GGUF":
            raise ValueError("not GGUF")
        version = n("I")
        if version not in (2, 3):
            raise ValueError("unsupported GGUF version")
        _tensors, count = n("Q"), n("Q")
        data = {}
        if count > 500000:
            raise ValueError("invalid GGUF metadata count")
        for _ in range(count):
            key = string()
            kind = n("I")
            want = bool(
                key
                and (
                    key.startswith(("general.", "split."))
                    or key.endswith(
                        (
                            ".context_length",
                            ".block_count",
                            ".expert_count",
                            ".expert_used_count",
                            ".embedding_length",
                            ".pooling_type",
                        )
                    )
                )
            )
            v = value(kind, want)
            if want and v is not None:
                data[key] = v
        return data


NON_LLM = (
    "stable-diffusion",
    "flux",
    "sdxl",
    "sd3",
    "wan",
    "diffusion",
    "qwen-image",
    "moss-image",
    "krea",
    "anima",
)


def classify(path, meta):
    name = path.name.lower()
    arch = str(meta.get("general.architecture", "")).lower()
    typ = str(meta.get("general.type", "")).lower()
    if "mmproj" in name or arch in ("clip", "siglip", "audio_encoder", "vision_encoder"):
        return "projector"
    if typ == "adapter" or "lora" in name:
        return "adapter"
    if any(x in name for x in ("dflash", "draft", "-mtp-", "mtp-")) or "draft" in typ:
        return "draft"
    if any(x in arch for x in NON_LLM) or any(
        x in name
        for x in (
            "diffusion",
            "lustify",
            "krea2",
            "flux",
            "sdxl",
            "wan2.",
            "moss",
            "anima",
            "z-image",
        )
    ):
        return "other"
    if "rerank" in name:
        return "rerank"
    if "embed" in name or "nomic" in name:
        return "embedding"
    if any(x in name for x in ("asr", "whisper", "transcrib")):
        return "asr"
    if not arch:
        return "unknown"
    return "text"


def discover(roots, progress=None):
    found = []
    visited = set()
    for root in roots:
        root = Path(root).expanduser()
        if not root.is_dir():
            continue
        for folder, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [
                d
                for d in dirs
                if d
                not in (
                    ".git",
                    "node_modules",
                    "__pycache__",
                    "$Recycle.Bin",
                    "System Volume Information",
                    "Backups",
                )
            ]
            for name in files:
                if not name.lower().endswith(".gguf"):
                    continue
                path = Path(folder) / name
                try:
                    unique = (
                        str(path.resolve()).casefold() if os.name == "nt" else str(path.resolve())
                    )
                    if unique in visited:
                        continue
                    visited.add(unique)
                    if not path.is_file():
                        continue
                    split = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", name, re.I)
                    if split and int(split.group(1)) != 1:
                        continue
                    meta = gguf_header(path)
                    role = classify(path, meta)
                    size = path.stat().st_size
                    if split:
                        total = int(split.group(2))
                        pieces = []
                        for index in range(1, total + 1):
                            piece = path.parent / (
                                name[: split.start()]
                                + f"-{index:05d}-of-{split.group(2)}.gguf"
                            )
                            if piece.is_file():
                                pieces.append(piece)
                        size = sum(p.stat().st_size for p in pieces)
                        if len(pieces) != total:
                            role = "incomplete"
                    arch = meta.get("general.architecture", "unknown")
                    if not isinstance(arch, str) or not arch:
                        arch = "unknown"
                    prefix = arch + "."
                    display_name = meta.get("general.name")
                    row = dict(
                        path=str(path),
                        name=display_name if isinstance(display_name, str) and display_name else path.stem,
                        filename=name,
                        role=role,
                        architecture=arch,
                        size_bytes=size,
                        context=meta.get(prefix + "context_length"),
                        layers=meta.get(prefix + "block_count"),
                        experts=meta.get(prefix + "expert_count"),
                        active_experts=meta.get(prefix + "expert_used_count"),
                        file_type=meta.get("general.file_type"),
                        metadata=meta,
                    )
                    found.append(row)
                    if progress:
                        progress(len(found), name)
                except (OSError, ValueError, TypeError, struct.error) as error:
                    found.append(
                        dict(
                            path=str(path),
                            name=name,
                            filename=name,
                            role="invalid",
                            error=str(error),
                            size_bytes=0,
                        )
                    )
    return sorted(found, key=lambda row: (row["role"], str(row["name"]).lower()))


def seed_profile(model, supported, device, context=8192):
    if model["role"] not in ("text", "embedding", "rerank", "asr"):
        raise ValueError("GGUF is not an executable base-model candidate")
    try:
        model_context = int(model.get("context") or context)
    except (TypeError, ValueError):
        model_context = context
    if model_context < 1:
        raise ValueError("Model context must be positive")
    result = {
        "model": model["path"],
        "device": device,
        "ctx-size": str(min(model_context, context)),
        "n-gpu-layers": "99",
        "threads": "6",
        "threads-batch": "6",
        "batch-size": "1024",
        "ubatch-size": "512",
        "parallel": "1",
        "flash-attn": "on",
        "cache-type-k": "q8_0",
        "cache-type-v": "q8_0",
    }
    experts = model.get("experts")
    if isinstance(experts, (int, float)) and experts > 0 and "cpu-moe" in supported:
        result["cpu-moe"] = "true"
        if "moe-cache-fit" in supported:
            result["moe-cache-fit"] = "true"
    if model.get("size_bytes", 0) > 6 * 1024**3 and "fit" in supported:
        result["fit"] = "on"
        if "fit-target" in supported:
            result["fit-target"] = "512"
    if model["role"] == "embedding":
        result["embeddings"] = "true"
    if model["role"] == "rerank":
        result["reranking"] = "true"
    return {k: v for k, v in result.items() if k in supported or k == "model"}


def candidate_profiles(base, supported, model, drafts=(), contexts=(), limit=16, variations=()):
    """One-factor screening followed by optional refinement around the best measured seed."""
    variants = []
    seen = set()
    base = dict(base)

    def add(label, profile):
        profile = dict(profile)
        sig = fingerprint(profile)
        if sig in seen:
            return
        seen.add(sig)
        variants.append({"label": label, "profile": profile, "fingerprint": sig})

    def replace(label, **settings):
        if any(k not in supported for k in settings):
            return
        row = dict(base)
        row.update({k: str(v) for k, v in settings.items()})
        add(label, row)

    def set_cache(kind):
        replace("KV " + kind, **{"cache-type-k": kind, "cache-type-v": kind})

    def drop_spec(row):
        return {
            k: v
            for k, v in row.items()
            if not (
                k.startswith("spec-")
                or k
                in (
                    "model-draft",
                    "device-draft",
                    "n-gpu-layers-draft",
                    "gpu-layers-draft",
                    "cache-type-k-draft",
                    "cache-type-v-draft",
                )
            )
        }

    add("baseline", base)
    protected = {
        "host",
        "port",
        "model",
        "mmproj",
        "lora",
        "alias",
        "model-draft",
        "spec-draft-model",
        "device",
        "spec-draft-device",
        "mmproj-device",
        "model-url",
        "model-repo",
        "model-url-draft",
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
        "jinja-file",
        "chat-template-file",
    }
    for key, values in variations:
        if (
            key in protected
            or key.startswith(("hf-", "rpc-", "api-key", "ssl-", "webui-"))
            or key not in supported
        ):
            raise ValueError("Unsupported or protected variation --" + key)
        for value in values:
            replace(f"custom {key}={value}", **{key: value})
    if "spec-type" in supported and (base.get("spec-type") or drafts):
        row = drop_spec(base)
        row["spec-type"] = "none"
        add("no speculation", row)
        if base.get("spec-draft-model") or base.get("model-draft"):
            for n in (2, 4, 6):
                replace("draft " + str(n), **{"spec-draft-n-max": n})
        for draft in drafts:
            kind, path = draft[:2]
            known = draft[2] if len(draft) > 2 else {}
            if not ({"spec-type", "spec-draft-model", "spec-draft-n-max"} <= set(supported)):
                break
            if not Path(path).is_file():
                continue
            row = drop_spec(base)
            row.update(
                {
                    k: v
                    for k, v in known.items()
                    if k in supported and (k.startswith("spec-") or k == "n-gpu-layers-draft")
                }
            )
            row.update(
                {
                    "spec-type": "draft-" + kind,
                    "spec-draft-model": str(path),
                    "spec-draft-n-max": str(
                        known.get("spec-draft-n-max", "2" if kind == "mtp" else "4")
                    ),
                }
            )
            if "spec-draft-device" in supported and base.get("device"):
                row["spec-draft-device"] = base["device"]
            if "n-gpu-layers-draft" in supported:
                row["n-gpu-layers-draft"] = "99"
            add(kind + " configured draft", row)
    set_cache("q4_0")
    set_cache("q8_0")
    set_cache("f16")
    if model.get("experts") or base.get("cpu-moe") == "true" or any("moe-cache" in k for k in base):
        if "moe-cache-fit" in supported:
            row = dict(base)
            row.pop("moe-cache-mib", None)
            row["moe-cache-fit"] = "true"
            if "cpu-moe" in supported:
                row["cpu-moe"] = "true"
            add("automatic MoE cache", row)
            for margin in (512, 768):
                if "fit-target" in supported:
                    add(
                        "automatic MoE reserve " + str(margin),
                        dict(row, **{"fit-target": str(margin)}),
                    )
        try:
            cache = int(base.get("moe-cache-mib", "0"))
        except ValueError:
            cache = 0
        for amount in (cache - 512, cache - 256, cache + 256, cache + 512):
            if amount >= 256 and cache and "moe-cache-mib" in supported:
                row = dict(base)
                row.pop("moe-cache-fit", None)
                row["moe-cache-mib"] = str(amount)
                add("MoE cache " + str(amount) + " MiB", row)
        for share in ("0", "0.1", "0.25"):
            replace("MoE CPU miss share " + share, **{"moe-cache-cpu-share": share})
    try:
        batch_size = int(base.get("batch-size", "2048"))
    except ValueError:
        batch_size = 2048
    for size in (256, 1024):
        if size <= batch_size:
            replace("microbatch " + str(size), **{"ubatch-size": size})
    for size in (512, 2048):
        row = dict(base)
        row["batch-size"] = str(size)
        try:
            if int(row.get("ubatch-size", "0")) > size:
                row["ubatch-size"] = str(size)
        except ValueError:
            pass
        if "batch-size" in supported:
            add("batch " + str(size), row)
    for ctx in contexts:
        if not model.get("context") or ctx <= int(model["context"]):
            replace("context " + str(ctx), **{"ctx-size": ctx})
    for threads in (4, 8):
        replace("threads " + str(threads), **{"threads": threads, "threads-batch": threads})
    for state in ("on", "auto"):
        replace("flash attention " + state, **{"flash-attn": state})
    for cache in (0, 1024, 4096):
        replace("prompt RAM cache " + str(cache), **{"cache-ram": cache})
    if "fit" in supported:
        replace("automatic layer fit", fit="on")
    if "no-mmap" in supported:
        row = dict(base)
        row.pop("mmap", None)
        row.pop("load-mode", None)
        row["no-mmap"] = "true"
        add("no mmap", row)
    if "load-mode" in supported:
        row = dict(base)
        row.pop("mmap", None)
        row.pop("no-mmap", None)
        row["load-mode"] = "mmap"
        add("mapped weights", row)
    if "no-kv-offload" in supported:
        replace("CPU KV cache", **{"no-kv-offload": "true"})
    if "cache-reuse" in supported:
        for reuse in (0, 128, 256):
            replace("cache reuse " + str(reuse), **{"cache-reuse": reuse})
    if "lazy-mode" in supported:
        for mode in ("on", "off", "auto"):
            replace("lazy " + mode, **{"lazy-mode": mode})
    if "no-kv-unified" in supported:
        row = dict(base)
        row.pop("kv-unified", None)
        row["no-kv-unified"] = "true"
        add("separate KV slots", row)
    if "kv-unified" in supported:
        row = dict(base)
        row.pop("no-kv-unified", None)
        row["kv-unified"] = "true"
        add("unified KV slots", row)
    if "fit" in supported and "fit-target" in supported:
        for margin in (512, 768, 1024):
            replace("fit reserve " + str(margin), fit="on", **{"fit-target": margin})
    if "spec-type" in supported and not base.get("spec-type", "").startswith("draft-"):
        spec_help = supported["spec-type"]["help"]
        for kind in ("ngram-simple", "ngram-mod", "ngram-map-k4v"):
            if kind in spec_help:
                replace("lookup " + kind, **{"spec-type": kind})
    if base.get("spec-type", "").startswith("draft-"):
        for probability in ("0.1", "0.2", "0.5"):
            replace("draft minimum p " + probability, **{"spec-draft-p-min": probability})
        for minimum in (1, 2):
            replace("draft minimum " + str(minimum), **{"spec-draft-n-min": minimum})
        for kind in ("q8_0", "bf16"):
            replace("draft KV " + kind, **{"spec-draft-type-k": kind, "spec-draft-type-v": kind})
        for threads in (2, 4):
            replace(
                "draft threads " + str(threads),
                **{"spec-draft-threads": threads, "spec-draft-threads-batch": threads},
            )
    if "spec-draft-n-ubatch" in supported and base.get("spec-type", "").startswith("draft-"):
        for ub in (64, 128, 256):
            replace("draft microbatch " + str(ub), **{"spec-draft-n-ubatch": ub})
    if limit is None or len(variants) <= limit:
        return variants
    # Keep a small budget representative instead of spending it on one dimension.
    def group(row):
        label = row["label"].lower()
        for name in ("custom", "draft", "kv", "moe", "microbatch", "batch", "context", "threads", "flash", "prompt", "fit", "load", "mapped", "no mmap", "cpu kv", "cache", "lazy", "separate", "unified", "lookup", "automatic", "no speculation"):
            if label.startswith(name):
                return name
        return label.split()[0] if label else "other"

    selected = variants[:1]
    counts = {group(variants[0]): 1}
    remaining = variants[1:]
    while remaining and len(selected) < limit:
        progressed = False
        for row in list(remaining):
            if len(selected) >= limit:
                break
            key = group(row)
            if counts.get(key, 0) < 2:
                selected.append(row)
                counts[key] = counts.get(key, 0) + 1
                remaining.remove(row)
                progressed = True
        if not progressed:
            selected.extend(remaining[: limit - len(selected)])
            break
    return selected


def profile_text(name, profile, description):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(name)).strip("-") or "profile"
    comment = "; " + re.sub(r"[\r\n]+", " ", str(description))
    lines = [comment, "[" + safe + "]"]
    for key, value in profile.items():
        if key in VOLATILE:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", str(key)):
            raise ValueError("Invalid profile option: " + str(key))
        text = str(value)
        if "\n" in text or "\r" in text:
            raise ValueError("Profile values must not contain line breaks: " + str(key))
        lines.append(f"{key} = {text}")
    return "\n".join(lines) + "\n"


def export_profiles(path, entries):
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    sections = []
    for index, row in enumerate(entries, 1):
        label = f"{row['model']}--{row['purpose']}--{index:02d}"
        description = f"{row.get('status', 'measured')} | {row.get('device_state', 'unknown')} | {row.get('description', '')}"
        content = profile_text(label, row["profile"], description)
        sections.append(content)
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", label).strip("-")
        (directory / (safe + ".ini")).write_text(content, "utf8")
    target = directory / "all-profiles.ini"
    if target.exists():
        target.replace(directory / "all-profiles.ini.bak")
    target.write_text("\n".join(sections), "utf8")
    atomic_json(directory / "profiles.json", entries)

def screening_profiles(candidates, supported, model, contexts):
    """Offer small changes first, retaining the original as the reference."""
    if not candidates:
        return []
    base = dict(candidates[0]["profile"])
    rows = []
    seen = set()

    def add(label, profile):
        key = fingerprint(profile)
        if key not in seen:
            rows.append(dict(label=label, profile=profile, fingerprint=key))
            seen.add(key)

    def vary(label, **settings):
        if all(key in supported for key in settings):
            add(label, {**base, **{k: str(v) for k, v in settings.items()}})

    add(candidates[0]["label"], dict(base))
    for context in contexts:
        if context > 0 and (not model.get("context") or context <= int(model["context"])):
            vary(f"Context {context}", **{"ctx-size": context})
    for k, v in (("q8_0", "q4_0"), ("q4_0", "q4_0"), ("q8_0", "q8_0")):
        vary(f"KV {k}/{v}", **{"cache-type-k": k, "cache-type-v": v})
    for size in (256, 128, 512):
        if size <= int(base.get("batch-size", 2048)):
            vary(f"Microbatch {size}", **{"ubatch-size": size})
    if base.get("spec-type", "").startswith("draft-"):
        for p in ("0.20", "0.50", "0.10"):
            vary("Draft probability " + p, **{"spec-draft-p-min": p})
        vary("Draft up to 8", **{"spec-draft-n-max": 8})
    for item in candidates[1:]:
        if "draft" in item["label"].lower() and "model" in " ".join(item["profile"]) and item["profile"].get("spec-type") != base.get("spec-type"):
            add(item["label"], item["profile"])
    if model.get("experts") or any(key.startswith("moe-cache") for key in base):
        for item in candidates:
            if "automatic moe" in item["label"].lower():
                add(item["label"], item["profile"])
        if "moe-cache-mib" in supported and str(base.get("moe-cache-mib","")).isdigit():
            for difference in (128, 192, 256, 512):
                size = int(base["moe-cache-mib"]) - difference
                if size >= 256:
                    row = dict(base)
                    row.pop("moe-cache-fit",None)
                    row["moe-cache-mib"] = str(size)
                    add(f"Expert cache {size} MiB",row)
    for item in candidates:
        add(item["label"], item["profile"])
    return rows

'@
    'overview.py' = @'
"""Path-free terminal pages. Display synthetic examples or paired local measurements."""

import json
from pathlib import Path
from statistics import median
from math import isfinite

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

'@
    'profile_report.py' = @'
"""Evidence-based model ratings and a single annotated llama.cpp INI export."""

from __future__ import annotations

import json
import os
import re
import statistics
from collections import defaultdict
from pathlib import Path

from rich.table import Table
from rich.console import Group
from rich.text import Text

from .core import VOLATILE, fingerprint

CATEGORIES = (
    "short-text",
    "long-text",
    "coding",
    "long-coding",
    "vision",
    "reasoning",
    "math",
    "tool-use",
    "ocr",
    "grounding",
    "embedding",
    "reranking",
    "asr",
    "fast-response",
    "low-memory",
)
LONG_CONTEXT = 16384


# Shared by the live view, rankings, CSV and INI. Values are requested settings.
HELP = dict(
    line.split(" ", 1)
    for line in """
device Execution device (CUDA0 is the first visible NVIDIA GPU)
ctx-size Combined input and output token capacity
cache-type-k Key precision in the attention cache
cache-type-v Value precision in the attention cache
flash-attn Flash attention mode
batch-size Logical batch size in tokens
ubatch-size Physical microbatch size in tokens
threads CPU threads for generation
threads-batch CPU threads for prompt processing
n-gpu-layers Number of layers requested on GPU
parallel Concurrent slots sharing context
cpu-moe Keep expert weights on CPU
n-cpu-moe Number of expert layers on CPU
moe-cache-mib Expert cache budget in MiB
moe-cache-fit Size the expert cache automatically
moe-cache-cpu-share Fraction of expert work assigned to CPU
spec-type Speculative decoding algorithm
spec-draft-n-max Maximum proposed tokens per step
spec-draft-n-min Minimum proposed tokens per step
spec-draft-p-min Draft acceptance probability threshold
spec-draft-n-ubatch Draft microbatch size
spec-draft-threads Draft generation threads
spec-draft-threads-batch Draft prompt processing threads
spec-draft-type-k Draft key cache format
spec-draft-type-v Draft value cache format
spec-draft-device Draft device
spec-draft-model Draft model
n-gpu-layers-draft GPU layers for the draft model
spec-ngram-mod-n-match Tokens to match in the lookup history
spec-ngram-mod-n-max Maximum lookup continuation
fit Automatic memory fitting
fit-target Requested free device memory in MiB
cache-ram Prompt cache budget in RAM
cache-reuse Minimum reusable cache length
kv-unified Share KV space across sequences
no-kv-unified Disable unified KV storage
no-kv-offload Keep KV storage on CPU
no-mmap Disable memory mapping
load-mode Model loading strategy
lazy-mode Load on first use
split-mode Distribution across devices
override-tensor Tensor placement rule
mmproj Multimodal projector
mmproj-device Projector device
mmproj-offload Offload projector computation
no-mmproj-offload Keep projector on CPU
lora Low-rank adapter
model GGUF weights
embedding Embedding mode
pooling Pooling strategy
rerank Reranking mode
chat-template-file Chat template file
chat-template-kwargs Extra chat template arguments
jinja Render the Jinja chat template
reasoning Reasoning mode
reasoning-budget Maximum reasoning tokens
reasoning-format Reasoning output format
temp Sampling temperature
top-k Maximum number of token candidates
top-p Cumulative probability cutoff
min-p Relative probability floor
presence-penalty Penalty for tokens already seen
repeat-penalty Repetition penalty (1 is neutral)
""".strip().splitlines()
)
for alias, original in {
    "draft-p-min": "spec-draft-p-min",
    "model-draft": "spec-draft-model",
    "device-draft": "spec-draft-device",
    "cache-type-k-draft": "spec-draft-type-k",
    "cache-type-v-draft": "spec-draft-type-v",
    "gpu-layers": "n-gpu-layers",
    "gpu-layers-draft": "n-gpu-layers-draft",
}.items():
    HELP[alias] = HELP[original]


def config_values(profile):
    return {
        k: str(profile[k])
        for k in sorted(
            profile.keys() - VOLATILE,
            key=lambda k: (k not in HELP, list(HELP).index(k) if k in HELP else k),
        )
    }


def explain(k):
    return HELP.get(k, "See llama-server --help for --" + k)


def brief(k, v):
    return (
        Path(v).name
        if k in ("model", "lora", "mmproj", "spec-draft-model", "model-draft", "chat-template-file")
        else v
    )


def config_summary(profile):
    p = config_values(profile)
    groups = [
        ("Context", "ctx-size"),
        ("KV K/V", "cache-type-k", "cache-type-v"),
        ("Flash", "flash-attn"),
        ("Batch/Teil", "batch-size", "ubatch-size"),
        ("Threads output/input", "threads", "threads-batch"),
        ("GPU-Layer", "n-gpu-layers"),
        ("Slots", "parallel"),
        ("MoE MiB", "moe-cache-mib"),
        ("MoE Auto", "moe-cache-fit"),
        ("CPU-MoE", "cpu-moe"),
        ("Spekulation", "spec-type"),
        ("Entwurf", "spec-draft-n-max"),
        ("Vision/Audio", "mmproj"),
    ]
    return [
        g[0] + " " + ("/".join(brief(k, p.get(k, "–")) for k in g[1:]))
        for g in groups
        if any(k in p for k in g[1:])
    ]


def config_table(profiles):
    table = Table(
        expand=True,
        title="Profile comparison · – = unset",
        border_style="green",
        header_style="bold bright_green",
        show_lines=False,
        padding=(0, 1),
    )
    table.add_column("Option", ratio=5)
    for i in range(len(profiles)):
        table.add_column(f"Rank {i + 1}", ratio=3)
    table.add_column("Meaning", ratio=8)
    for k in config_values({k: v for p in profiles for k, v in p.items()}):
        vals = [str(p.get(k, "–")) for p in profiles]
        style = "bold bright_green" if len(set(vals)) > 1 else "white"
        table.add_row(
            Text(k, style=style), *[Text(brief(k, v), style=style) for v in vals], Text(explain(k))
        )
    table.caption = "Green marks differences. KV caches past tokens. A dash means unset. Requests may override profile settings."
    return table


def run_table(results):
    table = Table(
        expand=True,
        title="Current run · Settings and measurements",
        border_style="green",
        header_style="bright_green",
        show_lines=True,
    )
    for name in ("Profile", "Settings", "Reported context / MoE", "Decode tok/s", "Status"):
        table.add_column(name)
    for r in results:
        m = r.get("resolved", {})
        speed = median(r.get("speed", []), "decode_tok_s")
        vals = config_values(r["profile"])
        table.add_row(
            Text(r["label"]),
            Text(" · ".join(k + "=" + brief(k, v) for k, v in vals.items() if k != "model")),
            str(m.get("context_slot") or "–")
            + " / "
            + (str(m["moe_cache_MiB"]) + " MiB" if m.get("moe_cache_MiB") is not None else "–"),
            f"{speed:.2f}" if speed is not None else "–",
            Text(r["status"] + (" · " + r["note"] if r.get("note") else "")),
        )
    errors = Table(title="Antwortfehler", border_style="green", header_style="bright_green")
    for k in ("Profile", "Task", "Expected", "Answer", "Finding"):
        errors.add_column(k)
    for r in results:
        for t in r.get("answer_errors", []):
            errors.add_row(
                *[
                    Text(str(v))
                    for v in (r["label"], t["task"], t["expected"], t["answer"], t["reason"])
                ]
            )
    return Group(table, errors) if errors.row_count else table


import ast

EXPECTED = {
    "text": "railway",
    "reasoning": "45",
    "coding-add": "def add(a,b): return a+b",
    "coding-square": "def square(x): return x*x",
    "long-coding-1": "def adjust_cost(x): return x + 731",
    "long-coding-2": "def adjust_total(x): return x + 419",
    "needle": "SUN-73921",
    "embedding": "Four vectors of equal length",
    "rerank": "Treffer 0 an erster Stelle",
    "asr": "blue, train, station, morning",
}


def problems(r, vision=None):
    rows = []

    def record(task, t, expected=None):
        if t.get("correct") is not False:
            return
        answer = t.get("answer")
        expected = expected or EXPECTED.get(task, "see validation log")
        kind = "Deviation"
        ok = False
        if answer is None:
            kind = "Only the check result was saved"
        elif not answer.strip():
            kind = "Empty response"
        elif "coding" in task:
            try:
                code = re.sub(r"^\x60{3}(?:python)?\s*|\s*\x60{3}$", "", answer.strip(), flags=re.I)
                tree = ast.parse(code)
                for fn in tree.body:
                    if isinstance(fn, ast.FunctionDef) and ast.get_docstring(fn) is not None:
                        fn.body = fn.body[1:]
                same = ast.dump(tree) == ast.dump(ast.parse(expected))
                if (
                    same
                    and task.startswith("long")
                    and (
                        t.get("tokens", 0) < 16384
                        or abs(
                            t["tokens"] - (r.get("needle", {}).get("target_tokens", 17000) - 160)
                        )
                        > 96
                    )
                ):
                    kind = "Context length missed"
                elif same:
                    kind = "Additional docstring"
                    ok = True
                else:
                    kind = "Code differs"
            except (ValueError, SyntaxError, RecursionError):
                kind = "Python syntax or output format"
        elif task == "reasoning":
            kind = "Arithmetic error" if answer.strip().isdigit() else "Number or output format"
        elif task == "vision":
            kind = "OCR missing or inconsistent: " + ", ".join(
                k for k in vision or [] if k.casefold() not in answer.casefold()
            )
        elif task == "needle" and expected in answer:
            kind = "Context length missed"
        rows.append(
            dict(
                task=task,
                expected=expected,
                answer=answer,
                reason=kind,
                strict=False,
                body_matches=ok,
            )
        )

    for t in r.get("quality", []):
        record(t["task"], t, " | ".join(vision) if vision and t["task"] == "vision" else None)
    for i, t in enumerate(r.get("long_coding", {}).get("tests", []), 1):
        record(f"long-coding-{i}", t)
    record("needle", r.get("needle", {}))
    for t in r.get("special", []):
        record(r.get("role", "special"), t)
    return rows


def review_result(r, vision=None):
    if r.get("review_version") == 1:
        return r
    from copy import deepcopy

    r = deepcopy(r)
    issues = problems(r, vision)
    r["review_version"] = 1
    r["answer_errors"] = [t for t in issues if not t["body_matches"]]
    for t in issues:
        if not t["body_matches"]:
            continue
        if t["task"].startswith("long-coding"):
            lng = r["long_coding"]
            test = lng["tests"][int(t["task"][-1]) - 1]
            lng.setdefault("strict_correct", lng["correct"])
            lng["correct"] += 1
        else:
            test = next(x for x in r["quality"] if x["task"] == t["task"])
        test.update(strict_correct=False, correct=True, note="Additional docstring")
        r["note"] = "Additional docstring"
    return r


def count(tests):
    return {"correct": sum(x.get("correct") is True for x in tests), "total": len(tests)}


def median(rows, key):
    values = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
    return statistics.median(values) if values else None


def metrics_for(metrics):
    if "speed" in metrics:
        tests = metrics.get("quality", [])
        speed = metrics["speed"]
        needle = metrics.get("needle", {})
        telemetry = metrics.get("telemetry", {})
        special = metrics.get("special", [])
        return {
            "quality": count(tests),
            "coding": count([x for x in tests if x["task"].startswith("coding")]),
            "vision": count([x for x in tests if x["task"] == "vision"]),
            "reasoning": count([x for x in tests if x["task"] == "reasoning"]),
            "text": count([x for x in tests if x["task"] == "text"]),
            "ocr": count(
                [
                    x
                    for x in tests
                    if x["task"] == "vision" and metrics.get("vision_probe_kind") == "ocr"
                ]
            ),
            "special": count(special),
            "role": metrics.get("role", "text"),
            "needle": {
                "correct": needle.get("correct"),
                "tokens": needle.get("prompt_tokens", 0),
                "error": needle.get("error"),
            },
            "long_coding": metrics.get("long_coding", {}),
            "decode_tok_s": median(speed, "decode_tok_s"),
            "prefill_tok_s": median(speed, "prefill_tok_s"),
            "seconds_per_token": median(speed, "seconds_per_token"),
            "load_s": metrics.get("load_s"),
            "special_s": median(special, "seconds"),
            "cache": metrics.get("cache", []),
            "answer_errors": metrics.get("answer_errors", []),
            "note": metrics.get("note", ""),
            "workloads": speed,
            "resources": telemetry,
            "resolved": metrics.get("resolved", {}),
        }
    quality = metrics.get("verified_quality", {})
    tests = []
    if metrics.get("file"):
        try:
            tests = [
                x
                for x in json.loads(Path(metrics["file"]).read_text("utf8")).get("measurements", [])
                if isinstance(x.get("correct"), bool)
            ]
        except (ValueError, OSError):
            pass

    def cases(*names):
        return count([x for x in tests if any(k in x.get("case", "").casefold() for k in names)])

    return {
        "quality": quality,
        "coding": metrics.get("coding", {}),
        "vision": metrics.get("vision", {}),
        "text": cases("ifeval", "control", "format", "translation", "summar"),
        "reasoning": cases("mmlu", "connections", "reasoning"),
        "math": cases("gsm8k", "math", "arithmetic"),
        "tool-use": cases("bfcl", "tool call"),
        "ocr": cases("ocr"),
        "grounding": cases("screenspot", "grounding", "button"),
        "special": quality if metrics.get("special_s") is not None else {},
        "needle": {
            "correct": True if metrics.get("full_context_verified", 0) else None,
            "tokens": metrics.get("full_context_verified", 0),
            "historical_tests": metrics.get("long", {}),
        },
        "long_coding": {},
        "decode_tok_s": metrics.get("text_decode"),
        "prefill_tok_s": metrics.get("text_prefill"),
        "seconds_per_token": 1 / metrics["text_decode"] if metrics.get("text_decode") else None,
        "load_s": metrics.get("load_s"),
        "special_s": metrics.get("special_s"),
        "cache_decode_tok_s": metrics.get("cache_decode"),
        "decode_32k_tok_s": metrics.get("standard_decode_32k"),
        "prefill_32k_tok_s": metrics.get("standard_prefill_32k"),
        "resources": {
            k: metrics.get(k)
            for k in (
                "peak_vram_MiB",
                "headroom_MiB",
                "min_ram_GiB",
                "page_growth_GiB",
                "mean_W",
                "peak_W",
                "peak_C",
                "battery_delta_mWh",
            )
        },
        "measurement_count": metrics.get("measurement_count"),
    }


def assessment(row):
    profile = row["profile"]
    evidence = row["evidence"]
    categories = {key: {"status": "untested"} for key in CATEGORIES}
    observed = [e["metrics"] for e in evidence]

    def apply(category, scores):
        scores = [s for s in scores if s.get("total", 0)]
        if scores:
            # A failed test in either protocol is visible and prevents a blanket pass.
            correct = sum(s["correct"] for s in scores)
            total = sum(s["total"] for s in scores)
            categories[category] = {
                "status": "pass" if correct == total else "partial" if correct else "fail",
                "correct": correct,
                "total": total,
            }

    specialist = (
        "embedding"
        if ("embed" in row["model"] or "embeddings" in profile or "embedding" in profile)
        else "reranking"
        if ("rerank" in row["model"] or "reranking" in profile)
        else "asr"
        if "asr" in row["model"]
        else None
    )
    if "rerank" in profile or "rerank" in row["model"]:
        specialist = "reranking"
    if specialist:
        apply(specialist, [m["special"] for m in observed])
    else:
        for category, key in [
            ("short-text", "text"),
            ("coding", "coding"),
            ("reasoning", "reasoning"),
            ("vision", "vision"),
            ("math", "math"),
            ("tool-use", "tool-use"),
            ("ocr", "ocr"),
            ("grounding", "grounding"),
        ]:
            apply(category, [m.get(key, {}) for m in observed])
        needles = [m["needle"] for m in observed]
        verified = max((n["tokens"] for n in needles if n.get("correct") is True), default=0)
        failed = sorted(n["tokens"] for n in needles if n.get("correct") is False)
        status = (
            "pass"
            if verified >= LONG_CONTEXT and not any(n <= verified for n in failed)
            else "partial"
            if verified
            else "fail"
            if failed
            else "untested"
        )
        categories["long-text"] = {
            "status": status,
            "verified_tokens": verified,
            "failed_at_tokens": failed,
            "minimum_tokens": LONG_CONTEXT,
            "probe_errors": [n["error"] for n in needles if n.get("error")],
        }
        code_evidence = [e for e in evidence if e["metrics"].get("long_coding", {}).get("total")]
        current = (
            preferred_evidence({"evidence": code_evidence})["runtime"] if code_evidence else None
        )
        long_code = [e["metrics"]["long_coding"] for e in code_evidence if e["runtime"] == current]
        if long_code:
            apply("long-coding", long_code)
            categories["long-coding"]["verified_tokens"] = max(
                (
                    x.get("tokens", 0)
                    for x in long_code
                    if x.get("total", 0) and x["correct"] == x["total"]
                ),
                default=0,
            )
        if (
            categories["long-coding"]["status"] == "pass"
            and categories["long-text"]["status"] != "pass"
        ):
            categories["long-coding"]["status"] = "partial"
        categories["long-coding"]["reason"] = (
            "Requires both verified long-context retention and independent long-context coding tasks; short coding and allocation alone are insufficient."
        )
        speeds = [m["decode_tok_s"] for m in observed if m.get("decode_tok_s") is not None]
        if speeds:
            categories["fast-response"] = {
                "status": "pass" if min(speeds) >= 30 else "partial",
                "min_observed_tok_s": min(speeds),
                "threshold_tok_s": 30,
            }
    resources = [m["resources"] for m in observed]
    reserves = [r.get("min_vram_free_MiB", r.get("headroom_MiB")) for r in resources]
    reserves = [v for v in reserves if v is not None]
    ram = [r["min_ram_GiB"] for r in resources if r.get("min_ram_GiB") is not None]
    pages = [r["page_growth_GiB"] for r in resources if r.get("page_growth_GiB") is not None]
    safe = bool(
        reserves and ram and pages and min(reserves) >= 256 and min(ram) >= 4 and max(pages) <= 0.5
    )
    categories["low-memory"] = {
        "status": "pass" if safe else "partial" if reserves else "untested",
        "min_vram_free_MiB": min(reserves, default=None),
        "min_ram_GiB": min(ram, default=None),
        "max_page_growth_GiB": max(pages, default=None),
    }
    return categories


def collect(catalog, directories):
    grouped = {}

    def add(model, state, profile, protocol, metrics, label, device=None, runtime=None):
        device_key = (device or {}).get("uuid") or (device or {}).get("id") or profile.get("device", "unknown")
        key = (model, state, fingerprint(profile), device_key, runtime or "archive")
        row = grouped.setdefault(
            key,
            {
                "model": model,
                "state": state,
                "id": key[2],
                "profile": profile,
                "gpu": device or {"id": profile.get("device", "unknown")},
                "evidence": [],
            },
        )
        item = {
            "protocol": protocol,
            "runtime": runtime or "historical source build (see archive)",
            "label": label,
            "metrics": metrics_for(metrics),
        }
        if device:
            row["gpu"] = device
        if item not in row["evidence"]:
            row["evidence"].append(item)

    for r in catalog.get("models", []) if isinstance(catalog, dict) else []:
        for state in ("baseline", "candidate"):
            metrics = r.get(state)
            if metrics and metrics.get("completed", True):
                add(
                    r["model"],
                    state,
                    r["profile"],
                    "matched A/B archive",
                    metrics,
                    " / ".join(r.get("labels", [])),
                )
    for directory in directories:
        for path in sorted(Path(directory).glob("*/results.json")):
            try:
                plan_path = path.parent / "replay-plan.json"
                if not plan_path.exists():
                    plan_path = path.parent / "plan.json"
                plan = json.loads(plan_path.read_text("utf8"))
                hardware = (
                    json.loads((path.parent / "hardware.json").read_text("utf8"))
                    if (path.parent / "hardware.json").exists()
                    else plan["hardware"]
                )
                for r in json.loads(path.read_text("utf8")):
                    r = review_result(r, plan["settings"].get("vision_expected"))
                    if r["status"] == "success":
                        add(
                            plan["model_id"],
                            hardware["state"],
                            r["profile"],
                            "live screening",
                            r,
                            r["label"],
                            next(iter(plan.get("settings", {}).get("gpu_selection") or []), None)
                            or ({"uuid": r["gpu_uuid"]} if r.get("gpu_uuid") else None),
                            r.get("runtime_version") or hardware.get("runtime_version"),
                        )
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
    rows = list(grouped.values())
    for row in rows:
        row["use_cases"] = assessment(row)
    return sorted(rows, key=lambda r: (r["model"], r["state"], r["id"]))


def preferred_evidence(row):
    evidence = row["evidence"]

    def version(item):
        match = re.search(r"build\s+(\d+)", item.get("runtime", ""))
        return int(match.group(1)) if match else -1

    live = [item for item in evidence if item["protocol"] == "live screening"]
    if live:
        return max(enumerate(live), key=lambda pair: (version(pair[1]), pair[0]))[1]
    return evidence[0]


def rank_key(row, purpose=None):
    ratings = row["use_cases"]
    row["evidence"]
    passed = sum(
        ratings[c]["status"] == "pass"
        for c in CATEGORIES
        if c not in ("low-memory", "fast-response")
    )
    partial = sum(x["status"] == "partial" for x in ratings.values())
    selected = ratings.get(purpose, {})
    grade = {"pass": 3, "partial": 2, "untested": 1, "fail": 0}.get(selected.get("status"), 0)
    safe = ratings["low-memory"]["status"] == "pass"
    long = ratings["long-text"].get("verified_tokens", 0)
    # Compare throughput only within the same evidence class; broader tests are ranked first.
    preferred = preferred_evidence(row)
    m = preferred["metrics"]
    q = m["quality"]
    accuracy = q.get("correct", 0) / max(1, q.get("total", 0))
    speed = m.get("decode_tok_s") or 0
    if purpose == "long-coding":
        return (
            grade,
            safe,
            ratings["long-coding"].get("verified_tokens", 0),
            accuracy,
            passed,
            speed,
        )
    if purpose == "long-text":
        return (grade, safe, long, accuracy, passed, speed)
    if purpose == "fast-response":
        return (grade, safe, speed, accuracy)
    if purpose == "low-memory":
        return (grade, safe, ratings["low-memory"].get("min_vram_free_MiB") or 0, passed, accuracy)
    return (
        grade,
        safe,
        passed,
        accuracy,
        -partial,
        long,
        speed,
    )


def top_three(rows, purpose=None):
    ordered = sorted(rows, key=lambda r: rank_key(r, purpose), reverse=True)
    if purpose or not ordered:
        return ordered[:3]
    # Present three distinct configurations covering general quality, validated context and speed.
    result = [ordered[0]]
    for use in ("long-text", "fast-response"):
        candidates = [
            r
            for r in rows
            if r not in result
            and r["use_cases"][use]["status"] == "pass"
            and r["use_cases"]["low-memory"]["status"] == "pass"
        ]
        if candidates:
            result.append(max(candidates, key=lambda r: rank_key(r, use)))
    result.extend(r for r in ordered if r not in result)
    return result[:3]


def model_groups(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["model"], row["state"])].append(row)
    return groups


def categories_text(row, statuses=("pass",)):
    return ", ".join(c for c in CATEGORIES if row["use_cases"][c]["status"] in statuses) or "—"


def model_table(rows, state):
    table = Table(
        title=f"Model capabilities · {state}",
        border_style="green",
        header_style="bold bright_green",
        show_lines=True,
        caption="Passed and partial refer to measured probes. Unlisted tasks are untested or failed.",
    )
    for label in (
        "Model",
        "Profiles",
        "Passed in any profile",
        "Partial / limitations in any profile",
        "Long coding",
    ):
        table.add_column(label, overflow="fold")
    for (model, side), group in model_groups(rows).items():
        if side != state:
            continue
        passed = {c for r in group for c in CATEGORIES if r["use_cases"][c]["status"] == "pass"}
        partial = {
            c for r in group for c in CATEGORIES if r["use_cases"][c]["status"] == "partial"
        } - passed
        table.add_row(
            Text(str(model)),
            str(len(group)),
            Text(", ".join(c for c in CATEGORIES if c in passed) or "—"),
            Text(", ".join(c for c in CATEGORIES if c in partial) or "—"),
            next(
                (
                    status
                    for status in ("pass", "partial", "fail", "untested")
                    if any(r["use_cases"]["long-coding"]["status"] == status for r in group)
                ),
                "untested",
            ),
        )
    return table


def top_table(rows, model, state, purpose=None):
    table = Table(
        title=f"Top 3 · {model} · {state}" + (f" · {purpose}" if purpose else ""),
        border_style="green",
        header_style="bold green",
        show_lines=True,
        caption="Overall: quality, verified context, speed. Long coding requires its own test.",
    )
    for label in (
        "Rank / profile",
        "Decode t/s",
        "Allocated / verified",
        "VRAM reserve",
        "Passed probes",
        "Partial / failed",
        "Long coding",
    ):
        table.add_column(label, overflow="fold")
    for i, r in enumerate(
        top_three([x for x in rows if x["model"] == model and x["state"] == state], purpose), 1
    ):
        e = preferred_evidence(r)
        m = e["metrics"]
        speed = m.get("decode_tok_s")
        v = r["use_cases"]["long-text"].get("verified_tokens", 0)
        reserve = r["use_cases"]["low-memory"].get("min_vram_free_MiB")
        label = e["label"].split(" / ")[0]
        build = re.search(r"build\s+(\d+)", e.get("runtime", ""))
        runtime = "b" + build.group(1) if build else "archive"
        table.add_row(
            Text(f"{i}. {label}\n{r['id']} · {r['profile'].get('device', '?')}\n{runtime}"),
            f"{speed:.2f}" if speed is not None else "—",
            f"{r['profile'].get('ctx-size', '—')} / {v}",
            f"{reserve} MiB" if reserve is not None else "—",
            Text(categories_text(r)),
            Text(categories_text(r, ("partial", "fail"))),
            Text(r["use_cases"]["long-coding"]["status"] + (" · " + m["note"] if m.get("note") else "")),
        )
    profiles = [
        r["profile"]
        for r in top_three(
            [x for x in rows if x["model"] == model and x["state"] == state], purpose
        )
    ]
    return Group(table, config_table(profiles)) if profiles else table


def export_report(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "# llama.cpp profile export | schema=2",
        "# All metadata lines are comments. JSON follows the literal prefix # profile-json=.",
        "# Statuses: pass, partial, fail, untested. Short task probes are screening evidence.",
        "# Long-text requires >=16384 checked tokens. Long-coding requires a dedicated long coding probe.",
        "# Choose matching GPU state and case-specific validated settings. Relative performance depends on benchmark protocol.",
    ]
    lines = header + [
        "# Profile defaults. Requests may override settings. KV q4/q8/f16: about 4/8/16 bits per value."
    ]
    lines.extend(
        "# " + k + " = " + re.sub(r"[\r\n]+", " ", explain(k))
        for k in config_values({k: v for r in rows for k, v in r["profile"].items()})
    )
    groups = model_groups(rows)
    for (model, state), group in groups.items():
        ranks = {r["id"]: i for i, r in enumerate(top_three(group), 1)}
        for row in group:
            section = re.sub(r"[^A-Za-z0-9_.-]+", "-", f"{model}--{state}--{row['id']}")
            metadata = {k: v for k, v in row.items() if k != "profile"}
            metadata["top3_rank"] = ranks.get(row["id"])
            metadata["section"] = section
            metadata["settings"] = config_values(row["profile"])
            lines.extend(
                [
                    "",
                    "# Model: "
                    + re.sub(r"[\r\n]+", " ", str(model))
                    + f" | State: {state} | Top 3 rank: {ranks.get(row['id'], '—')}",
                    f"# Suitable (passed probes): {categories_text(row)}",
                    f"# Partial or failed: {categories_text(row, ('partial', 'fail'))}",
                    f"# profile-json={json.dumps(metadata, ensure_ascii=False, separators=(',', ':'), allow_nan=False)}",
                    f"[{section}]",
                ]
            )
            lines.append(
                "# Profile: "
                + re.sub(r"[\r\n]+", " ", " | ".join(config_summary(row["profile"])))
            )
            for e in row["evidence"]:
                m = e["metrics"]
                resource = m["resources"]
                quality = m["quality"]
                needle = m["needle"]
                lng = m.get("long_coding", {})
                if m.get("note"):
                    lines.append("# Note: " + re.sub(r"[\r\n]+", " ", str(m["note"])))
                for issue in m.get("answer_errors", []):
                    lines.append("# Antwortfehler: " + json.dumps(issue, ensure_ascii=False))
                resolved = m.get("resolved") or {}
                if resolved:
                    lines.append(
                        f"# Reported: context per slot {resolved.get('context_slot') or '–'} tokens | MoE cache {resolved.get('moe_cache_MiB') if resolved.get('moe_cache_MiB') is not None else '–'} MiB"
                    )
                lines.append(
                    f"# Benchmark [{e['protocol']} / {e['runtime'].splitlines()[0]}]: decode={m.get('decode_tok_s')} tok/s | prefill={m.get('prefill_tok_s')} tok/s | load={m.get('load_s')} s | quality={quality.get('correct', 0)}/{quality.get('total', 0)} | VRAM={resource.get('peak_vram_MiB')} MiB | needle={needle.get('tokens', 0)} tokens, correct={needle.get('correct')} | long coding={lng.get('correct', 0)}/{lng.get('total', 0)} @ {lng.get('tokens', 0)} tokens"
                )
            for key, value in row["profile"].items():
                if key in VOLATILE:
                    continue
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", str(key)):
                    raise ValueError("Invalid profile option: " + str(key))
                if "\n" in str(value) or "\r" in str(value):
                    raise ValueError("Profile values must not contain line breaks: " + str(key))
                lines.append(f"{key} = {value}")
    temporary = path.with_suffix(".ini.tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if path.exists():
        os.replace(path, path.with_suffix(".ini.bak"))
    os.replace(temporary, path)
    return path

'@
    'runtime.py' = @'
"""Exclusive short live llama.cpp probes with measured speed, context validation and resource telemetry."""

from __future__ import annotations

import ast
import base64
import contextlib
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
from urllib.request import build_opener, ProxyHandler, Request
import psutil
from .core import atomic_json, nvidia_devices, PATH_KEYS, VOLATILE

GIB = 1024**3
OPENER = build_opener(ProxyHandler({}))
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_API_KEY = None


def _headers():
    headers = {"Content-Type": "application/json", "Connection": "close"}
    if _API_KEY:
        headers["Authorization"] = "Bearer " + _API_KEY
    return headers


def api(port, path, body=None, timeout=100):
    url = f"http://127.0.0.1:{port}{path}"
    payload = (
        None
        if body is None
        else json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    request = Request(url, data=payload, headers=_headers())
    # Retry only state-independent helpers and deterministic chat quality requests.
    # Completion throughput is retried at the whole-profile level, preserving timing semantics.
    attempts = 3 if path in ("/tokenize", "/detokenize", "/v1/chat/completions") else 1
    for attempt in range(attempts):
        try:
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
                raise ConnectionError(
                    f"{path} ({len(payload) if payload else 0} bytes): {error}"
                ) from error
            time.sleep(0.15 * (attempt + 1))


def api_stream(port, path, body, timeout=180):
    """Return (final event, seconds to first content event) for llama.cpp SSE."""
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    request = Request(
        f"http://127.0.0.1:{port}{path}", data=payload, headers=_headers()
    )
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
                elif self.gpu and values.get("vram_free_MiB") is None:
                    failure = "VRAM telemetry unavailable"
                elif self.gpu and values["vram_free_MiB"] < self.minimum_vram:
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
        if (
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*", key)
            or str(value).startswith("--")
            or "\n" in str(value)
            or "\r" in str(value)
        ):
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
    return api(port, "/tokenize", dict(content=text, add_special=False, parse_special=True))[
        "tokens"
    ]


def text_probe(port, size, generated, repeats, monitor):
    if size < 1 or generated < 1 or repeats < 1:
        raise ValueError("Prompt size, generated tokens and repeats must be positive")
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
        try:
            results.append(_specialist_once(port, role, monitor, audio, lines, start))
        except Exception as error:
            monitor.check()
            results.append(
                dict(seconds=time.perf_counter() - start, correct=False, answer="", error=str(error))
            )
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
            answer, _ = chat(
                port, "Transcribe this audio exactly. Language: English.", attachment, 96
            )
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
):
    status = on_status or (lambda phase, **metrics: None)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    profile = candidate["profile"]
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
        if (
            gpu
            and next(
                (d for d in nvidia_devices() if d["uuid"] == gpu["uuid"]),
                {"memory.used": 10**9},
            )["memory.used"]
            > 900
        ):
            raise RuntimeError("GPU already occupied, release existing work first")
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
                    if key.upper() in keep_env
                    or key.upper().startswith(("CUDA_", "NVIDIA_", "GGML_"))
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
        IndexError,
        TypeError,
        AttributeError,
        ArithmeticError,
        subprocess.SubprocessError,
    ) as error:
        result.update(status="failed", error=str(error))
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
                r.get("needle", {}).get("prompt_tokens", 0)
                if r.get("needle", {}).get("correct")
                else 0,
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

'@
    }
    $folder = Join-Path $app 'llm_autotune_bot'
    [void][IO.Directory]::CreateDirectory($folder)
    foreach ($item in $sources.GetEnumerator()) {
        [IO.File]::WriteAllText((Join-Path $folder $item.Key), $item.Value, [Text.UTF8Encoding]::new($false))
    }
    Invoke-Checked $python @('-I','-B','-X','utf8','-c','import sys, rich, psutil; sys.path.insert(0,sys.argv[1]); import llm_autotune_bot.cli, llm_autotune_bot.overview, llm_autotune_bot; assert llm_autotune_bot.__version__==sys.argv[2]',$app,$version)
    Set-Content -LiteralPath $ready -Value "$version`:$sourceStamp" -Encoding ascii
    } finally {
        if ($setupLock) { $setupLock.Dispose() }
    }
}
if (!$flags.Count) {
    $bin = Get-Command llama-server.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $default = $env:LLAMA_SERVER
    if (!$default -and $bin) { $default = $bin.Source }
    if (!$default -and (Test-Path -LiteralPath '.\llama-server.exe' -PathType Leaf)) { $default = (Resolve-Path '.\llama-server.exe').Path }
    Write-Host 'LLM AUTOTUNE BOT  /  START' -ForegroundColor Green
    Write-Host '  Enter  Guided setup     D  Offline demo     Q  Exit'
    while ($true) {
        $mode = (Read-Host 'Choose').Trim().ToLowerInvariant()
        if ($mode -in @('', 'd', 'q')) { break }
        Write-Host 'Choose Enter, D or Q.' -ForegroundColor Yellow
    }
    if ($mode -eq 'q') { return }
    if ($mode -eq 'd') { $flags = @('--demo') }
    else {
        $entry = (Read-Host "Trusted llama-server.exe or its folder [$default]").Trim(' ','"')
        if (!$entry) { $entry = $default }
        if ($entry -and (Test-Path -LiteralPath $entry -PathType Container)) { $entry = Join-Path $entry 'llama-server.exe' }
        if (!$entry) { Write-Host 'No server selected. Opening offline demo.'; $flags = @('--demo') }
        else {
            if (!(Test-Path -LiteralPath $entry -PathType Leaf)) { throw 'Choose an existing llama-server.exe.' }
            $flags = @('--exe',(Resolve-Path -LiteralPath $entry).Path)
        }
    }
}
$appArguments = @('-I','-B','-X','utf8','-c',"import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('llm_autotune_bot',run_name='__main__',alter_sys=True)",$app) + $flags
& $python @appArguments
$appExitCode = $LASTEXITCODE
if ($appExitCode -ne 0) {
    if ($MyInvocation.MyCommand.Path) { exit $appExitCode }
    $global:LASTEXITCODE = $appExitCode
    throw "LLM Autotune Bot exited with code $appExitCode."
}

<#
# PolyForm Noncommercial License 1.0.0

<https://polyformproject.org/licenses/noncommercial/1.0.0>

## Acceptance

In order to get any license under these terms, you must agree to them as both strict obligations and conditions to all your licenses.

## Copyright License

The licensor grants you a copyright license for the software to do everything you might do with the software that would otherwise infringe the licensor's copyright in it for any permitted purpose.  However, you may only distribute the software according to [Distribution License](#distribution-license) and make changes or new works based on the software according to [Changes and New Works License](#changes-and-new-works-license).

## Distribution License

The licensor grants you an additional copyright license to distribute copies of the software.  Your license to distribute covers distributing the software with changes and new works permitted by [Changes and New Works License](#changes-and-new-works-license).

## Notices

You must ensure that anyone who gets a copy of any part of the software from you also gets a copy of these terms or the URL for them above, as well as copies of any plain-text lines beginning with `Required Notice:` that the licensor provided with the software.  For example:

> Required Notice: Copyright Yoyodyne, Inc. (http://example.com)

## Changes and New Works License

The licensor grants you an additional copyright license to make changes and new works based on the software for any permitted purpose.

## Patent License

The licensor grants you a patent license for the software that covers patent claims the licensor can license, or becomes able to license, that you would infringe by using the software.

## Noncommercial Purposes

Any noncommercial purpose is a permitted purpose.

## Personal Uses

Personal use for research, experiment, and testing for the benefit of public knowledge, personal study, private entertainment, hobby projects, amateur pursuits, or religious observance, without any anticipated commercial application, is use for a permitted purpose.

## Noncommercial Organizations

Use by any charitable organization, educational institution, public research organization, public safety or health organization, environmental protection organization, or government institution is use for a permitted purpose regardless of the source of funding or obligations resulting from the funding.

## Fair Use

You may have "fair use" rights for the software under the law. These terms do not limit them.

## No Other Rights

These terms do not allow you to sublicense or transfer any of your licenses to anyone else, or prevent the licensor from granting licenses to anyone else.  These terms do not imply any other licenses.

## Patent Defense

If you make any written claim that the software infringes or contributes to infringement of any patent, your patent license for the software granted under these terms ends immediately. If your company makes such a claim, your patent license ends immediately for work on behalf of your company.

## Violations

The first time you are notified in writing that you have violated any of these terms, or done anything with the software not covered by your licenses, your licenses can nonetheless continue if you come into full compliance with these terms, and take practical steps to correct past violations, within 32 days of receiving notice.  Otherwise, all your licenses end immediately.

## No Liability

***As far as the law allows, the software comes as is, without any warranty or condition, and the licensor will not be liable to you for any damages arising out of these terms or the use or nature of the software, under any kind of legal claim.***

## Definitions

The **licensor** is the individual or entity offering these terms, and the **software** is the software the licensor makes available under these terms.

**You** refers to the individual or entity agreeing to these terms.

**Your company** is any legal entity, sole proprietorship, or other kind of organization that you work for, plus all organizations that have control over, are under the control of, or are under common control with that organization.  **Control** means ownership of substantially all the assets of an entity, or the power to direct its management and policies by vote, contract, or otherwise.  Control can be direct or indirect.

**Your licenses** are all the licenses granted to you for the software under these terms.

**Use** means anything you do with the software requiring one of your licenses.

#>
