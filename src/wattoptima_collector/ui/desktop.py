"""Tkinter controls for running the participant suite and finding its CSV."""

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread
from tkinter import ttk

from wattoptima_collector.core.runner import (
    EnergyProgress,
    RunProgress,
    SessionResult,
    Workload,
    run_session,
    full_session_plan,
)
from wattoptima_collector.paths import DEFAULT_RESULTS_DIR, DEVICE_ID_PATH
from wattoptima_collector.schemas.attempt import Status

WorkerMessage = EnergyProgress | RunProgress | SessionResult | Exception


def run_in_worker(
    workloads: tuple[Workload, ...],
    output_dir: Path,
    device_id_path: Path,
    cancel: Event,
    measure_energy: bool,
    messages: SimpleQueue[WorkerMessage],
) -> None:
    # Only the main thread reads or updates Tk widgets.
    try:
        result = run_session(
            workloads, output_dir, cancel, on_progress=messages.put,
            device_id_path=device_id_path, measure_energy=measure_energy,
        )
    except Exception as exc:
        messages.put(exc)
    else:
        messages.put(result)


def open_folder(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        command = "/usr/bin/open" if sys.platform == "darwin" else "xdg-open"
        process = subprocess.Popen([command, str(folder)])
        Thread(target=process.wait, daemon=True).start()


class BenchmarkWindow:
    def __init__(
        self,
        root: tk.Tk,
        *,
        output_dir: Path = DEFAULT_RESULTS_DIR,
        device_id_path: Path = DEVICE_ID_PATH,
        workloads: tuple[Workload, ...] | None = None,
    ) -> None:
        self.root = root
        self.output_dir = output_dir
        self.device_id_path = device_id_path
        self.measure_energy = workloads is None
        self.workloads = full_session_plan() if workloads is None else workloads
        self.messages: SimpleQueue[WorkerMessage] = SimpleQueue()
        self.cancel_event = Event()
        self.running = False
        self.closing = False
        self.status = tk.StringVar(root, "Ready to start")
        self.csv_location = tk.StringVar(root)
        self.detail = tk.StringVar(root)
        self.build_widgets()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def build_widgets(self) -> None:
        self.root.title("WattOptima Benchmark Collector")
        self.root.columnconfigure(0, weight=1)
        panel = ttk.Frame(self.root, padding=24)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)

        ttk.Label(panel, text="ZIP compression benchmark", font="TkHeadingFont").grid(sticky="w")
        description = f"{len(self.workloads)} runs on local sample data."
        if self.measure_energy:
            description = (
                "36 runs on this laptop. The nine generated size tests run first, "
                "followed by 27 level comparisons on bundled TXT, CSV, and JPEG samples."
            )
        ttk.Label(
            panel,
            text=description,
            wraplength=510,
        ).grid(sticky="w", pady=(6, 16))
        ttk.Label(panel, text="Data collected", font="TkHeadingFont").grid(sticky="w")
        ttk.Label(
            panel,
            text=(
                "Run and device IDs, workload settings, hardware, power mode, compression time, "
                "and output size. Supported Apple Silicon Macs also record CPU energy using "
                "standard user permissions. Your CSV stays local until you share it."
            ),
            wraplength=510,
        ).grid(sticky="w", pady=(5, 16))

        ttk.Label(panel, text="Results folder", font="TkHeadingFont").grid(sticky="w")
        ttk.Label(panel, text=str(self.output_dir), wraplength=510).grid(sticky="w", pady=(5, 16))

        actions = ttk.Frame(panel)
        actions.grid(sticky="w")
        self.start_button = ttk.Button(actions, text="Run Benchmark", command=self.start)
        self.start_button.grid(row=0, column=0, padx=(0, 8))
        self.cancel_button = ttk.Button(actions, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_button.grid(row=0, column=1, padx=(0, 8))
        self.folder_button = ttk.Button(actions, text="Open Results Folder", command=self.show_folder)
        self.folder_button.grid(row=0, column=2)

        ttk.Label(panel, textvariable=self.status, wraplength=510).grid(sticky="w", pady=(18, 6))
        self.progress = ttk.Progressbar(panel, mode="determinate", maximum=len(self.workloads))
        self.progress.grid(sticky="ew")
        ttk.Label(panel, text="CSV file").grid(sticky="w", pady=(14, 4))
        ttk.Entry(panel, textvariable=self.csv_location, width=68, state="readonly").grid(sticky="ew")
        ttk.Label(panel, textvariable=self.detail, wraplength=510).grid(sticky="w", pady=(6, 0))

        self.root.update_idletasks()
        self.root.minsize(self.root.winfo_reqwidth(), self.root.winfo_reqheight())
        self.start_button.focus_set()

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.cancel_event = Event()
        self.start_button.state(["disabled"])
        self.cancel_button.state(["!disabled"])
        self.progress["value"] = 0
        self.csv_location.set("")
        self.detail.set("")
        self.status.set("Preparing benchmark…")
        Thread(
            target=run_in_worker,
            args=(
                self.workloads, self.output_dir, self.device_id_path,
                self.cancel_event, self.measure_energy, self.messages,
            ),
        ).start()
        self.root.after(40, self.poll_messages)

    def cancel(self) -> None:
        if self.running:
            self.cancel_event.set()
            self.cancel_button.state(["disabled"])
            self.status.set("Cancelling and saving results…")

    def close(self) -> None:
        if self.running:
            self.closing = True
            self.cancel()
        else:
            self.root.destroy()

    def show_folder(self) -> None:
        try:
            open_folder(self.output_dir)
        except OSError as exc:
            self.detail.set(f"Could not open the results folder. Open the path above manually. {exc}")

    def poll_messages(self) -> None:
        while self.running:
            try:
                message = self.messages.get_nowait()
            except Empty:
                self.root.after(40, self.poll_messages)
                return

            if isinstance(message, RunProgress):
                self.csv_location.set(str(message.csv_path))
                self.progress["value"] = message.current - 1
                if not self.cancel_event.is_set():
                    self.status.set(
                        f"Run {message.current} of {message.total} · "
                        f"{message.workload.label} · level {message.workload.compression_level} · "
                        f"repetition {message.workload.repetition}"
                    )
            elif isinstance(message, EnergyProgress):
                if message.collecting:
                    self.progress["value"] = len(self.workloads)
                    if not self.cancel_event.is_set():
                        self.status.set(message.message)
                else:
                    self.detail.set(message.message)
            else:
                self.finish(message)

    def finish(self, result: SessionResult | Exception) -> None:
        self.running = False
        if self.closing:
            self.root.destroy()
            return

        self.start_button.state(["!disabled"])
        self.cancel_button.state(["disabled"])
        if isinstance(result, Exception):
            self.status.set("Could not finish the benchmark.")
            self.detail.set(str(result))
            return

        self.csv_location.set(str(result.csv_path))
        self.progress["value"] = len(result.attempts)
        summary = {
            Status.SUCCEEDED: "Completed",
            Status.CANCELLED: "Cancelled",
            Status.FAILED: "Finished with errors",
        }[result.status]
        self.status.set(
            f"{summary}. {result.succeeded} of {result.planned_runs} runs succeeded. "
            f"{result.failed} failed."
        )
        first_error = next((attempt.error for attempt in result.attempts if attempt.error), None)
        details = [first_error] if first_error else []
        if self.measure_energy:
            details.append(f"CPU energy estimates on {result.energy_rows} of {result.succeeded} successful rows.")
        self.detail.set(" ".join(details))
