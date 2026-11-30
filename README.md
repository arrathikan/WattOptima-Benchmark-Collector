# WattOptima Benchmark Collector

**Automated Computational Benchmarking and Dataset Collection**

![Status](https://img.shields.io/badge/Status-Participant%20Pilot-blue?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-blue?style=flat-square)
![Domain](https://img.shields.io/badge/Domain-Data%20Engineering-green?style=flat-square)

WattOptima Benchmark Collector runs reproducible ZIP compression workloads and records runtime and system information for workload prediction. It is an independent companion to [WattOptima](https://github.com/arrathikan/WattOptima), a carbon-aware workload scheduling and energy optimization project.

## For participants

Use **CPython 3.11 or newer**. Python 3.13 was used for the platform audit. Allow about 350 MB of space in the local temporary folder. Download or clone this repository and open a terminal in the folder containing `pyproject.toml`.

### macOS and Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m wattoptima_collector --full-session
```

On Apple Silicon, select a native ARM64 Python installation for the process CPU energy counter. On Ubuntu or Debian, install `python3-venv` if the environment command is unavailable. On Fedora, install the distro's Python and pip packages. The package installs `psutil` and includes all benchmark fixtures.

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m wattoptima_collector --full-session
```

Install Python 3.13 for your PC's architecture if the `py` command is unavailable. If you already have a compatible Python on PATH, use `python -m venv .venv` for the first line. [Python for Windows](https://www.python.org/downloads/windows/)

### Results and optional desktop app

Wait for the terminal to print your `wattoptima-<session_id>.csv` path. The default folder is **WattOptima-Benchmark-Results** inside your home folder. Review the 36 data rows and send the exact CSV manually.

To open the existing desktop app, use `.venv/bin/python -m wattoptima_collector.ui` on macOS or Linux or `.\.venv\Scripts\python.exe -m wattoptima_collector.ui` in Windows PowerShell. Click **Run Benchmark** once, then use **Open Results Folder**. The desktop app requires Tkinter and a display. Run the same Python with `-m tkinter` to check Tk, install `python3-tk` on Debian or Ubuntu or `python3-tkinter` on Fedora if needed. On Windows, enable Tcl/Tk in the Python installer. On macOS, use a Tk-enabled Python.org install or a matching Homebrew Python Tk package.

> Could you run one WattOptima benchmark session on your laptop? Download the collector, use the commands above for your OS, and send me the one CSV path printed at the end. The app uses built-in files and keeps your results local until you share them.

## CLI and tests

Run `python -m wattoptima_collector --help` using the virtual environment interpreter to see the command options. Add `--no-energy` to skip energy collection, use `--suite` for the nine legacy baselines or `--input-bytes N` for a single custom size. Use `--output-dir PATH` to select an export folder and Ctrl+C to stop and save results.

Run `.venv/bin/python -m unittest discover -s tests -v` on macOS or Linux. In PowerShell, use `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. Desktop tests opt in with `WATTOPTIMA_TEST_GUI=1` on a macOS or Linux display. Run `python tests/native_smoke.py arm64` or `python tests/native_smoke.py x86_64` using the environment interpreter to verify a real complete session.

## Benchmark and dataset

The 36 result rows are collected sequentially in two groups.

1. `size_baseline` runs 25,000,000, 100,000,000, and 250,000,000 bytes three times each, in that order. It uses the original `mixed-shake256-v1` recipe, seed `20260413`, and ZIP DEFLATE level 6.
2. `file_level_comparison` runs one bundled synthetic TXT, CSV, and JPEG at levels 1, 6, and 9, three times at each level. Every installation uses the same exact bytes. Compare levels within each `input_id`. The results describe these three files.

Wall time starts immediately before archive creation and stops after it closes. It includes streaming reads and writes. Input preparation, progress updates, archive verification, SHA-256 computation, energy batches, and CSV writes occur outside that interval. The collector compares the decompressed archive with the input before accepting each result. It writes UTF-8 CSV and appends each attempt before moving on.

### Energy and schema version 4

The collector records process CPU energy on supported Apple Silicon Macs and package CPU energy from readable Linux RAPL counters. Unsupported or inaccessible counters leave energy blank with a reason. The average joules per compression comes from a separate batch. Each batch has its own source, scope, ID, operation count and duration.

Schema v4 appends collector version, OS release/version, native architecture, CPU manufacturer, physical cores, pre-run CPU utilization, available CPU temperature, battery charge/state, plug status, and JSON reasons for missing hardware. It preserves the version 3 prefix and units. The validator accepts original v2, v3 and v4 files and checks for duplicate IDs, invalid observations, and complete sessions.

[Compatibility matrix, energy scope, and CSV migration](docs/platform-compatibility.md)

### CSV version 3 columns retained by version 4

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
| `measurement_scope` | `collector_process_cpu` or `cpu_package` when known | Measurement metadata |
| `energy_batch_id` | UUID shared by rows using the same batch estimate | Batch identifier |
| `energy_batch_seconds` | Elapsed batch duration in seconds | Batch observation |
| `energy_batch_operations` | Number of completed compressions in that batch | Batch observation |
| `energy_batch_joules` | Total joules in the selected measurement scope | Batch observation |

Use `runtime_seconds` from `succeeded` rows for runtime prediction. Workload settings, hardware, and system/software versions are available before a run. Process CPU time, output size, and any future observed memory usage are post-run observations. This release records total RAM and scoped CPU energy where supported. Peak process memory and whole-laptop energy are outside the measurement scope. Unavailable values are empty. Failed and cancelled rows leave the timing and output fields empty.

## Data privacy

Participation is voluntary. The collector generates its own input and keeps the CSV local for participant review and manual sharing. It excludes usernames, hostnames, serial numbers, personal paths, personal files, credentials, browsing history, and command arguments from the export. A random device ID persists in local application state so sessions from the same installation can be grouped.

## Pilot verification

See the [platform audit](docs/platform-compatibility.md) for the current verification evidence, supported energy scopes, and data quality guidance.

## Roadmap

- [x] Reproducible ZIP compression, archive verification, and runtime measurement
- [x] Nine generated baselines, 27 fixed-file comparisons, hardware detection, and one validated session CSV
- [x] Desktop participation flow with progress, cancellation, and results access
- [x] Cross-platform CI and participant instructions
- [ ] Two-laptop pilot and participant data collection
- [ ] Cross-platform standalone application packaging
- [x] Scoped CPU energy with Apple Silicon and Linux RAPL adapters
- [ ] Peak process memory and whole-device energy measurements
- [ ] Dataset preparation and WattOptima integration

Planned workloads include Random Forest training, XGBoost training, K-Means clustering, matrix multiplication, and CSV processing.

## Author

**Aravinthan Arrathikasarma**

AI Undergraduate — University of Moratuwa

[GitHub](https://github.com/arrathikan) · [LinkedIn](https://www.linkedin.com/in/aravinthan-arrathikasarma/)
