"""Read available power metadata without changing the system configuration."""

import ctypes
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field, replace
from math import isfinite
from pathlib import Path

import psutil


@dataclass(frozen=True)
class PowerProfile:
    source: str = "unknown"
    mode: str = "unknown"
    battery_percent: float | None = None
    battery_status: str | None = None
    plugged_in: bool | None = None
    unavailable: dict[str, str] = field(default_factory=dict)

    @property
    def configuration(self) -> tuple[str, str]:
        return self.source, self.mode

    def missing_reasons(self) -> dict[str, str]:
        optional = {
            "power_source": None if self.source == "unknown" else self.source,
            "power_mode": None if self.mode == "unknown" else self.mode,
            "battery_percent": self.battery_percent,
            "battery_status": self.battery_status,
            "plugged_in": self.plugged_in,
        }
        return {name: self.unavailable.get(name, "not_reported")
                for name, value in optional.items() if value is None}


def command_output(*command: str) -> str:
    try:
        return subprocess.check_output(
            command, text=True, stderr=subprocess.DEVNULL, timeout=2,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


BATTERY_STATES = {
    "charging": "charging", "discharging": "discharging",
    "charged": "full", "full": "full", "not charging": "not_charging",
    "finishing charge": "charging", "ac attached": "not_charging",
}


def apple_power_profile(base: PowerProfile) -> PowerProfile:
    report = command_output("/usr/bin/pmset", "-g", "batt")
    sources = {"AC Power": "ac", "Battery Power": "battery"}
    current = re.search(r"^Now drawing from '([^']+)'", report, re.MULTILINE)
    source = sources.get(current[1], base.source) if current else base.source
    status = re.search(r"\d+%;\s*([^;]+);", report)
    percent = re.search(r"(\d+)%;", report)
    base = replace(
        base, source=source,
        plugged_in=(source == "ac") if source != "unknown" else base.plugged_in,
        battery_status=BATTERY_STATES.get(status[1].strip().lower()) if status else None,
        battery_percent=(float(percent[1]) if percent and int(percent[1]) <= 100
                         else base.battery_percent),
    )
    settings = command_output("/usr/bin/pmset", "-g", "live")
    if not re.search(r"^\s*(?:powermode|lowpowermode)\s+\d+", settings, re.MULTILINE):
        profile = {"ac": "AC Power", "battery": "Battery Power"}.get(source)
        if profile:
            settings = command_output("/usr/bin/pmset", "-g", "custom")
            section = re.search(
                rf"^{profile}:\s*\n((?:[ \t]+[^\n]*\n?)*)", settings, re.MULTILINE,
            )
            settings = section[1] if section else ""
    mode = re.search(r"^\s*powermode\s+(\d+)\s*$", settings, re.MULTILINE)
    if mode:
        return replace(base, mode={"0": "automatic", "1": "low_power", "2": "high_power"}.get(
            mode[1], "unknown",
        ))
    low_power = re.search(r"^\s*lowpowermode\s+([01])\s*$", settings, re.MULTILINE)
    return replace(base, mode=(
        {"0": "low_power_off", "1": "low_power"}.get(low_power[1], "unknown")
        if low_power else "unknown"
    ))


class WindowsPowerStatus(ctypes.Structure):
    _fields_ = [
        ("ac", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
        ("percent", ctypes.c_ubyte), ("battery_saver", ctypes.c_ubyte),
        ("lifetime", ctypes.c_uint32), ("full_lifetime", ctypes.c_uint32),
    ]


def windows_power_status() -> WindowsPowerStatus:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    read = kernel.GetSystemPowerStatus
    read.argtypes = [ctypes.POINTER(WindowsPowerStatus)]
    read.restype = ctypes.c_int
    status = WindowsPowerStatus()
    if not read(ctypes.byref(status)):
        raise OSError(ctypes.get_last_error(), "Windows power status query failed")
    return status


def windows_battery_profile(base: PowerProfile, status: WindowsPowerStatus) -> PowerProfile:
    source = {0: "battery", 1: "ac"}.get(status.ac, base.source)
    plugged_in = (source == "ac") if source != "unknown" else base.plugged_in
    if status.flags != 255 and status.flags & 128:
        return replace(base, source=source, plugged_in=plugged_in, battery_percent=None,
                       battery_status="no_battery", unavailable={"battery_percent": "no_battery"})
    battery_status = None
    if status.flags != 255:
        if status.flags & 8:
            battery_status = "charging"
        elif source == "battery":
            battery_status = "discharging"
        elif source == "ac" and status.percent == 100:
            battery_status = "full"
        elif source == "ac":
            battery_status = "not_charging"
    return replace(
        base, source=source, plugged_in=plugged_in, battery_status=battery_status,
        battery_percent=float(status.percent) if status.percent <= 100 else base.battery_percent,
    )


def linux_battery_status(root: Path = Path("/sys/class/power_supply")) -> str | None:
    states = set()
    unreadable = 0
    for supply in sorted(root.glob("*")):
        try:
            if (supply / "type").read_text(encoding="ascii").strip() != "Battery":
                continue
            value = (supply / "status").read_text(encoding="ascii").strip().lower()
        except (OSError, UnicodeError):
            unreadable += 1
            continue
        states.add(BATTERY_STATES.get(value))
    if len(states) == 1 and not unreadable:
        return states.pop()
    if "charging" in states:
        return "charging"
    if "discharging" in states:
        return "discharging"
    return None


def read_power_profile() -> PowerProfile:
    try:
        battery = psutil.sensors_battery()
    except (AttributeError, OSError, RuntimeError, ValueError, psutil.Error) as exc:
        reason = "permission_denied" if isinstance(exc, (PermissionError, psutil.AccessDenied)) else "read_failed"
        base = PowerProfile(unavailable=dict.fromkeys(("battery_percent", "plugged_in", "power_source"), reason))
    else:
        base = PowerProfile()
        if battery is not None:
            percent = battery.percent
            source = {True: "ac", False: "battery"}.get(battery.power_plugged, "unknown")
            base = PowerProfile(
                source=source, plugged_in=battery.power_plugged,
                battery_percent=float(percent) if percent is not None and isfinite(percent)
                and 0 <= percent <= 100 else None,
            )

    if sys.platform == "darwin":
        return apple_power_profile(base)
    if sys.platform == "win32":
        try:
            base = windows_battery_profile(base, windows_power_status())
        except (AttributeError, OSError):
            pass
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        output = command_output(str(system_root / "System32" / "powercfg.exe"), "/GETACTIVESCHEME").lower()
        plans = {
            "381b4222-f694-41f0-9685-ff5bb260df2e": "plan_balanced",
            "a1841308-3541-4fab-bc81-f71556f20b4a": "plan_power_saver",
            "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "plan_high_performance",
        }
        mode = next((mode for guid, mode in plans.items() if guid in output), "unknown")
        return replace(base, mode=mode)
    if sys.platform == "linux":
        try:
            profile = Path("/sys/firmware/acpi/platform_profile").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            profile = ""
        modes = {"low-power", "cool", "quiet", "balanced", "balanced-performance", "performance"}
        return replace(base, mode=profile if profile in modes else "unknown",
                       battery_status=linux_battery_status())
    return base
