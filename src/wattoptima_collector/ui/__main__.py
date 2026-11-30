"""Launch the participant desktop application."""

import sys


def main() -> int:
    try:
        import tkinter as tk
    except ImportError:
        print(
            "Tkinter is unavailable in this Python installation. "
            "See the README for the Tk setup steps on your operating system.",
            file=sys.stderr,
        )
        return 1

    try:
        from wattoptima_collector.ui.desktop import BenchmarkWindow
    except ModuleNotFoundError as exc:
        if exc.name != "psutil":
            raise
        print("The collector requires psutil. Reinstall it with 'python -m pip install .'.", file=sys.stderr)
        return 1

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(
            f"Could not open the desktop window: {exc}. "
            "Launch from an active desktop session with Tkinter installed.",
            file=sys.stderr,
        )
        return 1
    BenchmarkWindow(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
