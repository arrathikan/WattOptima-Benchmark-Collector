"""Read the small, explicit set of system attributes used by the CSV."""

import os
import platform
import subprocess
import zlib
from pathlib import Path
from uuid import UUID

import psutil

from wattoptima_collector.schemas.attempt import SystemProfile


def cpu_model(system: str) -> str | None:
    try:
        if system == "macOS":
            model = subprocess.check_output(
                ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
            )
        elif system == "Windows":
            import winreg

            key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                model, kind = winreg.QueryValueEx(key, "ProcessorNameString")
            if kind != winreg.REG_SZ:
                return None
        elif system == "Linux":
            model = ""
            with Path("/proc/cpuinfo").open(encoding="utf-8", errors="replace") as cpuinfo:
                for line in cpuinfo:
                    key, _, value = line.partition(":")
                    if key.strip() in {"model name", "Processor"} and value.strip():
                        model = value
                        break
        else:
            return None
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None

    model = " ".join(model.split())
    # Prevent a device-supplied value from being interpreted as a spreadsheet formula.
    return model if model and model[0] not in "=+-@" else None


def collect_system_profile(device_id: UUID) -> SystemProfile:
    system = platform.system()
    if system == "Darwin":
        system = "macOS"
    try:
        total_ram = psutil.virtual_memory().total
    except (OSError, RuntimeError):
        total_ram = None
    return SystemProfile(
        device_id=device_id,
        os=system,
        cpu_architecture=platform.machine() or None,
        cpu_model=cpu_model(system),
        logical_core_count=os.cpu_count(),
        total_ram_bytes=total_ram,
        python_version=platform.python_version(),
        zlib_runtime_version=zlib.ZLIB_RUNTIME_VERSION,
    )
