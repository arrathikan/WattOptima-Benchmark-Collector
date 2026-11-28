"""Exercise the installed command-line module in separate Python processes."""

import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import UUID

from wattoptima_collector.exporters.csv_export import CSV_FIELDS

# The launcher isolates the persisted identity and injects real I/O or signal faults.
# Everything from argument parsing through the exported row goes through the CLI.
LAUNCH_CLI = """
import runpy
import signal
import sys
from pathlib import Path

from wattoptima_collector import paths
from wattoptima_collector.benchmarks import zip_compression

paths.DEVICE_ID_PATH = Path(sys.argv.pop(1))
mode = sys.argv.pop(1)

def corrupt_archive(source, archive, cancel):
    archive.write_bytes(b"corrupt test archive")
    verify_archive(source, archive, cancel)

def signal_during_compression():
    signal.raise_signal(signal.SIGINT)
    return perf_counter()

verify_archive = zip_compression.verify_archive
perf_counter = zip_compression.perf_counter
if mode == "fail":
    zip_compression.verify_archive = corrupt_archive
elif mode == "cancel":
    zip_compression.perf_counter = signal_during_compression
runpy.run_module("wattoptima_collector", run_name="__main__", alter_sys=True)
"""


class CliEndToEndTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.exports = self.root / "local exports"

    def run_cli(self, mode, expected_exit):
        result = subprocess.run(
            [
                sys.executable, "-c", LAUNCH_CLI,
                str(self.root / "state" / "identity.sqlite3"), mode,
                "--input-bytes", "135791", "--output-dir", str(self.exports),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)
        self.assertIn("Run 1 of 1", result.stdout)
        csv_line, = (line for line in result.stdout.splitlines() if line.startswith("CSV: "))
        path = Path(csv_line.removeprefix("CSV: "))
        self.assertEqual(path.parent.resolve(), self.exports.resolve())
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(tuple(reader.fieldnames), CSV_FIELDS)
            row, = reader
        self.assertEqual(row["schema_version"], "3")
        self.assertEqual(row["input_bytes"], "135791")
        self.assertEqual(row["repetition"], "1")
        self.assertEqual(path.name, f"wattoptima-{row['session_id']}.csv")
        self.assertNotIn(str(self.root), path.read_text(encoding="utf-8"))
        return path, row

    def test_exports_unique_sessions_and_retains_prior_rows_on_failure_and_cancel(self):
        snapshots = {}
        run_ids = set()
        session_ids = set()
        device_ids = set()

        for mode, status, exit_code in (
            ("normal", "succeeded", 0),
            ("normal", "succeeded", 0),
            ("fail", "failed", 1),
            ("cancel", "cancelled", 130),
        ):
            with self.subTest(mode=mode):
                path, row = self.run_cli(mode, exit_code)
                self.assertNotIn(path, snapshots)
                self.assertEqual(row["status"], status)
                if status == "succeeded":
                    self.assertGreater(float(row["runtime_seconds"]), 0)
                    self.assertGreaterEqual(float(row["process_cpu_seconds"]), 0)
                    self.assertGreater(int(row["output_bytes"]), 0)
                else:
                    for field in ("runtime_seconds", "process_cpu_seconds", "output_bytes"):
                        self.assertEqual(row[field], "")
                run_ids.add(UUID(row["run_id"]))
                session_ids.add(UUID(row["session_id"]))
                device_ids.add(UUID(row["device_id"]))
                snapshots[path] = path.read_bytes()

        self.assertEqual(len(run_ids), 4)
        self.assertEqual(len(session_ids), 4)
        self.assertEqual(len(device_ids), 1)
        self.assertTrue(all(identifier.version == 4 for identifier in run_ids | session_ids | device_ids))
        self.assertEqual(set(self.exports.glob("*.csv")), set(snapshots))
        for path, original in snapshots.items():
            self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
