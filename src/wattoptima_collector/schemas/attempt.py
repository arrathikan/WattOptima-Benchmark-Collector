"""Validated in-memory representation of a CSV attempt."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from math import isclose, isfinite
from uuid import UUID

from wattoptima_collector import __version__
from wattoptima_collector.benchmarks.zip_compression import (
    BENCHMARK_VERSION,
    COMPRESSION_LEVEL,
    COMPRESSION_METHOD,
    SAMPLE_VERSION,
    SEED,
)

SCHEMA_VERSION = 4


class Status(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, kw_only=True)
class SystemProfile:
    device_id: UUID
    os: str
    cpu_architecture: str | None
    cpu_model: str | None
    logical_core_count: int | None
    total_ram_bytes: int | None
    python_version: str
    zlib_runtime_version: str
    os_release: str | None = None
    os_version: str | None = None
    native_cpu_architecture: str | None = None
    cpu_manufacturer: str | None = None
    physical_core_count: int | None = None
    hardware_unavailable: dict[str, str] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if self.device_id.version != 4:
            raise ValueError("A device ID must be a random UUID")
        for number in (self.logical_core_count, self.physical_core_count, self.total_ram_bytes):
            if number is not None and number <= 0:
                raise ValueError("Core count and total RAM must be positive when available")


@dataclass(frozen=True, kw_only=True)
class Energy:
    energy_joules: float | None = None
    energy_status: str = "unavailable"
    energy_reason: str | None = "not_requested"
    measurement_source: str | None = None
    measurement_scope: str | None = None
    energy_batch_id: UUID | None = None
    energy_batch_seconds: float | None = None
    energy_batch_operations: int | None = None
    energy_batch_joules: float | None = None

    def __post_init__(self) -> None:
        batch_values = (
            self.energy_joules, self.energy_batch_id, self.energy_batch_seconds,
            self.energy_batch_operations, self.energy_batch_joules,
        )
        if self.energy_status == "unavailable":
            if not self.energy_reason or any(value is not None for value in batch_values):
                raise ValueError("Unavailable energy requires a reason and empty measurements")
            return

        if self.energy_status != "batch_estimate" or self.energy_reason is not None:
            raise ValueError("Invalid energy status")
        if not self.measurement_source or not self.measurement_scope:
            raise ValueError("Measured energy requires a source and a scope")
        if self.energy_batch_id is None or self.energy_batch_id.version != 4:
            raise ValueError("Batch energy requires a random batch ID")
        if self.energy_batch_operations is None or self.energy_batch_operations < 2:
            raise ValueError("Batch energy requires at least two completed operations")
        for value in (self.energy_joules, self.energy_batch_joules, self.energy_batch_seconds):
            if value is None or not isfinite(value) or value <= 0:
                raise ValueError("Batch energy requires positive finite measurements")
        if not isclose(self.energy_joules * self.energy_batch_operations, self.energy_batch_joules):
            raise ValueError("Average energy must agree with batch energy and operation count")


@dataclass(frozen=True, kw_only=True)
class Attempt:
    schema_version: int = field(default=SCHEMA_VERSION, init=False)
    benchmark_version: str = BENCHMARK_VERSION
    run_id: UUID
    started_at_utc: datetime
    sample_version: str = SAMPLE_VERSION
    seed: int | None = SEED
    input_bytes: int
    compression_method: str = field(default=COMPRESSION_METHOD, init=False)
    compression_level: int = COMPRESSION_LEVEL
    runtime_seconds: float | None
    output_bytes: int | None
    status: Status
    session_id: UUID
    repetition: int
    system: SystemProfile
    process_cpu_seconds: float | None
    benchmark_group: str
    input_id: str
    input_type: str
    input_sha256: str | None
    power_source: str = "unknown"
    power_mode: str = "unknown"
    error: str | None = None
    energy: Energy = field(default_factory=Energy)
    collector_version: str = field(default=__version__, init=False)
    cpu_utilization_percent: float | None = None
    cpu_temperature_celsius: float | None = None
    cpu_temperature_source: str | None = None
    battery_percent: float | None = None
    battery_status: str | None = None
    plugged_in: bool | None = None
    hardware_unavailable_reasons: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for value in (self.cpu_utilization_percent, self.battery_percent):
            if value is not None and (not isfinite(value) or not 0 <= value <= 100):
                raise ValueError("Hardware percentages must be finite and between 0 and 100")
        if self.cpu_temperature_celsius is not None and not isfinite(self.cpu_temperature_celsius):
            raise ValueError("CPU temperature must be finite when reported")
        if (self.cpu_temperature_celsius is None) != (self.cpu_temperature_source is None):
            raise ValueError("CPU temperature must include its source")
        if self.plugged_in is not None and not isinstance(self.plugged_in, bool):
            raise ValueError("Plugged-in status must be boolean when reported")
        if self.run_id.version != 4 or self.session_id.version != 4:
            raise ValueError("An attempt requires random run and session IDs")
        if self.started_at_utc.utcoffset() != timedelta(0) or self.repetition <= 0:
            raise ValueError("An attempt requires a UTC timestamp and a positive repetition")
        if self.input_bytes <= 0 or not isinstance(self.status, Status):
            raise ValueError("An attempt requires a positive input size and a valid status")
        if not self.input_id or self.compression_level not in {1, 6, 9}:
            raise ValueError("An attempt requires an input ID and an allowed compression level")
        if self.input_sha256 is not None and (
            len(self.input_sha256) != 64 or any(c not in "0123456789abcdef" for c in self.input_sha256)
        ):
            raise ValueError("The input hash must be a SHA-256 digest")
        if self.status is Status.SUCCEEDED:
            if not self.input_sha256 or self.error:
                raise ValueError("A successful attempt requires an input hash and no error")
            if self.runtime_seconds is None or not isfinite(self.runtime_seconds) or self.runtime_seconds <= 0:
                raise ValueError("A successful attempt requires a positive, finite runtime")
            if self.output_bytes is None or self.output_bytes <= 0:
                raise ValueError("A successful attempt requires a positive output size")
            cpu = self.process_cpu_seconds
            if cpu is None or not isfinite(cpu) or cpu < 0:
                raise ValueError("A successful attempt requires finite, nonnegative process CPU time")
        elif any(value is not None for value in (
            self.runtime_seconds, self.output_bytes, self.process_cpu_seconds
        )):
            raise ValueError("An unsuccessful attempt must leave measurements empty")
        if self.status is Status.FAILED and not self.error:
            raise ValueError("A failed attempt requires an error description")
        if self.status is not Status.SUCCEEDED and self.energy.energy_joules is not None:
            raise ValueError("An unsuccessful attempt cannot have an energy measurement")
