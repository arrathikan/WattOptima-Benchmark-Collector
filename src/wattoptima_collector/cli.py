"""Command-line entry point for the ZIP benchmark and the nine-run suite."""

import argparse
import signal
import sys
from pathlib import Path
from threading import Event

from wattoptima_collector.benchmarks.zip_compression import DEFAULT_INPUT_BYTES
from wattoptima_collector.core.runner import RunProgress, Workload, run_session, suite_plan
from wattoptima_collector.paths import DEFAULT_RESULTS_DIR
from wattoptima_collector.schemas.attempt import Status


def positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def print_progress(progress: RunProgress) -> None:
    print(
        f"Run {progress.current} of {progress.total} "
        f"({progress.workload.input_bytes:,} bytes, repetition {progress.workload.repetition})",
        flush=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a WattOptima ZIP benchmark.")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--suite", action="store_true", help="run the nine participant workloads")
    scope.add_argument(
        "--input-bytes", type=positive_int, default=DEFAULT_INPUT_BYTES,
        help=f"single-run sample size in bytes (default: {DEFAULT_INPUT_BYTES})",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR,
                        help="folder for the local CSV (default: %(default)s)")
    args = parser.parse_args(argv)

    workloads = suite_plan() if args.suite else (Workload(args.input_bytes),)
    cancel = Event()
    previous_handler = signal.signal(signal.SIGINT, lambda *_: cancel.set())
    try:
        result = run_session(
            workloads, args.output_dir.expanduser().resolve(), cancel, on_progress=print_progress
        )
    except OSError as exc:
        print(f"Could not save the benchmark session: {exc}", file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGINT, previous_handler)

    print(f"Benchmark {result.status} ({result.succeeded}/{result.planned_runs} succeeded).")
    print(f"CSV: {result.csv_path}")
    for attempt in result.attempts:
        if attempt.error:
            print(
                f"{attempt.attempt.input_bytes:,} bytes, repetition {attempt.attempt.repetition}: "
                f"{attempt.error}",
                file=sys.stderr,
            )
    return {Status.SUCCEEDED: 0, Status.FAILED: 1, Status.CANCELLED: 130}[result.status]
