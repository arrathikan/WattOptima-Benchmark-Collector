"""Validated in-memory representation of a CSV attempt."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from math import isfinite
from uuid import UUID

from wattoptima_collector.benchmarks.zip_compression import (
    BENCHMARK_VERSION,
    COMPRESSION_LEVEL,
    COMPRESSION_METHOD,
    SAMPLE_VERSION,
    SEED,
)

SCHEMA_VERSION = 2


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

    def __post_init__(self) -> None:
        if self.device_id.version != 4:
            raise ValueError("A device ID must be a random UUID")
        for number in (self.logical_core_count, self.total_ram_bytes):
            if number is not None and number <= 0:
                raise ValueError("Core count and total RAM must be positive when available")


@dataclass(frozen=True, kw_only=True)
class Attempt:
    schema_version: int = field(default=SCHEMA_VERSION, init=False)
    benchmark_version: str = field(default=BENCHMARK_VERSION, init=False)
    run_id: UUID
    started_at_utc: datetime
    sample_version: str = field(default=SAMPLE_VERSION, init=False)
    seed: int = field(default=SEED, init=False)
    input_bytes: int
    compression_method: str = field(default=COMPRESSION_METHOD, init=False)
    compression_level: int = field(default=COMPRESSION_LEVEL, init=False)
    runtime_seconds: float | None
    output_bytes: int | None
    status: Status
    session_id: UUID
    repetition: int
    system: SystemProfile
    process_cpu_seconds: float | None

    def __post_init__(self) -> None:
        if self.run_id.version != 4 or self.session_id.version != 4:
            raise ValueError("An attempt requires random run and session IDs")
        if self.started_at_utc.utcoffset() != timedelta(0) or self.repetition <= 0:
            raise ValueError("An attempt requires a UTC timestamp and a positive repetition")
        if self.input_bytes <= 0 or not isinstance(self.status, Status):
            raise ValueError("An attempt requires a positive input size and a valid status")
        if self.status is Status.SUCCEEDED:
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
