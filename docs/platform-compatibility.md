# Cross-platform compatibility audit

## What changed

- The previous export recorded an OS family and a single architecture string. Schema v4 adds OS release and version, native CPU architecture, manufacturer, physical cores, pre-run CPU utilization, battery and charging state, and supported CPU temperature readings. Unavailable readings include field-specific reasons.
- macOS keeps the original process CPU counter. Linux probes readable RAPL CPU package counters in powercap. Windows and Intel-only Mac setups finish with explicit unavailable energy. Every recorded batch carries its source and scope.
- The validator reads original v2, v3, and v4 exports, rejects duplicate records and incomplete sessions when requested, and checks the file manifest and batch arithmetic.
- Source installation and the CLI work from paths containing spaces. Tkinter is optional for CLI users and enables the existing desktop app.

## Compatibility matrix

Verification refers to the collector's benchmark and export paths on the listed OS and architecture. Real energy coverage is stated separately.

| OS | Architecture | Hardware Detection | Benchmark Execution | Energy Measurement | CSV Generation | Verification Status |
|---|---|---|---|---|---|---|
| macOS on Apple M3 | arm64 | OS, CPU, core counts, RAM, battery and CPU utilization sampled | Native 36-run CLI plus desktop tests | 12 measured process CPU batches per session | 36 valid schema v4 rows | Verified on real hardware |
| macOS 15 hosted | arm64 | Native OS and architecture reported | 36-run CLI | Counter did not advance in CI | 36 valid schema v4 rows | Verified in CI |
| Other physical Apple Silicon models | arm64 | Same capability probes | Same CLI workflow | Process CPU counter if readable | Schema v4 | Not yet verified |
| macOS 15 on Intel hosted | x86_64 | Native OS and architecture reported | 36-run CLI | Explicit unavailable | 36 valid schema v4 rows | Verified in CI |
| Windows Server hosted | x86_64 | Native OS and Win32 probes | 36-run CLI | Explicit unavailable | 36 valid schema v4 rows | Verified in CI |
| Windows 10 and Windows 11 PCs on Intel or AMD | x86_64 | Relevant Win32 architecture, battery and OS version cases | Same CLI workflow | Explicit unavailable | Schema v4 | Verified using mocked tests |
| Windows 11 hosted | arm64 | Native OS and architecture reported | 36-run CLI | Explicit unavailable | 36 valid schema v4 rows | Verified in CI |
| Ubuntu 24.04 | x86_64 | OS, architecture, cores and RAM reported | 36-run CLI on Python 3.11 and 3.13 | Counter unavailable in CI. RAPL adapter tested with mocks | 36 valid schema v4 rows | Verified in CI |
| Ubuntu 24.04 | arm64 | OS, architecture, cores and RAM reported | 36-run CLI | Counter unavailable in CI | 36 valid schema v4 rows | Verified in CI |
| Debian and Fedora | x86_64 and arm64 | Shared Linux probes | Same CLI workflow | Readable RAPL counters where exposed | Schema v4 | Partially supported |

The seven CI jobs on the audited implementation each installed the package, checked dependencies, ran the test suite, and validated the full 36-row export, including the original baseline input hashes. Each hosted run exercised the explicit energy-unavailable path. The Windows desktop and physical Intel Mac, Windows, Debian, Fedora, and Linux RAPL readings remain unverified. [Native CI evidence](https://github.com/arrathikan/WattOptima-Benchmark-Collector/actions/runs/46480934382)

## Energy and hardware scope

- **Apple Silicon macOS.** The collector probes the process CPU counter at startup. It uses standard user permissions on supported macOS versions with native ARM Python. Intel and translated processes receive an explicit unavailable reason. [Apple XNU CPU accounting](https://github.com/apple-oss-distributions/xnu/blob/main/doc/observability/recount.md)
- **Linux.** The collector reads `energy_uj` and validates the corresponding counter range for top-level RAPL package domains. It chooses one backend and excludes core, DRAM and system domains to avoid double-counting. A denied, unreadable, unchanged or decreasing counter makes the affected batch unavailable. There is no privilege escalation or write to sysfs. Package energy includes other activity on the CPU packages during the batch. [Linux powercap ABI](https://docs.kernel.org/power/powercap/powercap.html)
- **Windows.** The collector reads battery and AC state through Win32 and identifies known built-in power plans. Microsoft's Energy Metering Interface is exposed by specific devices and drivers, with hardware-defined measurement scopes. A portable, scoped Windows energy adapter remains unavailable for this pilot. Windows CSVs explicitly record that status. [Microsoft Energy Metering Interface](https://learn.microsoft.com/en-us/windows-hardware/drivers/powermeter/energy-meter-interface) · [Win32 power status](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getsystempowerstatus)
- **CPU temperature.** Where Linux reports supported sensors, the value is the highest reading among supported package or die sensors and includes the sensor family. Battery or platform sensors can be missing on desktops and VMs. macOS and Windows CPU temperature are currently unavailable through this collector.
- **CPU utilization.** System-wide busy percentage is sampled for 100 ms outside each timed workload. The reported percentage describes the system at that point in the session. Windows power plan labels represent known system plans, while macOS and Linux report their available mode or profile.
- **Energy batches.** Joules per compression equal the positive counter delta in joules divided by the completed operation count. Three rows can reference the same batch. Use one observation per `energy_batch_id`. Analyze process CPU and CPU package labels separately.

## Schema v4 additions

| Column | CSV value |
|---|---|
| `collector_version` | Package version string |
| `os_release`, `os_version` | Distribution or OS release and version strings |
| `native_cpu_architecture`, `cpu_manufacturer` | OS-reported hardware strings |
| `physical_core_count` | Positive integer count |
| `cpu_utilization_percent` | System-wide pre-run busy percentage, 0 to 100 |
| `cpu_temperature_celsius`, `cpu_temperature_source` | Finite degrees Celsius and the sensor family |
| `battery_percent` | Battery charge percentage, 0 to 100 |
| `battery_status` | Reported charging state or `no_battery` when the OS reports it |
| `plugged_in` | `true`, `false`, or blank |
| `hardware_unavailable_reasons` | JSON object mapping field names to reasons |

Optional fields are blank when unavailable, with `unknown` retained for the existing power source and mode columns. A true zero percentage remains a valid observation.

## Validating and combining participant exports

Run the validator on original UTF-8 session files before importing them. Use `--require-complete` for a campaign that accepts complete v3 or v4 sessions only.

```text
python -m wattoptima_collector --validate-csv sample-mac.csv sample-windows.csv
python -m wattoptima_collector --validate-csv sample-linux.csv --require-complete
```

- Keep `schema_version` and the raw CSVs. For a combined table, align columns by name and leave columns absent in older schemas as missing. v2 contains the generated baseline columns. v3 adds the fixed-file comparison and energy columns. v4 appends collector version and more measured hardware fields.
- Reserve successful rows for timing labels. Group train and test splits by `device_id` for unseen-device evaluation. Deduplicate runs by `run_id` and keep each participant session intact.
- Use values known before a run as prediction features. Runtime, recorded process CPU time, ZIP output size, and energy batch results are measured outcomes. Treat device and session IDs as grouping keys.
- Keep power mode and power source steady and avoid heavy background work. Track collector version, Python version and zlib version when comparing results. Identical input hashes identify the same workload, while output bytes can vary with the compression library.
- Collect a small physical pilot across the target OS and architecture groups before inviting 40 laptops. Confirm each participant can locate the CSV, and use the validator on a representative export from each group.
