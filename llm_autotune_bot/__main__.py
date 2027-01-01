import sys
from pathlib import Path

from .app_control_v1 import ACTIONS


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
        if sys.argv[1:] == ["--demo"]:
            from rich.console import Console

            from .overview import show_demo

            return show_demo(Console())
        from .cli import main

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
        from rich.console import Console

        Console(stderr=True).print(str(exc), markup=False, style="red")
        return 1


if __name__ == "__main__":
    from .app_control_v1 import prefer_registered_python

    if sys.argv[1:2] == ["--shared-python"]:
        import os

        if len(sys.argv) < 4 or not Path(sys.argv[2]).is_absolute():
            raise SystemExit("Use --shared-python ABSOLUTE_PYTHON_PATH COMMAND")
        os.environ["APP_CONTROL_SHARED_PYTHON"] = sys.argv[2]
        del sys.argv[1:3]
    prefer_registered_python("llm_autotune_bot", Path(__file__).resolve().parents[1])
    if sys.argv[1:] == ["--runtime-local"]:
        import json

        from .app_control_v1 import local_instance

        print(json.dumps(local_instance()))
        raise SystemExit(0)
    raise SystemExit(run())
