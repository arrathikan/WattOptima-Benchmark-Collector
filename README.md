# WattOptima Benchmark Collector

**Automated Computational Benchmarking and Dataset Collection**

![Status](https://img.shields.io/badge/Status-Participant%20Pilot-blue?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-blue?style=flat-square)
![Domain](https://img.shields.io/badge/Domain-Data%20Engineering-green?style=flat-square)

WattOptima Benchmark Collector runs reproducible ZIP compression workloads and records runtime and system information for workload prediction. It is an independent companion to [WattOptima](https://github.com/arrathikan/WattOptima), a carbon-aware workload scheduling and energy optimization project.

## For participants

Use **Python 3.11 or newer with Tkinter**, Git, and a desktop session. A run needs about 315 MB of free space in the system temporary folder at the largest input size.

1. Clone the collector and open its folder.

   ```bash
   git clone https://github.com/arrathikan/WattOptima-Benchmark-Collector.git
   cd WattOptima-Benchmark-Collector
   ```

2. Create an environment, install the collector, and launch the app using the commands for your operating system.

   | Platform | Create environment | Install | Open the app |
   |---|---|---|---|
   | macOS or Linux | `python3 -m venv .venv` | `.venv/bin/python -m pip install .` | `.venv/bin/python -m wattoptima_collector.ui` |
   | Windows PowerShell | `py -3 -m venv .venv` | `.\.venv\Scripts\python.exe -m pip install .` | `.\.venv\Scripts\python.exe -m wattoptima_collector.ui` |

3. Review the data summary in the window and select **Start Benchmark**. The app runs 25 MB, 100 MB, and 250 MB workloads three times each using generated data. **Cancel** stops the active run and keeps any rows already saved.
4. When the window shows **Completed. 9 of 9 runs succeeded.**, select **Open Results Folder**. Open the exact CSV shown in the window and review its nine data rows. Share only that `wattoptima-<session_id>.csv` file manually. A cancelled or failed session is also saved locally. Start a fresh session if you need a complete file.

By default, results are in the **WattOptima-Benchmark-Results** folder in your home folder. Each session has a new filename.

### If the desktop window does not open

Check Tkinter by running the launch command with `-m tkinter` in place of `-m wattoptima_collector.ui`. It should open a small demo window.

- On macOS, use the [python.org installer](https://www.python.org/downloads/macos/) or install the Homebrew `python-tk@<version>` formula that matches your Python. Create the virtual environment with the Tk-enabled interpreter. For a python.org Python 3.13 install, the interpreter is `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3`.
- On Windows, enable **Tcl/Tk and IDLE** in the [python.org installer](https://www.python.org/downloads/windows/).
- On Debian or Ubuntu, run `sudo apt install python3-venv python3-tk`. On Fedora, run `sudo dnf install python3-tkinter`. Use the Python interpreter that matches the installed Tk package.

## CLI and tests

| Task | macOS or Linux | Windows PowerShell |
|---|---|---|
| Run one 25 MB benchmark | `.venv/bin/python -m wattoptima_collector` | `.\.venv\Scripts\python.exe -m wattoptima_collector` |
| Run the nine-run suite | `.venv/bin/python -m wattoptima_collector --suite` | `.\.venv\Scripts\python.exe -m wattoptima_collector --suite` |
| Run the automated tests | `.venv/bin/python -m unittest discover -s tests -v` | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` |

For the CLI, use Ctrl+C to cancel and `--output-dir PATH` to choose another local results folder. Use `--input-bytes N` for a custom single run, such as a tiny installation check. A single run also uses the session CSV format.

The display tests are opt-in. On a Mac with Tkinter and an active desktop, run `WATTOPTIMA_TEST_GUI=1 .venv/bin/python -m unittest discover -s tests -v`. Linux CI enables these tests under Xvfb.

## Benchmark and dataset

A decimal megabyte is 1,000,000 bytes. The versioned sample recipe combines repeated text and SHAKE-256 bytes derived from a fixed seed. Each repetition at a given size uses identical input bytes. Each run streams that sample into a ZIP archive using DEFLATE level 6.

Wall time starts immediately before archive creation and stops after it closes. It includes the streaming reads and writes. The collector generates the sample first, then verifies every decompressed byte after timing and deletes the temporary sample and archive. The CSV is UTF-8 with one header and one row per attempted run. The collector appends each attempt before moving on.

### CSV schema version 2

| Field | Meaning and unit | Dataset role |
|---|---|---|
| `schema_version` | Integer CSV format version | Format metadata |
| `benchmark_version` | ZIP workload version | Pre-run workload |
| `run_id` | Random UUID for this attempt | Attempt identifier |
| `started_at_utc` | ISO 8601 timestamp in UTC, millisecond precision | Attempt metadata |
| `sample_version` | Generated input recipe version | Pre-run workload |
| `seed` | Integer input recipe seed | Pre-run workload |
| `input_bytes` | Uncompressed sample size in bytes | Pre-run workload |
| `compression_method` | ZIP compression method | Pre-run workload |
| `compression_level` | Integer DEFLATE level | Pre-run workload |
| `runtime_seconds` | Compression wall time in seconds | **Prediction target** |
| `output_bytes` | Size of the closed ZIP archive in bytes | Post-run observation |
| `status` | `succeeded`, `failed`, or `cancelled` | Attempt outcome |
| `session_id` | Random UUID shared by the rows in one CSV | Session identifier |
| `repetition` | One-based repetition number within the input size | Pre-run workload |
| `process_cpu_seconds` | User plus system CPU time in seconds for the collector process across all its threads during compression | Post-run observation |
| `device_id` | Persistent, random UUID generated locally on first use | Device identifier |
| `os` | Operating system family | Pre-run system |
| `cpu_architecture` | Architecture visible to the Python process | Pre-run hardware |
| `cpu_model` | CPU model reported by the system, when available | Pre-run hardware |
| `logical_core_count` | Logical CPU count reported by Python | Pre-run hardware |
| `total_ram_bytes` | System-reported total RAM in bytes | Pre-run hardware |
| `python_version` | Python runtime version | Pre-run software |
| `zlib_runtime_version` | Loaded zlib library version | Pre-run software |

Use `runtime_seconds` from `succeeded` rows for runtime prediction. Workload settings, hardware, and system/software versions are available before a run. Process CPU time, output size, and any future observed memory usage are post-run observations. This release records total RAM and omits peak process memory and energy measurements. Unavailable values are empty. Failed and cancelled rows leave the timing and output fields empty.

## Data privacy

Participation is voluntary. The collector generates its own input and keeps the CSV local for participant review and manual sharing. It excludes usernames, hostnames, serial numbers, personal paths, personal files, credentials, browsing history, and command arguments from the export. A random device ID persists in local application state so sessions from the same installation can be grouped.

## Pilot verification

- **Automated CI** runs the installed package on Linux, macOS, and Windows. Both Linux jobs exercise the Tkinter controls on a virtual display.
- **Native desktop checks** on macOS exercised Start, progress, duplicate-start protection, Cancel, closing during a run, completion, and Open Results Folder.
- **Physical laptop checks** so far cover a Mac that produced complete nine-row CLI and desktop exports. The two-laptop participant pilot remains a separate check.

For the pilot, each person should install on their own laptop, complete the app suite, open the exported CSV, and confirm nine successful data rows. Check that both files have the same header, three repetitions at each size, one session ID per file, and different device IDs across laptops.

## Roadmap

- [x] Reproducible ZIP compression, archive verification, and runtime measurement
- [x] Nine-run ZIP suite, hardware detection, process CPU time, and validated local CSV export
- [x] Desktop participation flow with progress, cancellation, and results access
- [x] Cross-platform CI and participant instructions
- [ ] Two-laptop pilot and participant data collection
- [ ] Cross-platform standalone application packaging
- [ ] Memory and supported energy measurements
- [ ] Dataset preparation and WattOptima integration

Planned workloads include Random Forest training, XGBoost training, K-Means clustering, matrix multiplication, and CSV processing.

## Author

**Aravinthan Arrathikasarma**

AI Undergraduate — University of Moratuwa

[GitHub](https://github.com/arrathikan) · [LinkedIn](https://www.linkedin.com/in/aravinthan-arrathikasarma/)
