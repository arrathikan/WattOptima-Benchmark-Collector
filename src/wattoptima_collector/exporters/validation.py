"""Check versioned session exports before adding them to a dataset."""

import csv
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite
from pathlib import Path
from uuid import UUID

from wattoptima_collector.benchmarks.inputs import (
    BUNDLED_INPUTS, FILE_BENCHMARK_VERSION, FILE_LEVELS, FILE_SAMPLE_VERSION,
)
from wattoptima_collector.benchmarks.zip_compression import BENCHMARK_VERSION, SAMPLE_VERSION, SEED
from wattoptima_collector.core.runner import SUITE_SIZES
from wattoptima_collector.exporters.csv_export import CSV_FIELDS, CSV_V2_FIELDS, CSV_V3_FIELDS
from wattoptima_collector.schemas.attempt import Energy, Status

SCHEMAS = {CSV_V2_FIELDS: "2", CSV_V3_FIELDS: "3", CSV_FIELDS: "4"}
SAMPLES = {sample.input_id: sample for sample in BUNDLED_INPUTS}
MISSING_FIELDS = (
    "os_release", "os_version", "cpu_architecture", "native_cpu_architecture",
    "cpu_model", "cpu_manufacturer", "logical_core_count", "physical_core_count",
    "total_ram_bytes", "power_source", "power_mode", "cpu_utilization_percent",
    "cpu_temperature_celsius", "cpu_temperature_source", "battery_percent",
    "battery_status", "plugged_in",
)


@dataclass(frozen=True)
class ValidationResult:
    sessions: int
    rows: int


def uuid4_value(value: str) -> UUID:
    identifier = UUID(value)
    if identifier.version != 4:
        raise ValueError("expected a random UUID")
    return identifier


def optional_number(value: str, parse=float):
    if value == "":
        return None
    number = parse(value)
    if not isfinite(number):
        raise ValueError("expected a finite number")
    return number


def validate_hardware(row: dict[str, str]) -> None:
    reasons = json.loads(row["hardware_unavailable_reasons"])
    if not isinstance(reasons, dict) or not all(isinstance(v, str) and v for v in reasons.values()):
        raise ValueError("expected a JSON object with hardware unavailable reasons")
    for name in MISSING_FIELDS:
        if (row[name] == "" or row[name] == "unknown") and name not in reasons:
            raise ValueError(f"missing reason for {name}")
    for name in ("cpu_utilization_percent", "battery_percent"):
        value = optional_number(row[name])
        if value is not None and not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    optional_number(row["cpu_temperature_celsius"])
    if bool(row["cpu_temperature_celsius"]) != bool(row["cpu_temperature_source"]):
        raise ValueError("CPU temperature must include its measurement source")
    if row["plugged_in"] not in {"", "true", "false"} or not row["collector_version"]:
        raise ValueError("invalid plugged-in status or missing collector version")


def validate_measurements(row: dict[str, str]) -> Status:
    started = datetime.fromisoformat(row["started_at_utc"])
    if started.utcoffset() != timedelta(0):
        raise ValueError("started_at_utc must use UTC")
    status = Status(row["status"])
    seconds = optional_number(row["runtime_seconds"])
    cpu = optional_number(row["process_cpu_seconds"])
    output = optional_number(row["output_bytes"], int)
    if status is Status.SUCCEEDED:
        if seconds is None or seconds <= 0 or cpu is None or cpu < 0 or output is None or output <= 0:
            raise ValueError("successful runs require valid runtime, CPU time, and output size")
    elif any(value is not None for value in (seconds, cpu, output)):
        raise ValueError("unsuccessful runs must leave timing and output fields empty")
    for name in ("logical_core_count", "physical_core_count", "total_ram_bytes"):
        count = optional_number(row.get(name, ""), int)
        if count is not None and count <= 0:
            raise ValueError(f"{name} must be positive")
    return status


def validate_workload(row: dict[str, str], status: Status) -> tuple[str, int, int, int]:
    size, level, repetition = (int(row[name]) for name in ("input_bytes", "compression_level", "repetition"))
    if size <= 0 or level not in FILE_LEVELS or repetition <= 0 or row["compression_method"] != "ZIP_DEFLATED":
        raise ValueError("invalid input size, compression method, level, or repetition")
    if row["schema_version"] == "2":
        if (row["benchmark_version"], row["sample_version"], row["seed"], level) != (
            BENCHMARK_VERSION, SAMPLE_VERSION, str(SEED), 6,
        ):
            raise ValueError("legacy input configuration differs from the versioned recipe")
        return "size_baseline", size, level, repetition

    digest = row["input_sha256"]
    if digest and (len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest)):
        raise ValueError("invalid input SHA-256")
    if status is Status.SUCCEEDED and not digest:
        raise ValueError("successful run has no input SHA-256")
    group = row["benchmark_group"]
    if group == "size_baseline":
        input_id = f"{SAMPLE_VERSION}:{SEED}:{size}"
        if (row["input_id"], row["input_type"], row["benchmark_version"], row["sample_version"],
            row["seed"], level) != (input_id, "generated", BENCHMARK_VERSION, SAMPLE_VERSION, str(SEED), 6):
            raise ValueError("generated input configuration differs from the versioned recipe")
        return group, size, level, repetition

    sample = SAMPLES.get(row["input_id"])
    if (
        group != "file_level_comparison" or sample is None
        or (size, row["input_type"], digest) != (sample.input_bytes, sample.input_type, sample.sha256)
        or (row["benchmark_version"], row["sample_version"], row["seed"]) != (
            FILE_BENCHMARK_VERSION, FILE_SAMPLE_VERSION, "",
        )
    ):
        raise ValueError("bundled file metadata differs from its manifest")
    return sample.input_id, size, level, repetition


def validate_energy(row: dict[str, str], status: Status) -> Energy:
    reading = Energy(
        energy_joules=optional_number(row["energy_joules"]),
        energy_status=row["energy_status"],
        energy_reason=row["energy_reason"] or None,
        measurement_source=row["measurement_source"] or None,
        measurement_scope=row["measurement_scope"] or None,
        energy_batch_id=uuid4_value(row["energy_batch_id"]) if row["energy_batch_id"] else None,
        energy_batch_seconds=optional_number(row["energy_batch_seconds"]),
        energy_batch_operations=optional_number(row["energy_batch_operations"], int),
        energy_batch_joules=optional_number(row["energy_batch_joules"]),
    )
    if status is not Status.SUCCEEDED and reading.energy_joules is not None:
        raise ValueError("unsuccessful runs cannot carry energy estimates")
    return reading


def full_configuration() -> list[tuple[str, int, int, int]]:
    baseline = [("size_baseline", size, 6, repetition)
                for size in SUITE_SIZES for repetition in range(1, 4)]
    files = [(s.input_id, s.input_bytes, level, repetition)
             for s in BUNDLED_INPUTS for level in FILE_LEVELS for repetition in range(1, 4)]
    return baseline + files


def validate_exports(paths: list[Path], require_complete: bool = False) -> ValidationResult:
    runs: set[UUID] = set()
    sessions: set[UUID] = set()
    batches: dict[UUID, tuple] = {}
    hashes: dict[str, str] = {}
    for path in paths:
        configuration = []
        observed_configuration = set()
        session = device = None
        with path.open(encoding="utf-8", newline="") as output:
            reader = csv.DictReader(output, strict=True)
            version = SCHEMAS.get(tuple(reader.fieldnames or ()))
            if version is None:
                raise ValueError(f"{path}: unrecognized CSV header")
            for row in reader:
                try:
                    if None in row or None in row.values() or row["schema_version"] != version:
                        raise ValueError("row does not match the CSV schema")
                    run = uuid4_value(row["run_id"])
                    current_session = uuid4_value(row["session_id"])
                    current_device = uuid4_value(row["device_id"])
                    if run in runs:
                        raise ValueError("duplicate run_id")
                    if session is None:
                        if current_session in sessions:
                            raise ValueError("session_id was already supplied")
                        session, device = current_session, current_device
                        sessions.add(session)
                    elif (current_session, current_device) != (session, device):
                        raise ValueError("the CSV has more than one session or device")
                    status = validate_measurements(row)
                    key = validate_workload(row, status)
                    if key in observed_configuration:
                        raise ValueError("duplicate configuration and repetition")
                    observed_configuration.add(key)
                    if version != "2":
                        if row["input_sha256"]:
                            previous = hashes.setdefault(row["input_id"], row["input_sha256"])
                            if previous != row["input_sha256"]:
                                raise ValueError("the same input_id has different SHA-256 values")
                        reading = validate_energy(row, status)
                        if reading.energy_batch_id:
                            batch = (session, device, key[:-1], row["power_source"], row["power_mode"], reading)
                            if batches.setdefault(reading.energy_batch_id, batch) != batch:
                                raise ValueError("energy batch ID was reused across different observations")
                    if version == "4":
                        validate_hardware(row)
                    if status is Status.SUCCEEDED:
                        configuration.append(key)
                    runs.add(run)
                except (ValueError, OverflowError) as exc:
                    raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
        if session is None:
            raise ValueError(f"{path}: no benchmark rows")
        if require_complete and configuration != full_configuration():
            raise ValueError(f"{path}: expected the complete, ordered 36-run session")

    return ValidationResult(len(sessions), len(runs))
