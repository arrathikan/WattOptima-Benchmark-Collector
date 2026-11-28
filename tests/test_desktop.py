import contextlib
import csv
import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from wattoptima_collector import cli
from wattoptima_collector.benchmarks import zip_compression
from wattoptima_collector.core.runner import run_session, suite_plan
from wattoptima_collector.exporters.csv_export import CSV_FIELDS


@unittest.skipUnless(os.environ.get("WATTOPTIMA_TEST_GUI") == "1", "requires a desktop display")
class DesktopTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk

        from wattoptima_collector.ui.desktop import BenchmarkWindow

        self.tk = tk
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = tk.Tk()
        self.addCleanup(self.destroy_root)
        self.device_id_path = Path(temporary.name) / "identity.sqlite3"
        self.output_dir = Path(temporary.name) / "results"
        self.window = BenchmarkWindow(
            self.root,
            output_dir=self.output_dir,
            device_id_path=self.device_id_path,
            workloads=suite_plan((1000, 2000, 3000)),
        )
        self.root.update()
        self.assertTrue(self.root.winfo_ismapped())

    def destroy_root(self):
        if hasattr(self, "window") and self.window.running:
            self.window.cancel_event.set()
            self.wait_until(lambda: not self.window.running)
        with contextlib.suppress(self.tk.TclError):
            self.root.destroy()

    def wait_until(self, condition):
        deadline = time.monotonic() + 5
        while not condition():
            self.root.update()
            if time.monotonic() >= deadline:
                self.fail("The Tk event loop did not reach the expected state")
            time.sleep(0.01)

    def test_start_progress_completion_and_cli_schema(self):
        continue_work = Event()
        started = Event()
        original = zip_compression.generate_sample

        def pause_generation(path, size, cancel):
            started.set()
            if not continue_work.wait(5):
                raise RuntimeError("UI did not release the workload")
            return original(path, size, cancel)

        with patch.object(zip_compression, "generate_sample", pause_generation):
            try:
                self.window.start_button.invoke()
                self.wait_until(
                    lambda: started.is_set() and self.window.status.get().startswith("Run 1 of 9")
                )
                self.assertTrue(self.window.start_button.instate(["disabled"]))
                self.assertTrue(self.window.cancel_button.instate(["!disabled"]))
                self.window.start_button.invoke()
            finally:
                continue_work.set()
            self.wait_until(lambda: not self.window.running)

        self.assertEqual(self.window.status.get(), "Completed. 9 of 9 runs succeeded. 0 failed.")
        self.assertEqual(int(self.window.progress["value"]), 9)
        csv_path = Path(self.window.csv_location.get())
        self.assertEqual(list(self.output_dir.glob("*.csv")), [csv_path])
        with csv_path.open(encoding="utf-8", newline="") as output:
            reader = csv.DictReader(output)
            self.assertEqual(tuple(reader.fieldnames), CSV_FIELDS)
            self.assertEqual([row["status"] for row in reader], ["succeeded"] * 9)

        with patch("wattoptima_collector.ui.desktop.open_folder") as open_folder:
            self.window.folder_button.invoke()
            open_folder.assert_called_once_with(self.output_dir)

        cli_output = self.output_dir.parent / "cli"

        def run_cli_session(workloads, output, cancel, **kwargs):
            return run_session(workloads, output, cancel, device_id_path=self.device_id_path, **kwargs)

        with (patch.object(cli, "run_session", run_cli_session), contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(cli.main(["--input-bytes", "1000", "--output-dir", str(cli_output)]), 0)

        cli_path, = cli_output.glob("*.csv")
        with cli_path.open(encoding="utf-8", newline="") as output:
            self.assertEqual(tuple(csv.DictReader(output).fieldnames), CSV_FIELDS)

    def cancel_second_run(self, request_cancel):
        original = zip_compression.generate_sample
        count = 0
        waiting = Event()

        def wait_for_cancellation(path, size, cancel):
            nonlocal count
            count += 1
            if count == 2:
                waiting.set()
                if not cancel.wait(5):
                    raise RuntimeError("UI did not request cancellation")
                zip_compression.check_cancelled(cancel)
            return original(path, size, cancel)

        with patch.object(zip_compression, "generate_sample", wait_for_cancellation):
            self.window.start_button.invoke()
            self.wait_until(
                lambda: waiting.is_set() and self.window.status.get().startswith("Run 2 of 9")
            )
            csv_path = Path(self.window.csv_location.get())
            request_cancel()
            self.wait_until(lambda: not self.window.running)

        with csv_path.open(encoding="utf-8", newline="") as output:
            first, second = csv.DictReader(output)
        self.assertEqual(first["status"], "succeeded")
        self.assertEqual(second["status"], "cancelled")
        self.assertEqual(second["runtime_seconds"], "")
        self.assertEqual(second["process_cpu_seconds"], "")
        self.assertEqual(second["output_bytes"], "")

    def test_cancel_retains_earlier_rows(self):
        self.cancel_second_run(self.window.cancel_button.invoke)
        self.assertEqual(self.window.status.get(), "Cancelled. 1 of 9 runs succeeded. 0 failed.")
        self.assertTrue(self.window.start_button.instate(["!disabled"]))

    def test_window_close_waits_for_cancellation_and_export(self):
        def close_from_window_manager():
            self.root.tk.call(self.root.protocol("WM_DELETE_WINDOW"))
            self.assertTrue(self.window.running)

        self.cancel_second_run(close_from_window_manager)
        with self.assertRaises(self.tk.TclError):
            self.root.winfo_exists()


if __name__ == "__main__":
    unittest.main()
