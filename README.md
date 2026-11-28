# WattOptima Benchmark Collector

**Automated Computational Benchmarking and Dataset Collection**

![Status](https://img.shields.io/badge/Status-Participant%20Pilot-blue?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-blue?style=flat-square)
![Domain](https://img.shields.io/badge/Domain-Data%20Engineering-green?style=flat-square)

WattOptima Benchmark Collector runs reproducible ZIP compression workloads and records runtime and system information for workload prediction. It is an independent companion to [WattOptima](https://github.com/arrathikan/WattOptima), a carbon-aware workload scheduling and energy optimization project.

## For participants

Use **Python 3.11 or newer with Tkinter** and an active desktop session. Allow about 350 MB of free space in your system temporary folder. The app runs directly on your laptop using its bundled inputs.

1. Unzip the pilot package and open a terminal in the extracted folder that contains the wheel. Install and launch using the commands for your operating system.

   | Platform | Create environment | Install | Open the app |
   |---|---|---|---|
   | macOS or Linux | `python3 -m venv .venv` | `.venv/bin/python -m pip install ./wattoptima_benchmark_collector-0.2.0-py3-none-any.whl` | `.venv/bin/python -m wattoptima_collector.ui` |
   | Windows PowerShell | `py -3 -m venv .venv` | `.\.venv\Scripts\python.exe -m pip install .\wattoptima_benchmark_collector-0.2.0-py3-none-any.whl` | `.\.venv\Scripts\python.exe -m wattoptima_collector.ui` |

2. Click **Run Benchmark** once. Watch progress through 36 tests, followed by CPU energy batches on Macs with a supported counter. Keep your power source and power mode steady during the session. **Cancel** keeps rows already saved.
3. Wait for the completed count, then use **Open Results Folder**. Review and send the exact `wattoptima-<session_id>.csv` shown in the app. A completed session has 36 data rows, with a status and configuration for each attempted run.

The default results folder is **WattOptima-Benchmark-Results** in your home folder. Each session creates a new CSV. Initial installation may download the `psutil` dependency. Once installed, the benchmark and export work locally with bundled files.

### What to send your friends

Send the pilot ZIP containing the Python wheel and this README. Ask each participant to send back the single CSV from their session.

> Could you run one ZIP benchmark session on your laptop for my WattOptima project? Unzip the package, follow the “For participants” commands for your OS, and click **Run Benchmark** once. When it finishes, use **Open Results Folder** to review the CSV shown in the app, then send me that one file. The app uses built-in sample files and keeps the results on your laptop until you share them.

### If the desktop window does not open

Check Tkinter by running the launch command with `-m tkinter` in place of `-m wattoptima_collector.ui`. It should open a small demo window.

- On macOS, use the [python.org installer](https://www.python.org/downloads/macos/) or install the Homebrew `python-tk@<version>` formula that matches your Python. Create the virtual environment with the Tk-enabled interpreter. For a python.org Python 3.13 install, the interpreter is `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3`.
- On Windows, enable **Tcl/Tk and IDLE** in the [python.org installer](https://www.python.org/downloads/windows/).
- On Debian or Ubuntu, run `sudo apt install python3-venv python3-tk`. On Fedora, run `sudo dnf install python3-tkinter`. Use the Python interpreter that matches the installed Tk package.

## CLI and tests

For a source checkout, create the virtual environment using the same platform commands above and install with `.venv/bin/python -m pip install .` on macOS or Linux, or `.\.venv\Scripts\python.exe -m pip install .` in PowerShell.

| Task | macOS or Linux | Windows PowerShell |
|---|---|---|
| Run one 25 MB benchmark | `.venv/bin/python -m wattoptima_collector` | `.\.venv\Scripts\python.exe -m wattoptima_collector` |
| Run all 36 participant tests | `.venv/bin/python -m wattoptima_collector --full-session` | `.\.venv\Scripts\python.exe -m wattoptima_collector --full-session` |
| Run the nine generated baselines | `.venv/bin/python -m wattoptima_collector --suite` | `.\.venv\Scripts\python.exe -m wattoptima_collector --suite` |
| Run the automated tests | `.venv/bin/python -m unittest discover -s tests -v` | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` |

For the CLI, use Ctrl+C to cancel and `--output-dir PATH` to choose another local results folder. Use `--input-bytes N` for a custom single run, such as a tiny installation check. A single run also uses the session CSV format. To skip the optional CPU energy batches in a full CLI session, add `--no-energy`.

The display tests are opt-in. On a Mac with Tkinter and an active desktop, run `WATTOPTIMA_TEST_GUI=1 .venv/bin/python -m unittest discover -s tests -v`. Linux CI enables these tests under Xvfb.

## Benchmark and dataset

The 36 result rows are collected sequentially in two groups.

1. `size_baseline` runs 25,000,000, 100,000,000, and 250,000,000 bytes three times each, in that order. It uses the original `mixed-shake256-v1` recipe, seed `20260413`, and ZIP DEFLATE level 6.
2. `file_level_comparison` runs one bundled synthetic TXT, CSV, and JPEG at levels 1, 6, and 9, three times at each level. Every installation uses the same exact bytes. Compare levels within each `input_id`. The results describe these three files.

Wall time starts immediately before archive creation and stops after it closes. It includes streaming reads and writes. Input preparation, progress updates, archive verification, SHA-256 computation, energy batches, and CSV writes occur outside that interval. The collector compares the decompressed archive with the input before accepting each result. It writes UTF-8 CSV and appends each attempt before moving on.

### CPU energy

At the start of a full session, the app checks whether the macOS kernel can report CPU energy attributed to its own process. Supported Apple Silicon Macs use `proc_pid_rusage(RUSAGE_INFO_V6)` with standard user permissions. The counter covers CPU work attributed to the collector process across its threads. The measurement scope is `collector_process_cpu`.

After the 36 timing runs, the app measures one batch per successful configuration and observed power profile. It repeats identical compressions for at least one second and at least two completed operations. It reads the counter before and after the batch and converts the positive difference from nanojoules to joules. Each successful row for that configuration shares the average joules per operation and the batch ID. For energy analysis, count each distinct `energy_batch_id` once.

The original per-run timings stay in the CSV. Unsupported systems, failed readings, cancelled batches, and power-profile changes leave energy fields empty and record a reason. Battery or AC source and available power mode are recorded per run. Windows built-in plans are labeled as plans. `unknown` indicates unavailable power metadata.

[Apple XNU CPU energy accounting](https://github.com/apple-oss-distributions/xnu/blob/main/doc/observability/recount.md)

### CSV schema version 3

Version 3 keeps the version 2 column order and meanings at the start of each row, then appends the fields below.

| Field | Meaning and unit | Dataset role |
|---|---|---|
| `schema_version` | Integer CSV format version | Format metadata |
| `benchmark_version` | ZIP workload version | Pre-run workload |
| `run_id` | Random UUID for this attempt | Attempt identifier |
| `started_at_utc` | ISO 8601 timestamp in UTC, millisecond precision | Attempt metadata |
| `sample_version` | Generated input recipe or bundled input set version | Pre-run workload |
| `seed` | Integer generated sample seed, empty for bundled input | Pre-run workload |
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
| `benchmark_group` | `size_baseline` or `file_level_comparison` | Pre-run workload |
| `input_id` | Stable ID for the recipe and size or the specific bundled file | Input identifier |
| `input_type` | `generated`, `txt`, `csv`, or `jpg` | Pre-run workload |
| `input_sha256` | SHA-256 of the verified input. Failed bundled runs retain the expected manifest digest | Input identifier |
| `power_source` | `ac`, `battery`, or `unknown` | Pre-run system |
| `power_mode` | OS-reported mode or plan when known | Pre-run system |
| `error` | Path-free error category on failed attempts | Attempt outcome |
| `energy_joules` | Mean CPU joules per completed compression in the batch | Batch estimate |
| `energy_status` | `batch_estimate` or `unavailable` | Measurement metadata |
| `energy_reason` | Reason for unavailable energy | Measurement metadata |
| `measurement_source` | Energy counter identifier when detected | Measurement metadata |
| `measurement_scope` | `collector_process_cpu` when the counter is detected | Measurement metadata |
| `energy_batch_id` | UUID shared by rows using the same batch estimate | Batch identifier |
| `energy_batch_seconds` | Elapsed batch duration in seconds | Batch observation |
| `energy_batch_operations` | Number of completed compressions in that batch | Batch observation |
| `energy_batch_joules` | Total CPU joules attributed to the batch | Batch observation |

Use `runtime_seconds` from `succeeded` rows for runtime prediction. Workload settings, hardware, and system/software versions are available before a run. Process CPU time, output size, and any future observed memory usage are post-run observations. This release records total RAM and process CPU energy where supported. Peak process memory and whole-laptop energy are outside the measurement scope. Unavailable values are empty. Failed and cancelled rows leave the timing and output fields empty.

## Data privacy

Participation is voluntary. The collector generates its own input and keeps the CSV local for participant review and manual sharing. It excludes usernames, hostnames, serial numbers, personal paths, personal files, credentials, browsing history, and command arguments from the export. A random device ID persists in local application state so sessions from the same installation can be grouped.

## Pilot verification

- **Verified locally** on an Apple M3 Mac with Python 3.13 and native Tk. The CLI and desktop launched complete 36-row sessions using the local app package.
- **Cross-platform verification for v0.2.0** still needs Windows and Linux machines. The existing CI matrix is configured to test macOS, Windows, and Linux.

For the pilot, ask each friend to complete one session and locate its CSV. Check for matching headers, 9 baseline rows, 27 file-level rows, one session ID per file, and a different device ID per laptop.

## Roadmap

- [x] Reproducible ZIP compression, archive verification, and runtime measurement
- [x] Nine generated baselines, 27 fixed-file comparisons, hardware detection, and one validated session CSV
- [x] Desktop participation flow with progress, cancellation, and results access
- [x] Cross-platform CI and participant instructions
- [ ] Two-laptop pilot and participant data collection
- [ ] Cross-platform standalone application packaging
- [x] CPU energy batches on supported Apple Silicon Macs
- [ ] Peak process memory and whole-device energy measurements
- [ ] Dataset preparation and WattOptima integration

Planned workloads include Random Forest training, XGBoost training, K-Means clustering, matrix multiplication, and CSV processing.

## Author

**Aravinthan Arrathikasarma**

AI Undergraduate — University of Moratuwa

[GitHub](https://github.com/arrathikan) · [LinkedIn](https://www.linkedin.com/in/aravinthan-arrathikasarma/)
