from rich.console import Console

from .cli import main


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
