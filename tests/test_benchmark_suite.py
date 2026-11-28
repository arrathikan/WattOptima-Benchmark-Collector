import csv
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch
from uuid import UUID

from wattoptima_collector.benchmarks import zip_compression
from wattoptima_collector.core.runner import run_session, suite_plan
from wattoptima_collector.privacy.device_id import load_device_id
from wattoptima_collector.schemas.attempt import Status


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as output:
        return list(csv.DictReader(output))


class SuiteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.device_id_path = self.root / "state" / "identity.sqlite3"
        self.plan = suite_plan((1000, 2000, 3000))
        self.results = self.root / "results"

    def test_suite_records_nine_attempts_and_preserves_previous_sessions(self):
        observed = []
        result = run_session(
            self.plan, self.results, Event(), device_id_path=self.device_id_path,
            on_progress=lambda progress: observed.append((progress.current, progress.total)),
        )
        self.assertEqual(result.status, Status.SUCCEEDED)
        self.assertEqual(observed, [(index, 9) for index in range(1, 10)])
        rows = read_rows(result.csv_path)
        self.assertEqual({row["status"] for row in rows}, {"succeeded"})
        self.assertEqual({row["schema_version"] for row in rows}, {"3"})
        self.assertEqual(len({row["run_id"] for row in rows}), 9)
        self.assertEqual(len({row["session_id"] for row in rows}), 1)
        self.assertEqual(len({row["device_id"] for row in rows}), 1)
        self.assertEqual(UUID(rows[0]["device_id"]).version, 4)
        self.assertEqual(Counter(int(row["input_bytes"]) for row in rows), {1000: 3, 2000: 3, 3000: 3})
        for size in ("1000", "2000", "3000"):
            group = [row for row in rows if row["input_bytes"] == size]
            self.assertEqual([row["repetition"] for row in group], ["1", "2", "3"])
            self.assertEqual(len({row["output_bytes"] for row in group}), 1)
        self.assertTrue(all(float(row["process_cpu_seconds"]) >= 0 for row in rows))
        self.assertTrue(rows[0]["os"])
        self.assertTrue(rows[0]["python_version"])
        self.assertTrue(rows[0]["zlib_runtime_version"])

        initial = result.csv_path.read_bytes()
        following = run_session(self.plan[:1], self.results, Event(), device_id_path=self.device_id_path)
        following_row, = read_rows(following.csv_path)
        self.assertNotEqual(result.csv_path, following.csv_path)
        self.assertEqual(result.csv_path.read_bytes(), initial)
        self.assertEqual(following_row["device_id"], rows[0]["device_id"])
        self.assertNotEqual(following_row["session_id"], rows[0]["session_id"])

    def test_cancel_during_compression_retains_prior_rows(self):
        cancel = Event()
        progress = []
        read_clock = zip_compression.perf_counter

        def on_progress(update):
            progress.append(update.current)
            if update.current == 2:
                self.assertEqual([row["status"] for row in read_rows(update.csv_path)], ["succeeded"])

        def request_during_second_compression():
            if progress[-1] == 2:
                cancel.set()
            return read_clock()

        with patch.object(zip_compression, "perf_counter", request_during_second_compression):
            result = run_session(
                self.plan, self.results, cancel, on_progress=on_progress,
                device_id_path=self.device_id_path,
            )
        self.assertEqual(result.status, Status.CANCELLED)
        self.assertEqual(progress, [1, 2])
        first, second = read_rows(result.csv_path)
        self.assertEqual(first["status"], "succeeded")
        self.assertEqual(second["status"], "cancelled")
        for field in ("runtime_seconds", "process_cpu_seconds", "output_bytes"):
            self.assertEqual(second[field], "")

    def test_failed_attempt_does_not_destroy_prior_rows_or_stop_later_runs(self):
        generate = zip_compression.generate_sample

        def fail_for_second_size(path, size, cancel):
            if size == 2000:
                raise OSError("test failure")
            return generate(path, size, cancel)

        with patch.object(zip_compression, "generate_sample", fail_for_second_size):
            result = run_session(self.plan, self.results, Event(), device_id_path=self.device_id_path)

        self.assertEqual(result.status, Status.FAILED)
        self.assertEqual(
            [row["status"] for row in read_rows(result.csv_path)],
            ["succeeded"] * 3 + ["failed"] * 3 + ["succeeded"] * 3,
        )

    def test_device_id_is_stable_under_concurrent_first_use(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            ids = set(pool.map(load_device_id, [self.device_id_path] * 12))
        self.assertEqual(len(ids), 1)
        self.assertNotIn(load_device_id(self.root / "another" / "identity.sqlite3"), ids)


if __name__ == "__main__":
    unittest.main()
