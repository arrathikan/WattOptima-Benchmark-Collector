"""Run and classify an individual benchmark attempt."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import UUID

from wattoptima_collector.benchmarks.zip_compression import BenchmarkCancelled, benchmark
from wattoptima_collector.schemas.attempt import Attempt, Status


@dataclass(frozen=True)
class AttemptResult:
    attempt: Attempt
    error: str | None = None


def run_attempt(run_id: UUID, input_bytes: int, cancel: Event) -> AttemptResult:
    started_at = datetime.now(UTC)
    try:
        with TemporaryDirectory(prefix="wattoptima-") as directory:
            measurement = benchmark(Path(directory), input_bytes, cancel)
        attempt = Attempt(
            run_id=run_id,
            started_at_utc=started_at,
            input_bytes=input_bytes,
            runtime_seconds=measurement.runtime_seconds,
            output_bytes=measurement.output_bytes,
            status=Status.SUCCEEDED,
        )
        return AttemptResult(attempt)
    except (BenchmarkCancelled, KeyboardInterrupt):
        status, error = Status.CANCELLED, None
    except Exception as exc:
        status, error = Status.FAILED, f"{type(exc).__name__}: {exc}"

    attempt = Attempt(
        run_id=run_id,
        started_at_utc=started_at,
        input_bytes=input_bytes,
        runtime_seconds=None,
        output_bytes=None,
        status=status,
    )
    return AttemptResult(attempt, error)
