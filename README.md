# WattOptima Benchmark Collector

**Automated Computational Benchmarking and Dataset Collection**

![Status](https://img.shields.io/badge/Status-In%20Development-orange?style=flat-square)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-blue?style=flat-square)
![Domain](https://img.shields.io/badge/Domain-Data%20Engineering-green?style=flat-square)

## Overview

WattOptima Benchmark Collector is a cross-platform Python application designed to collect computational workload performance data across different hardware configurations and operating systems.

The application executes standardized computational benchmarks and records hardware specifications, execution runtime, CPU utilization, memory consumption, and supported energy measurements.

It is developed as an independent companion project to [WattOptima](https://github.com/arrathikan/WattOptima), a machine learning-powered carbon-aware workload scheduling and energy optimization platform.

The collected dataset will support machine learning model training, performance prediction, and sustainable workload optimization.

## Objectives

- Automate computational performance data collection.
- Build an original multi-device benchmark dataset.
- Collect consistent and reproducible workload measurements.
- Analyze computational performance across different hardware configurations.
- Support machine learning research and energy-aware computing.

## Current Release Scope

The collector currently runs a single ZIP compression benchmark on generated sample data.
The other workloads below remain on the roadmap.

## Planned Features

- Automatic hardware and operating system detection.
- Standardized computational benchmark execution.
- Real-time CPU and memory monitoring.
- Accurate workload runtime measurement.
- Energy measurement where supported.
- Configurable benchmark workloads.
- Validated CSV data export.
- Cross-platform desktop interface.
- Privacy-conscious, consent-based data collection.

## Benchmark Workloads

| Benchmark | Purpose |
|---|---|
| Random Forest Training | Machine learning performance |
| XGBoost Training | Gradient boosting performance |
| K-Means Clustering | Clustering performance |
| Matrix Multiplication | Numerical computation |
| CSV Processing | Data processing performance |
| File Compression (ZIP) | Computational and file processing performance |

The ZIP CLI currently runs one 25,000,000-byte sample per invocation. Multiple configurations and repetitions are planned.

## System Workflow

```mermaid
flowchart TD
    A[Participant Device] --> B[Hardware Detection]
    B --> C[Benchmark Execution]
    C --> D[Performance Monitoring]
    D --> E[Data Validation]
    E --> F[CSV Export]
    F --> G[WattOptima Benchmark Dataset]
    G --> H[WattOptima ML Platform]
```

## Dataset Collection

The application is designed to collect the following information:

| Category | Collected Information |
|---|---|
| Hardware | CPU model, architecture, cores, RAM |
| System | Operating system, power source, power mode |
| Workload | Task type, input size, CPU workers |
| Performance | Execution runtime, CPU utilization |
| Memory | Available and peak memory usage |
| Energy | Supported energy measurements |
| Execution | Timestamp, completion status |

Unsupported energy measurements will be recorded as unavailable rather than fabricated or assumed to be zero.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Application development |
| psutil | System and resource monitoring |
| NumPy | Numerical computation |
| Pandas | Data processing and CSV export |
| Scikit-learn | Machine learning benchmarks |
| XGBoost | Gradient boosting benchmarks |
| Pydantic | Data validation |
| Tkinter | Desktop interface |
| PyInstaller | Application packaging |
| Pytest | Automated testing |
| GitHub Actions | Continuous integration |

## Project Structure

```text
WattOptima-Benchmark-Collector/
├── src/
│   └── wattoptima_collector/
│       ├── benchmarks/
│       ├── collectors/
│       ├── exporters/
│       ├── core/
│       ├── schemas/
│       ├── privacy/
│       ├── ui/
│       └── utils/
├── config/
├── scripts/
├── data/
├── tests/
├── docs/
├── packaging/
├── .github/
├── .gitignore
└── README.md
```

## Data Privacy

Participant privacy and responsible data collection are fundamental requirements of this project.

- Participation is voluntary and consent-based.
- Randomly generated device identifiers will be used.
- Personal files, credentials, and browsing history will not be collected.
- Hardware serial numbers and unnecessary personal identifiers will not be collected.
- Participants will be able to review and cancel benchmark execution.
- Data uploads will require participant consent.

## Development Roadmap

- [ ] Project initialization
- [ ] Hardware detection
- [ ] Computational benchmark implementation
- [ ] CPU and memory monitoring
- [ ] Benchmark execution engine
- [ ] Data validation and CSV export
- [ ] Desktop application development
- [ ] Cross-platform application packaging
- [ ] Testing and performance validation
- [ ] Participant data collection
- [ ] Dataset preparation and documentation
- [ ] Integration with WattOptima

## Getting Started

Clone the repository:

```bash
git clone https://github.com/arrathikan/WattOptima-Benchmark-Collector.git
cd WattOptima-Benchmark-Collector
```

Use Python 3.11 or newer from the cloned repository. Create a virtual environment once.

| Platform | Create environment | Install | Run one 25 MB benchmark |
|---|---|---|---|
| macOS | `python3 -m venv .venv` | `.venv/bin/python -m pip install .` | `.venv/bin/python -m wattoptima_collector` |
| Windows (PowerShell) | `py -3 -m venv .venv` | `.\.venv\Scripts\python.exe -m pip install .` | `.\.venv\Scripts\python.exe -m wattoptima_collector` |
| Linux | `python3 -m venv .venv` | `.venv/bin/python -m pip install .` | `.venv/bin/python -m wattoptima_collector` |

Each run saves one CSV in `WattOptima-Benchmark-Results` in your home folder and prints its exact path. Use `--output-dir PATH` to choose another folder. Press Ctrl+C to cancel a run.

ZIP uses DEFLATE level 6. Wall-clock time starts immediately before the archive is created and stops after it closes. The collector generates the sample first and checks the entire decompressed file against the input after timing.

Run the tests on macOS or Linux with `.venv/bin/python -m unittest discover -s tests -v`. In Windows PowerShell use `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.

## Related Project

[**WattOptima**](https://github.com/arrathikan/WattOptima)

A machine learning-powered carbon-aware workload scheduling and energy optimization platform.

The Benchmark Collector is developed independently and provides the computational performance dataset required for WattOptima's machine learning models.

## Project Status

**Currently in development.**

The initial development focuses on hardware detection, standardized benchmark execution, performance monitoring, and reliable dataset collection.

## Author

**Aravinthan Arrathikasarma**

AI Undergraduate — University of Moratuwa

[GitHub](https://github.com/arrathikan) · [LinkedIn](https://www.linkedin.com/in/aravinthan-arrathikasarma/)

---

<p align="center">
  <strong>WattOptima Benchmark Collector</strong><br>
  Benchmark. Measure. Collect.
</p>
