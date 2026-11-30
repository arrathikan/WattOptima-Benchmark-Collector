"""Command-line entry point for local ZIP benchmark sessions."""

import argparse
import csv
import signal
import sys
from pathlib import Path
from threading import Event

from wattoptima_collector.benchmarks.zip_compression import DEFAULT_INPUT_BYTES
from wattoptima_collector.core.runner import (
    EnergyProgress,
    Progress,
    Workload,
    full_session_plan,
    run_session,
    suite_plan,
)
from wattoptima_collector.exporters.validation import validate_exports
from wattoptima_collector.paths import DEFAULT_RESULTS_DIR
from wattoptima_collector.schemas.attempt import Status


def positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def print_progress(progress: Progress) -> None:
    if isinstance(progress, EnergyProgress):
        print(progress.message, flush=True)
        return
    print(
        f"Run {progress.current} of {progress.total} "
        f"({progress.workload.label}, level {progress.workload.compression_level}, "
        f"repetition {progress.workload.repetition})",
        flush=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a WattOptima ZIP benchmark.")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--suite", action="store_true", help="run the nine generated baselines")
    scope.add_argument("--full-session", action="store_true", help="run the 36 participant tests")
    scope.add_argument("--validate-csv", nargs="+", type=Path, metavar="CSV",
                       help="validate participant CSVs and check for duplicate records")
    parser.add_argument("--require-complete", action="store_true",
                        help="with --validate-csv, require all 36 successful runs in order")
    scope.add_argument(
        "--input-bytes", type=positive_int, default=DEFAULT_INPUT_BYTES,
        help=f"single-run sample size in bytes (default: {DEFAULT_INPUT_BYTES})",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR,
                        help="folder for the local CSV (default: %(default)s)")
    parser.add_argument("--no-energy", action="store_true",
                        help="skip energy batches in a full session")
    args = parser.parse_args(argv)

    if args.require_complete and args.validate_csv is None:
        parser.error("--require-complete needs --validate-csv")
    if args.validate_csv is not None:
        try:
            validation = validate_exports(args.validate_csv, require_complete=args.require_complete)
        except (OSError, ValueError, csv.Error) as exc:
            print(f"CSV validation failed: {exc}", file=sys.stderr)
            return 1
        print(f"Validated {validation.rows} rows across {validation.sessions} sessions.")
        return 0

    if args.full_session:
        workloads = full_session_plan()
    elif args.suite:
        workloads = suite_plan()
    else:
        workloads = (Workload(args.input_bytes),)
    cancel = Event()
    previous_handler = signal.signal(signal.SIGINT, lambda *_: cancel.set())
    try:
        result = run_session(
            workloads, args.output_dir.expanduser().resolve(), cancel,
            on_progress=print_progress, measure_energy=args.full_session and not args.no_energy,
        )
    except OSError as exc:
        print(f"Could not save the benchmark session: {exc}", file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGINT, previous_handler)

    print(f"Benchmark {result.status} ({result.succeeded}/{result.planned_runs} succeeded).")
    print(f"Failed: {result.failed}. Rows with energy batch estimates: {result.energy_rows}.")
    print(f"CSV: {result.csv_path}")
    for attempt in result.attempts:
        if attempt.error:
            print(
                f"{attempt.attempt.input_bytes:,} bytes, repetition {attempt.attempt.repetition}: "
                f"{attempt.error}",
                file=sys.stderr,
            )
    return {Status.SUCCEEDED: 0, Status.FAILED: 1, Status.CANCELLED: 130}[result.status]
