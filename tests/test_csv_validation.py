import csv
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from uuid import uuid4

from wattoptima_collector.core.runner import Workload, run_session
from wattoptima_collector.exporters.csv_export import CSV_V2_FIELDS, CSV_V3_FIELDS, create_export
from wattoptima_collector.exporters.validation import validate_exports


class CSVValidationTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="WattOptima test ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.options = {"device_id_path": self.root / "local identity" / "device.sqlite3"}

    def new_session(self):
        return run_session((Workload(1000),), self.root / "CSV directory", Event(), **self.options).csv_path

    def read(self, path):
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            return reader.fieldnames, list(reader)

    def write(self, path, fields, rows):
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def test_legacy_and_new_exports_validate_together(self):
        current = self.new_session()
        legacy = []
        for version, fields in (("2", CSV_V2_FIELDS), ("3", CSV_V3_FIELDS)):
            _, rows = self.read(self.new_session())
            rows[0]["schema_version"] = version
            path = self.root / f"legacy-{version}.csv"
            self.write(path, fields, rows)
            legacy.append(path)
        result = validate_exports([*legacy, current])
        self.assertEqual((result.sessions, result.rows), (3, 3))
        with self.assertRaisesRegex(ValueError, "complete, ordered 36"):
            validate_exports([current], require_complete=True)

    def test_duplicate_run_ids_and_repeated_export_are_rejected(self):
        first, second = self.new_session(), self.new_session()
        fields, left = self.read(first)
        _, right = self.read(second)
        right[0]["run_id"] = left[0]["run_id"]
        self.write(second, fields, right)
        with self.assertRaisesRegex(ValueError, "duplicate run_id"):
            validate_exports([first, second])
        with self.assertRaisesRegex(ValueError, "duplicate run_id"):
            validate_exports([first, first])
        identifier = uuid4()
        create_export(self.root, identifier)
        with self.assertRaises(FileExistsError):
            create_export(self.root, identifier)

    def test_invalid_measurements_are_rejected(self):
        source = self.new_session()
        fields, rows = self.read(source)
        rows[0]["runtime_seconds"] = "nan"
        self.write(source, fields, rows)
        with self.assertRaisesRegex(ValueError, "expected a finite number"):
            validate_exports([source])

    def test_invalid_input_size_cannot_create_an_export(self):
        result = subprocess.run(
            [sys.executable, "-m", "wattoptima_collector", "--input-bytes", "0",
             "--output-dir", str(self.root / "invalid")],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("must be a positive integer", result.stderr)
        self.assertFalse((self.root / "invalid").exists())

    def test_missing_dependency_has_actionable_cli_error(self):
        script = """
import runpy, sys
class NoPsutil:
    def find_spec(self, name, path=None, target=None):
        if name == "psutil":
            raise ModuleNotFoundError("psutil", name=name)
sys.meta_path.insert(0, NoPsutil())
runpy.run_module("wattoptima_collector", run_name="__main__", alter_sys=True)
"""
        result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("requires psutil", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
