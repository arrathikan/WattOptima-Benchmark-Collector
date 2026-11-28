"""Write validated attempts to an exclusively created, local CSV."""

import csv
from dataclasses import asdict, fields
from pathlib import Path
from uuid import UUID

from wattoptima_collector.schemas.attempt import Attempt, SystemProfile

CSV_FIELDS = (
    tuple(field.name for field in fields(Attempt) if field.name != "system")
    + tuple(field.name for field in fields(SystemProfile))
)


def create_export(folder: Path, export_id: UUID) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"wattoptima-{export_id}.csv"
    with path.open("x", encoding="utf-8", newline="") as output:
        csv.DictWriter(output, CSV_FIELDS).writeheader()
    return path


def append_attempt(path: Path, attempt: Attempt) -> None:
    row = asdict(attempt)
    row.update(row.pop("system"))
    row["started_at_utc"] = attempt.started_at_utc.isoformat(timespec="milliseconds")
    with path.open("a", encoding="utf-8", newline="") as output:
        csv.DictWriter(output, CSV_FIELDS).writerow(row)
