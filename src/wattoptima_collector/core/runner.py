"""Run ordered workloads and record each result as soon as it is available."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import UUID, uuid4

from wattoptima_collector.benchmarks.zip_compression import (
    BenchmarkCancelled,
    benchmark,
    check_cancelled,
)
from wattoptima_collector.collectors.system import collect_system_profile
from wattoptima_collector.exporters.csv_export import append_attempt, create_export
from wattoptima_collector.paths import DEVICE_ID_PATH
from wattoptima_collector.privacy.device_id import load_device_id
from wattoptima_collector.schemas.attempt import Attempt, Status, SystemProfile

MB = 1_000_000
SUITE_SIZES = (25 * MB, 100 * MB, 250 * MB)
SUITE_REPETITIONS = 3


@dataclass(frozen=True)
class Workload:
    input_bytes: int
    repetition: int = 1

    def __post_init__(self) -> None:
        if self.input_bytes <= 0 or self.repetition <= 0:
            raise ValueError("A workload requires a positive size and repetition number")


def suite_plan(sizes: Sequence[int] = SUITE_SIZES) -> tuple[Workload, ...]:
    return tuple(
        Workload(size, repetition)
        for size in sizes
        for repetition in range(1, SUITE_REPETITIONS + 1)
    )


@dataclass(frozen=True)
class AttemptResult:
    attempt: Attempt
    error: str | None = None


@dataclass(frozen=True)
class RunProgress:
    current: int
    total: int
    workload: Workload
    csv_path: Path


@dataclass(frozen=True)
class SessionResult:
    csv_path: Path
    planned_runs: int
    attempts: tuple[AttemptResult, ...]

    @property
    def succeeded(self) -> int:
        return sum(result.attempt.status is Status.SUCCEEDED for result in self.attempts)

    @property
    def status(self) -> Status:
        if len(self.attempts) < self.planned_runs or self.attempts[-1].attempt.status is Status.CANCELLED:
            return Status.CANCELLED
        return Status.SUCCEEDED if self.succeeded == self.planned_runs else Status.FAILED


def run_attempt(
    session_id: UUID, workload: Workload, system: SystemProfile, cancel: Event
) -> AttemptResult:
    metadata = dict(
        run_id=uuid4(),
        started_at_utc=datetime.now(UTC),
        input_bytes=workload.input_bytes,
        session_id=session_id,
        repetition=workload.repetition,
        system=system,
    )
    try:
        with TemporaryDirectory(prefix="wattoptima-") as directory:
            measurement = benchmark(Path(directory), workload.input_bytes, cancel)
        check_cancelled(cancel)
        attempt = Attempt(
            **metadata,
            runtime_seconds=measurement.runtime_seconds,
            output_bytes=measurement.output_bytes,
            process_cpu_seconds=measurement.process_cpu_seconds,
            status=Status.SUCCEEDED,
        )
        return AttemptResult(attempt)
    except (BenchmarkCancelled, KeyboardInterrupt):
        status, error = Status.CANCELLED, None
    except Exception as exc:
        status, error = Status.FAILED, f"{type(exc).__name__}: {exc}"

    attempt = Attempt(
        **metadata,
        runtime_seconds=None,
        output_bytes=None,
        process_cpu_seconds=None,
        status=status,
    )
    return AttemptResult(attempt, error)


def run_session(
    workloads: Sequence[Workload],
    output_dir: Path,
    cancel: Event,
    *,
    on_progress: Callable[[RunProgress], None] | None = None,
    device_id_path: Path = DEVICE_ID_PATH,
) -> SessionResult:
    if not workloads:
        raise ValueError("A session requires at least one workload")

    session_id = uuid4()
    system = collect_system_profile(load_device_id(device_id_path))
    csv_path = create_export(output_dir, session_id)
    attempts = []
    for current, workload in enumerate(workloads, start=1):
        if cancel.is_set():
            break
        if on_progress is not None:
            on_progress(RunProgress(current, len(workloads), workload, csv_path))
        result = run_attempt(session_id, workload, system, cancel)
        append_attempt(csv_path, result.attempt)
        attempts.append(result)
        if result.attempt.status is Status.CANCELLED:
            break
    return SessionResult(csv_path, len(workloads), tuple(attempts))
