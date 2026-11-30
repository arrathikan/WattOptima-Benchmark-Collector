"""Collect OS and hardware attributes through the available local interfaces."""

import ctypes
import os
import platform
import zlib
from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path
from uuid import UUID

import psutil

from wattoptima_collector.collectors.power import command_output
from wattoptima_collector.schemas.attempt import SystemProfile

CPU_SAMPLE_SECONDS = 0.1
CPUINFO = Path("/proc/cpuinfo")
VENDORS = {"GenuineIntel": "Intel", "AuthenticAMD": "AMD", "HygonGenuine": "Hygon"}
ARM_IMPLEMENTERS = {
    "0x41": "Arm", "0x42": "Broadcom", "0x43": "Cavium", "0x46": "Fujitsu",
    "0x48": "HiSilicon", "0x4e": "NVIDIA", "0x50": "Ampere", "0x51": "Qualcomm",
    "0x53": "Samsung", "0x61": "Apple", "0x69": "Intel",
}
READ_ERRORS = (AttributeError, OSError, RuntimeError, ValueError, psutil.Error)


def safe_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = " ".join(value.split())
    if not text or text[0] in "=+-@":
        return None
    return text


def canonical_architecture(value: str | None) -> str | None:
    name = safe_text(value)
    if name is None:
        return None
    normalized = name.lower()
    return {
        "amd64": "x86_64", "x64": "x86_64", "aarch64": "arm64",
        "i386": "x86", "i486": "x86", "i586": "x86", "i686": "x86",
    }.get(normalized, normalized)


def detected_os() -> str:
    system = platform.system()
    return "macOS" if system == "Darwin" else system or "unknown"


def os_details(system: str) -> tuple[str | None, str | None]:
    if system == "macOS":
        return "macOS", safe_text(platform.mac_ver()[0])
    if system == "Windows":
        release, version, _, _ = platform.win32_ver()
        return safe_text(release), safe_text(version)
    if system == "Linux":
        try:
            info = platform.freedesktop_os_release()
        except OSError:
            return None, None
        return safe_text(info.get("ID")), safe_text(info.get("VERSION_ID"))
    return None, None


def windows_native_architecture() -> str | None:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_process = kernel.GetCurrentProcess
    get_process.restype = ctypes.c_void_p
    identify = kernel.IsWow64Process2
    identify.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_ushort), ctypes.POINTER(ctypes.c_ushort),
    ]
    identify.restype = ctypes.c_int
    process_machine, native_machine = ctypes.c_ushort(), ctypes.c_ushort()
    if not identify(get_process(), ctypes.byref(process_machine), ctypes.byref(native_machine)):
        raise OSError(ctypes.get_last_error(), "Windows architecture query failed")
    return {0x014C: "x86", 0x8664: "x86_64", 0xAA64: "arm64"}.get(native_machine.value)


def native_architecture(system: str, reported: str | None) -> str | None:
    if system == "macOS":
        arm64 = command_output("/usr/sbin/sysctl", "-n", "hw.optional.arm64").strip()
        if arm64 == "1" or canonical_architecture(reported) == "arm64":
            return "arm64"
        if arm64 == "0":
            return canonical_architecture(reported)
        vendor = command_output("/usr/sbin/sysctl", "-n", "machdep.cpu.vendor").strip()
        return "x86_64" if vendor == "GenuineIntel" else None
    if system == "Windows":
        return windows_native_architecture()
    if system == "Linux":
        return canonical_architecture(os.uname().machine)
    return None


def linux_cpu_identity(path: Path = CPUINFO) -> tuple[str | None, str | None]:
    keys = {"model name", "Processor", "vendor_id", "CPU implementer"}
    values = {}
    with path.open(encoding="utf-8", errors="replace") as cpuinfo:
        for line in cpuinfo:
            key, _, value = line.partition(":")
            if key.strip() in keys and value.strip():
                values.setdefault(key.strip(), value.strip())
    vendor = values.get("vendor_id")
    implementer = values.get("CPU implementer", "").lower()
    return safe_text(values.get("model name") or values.get("Processor")), (
        VENDORS.get(vendor, safe_text(vendor)) if vendor else ARM_IMPLEMENTERS.get(implementer)
    )


def cpu_identity(system: str, native: str | None) -> tuple[str | None, str | None]:
    if system == "macOS":
        model = safe_text(command_output("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"))
        vendor = safe_text(command_output("/usr/sbin/sysctl", "-n", "machdep.cpu.vendor"))
        return model, "Apple" if native == "arm64" else VENDORS.get(vendor, vendor)
    if system == "Windows":
        import winreg

        key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
            labels = []
            for field_name in ("ProcessorNameString", "VendorIdentifier"):
                try:
                    value, kind = winreg.QueryValueEx(key, field_name)
                except FileNotFoundError:
                    labels.append(None)
                else:
                    labels.append(safe_text(value) if kind == winreg.REG_SZ else None)
        return labels[0], VENDORS.get(labels[1], labels[1])
    if system == "Linux":
        return linux_cpu_identity()
    return None, None


def failure_reason(exc: Exception) -> str:
    if isinstance(exc, (PermissionError, psutil.AccessDenied)):
        return "permission_denied"
    return "read_failed"


def collect_system_profile(device_id: UUID) -> SystemProfile:
    system = detected_os()
    missing: dict[str, str] = {}

    def read(name, getter):
        try:
            value = getter()
        except READ_ERRORS as exc:
            missing[name] = failure_reason(exc)
            return None
        if value is None:
            missing[name] = "not_reported"
        return value

    reported = read("cpu_architecture", lambda: safe_text(platform.machine()))
    native = read("native_cpu_architecture", lambda: native_architecture(system, reported))
    try:
        model, manufacturer = cpu_identity(system, native)
    except READ_ERRORS as exc:
        model = manufacturer = None
        missing.update(dict.fromkeys(("cpu_model", "cpu_manufacturer"), failure_reason(exc)))

    try:
        release, version = os_details(system)
    except READ_ERRORS as exc:
        release = version = None
        missing.update(dict.fromkeys(("os_release", "os_version"), failure_reason(exc)))

    for name, value in (
        ("cpu_model", model), ("cpu_manufacturer", manufacturer),
        ("os_release", release), ("os_version", version),
    ):
        if value is None:
            missing.setdefault(name, "not_reported")

    def positive(value: int | None) -> int | None:
        return value if value is not None and value > 0 else None

    return SystemProfile(
        device_id=device_id,
        os=system,
        cpu_architecture=reported,
        cpu_model=model,
        logical_core_count=read("logical_core_count", lambda: positive(os.cpu_count())),
        total_ram_bytes=read("total_ram_bytes", lambda: positive(psutil.virtual_memory().total)),
        python_version=platform.python_version(),
        zlib_runtime_version=zlib.ZLIB_RUNTIME_VERSION,
        os_release=release,
        os_version=version,
        native_cpu_architecture=native,
        cpu_manufacturer=manufacturer,
        physical_core_count=read("physical_core_count", lambda: positive(psutil.cpu_count(logical=False))),
        hardware_unavailable=missing,
    )


@dataclass(frozen=True)
class RunTelemetry:
    cpu_utilization_percent: float | None = None
    cpu_temperature_celsius: float | None = None
    cpu_temperature_source: str | None = None
    unavailable: dict[str, str] = field(default_factory=dict)


def cpu_temperature(sensors) -> tuple[float | None, str | None]:
    values = []
    for group, readings in sensors.items():
        for sensor in readings:
            label = (sensor.label or "").lower()
            if (
                (group == "coretemp" and label.startswith("package id"))
                or (group in {"k10temp", "zenpower"} and label == "tdie")
                or group in {"cpu_thermal", "cpu-thermal"}
            ):
                value = sensor.current
                if value is not None and isfinite(value):
                    values.append((float(value), f"psutil:{group}"))
    return max(values) if values else (None, None)


def read_run_telemetry(system: str) -> RunTelemetry:
    missing = {}
    try:
        utilization = psutil.cpu_percent(interval=CPU_SAMPLE_SECONDS)
    except READ_ERRORS as exc:
        utilization = None
        missing["cpu_utilization_percent"] = failure_reason(exc)
    if utilization is None or not isfinite(utilization) or not 0 <= utilization <= 100:
        utilization = None
        missing.setdefault("cpu_utilization_percent", "invalid_or_missing_reading")

    temperature = source = None
    if system == "Linux" and hasattr(psutil, "sensors_temperatures"):
        try:
            temperature, source = cpu_temperature(psutil.sensors_temperatures())
        except READ_ERRORS as exc:
            missing["cpu_temperature_celsius"] = failure_reason(exc)
    else:
        missing["cpu_temperature_celsius"] = "unsupported_platform"
    if temperature is None:
        missing.setdefault("cpu_temperature_celsius", "cpu_sensor_not_reported")
        missing["cpu_temperature_source"] = missing["cpu_temperature_celsius"]
    return RunTelemetry(utilization, temperature, source, missing)
