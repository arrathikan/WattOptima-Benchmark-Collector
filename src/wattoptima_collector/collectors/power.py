"""Read available power metadata without changing the system configuration."""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import psutil


@dataclass(frozen=True)
class PowerProfile:
    source: str = "unknown"
    mode: str = "unknown"


def command_output(*command: str) -> str:
    try:
        return subprocess.check_output(
            command, text=True, stderr=subprocess.DEVNULL, timeout=2,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def apple_power_profile(fallback: str) -> PowerProfile:
    report = command_output("/usr/bin/pmset", "-g", "batt")
    sources = {"AC Power": "ac", "Battery Power": "battery"}
    current = re.search(r"^Now drawing from '([^']+)'", report, re.MULTILINE)
    source = sources.get(current[1], fallback) if current else fallback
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
        return PowerProfile(source, {"0": "automatic", "1": "low_power", "2": "high_power"}.get(
            mode[1], "unknown",
        ))
    low_power = re.search(r"^\s*lowpowermode\s+([01])\s*$", settings, re.MULTILINE)
    return PowerProfile(source, (
        {"0": "low_power_off", "1": "low_power"}.get(low_power[1], "unknown")
        if low_power else "unknown"
    ))


def read_power_profile() -> PowerProfile:
    try:
        battery = psutil.sensors_battery()
    except (AttributeError, OSError, RuntimeError, NotImplementedError):
        battery = None
    source = "unknown"
    if battery is not None and battery.power_plugged is not None:
        source = "ac" if battery.power_plugged else "battery"

    if sys.platform == "darwin":
        return apple_power_profile(source)
    if sys.platform == "win32":
        powercfg = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "powercfg.exe"
        output = command_output(str(powercfg), "/GETACTIVESCHEME").lower()
        plans = {
            "381b4222-f694-41f0-9685-ff5bb260df2e": "plan_balanced",
            "a1841308-3541-4fab-bc81-f71556f20b4a": "plan_power_saver",
            "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "plan_high_performance",
        }
        return PowerProfile(source, next((mode for guid, mode in plans.items() if guid in output), "unknown"))
    if sys.platform == "linux":
        try:
            profile = Path("/sys/firmware/acpi/platform_profile").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            profile = ""
        if profile in {"low-power", "cool", "quiet", "balanced", "balanced-performance", "performance"}:
            return PowerProfile(source, profile)
    return PowerProfile(source)
