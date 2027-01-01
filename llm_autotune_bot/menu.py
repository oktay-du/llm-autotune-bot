"""Human-first terminal menu.

Design: one screen, one job. Arrow keys move, Space toggles, Enter confirms,
Esc goes back, / searches, ? shows help, q quits. No flags to memorise.
"""

from __future__ import annotations

import os
import sys
from typing import Any, cast

ACTIONS = [
    ("Tuning + Benchmark", "Recommended: tune first, then benchmark baseline vs tuned"),
    ("Tuning only", "Find the best config per purpose"),
    ("Benchmark only", "Measure existing tuning profiles"),
    ("Quality Eval", "Check answer quality"),
    ("KV Parity", "Check quantized KV cache against f16/f16"),
    ("Security Eval", "Run safety dataset evaluation"),
    ("Find other models", "Rank models for your hardware and job"),
    ("Compare / History", "See previous results"),
    ("Settings", "Permanent settings and censorship answers"),
    ("Doctor", "Check llama-server, folders and output"),
]
LENGTHS = [
    ("minimal", "Minimal", "Fast direction check"),
    ("standard", "Standard", "Reliable middle"),
    ("full", "Full", "Complete test"),
]
SELECTIONS = [
    ("standard", "Standard selection", "No downloads, no near-duplicates"),
    ("full", "Full selection", "Every test, including downloads"),
]


class MenuState:
    def __init__(self: Any, models: Any) -> None:
        self.models = list(models)
        self.screen = "action"
        self.cursor = 0
        self.action = ACTIONS[0][0]
        self.selected = {row["name"] for row in self.models if row.get("selected")}
        self.length = "standard"
        self.selection = "standard"
        self.search = ""
        self.searching = False
        self.help = False
        self.done = False
        self.quit = False
        self.message = ""

    def visible_models(self: Any) -> Any:
        cache_key = (self.search, len(self.models))
        if getattr(self, "_visible_cache_key", None) != cache_key:
            needle = self.search.casefold()
            self._visible_cache = [row for row in self.models if needle in row["name"].casefold()]
            self._visible_cache_key = cache_key
        return self._visible_cache

    def items(self: Any) -> Any:
        if self.screen == "action":
            return ACTIONS
        if self.screen == "models":
            return self.visible_models()
        if self.screen == "length":
            return LENGTHS
        if self.screen == "selection":
            return SELECTIONS
        return [("Start", "Run with these choices"), ("Back", "Change choices")]

    def move(self: Any, delta: Any) -> Any:
        count = len(self.items())
        if count:
            self.cursor = (self.cursor + delta) % count

    def handle(self: Any, key: Any) -> Any:
        if self.help:
            self.help = False
            return
        if self.searching:
            if key == "enter":
                self.searching = False
            elif key == "esc":
                self.search = ""
                self.searching = False
            elif key == "backspace":
                self.search = self.search[:-1]
            elif len(key) == 1 and key.isprintable():
                self.search += key
            self.cursor = 0
            return
        if key in ("q", "ctrl-c"):
            self.quit = True
            self.done = True
            return
        if key == "?":
            self.help = True
            return
        if key in ("up", "k"):
            self.move(-1)
            return
        if key in ("down", "j"):
            self.move(1)
            return
        if key == "home":
            self.cursor = 0
            return
        if key == "end":
            self.cursor = max(0, len(self.items()) - 1)
            return
        if key == "/" and self.screen == "models":
            self.searching = True
            return
        if key == "esc":
            order = ["action", "models", "length", "selection", "confirm"]
            index = order.index(self.screen)
            if index == 0:
                self.quit = True
                self.done = True
            else:
                self.screen = order[index - 1]
                self.cursor = 0
            return
        if self.screen == "models" and key in ("space", "a", "i", "n"):
            visible = self.visible_models()
            if key == "a":
                self.selected.update(row["name"] for row in visible)
            elif key == "n":
                self.selected.difference_update(row["name"] for row in visible)
            elif key == "i":
                for row in visible:
                    self.selected.symmetric_difference_update({row["name"]})
            elif visible:
                name = visible[self.cursor]["name"]
                self.selected.symmetric_difference_update({name})
            return
        if key != "enter":
            return
        if self.screen == "action":
            self.action = ACTIONS[self.cursor][0]
            self.screen = "models"
        elif self.screen == "models":
            if not self.selected:
                self.message = "Select at least one model with Space."
                return
            self.screen = "length"
        elif self.screen == "length":
            self.length = LENGTHS[self.cursor][0]
            self.screen = "selection"
        elif self.screen == "selection":
            self.selection = SELECTIONS[self.cursor][0]
            self.screen = "confirm"
        elif self.screen == "confirm":
            if self.cursor == 0:
                self.done = True
            else:
                self.screen = "action"
        self.cursor = 0
        self.message = ""

    def result(self: Any) -> Any:
        return {
            "action": self.action,
            "models": sorted(self.selected),
            "length": self.length,
            "selection": self.selection,
            "quit": self.quit,
        }


def render(state: Any) -> Any:
    lines = ["LLM AUTOTUNE BOT", ""]
    if state.help:
        lines += [
            "Help",
            "  ↑/↓ or j/k   move",
            "  Space        select / deselect model",
            "  Enter        continue / confirm",
            "  Esc          back",
            "  /            search models",
            "  a / n / i    all / none / invert visible models",
            "  ?            help",
            "  q            quit",
            "",
            "Press any key to return.",
        ]
        return "\n".join(lines)
    titles = {
        "action": "What do you want to do?",
        "models": "Which models? Space selects, Enter continues.",
        "length": "How long should the test be?",
        "selection": "Which tests should run?",
        "confirm": "Ready?",
    }
    lines.append(titles[state.screen])
    if state.screen == "models" and (state.search or state.searching):
        lines.append(f"Search: {state.search}")
    lines.append("")
    if state.screen == "confirm":
        lines += [
            f"Action: {state.action}",
            f"Models: {', '.join(sorted(state.selected))}",
            f"Length: {state.length}",
            f"Selection: {state.selection}",
            "",
        ]
    for index, item in enumerate(state.items()):
        pointer = "›" if index == state.cursor else " "
        if state.screen == "models":
            box = "[x]" if item["name"] in state.selected else "[ ]"
            role = str(item.get("role", "model")).replace("-", " ").title()
            tuning = (
                "No tuning profile yet" if item.get("tuning_status") == "missing" else f"Tuning: {item.get('tuning_status', 'unknown')}"
            )
            next_step = str(item.get("next_step", "-")).replace("-", " ").title()
            detail = f"Type: {role} · {tuning} · Next: {next_step}"
            lines.append(f"{pointer} {box} {item['name']}")
            lines.append(f"      {detail}")
        else:
            label, detail = item[-2], item[-1]
            lines.append(f"{pointer} {label}")
            lines.append(f"    {detail}")
    if state.message:
        lines += ["", state.message]
    lines += ["", "↑↓ move · Space select · Enter continue · Esc back · / search · ? help · q quit"]
    return "\n".join(lines)


def read_key() -> Any:
    if os.name == "nt":
        import msvcrt

        char = cast(Any, msvcrt).getwch()
        if char in ("\x00", "\xe0"):
            return {"H": "up", "P": "down", "G": "home", "O": "end"}.get(cast(Any, msvcrt).getwch(), "unknown")
        return {"\r": "enter", "\x1b": "esc", " ": "space", "\x08": "backspace", "\x03": "ctrl-c"}.get(char, char)
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        char = sys.stdin.read(1)
        if char == "\x1b":
            rest = sys.stdin.read(2)
            return {"[A": "up", "[B": "down", "[H": "home", "[F": "end"}.get(rest, "esc")
        return {"\r": "enter", "\n": "enter", " ": "space", "\x7f": "backspace", "\x03": "ctrl-c"}.get(char, char)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def run_menu(models: Any, key_reader: Any = read_key, output: Any = sys.stdout) -> Any:
    state = MenuState(models)
    interactive = bool(getattr(output, "isatty", lambda: False)())
    while not state.done:
        if interactive:
            output.write("\x1b[2J\x1b[H")
        output.write(render(state) + "\n")
        output.flush()
        state.handle(key_reader())
    return state.result()
