"""Shared local paths for the CLI and desktop application."""

from pathlib import Path


DEFAULT_RESULTS_DIR = Path.home() / "WattOptima-Benchmark-Results"
DEVICE_ID_PATH = Path.home() / ".wattoptima" / "collector" / "identity.sqlite3"
