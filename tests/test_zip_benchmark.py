import csv
import hashlib
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from wattoptima_collector.benchmarks import zip_compression
from wattoptima_collector.collectors.system import collect_system_profile
from wattoptima_collector.core.runner import Workload, run_attempt
from wattoptima_collector.exporters.csv_export import CSV_FIELDS, append_attempt, create_export
from wattoptima_collector.schemas.attempt import Status


class ZipBenchmarkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.cancel = Event()

    def test_sample_matches_versioned_golden_digest(self):
        sample = self.folder / "sample.bin"
        zip_compression.generate_sample(sample, 135_791, self.cancel)
        self.assertEqual(sample.stat().st_size, 135_791)
        self.assertEqual(
            hashlib.sha256(sample.read_bytes()).hexdigest(),
            "8a648947fef00c3aeb7a4cfb8686ae7a8118a69368253f0520408b98e466520c",
        )

    def test_compression_interval_excludes_generation_and_verification(self):
        events = []
        real_generate = zip_compression.generate_sample
        real_verify = zip_compression.verify_archive

        def generate(*args):
            events.append("generate")
            return real_generate(*args)

        def timer():
            events.append("timer")
            if events.count("timer") == 2:
                with ZipFile(self.folder / "sample.zip") as archive:
                    self.assertEqual(archive.getinfo("sample.bin").compress_type, ZIP_DEFLATED)
            return 10.0 + events.count("timer")

        def verify(*args):
            events.append("verify")
            return real_verify(*args)

        with (patch.object(zip_compression, "generate_sample", generate),
              patch.object(zip_compression, "perf_counter", timer),
              patch.object(zip_compression, "verify_archive", verify)):
            result = zip_compression.benchmark(self.folder, 135_791, self.cancel)

        self.assertEqual(events, ["generate", "timer", "timer", "verify"])
        self.assertEqual(result.runtime_seconds, 1.0)
        self.assertEqual(result.output_bytes, (self.folder / "sample.zip").stat().st_size)

    def test_verification_rejects_mismatched_bytes(self):
        zip_compression.benchmark(self.folder, 100, self.cancel)
        sample = self.folder / "sample.bin"
        sample.write_bytes(b"x" * 100)
        with self.assertRaises(BadZipFile):
            zip_compression.verify_archive(sample, self.folder / "sample.zip", self.cancel)

    def test_failed_and_cancelled_attempts_are_cleaned_and_export_without_measurements(self):
        for status in (Status.FAILED, Status.CANCELLED):
            with self.subTest(status=status):
                attempt_dir = None

                def interrupt(directory, input_bytes, cancel):
                    nonlocal attempt_dir
                    attempt_dir = directory
                    (directory / "sample.bin").touch()
                    if status is Status.FAILED:
                        raise OSError("test failure")
                    cancel.set()
                    zip_compression.check_cancelled(cancel)

                session_id = uuid4()
                system = collect_system_profile(uuid4())
                with patch("wattoptima_collector.core.runner.benchmark", interrupt):
                    result = run_attempt(session_id, Workload(100), system, self.cancel)
                self.assertFalse(attempt_dir.exists())
                self.assertEqual(result.attempt.status, status)
                path = create_export(self.folder, session_id)
                append_attempt(path, result.attempt)
                with path.open(encoding="utf-8", newline="") as output:
                    reader = csv.DictReader(output)
                    self.assertEqual(tuple(reader.fieldnames), CSV_FIELDS)
                    row, = reader
                self.assertEqual(row["status"], status)
                self.assertEqual(row["runtime_seconds"], "")
                self.assertEqual(row["output_bytes"], "")
                self.assertEqual(row["process_cpu_seconds"], "")


if __name__ == "__main__":
    unittest.main()
