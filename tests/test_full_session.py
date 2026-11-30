import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from wattoptima_collector.benchmarks.inputs import BUNDLED_INPUTS
from wattoptima_collector.collectors import energy
from wattoptima_collector.collectors.energy import EnergySupport, measure_batch
from wattoptima_collector.collectors.power import PowerProfile
from wattoptima_collector.core.runner import Workload, full_session_plan, run_session, suite_plan
from wattoptima_collector.schemas.attempt import Energy


class FullSessionTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.options = {"device_id_path": self.root / "state" / "identity.sqlite3"}
        self.power = PowerProfile("ac", "automatic")

    def test_full_plan_preserves_baseline_order_and_uses_fixed_files(self):
        plan = full_session_plan()
        self.assertEqual(plan[:9], suite_plan())
        self.assertEqual(
            [(workload.input_bytes, workload.compression_level, workload.repetition) for workload in plan[:9]],
            [(size, 6, repetition) for size in (25_000_000, 100_000_000, 250_000_000)
             for repetition in (1, 2, 3)],
        )
        self.assertEqual(
            [(workload.bundled_input, workload.compression_level, workload.repetition) for workload in plan[9:]],
            [(file, level, rep) for file in BUNDLED_INPUTS for level in (1, 6, 9) for rep in (1, 2, 3)],
        )
        for file in BUNDLED_INPUTS:
            path = self.root / file.input_type
            file.copy_to(path)
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), file.sha256)

    def test_unavailable_energy_preserves_full_mixed_results(self):
        plan = suite_plan((1000, 2000, 3000)) + full_session_plan()[9:]
        with (
            patch("wattoptima_collector.core.runner.detect_energy_support",
                  return_value=EnergySupport(None, "counter_permission_denied")) as detect,
            patch("wattoptima_collector.core.runner.read_power_profile", return_value=self.power),
        ):
            result = run_session(plan, self.root, Event(), measure_energy=True, **self.options)
        detect.assert_called_once_with()
        self.assertEqual((result.succeeded, result.failed, result.energy_rows), (36, 0, 0))
        with result.csv_path.open(encoding="utf-8", newline="") as output:
            rows = list(csv.DictReader(output))
        self.assertEqual(len(rows), 36)
        self.assertEqual([row["benchmark_group"] for row in rows],
                         ["size_baseline"] * 9 + ["file_level_comparison"] * 27)
        self.assertTrue(all(row["energy_status"] == "unavailable" for row in rows))
        self.assertTrue(all(row["energy_reason"] == "counter_permission_denied" for row in rows))
        self.assertTrue(all(row["energy_joules"] == "" for row in rows))
        self.assertTrue(all(row["power_source"] == "ac" for row in rows))
        for sample in BUNDLED_INPUTS:
            related = [row for row in rows if row["input_id"] == sample.input_id]
            self.assertEqual(len(related), 9)
            self.assertEqual({row["input_sha256"] for row in related}, {sample.sha256})
            self.assertEqual({int(row["input_bytes"]) for row in related}, {sample.input_bytes})

    def test_batch_is_shared_without_overwriting_original_runtime(self):
        fake_energy = Energy(
            energy_joules=0.5, energy_status="batch_estimate", energy_reason=None,
            measurement_source=energy.ENERGY_SOURCE, measurement_scope=energy.ENERGY_SCOPE,
            energy_batch_id=uuid4(), energy_batch_seconds=1.25,
            energy_batch_operations=4, energy_batch_joules=2.0,
        )
        original_times = []

        def capture_before_batch(*args):
            path, = self.root.glob("*.csv")
            with path.open(encoding="utf-8", newline="") as output:
                for row in csv.DictReader(output):
                    self.assertEqual(row["energy_joules"], "")
                    original_times.append(row["runtime_seconds"])
            return fake_energy

        with (
            patch("wattoptima_collector.core.runner.detect_energy_support",
                  return_value=EnergySupport(lambda: 42, "batch_not_completed")),
            patch("wattoptima_collector.core.runner.read_power_profile", return_value=self.power),
            patch("wattoptima_collector.core.runner.measure_batch", side_effect=capture_before_batch) as measure,
        ):
            result = run_session(suite_plan((1000,)), self.root, Event(), measure_energy=True, **self.options)
        measure.assert_called_once()
        self.assertEqual((result.succeeded, result.energy_rows), (3, 3))
        with result.csv_path.open(encoding="utf-8", newline="") as output:
            rows = list(csv.DictReader(output))
        self.assertEqual([row["runtime_seconds"] for row in rows], original_times)
        self.assertEqual({row["energy_batch_id"] for row in rows}, {str(fake_energy.energy_batch_id)})
        self.assertEqual({float(row["energy_joules"]) for row in rows}, {0.5})

    def test_batch_uses_the_counter_delta_and_checks_for_stale_readings(self):
        source = self.root / "input.bin"
        source.write_bytes(b"test input" * 10_000)
        archive = self.root / "archive.zip"

        with patch.object(energy, "MIN_BATCH_SECONDS", 0):
            readings = iter((10, 2_000_000_010))
            measured = measure_batch(
                EnergySupport(readings.__next__, "test", energy.ENERGY_SOURCE, energy.ENERGY_SCOPE),
                source, archive, source.stat().st_size, 9, Event(),
            )
            self.assertEqual(measured.energy_batch_operations, 2)
            self.assertEqual(measured.energy_batch_joules, 2.0)
            self.assertEqual(measured.energy_joules, 1.0)
            with self.assertRaisesRegex(energy.EnergyUnavailable, "counter_did_not_advance"):
                measure_batch(EnergySupport(lambda: 42, "test"), source, archive, source.stat().st_size, 9, Event())

    def test_individual_failure_keeps_configuration_and_redacts_paths(self):
        plan = (Workload(1000), Workload(2000))
        from wattoptima_collector.core import runner

        original = runner.benchmark

        def fail_first(directory, size, cancel):
            if size == 1000:
                raise FileNotFoundError(2, "Fixture missing", "/private/personal/file")
            return original(directory, size, cancel)

        with patch.object(runner, "benchmark", side_effect=fail_first):
            result = run_session(plan, self.root, Event(), **self.options)

        self.assertEqual((result.succeeded, result.failed), (1, 1))
        with result.csv_path.open(encoding="utf-8", newline="") as output:
            failed, succeeded = list(csv.DictReader(output))
        self.assertEqual(failed["input_bytes"], "1000")
        self.assertEqual(failed["error"], "FileNotFoundError (errno 2)")
        self.assertEqual(failed["energy_reason"], "attempt_unsuccessful")
        self.assertEqual(succeeded["status"], "succeeded")
        self.assertNotIn("/private/personal/file", result.csv_path.read_text(encoding="utf-8"))
