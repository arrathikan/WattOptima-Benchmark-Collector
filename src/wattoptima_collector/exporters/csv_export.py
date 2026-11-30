"""Append attempts promptly and replace the CSV atomically when energy is added."""

import csv
import json
from collections.abc import Iterable
from dataclasses import asdict, fields
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from wattoptima_collector.schemas.attempt import Attempt, Energy

CSV_V3_FIELDS = (
    "schema_version", "benchmark_version", "run_id", "started_at_utc", "sample_version",
    "seed", "input_bytes", "compression_method", "compression_level", "runtime_seconds",
    "output_bytes", "status", "session_id", "repetition", "process_cpu_seconds",
    "device_id", "os", "cpu_architecture", "cpu_model", "logical_core_count", "total_ram_bytes",
    "python_version", "zlib_runtime_version",
    "benchmark_group", "input_id", "input_type", "input_sha256", "power_source", "power_mode", "error",
    *(field.name for field in fields(Energy)),
)


CSV_V2_FIELDS = CSV_V3_FIELDS[:23]
CSV_FIELDS = (*CSV_V3_FIELDS,
    "collector_version", "os_release", "os_version", "native_cpu_architecture", "cpu_manufacturer",
    "physical_core_count", "cpu_utilization_percent", "cpu_temperature_celsius",
    "cpu_temperature_source", "battery_percent", "battery_status", "plugged_in",
    "hardware_unavailable_reasons",
)


def create_export(folder: Path, export_id: UUID) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"wattoptima-{export_id}.csv"
    with path.open("x", encoding="utf-8", newline="") as output:
        csv.DictWriter(output, CSV_FIELDS).writeheader()
    return path


def csv_row(attempt: Attempt) -> dict:
    row = asdict(attempt)
    system = row.pop("system")
    row.pop("hardware_unavailable_reasons")
    missing = system.pop("hardware_unavailable")
    row.update(system)
    row["hardware_unavailable_reasons"] = json.dumps(
        {**missing, **attempt.hardware_unavailable_reasons}, sort_keys=True, separators=(",", ":"),
    )
    if attempt.plugged_in is not None:
        row["plugged_in"] = str(attempt.plugged_in).lower()
    row.update(row.pop("energy"))
    row["started_at_utc"] = attempt.started_at_utc.isoformat(timespec="milliseconds")
    return row


def append_attempt(path: Path, attempt: Attempt) -> None:
    with path.open("a", encoding="utf-8", newline="") as output:
        csv.DictWriter(output, CSV_FIELDS).writerow(csv_row(attempt))


def replace_attempts(path: Path, attempts: Iterable[Attempt]) -> None:
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent,
        prefix=".wattoptima-", suffix=".tmp", delete=False,
    ) as output:
        temporary = Path(output.name)
        try:
            writer = csv.DictWriter(output, CSV_FIELDS)
            writer.writeheader()
            writer.writerows(csv_row(attempt) for attempt in attempts)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
