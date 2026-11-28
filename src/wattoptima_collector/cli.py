"""Command-line entry point for the ZIP benchmark."""

import argparse
import sys
from pathlib import Path
from threading import Event
from uuid import uuid4

from wattoptima_collector.benchmarks.zip_compression import DEFAULT_INPUT_BYTES
from wattoptima_collector.core.runner import run_attempt
from wattoptima_collector.exporters.csv_export import append_attempt, create_export
from wattoptima_collector.schemas.attempt import Status

DEFAULT_RESULTS_DIR = Path.home() / "WattOptima-Benchmark-Results"


def positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a WattOptima ZIP benchmark.")
    parser.add_argument("--input-bytes", type=positive_int, default=DEFAULT_INPUT_BYTES,
                        help=f"single-run sample size in bytes (default: {DEFAULT_INPUT_BYTES})")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR,
                        help="folder for the local CSV (default: %(default)s)")
    args = parser.parse_args(argv)
    run_id = uuid4()
    try:
        path = create_export(args.output_dir.expanduser().resolve(), run_id)
        result = run_attempt(run_id, args.input_bytes, Event())
        append_attempt(path, result.attempt)
    except OSError as exc:
        print(f"Could not write the results CSV: {exc}", file=sys.stderr)
        return 1

    print(f"Benchmark {result.attempt.status}. CSV: {path}")
    if result.error:
        print(result.error, file=sys.stderr)
    return {Status.SUCCEEDED: 0, Status.FAILED: 1, Status.CANCELLED: 130}[result.attempt.status]
