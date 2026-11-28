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

SCHEMA_VERSION = 1


class Status(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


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

    def __post_init__(self) -> None:
        if self.run_id.version != 4 or self.started_at_utc.utcoffset() != timedelta(0):
            raise ValueError("An attempt requires a random run ID and a UTC timestamp")
        if self.input_bytes <= 0 or not isinstance(self.status, Status):
            raise ValueError("An attempt requires a positive input size and a valid status")
        if self.status is Status.SUCCEEDED:
            if self.runtime_seconds is None or not isfinite(self.runtime_seconds) or self.runtime_seconds <= 0:
                raise ValueError("A successful attempt requires a positive, finite runtime")
            if self.output_bytes is None or self.output_bytes <= 0:
                raise ValueError("A successful attempt requires a positive output size")
        elif self.runtime_seconds is not None or self.output_bytes is not None:
            raise ValueError("An unsuccessful attempt must leave measurements empty")
