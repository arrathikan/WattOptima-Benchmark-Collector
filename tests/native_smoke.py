"""Exercise the installed CLI with the real 36-workload plan on a native runner."""

import csv
import platform
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from wattoptima_collector.collectors.system import canonical_architecture
from wattoptima_collector.exporters.validation import validate_exports

# Digests from the existing v0.2.0 workload, using the unchanged seed and generator.
EXPECTED_BASELINE_HASHES = {
    "25000000": "68ed3fc9202c8cf19d16eef5fc94a29c28654ce3ea8320dee58a03283ba6fffc",
    "100000000": "dd5eebcddd5ab83dec466695c2a346fe363b60cfe647b961b7423bc1d518f61f",
    "250000000": "383579bd0c974e1d0801feed75d71edd5ba588bd0d83f6153d5986c66be5d617",
}


def main():
    expected_architecture = sys.argv[1]
    architecture = canonical_architecture(platform.machine())
    if architecture != expected_architecture:
        raise ValueError(f"Expected {expected_architecture}, Python reported {architecture}")
    with TemporaryDirectory(prefix="WattOptima native smoke ") as temporary:
        results = Path(temporary) / "participant results"
        subprocess.run(
            [sys.executable, "-m", "wattoptima_collector", "--full-session", "--output-dir", str(results)],
            check=True, timeout=240,
        )
        path, = results.glob("wattoptima-*.csv")
        if validate_exports([path], require_complete=True).rows != 36:
            raise ValueError("The exported CSV must have 36 rows")
        with path.open(encoding="utf-8", newline="") as output:
            rows = list(csv.DictReader(output))
        for row in rows[:9]:
            if row["input_sha256"] != EXPECTED_BASELINE_HASHES[row["input_bytes"]]:
                raise ValueError("The generated input differs from the v0.2.0 benchmark")
        first = rows[0]
        if first["os"] != {"Darwin": "macOS"}.get(platform.system(), platform.system()):
            raise ValueError("The CSV has an incorrect operating system")
        if first["native_cpu_architecture"] != expected_architecture:
            raise ValueError(f"The CSV reported native architecture {first['native_cpu_architecture']!r}")
        if not first["logical_core_count"] or not first["total_ram_bytes"] or not first["os_version"]:
            raise ValueError("Required OS version, logical cores, or total RAM are missing")
        print(
            f"Validated 36 rows on {first['os']} {architecture}; "
            f"energy statuses: {sorted({row['energy_status'] for row in rows})}"
        )


if __name__ == "__main__":
    main()
