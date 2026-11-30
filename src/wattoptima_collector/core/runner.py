"""Run ordered local workloads and persist each attempt as soon as it finishes."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import UUID, uuid4
from zipfile import BadZipFile

from wattoptima_collector.benchmarks.inputs import (
    BUNDLED_INPUTS,
    FILE_BENCHMARK_VERSION,
    FILE_LEVELS,
    FILE_SAMPLE_VERSION,
    BundledInput,
)
from wattoptima_collector.benchmarks.zip_compression import (
    BENCHMARK_VERSION,
    COMPRESSION_LEVEL,
    SAMPLE_VERSION,
    SEED,
    BenchmarkCancelled,
    benchmark,
    check_cancelled,
    prepare_source,
)
from wattoptima_collector.collectors.energy import (
    EnergySupport,
    EnergyUnavailable,
    detect_energy_support,
    measure_batch,
)
from wattoptima_collector.collectors.power import PowerProfile, read_power_profile
from wattoptima_collector.collectors.system import RunTelemetry, collect_system_profile, read_run_telemetry
from wattoptima_collector.exporters.csv_export import append_attempt, create_export, replace_attempts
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
    bundled_input: BundledInput | None = None
    compression_level: int = COMPRESSION_LEVEL

    def __post_init__(self) -> None:
        if self.input_bytes <= 0 or self.repetition <= 0:
            raise ValueError("A workload requires a positive size and repetition number")
        if self.bundled_input is None:
            if self.compression_level != COMPRESSION_LEVEL:
                raise ValueError("Generated baselines require their original compression level")
        elif self.input_bytes != self.bundled_input.input_bytes or self.compression_level not in FILE_LEVELS:
            raise ValueError("A bundled workload requires the manifest size and an allowed level")

    @property
    def label(self) -> str:
        if self.bundled_input is not None:
            return self.bundled_input.label
        size = f"{self.input_bytes:,} bytes"
        if self.input_bytes % MB == 0:
            size = f"{self.input_bytes // MB} MB"
        return f"{size} generated sample"


def suite_plan(sizes: Sequence[int] = SUITE_SIZES) -> tuple[Workload, ...]:
    return tuple(
        Workload(size, repetition)
        for size in sizes
        for repetition in range(1, SUITE_REPETITIONS + 1)
    )


def full_session_plan() -> tuple[Workload, ...]:
    files = tuple(
        Workload(sample.input_bytes, repetition, sample, level)
        for sample in BUNDLED_INPUTS
        for level in FILE_LEVELS
        for repetition in range(1, SUITE_REPETITIONS + 1)
    )
    return suite_plan() + files


@dataclass(frozen=True)
class AttemptResult:
    attempt: Attempt

    @property
    def error(self) -> str | None:
        return self.attempt.error


@dataclass(frozen=True)
class RunProgress:
    current: int
    total: int
    workload: Workload
    csv_path: Path


@dataclass(frozen=True)
class EnergyProgress:
    message: str
    collecting: bool = False


Progress = RunProgress | EnergyProgress


@dataclass(frozen=True)
class SessionResult:
    csv_path: Path
    planned_runs: int
    attempts: tuple[AttemptResult, ...]
    energy_cancelled: bool = False

    @property
    def succeeded(self) -> int:
        return sum(result.attempt.status is Status.SUCCEEDED for result in self.attempts)

    @property
    def failed(self) -> int:
        return sum(result.attempt.status is Status.FAILED for result in self.attempts)

    @property
    def energy_rows(self) -> int:
        return sum(result.attempt.energy.energy_status == "batch_estimate" for result in self.attempts)

    @property
    def status(self) -> Status:
        if (
            self.energy_cancelled
            or len(self.attempts) < self.planned_runs
            or self.attempts[-1].attempt.status is Status.CANCELLED
        ):
            return Status.CANCELLED
        return Status.SUCCEEDED if self.succeeded == self.planned_runs else Status.FAILED


def safe_error(exc: Exception) -> str:
    if isinstance(exc, BadZipFile):
        return "Archive verification failed"
    if isinstance(exc, OSError) and exc.errno is not None:
        return f"{type(exc).__name__} (errno {exc.errno})"
    if isinstance(exc, ValueError):
        return "Input or measurement validation failed"
    return type(exc).__name__


def run_attempt(
    session_id: UUID,
    workload: Workload,
    system: SystemProfile,
    cancel: Event,
    *,
    power: PowerProfile = PowerProfile(),
    energy_support: EnergySupport = EnergySupport(None, "not_requested"),
    telemetry: RunTelemetry | None = None,
) -> AttemptResult:
    file = workload.bundled_input
    if telemetry is None:
        telemetry = read_run_telemetry(system.os)
    metadata = dict(
        run_id=uuid4(),
        started_at_utc=datetime.now(UTC),
        input_bytes=workload.input_bytes,
        session_id=session_id,
        repetition=workload.repetition,
        system=system,
        benchmark_group="file_level_comparison" if file else "size_baseline",
        benchmark_version=FILE_BENCHMARK_VERSION if file else BENCHMARK_VERSION,
        sample_version=FILE_SAMPLE_VERSION if file else SAMPLE_VERSION,
        seed=None if file else SEED,
        input_id=file.input_id if file else f"{SAMPLE_VERSION}:{SEED}:{workload.input_bytes}",
        input_type=file.input_type if file else "generated",
        compression_level=workload.compression_level,
        power_source=power.source,
        power_mode=power.mode,
        battery_percent=power.battery_percent,
        battery_status=power.battery_status,
        plugged_in=power.plugged_in,
        cpu_utilization_percent=telemetry.cpu_utilization_percent,
        cpu_temperature_celsius=telemetry.cpu_temperature_celsius,
        cpu_temperature_source=telemetry.cpu_temperature_source,
        hardware_unavailable_reasons={**power.missing_reasons(), **telemetry.unavailable},
    )
    try:
        with TemporaryDirectory(prefix="wattoptima-") as directory:
            if file is None:
                measurement = benchmark(Path(directory), workload.input_bytes, cancel)
            else:
                measurement = benchmark(
                    Path(directory), workload.input_bytes, cancel,
                    bundled_input=file, level=workload.compression_level,
                )
        check_cancelled(cancel)
        attempt = Attempt(
            **metadata,
            runtime_seconds=measurement.runtime_seconds,
            output_bytes=measurement.output_bytes,
            process_cpu_seconds=measurement.process_cpu_seconds,
            input_sha256=measurement.input_sha256,
            status=Status.SUCCEEDED,
            energy=energy_support.unavailable(),
        )
        return AttemptResult(attempt)
    except (BenchmarkCancelled, KeyboardInterrupt):
        status, error = Status.CANCELLED, None
    except Exception as exc:
        status, error = Status.FAILED, safe_error(exc)

    attempt = Attempt(
        **metadata,
        runtime_seconds=None,
        output_bytes=None,
        process_cpu_seconds=None,
        input_sha256=file.sha256 if file else None,
        status=status,
        error=error,
        energy=energy_support.unavailable("attempt_unsuccessful"),
    )
    return AttemptResult(attempt)


def collect_batches(
    attempts: list[AttemptResult],
    batches: dict[tuple[Workload, tuple[str, str]], list[int]],
    energy_support: EnergySupport,
    csv_path: Path,
    cancel: Event,
    on_progress: Callable[[Progress], None] | None,
) -> bool:
    reader = energy_support.read_nj
    if reader is None:
        return False

    for current, ((workload, power), indexes) in enumerate(batches.items(), start=1):
        if on_progress is not None and not cancel.is_set():
            on_progress(EnergyProgress(
                f"CPU energy batch {current} of {len(batches)} · "
                f"{workload.label} · level {workload.compression_level}",
                collecting=True,
            ))
        try:
            check_cancelled(cancel)
            with TemporaryDirectory(prefix="wattoptima-energy-") as directory:
                source = prepare_source(
                    Path(directory), workload.input_bytes, cancel, workload.bundled_input,
                )
                if workload.bundled_input is not None:
                    with source.open("rb") as sample:
                        if file_digest(sample, "sha256").hexdigest() != workload.bundled_input.sha256:
                            raise EnergyUnavailable("input_mismatch")
                if read_power_profile().configuration != power:
                    raise EnergyUnavailable("power_configuration_changed")
                energy = measure_batch(
                    energy_support, source, Path(directory) / "sample.zip",
                    workload.input_bytes, workload.compression_level, cancel,
                )
                if read_power_profile().configuration != power:
                    raise EnergyUnavailable("power_configuration_changed")
        except (BenchmarkCancelled, KeyboardInterrupt):
            cancel.set()
            energy = energy_support.unavailable("batch_cancelled")
        except EnergyUnavailable as exc:
            energy = energy_support.unavailable(str(exc))
        except Exception:
            energy = energy_support.unavailable("batch_failed")

        for index in indexes:
            attempts[index] = AttemptResult(replace(attempts[index].attempt, energy=energy))
        replace_attempts(csv_path, (result.attempt for result in attempts))
    return cancel.is_set()


def run_session(
    workloads: Sequence[Workload],
    output_dir: Path,
    cancel: Event,
    *,
    on_progress: Callable[[Progress], None] | None = None,
    device_id_path: Path = DEVICE_ID_PATH,
    measure_energy: bool = False,
) -> SessionResult:
    if not workloads:
        raise ValueError("A session requires at least one workload")

    session_id = uuid4()
    system = collect_system_profile(load_device_id(device_id_path))
    support = detect_energy_support() if measure_energy else EnergySupport(None, "not_requested")
    if measure_energy and on_progress is not None:
        message = (
            f"Energy counter available ({support.scope}) with current permissions."
            if support.read_nj is not None
            else f"CPU energy unavailable ({support.reason}). Compression tests will continue."
        )
        on_progress(EnergyProgress(message))

    csv_path = create_export(output_dir, session_id)
    attempts: list[AttemptResult] = []
    batches: dict[tuple[Workload, tuple[str, str]], list[int]] = {}
    for current, workload in enumerate(workloads, start=1):
        if cancel.is_set():
            break
        power = read_power_profile()
        if on_progress is not None:
            on_progress(RunProgress(current, len(workloads), workload, csv_path))
        result = run_attempt(session_id, workload, system, cancel, power=power, energy_support=support)
        append_attempt(csv_path, result.attempt)
        attempts.append(result)
        if result.attempt.status is Status.CANCELLED:
            break
        if support.read_nj is not None and result.attempt.status is Status.SUCCEEDED:
            key = (replace(workload, repetition=1), power.configuration)
            batches.setdefault(key, []).append(len(attempts) - 1)

    energy_cancelled = collect_batches(attempts, batches, support, csv_path, cancel, on_progress)
    return SessionResult(csv_path, len(workloads), tuple(attempts), energy_cancelled)
