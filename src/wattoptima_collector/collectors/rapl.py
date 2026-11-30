"""Read Linux RAPL CPU package counters from the powercap sysfs ABI."""

import re
from collections.abc import Callable
from pathlib import Path

POWERCAP = Path("/sys/class/powercap")
SOURCE = "linux_powercap_rapl"
SCOPE = "cpu_package"
BACKENDS = ("intel-rapl", "amd-rapl", "intel-rapl-mmio")


def package_zones(root: Path, backend: str) -> tuple[Path, ...]:
    pattern = re.compile(rf"{re.escape(backend)}:\d+")
    candidates = root.glob(f"{backend}:*")
    nested = (root / backend).glob(f"{backend}:*")
    zones = {path.resolve() for path in (*candidates, *nested) if pattern.fullmatch(path.name)}
    return tuple(
        path for path in sorted(zones)
        if re.fullmatch(r"package-\d+", (path / "name").read_text(encoding="ascii").strip())
    )


def package_counter(zones: tuple[Path, ...]) -> Callable[[], tuple[int, ...]]:
    counters = [
        (zone / "energy_uj", int((zone / "max_energy_range_uj").read_text(encoding="ascii")))
        for zone in zones
    ]
    if any(maximum <= 0 for _, maximum in counters):
        raise ValueError("Invalid RAPL counter range")

    def read() -> tuple[int, ...]:
        readings = []
        for counter, maximum in counters:
            microjoules = int(counter.read_text(encoding="ascii"))
            if not 0 <= microjoules <= maximum:
                raise ValueError("RAPL counter reading outside its reported range")
            readings.append(microjoules * 1000)
        return tuple(readings)

    return read


def detect(root: Path = POWERCAP) -> tuple[Callable[[], tuple[int, ...]] | None, str]:
    try:
        tuple(root.iterdir())
    except FileNotFoundError:
        return None, "linux_rapl_package_not_reported"
    except PermissionError:
        return None, "counter_permission_denied"
    except OSError:
        return None, "counter_unreadable"

    reason = "linux_rapl_package_not_reported"
    for backend in BACKENDS:
        try:
            zones = package_zones(root, backend)
            if not zones:
                continue
            read = package_counter(zones)
            read()
        except PermissionError:
            reason = "counter_permission_denied"
        except (OSError, RuntimeError, ValueError):
            if reason != "counter_permission_denied":
                reason = "counter_unreadable"
        else:
            return read, "batch_not_completed"
    return None, reason
