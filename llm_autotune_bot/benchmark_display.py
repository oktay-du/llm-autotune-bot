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
