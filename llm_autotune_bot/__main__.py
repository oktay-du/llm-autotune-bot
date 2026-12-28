import sys
from pathlib import Path

from rich.console import Console

from .app_control_v1 import ACTIONS
from .cli import main


def run():
    try:
        if len(sys.argv) == 1 or sys.argv[1:] == ["studio"]:
            from .desktop import run as desktop

            return desktop()
        if sys.argv[1:] in (["studio", "--text"], ["--text"]):
            from .control import studio

            return studio()
        if sys.argv[1:2] and sys.argv[1] in (*ACTIONS, "commands", "schema", "call", "mcp", "json", "mcp-config"):
            from .control import build
            from .desktop import restore

            restore()

            # The standalone Windows launcher embeds this package outside site-packages.
            entry = [
                "-I",
                "-B",
                "-X",
                "utf8",
                "-c",
                "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('llm_autotune_bot', run_name='__main__', alter_sys=True)",
                str(Path(__file__).resolve().parents[1]),
            ]
            return build().cli(sys.argv[1:], entry)
        main()
    except (EOFError, KeyboardInterrupt):
        return 130
    except (
        ImportError,
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
    ) as exc:
        Console(stderr=True).print(str(exc), markup=False, style="red")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
