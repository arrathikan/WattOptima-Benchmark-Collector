"""Command-line startup with an actionable dependency error."""

import sys


def main() -> int:
    try:
        from wattoptima_collector.cli import main as run
    except ModuleNotFoundError as exc:
        if exc.name != "psutil":
            raise
        print("The collector requires psutil. Reinstall it with 'python -m pip install .'.", file=sys.stderr)
        return 1
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
