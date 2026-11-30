import csv
import json
from types import SimpleNamespace
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import psutil

from wattoptima_collector.collectors import energy, power, rapl, system
from wattoptima_collector.core.runner import Workload, run_session


class HardwareCollectorTests(TestCase):
    def test_os_dispatch_and_version_sources(self):
        for kernel, expected in (("Darwin", "macOS"), ("Windows", "Windows"), ("Linux", "Linux")):
            with self.subTest(kernel=kernel), patch.object(system.platform, "system", return_value=kernel):
                self.assertEqual(system.detected_os(), expected)
        with patch.object(system.platform, "mac_ver", return_value=("15.4", ("", "", ""), "arm64")):
            self.assertEqual(system.os_details("macOS"), ("macOS", "15.4"))
        with patch.object(system.platform, "win32_ver", return_value=("11", "10.0.26100", "", "")):
            self.assertEqual(system.os_details("Windows"), ("11", "10.0.26100"))
        with patch.object(system.platform, "freedesktop_os_release", return_value={"ID": "fedora", "VERSION_ID": "43"}):
            self.assertEqual(system.os_details("Linux"), ("fedora", "43"))

    def test_native_architecture_identifies_translation_and_normalizes_aliases(self):
        with patch.object(system, "command_output", return_value="1\n"):
            self.assertEqual(system.native_architecture("macOS", "x86_64"), "arm64")
        with patch.object(system, "windows_native_architecture", return_value="arm64"):
            self.assertEqual(system.native_architecture("Windows", "AMD64"), "arm64")
        with patch.object(system.os, "uname", return_value=SimpleNamespace(machine="aarch64"), create=True):
            self.assertEqual(system.native_architecture("Linux", "aarch64"), "arm64")
        self.assertEqual(system.canonical_architecture("AMD64"), "x86_64")

    def test_x86_and_arm_linux_cpu_info(self):
        with TemporaryDirectory() as temporary:
            source = Path(temporary) / "cpuinfo"
            for raw, expected in (
                ("processor : 0\nvendor_id : AuthenticAMD\nmodel name : AMD Test CPU\n", ("AMD Test CPU", "AMD")),
                ("processor : 0\nCPU implementer : 0x41\nCPU part : 0xd03\n", (None, "Arm")),
            ):
                source.write_text(raw, encoding="utf-8")
                self.assertEqual(system.linux_cpu_identity(source), expected)
        self.assertIsNone(system.safe_text(" =1+1 "))

    def test_missing_hardware_has_reasons_and_does_not_abort_export(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with (
                patch.object(system, "cpu_identity", side_effect=PermissionError),
                patch.object(system, "os_details", return_value=(None, None)),
                patch.object(system.psutil, "virtual_memory", side_effect=psutil.AccessDenied),
                patch.object(system.psutil, "cpu_count", return_value=None),
                patch.object(system.psutil, "cpu_percent", side_effect=OSError),
                patch("wattoptima_collector.core.runner.read_power_profile", return_value=power.PowerProfile()),
            ):
                result = run_session(
                    (Workload(1000),), directory, Event(), device_id_path=directory / "device.sqlite3",
                )
            with result.csv_path.open(encoding="utf-8", newline="") as handle:
                row, = csv.DictReader(handle)
            self.assertEqual(row["status"], "succeeded")
            reasons = json.loads(row["hardware_unavailable_reasons"])
            for name, reason in (
                ("cpu_model", "permission_denied"), ("total_ram_bytes", "permission_denied"),
                ("physical_core_count", "not_reported"), ("os_version", "not_reported"),
                ("cpu_utilization_percent", "read_failed"), ("battery_percent", "not_reported"),
            ):
                self.assertEqual(row[name], "")
                self.assertEqual(reasons[name], reason)

    def test_cpu_utilization_and_temperature_scope(self):
        sensor = lambda label, value: SimpleNamespace(label=label, current=value)
        temperatures = {
            "coretemp": [sensor("Package id 0", 58), sensor("Core 0", 67)],
            "k10temp": [sensor("Tctl", 85), sensor("Tdie", 61)],
            "nvme": [sensor("Composite", 65)],
        }
        with (
            patch.object(system.psutil, "cpu_percent", return_value=0.0) as utilization,
            patch.object(system.psutil, "sensors_temperatures", return_value=temperatures, create=True),
        ):
            snapshot = system.read_run_telemetry("Linux")
        utilization.assert_called_once_with(interval=0.1)
        self.assertEqual(snapshot.cpu_utilization_percent, 0.0)
        self.assertEqual((snapshot.cpu_temperature_celsius, snapshot.cpu_temperature_source),
                         (61.0, "psutil:k10temp"))

    def test_windows_power_flags_and_missing_battery(self):
        base = power.PowerProfile()
        status = power.WindowsPowerStatus(ac=1, flags=8, percent=44)
        profile = power.windows_battery_profile(base, status)
        self.assertEqual((profile.source, profile.plugged_in, profile.battery_percent, profile.battery_status),
                         ("ac", True, 44.0, "charging"))
        profile = power.windows_battery_profile(base, power.WindowsPowerStatus(ac=1, flags=128, percent=255))
        self.assertIsNone(profile.battery_percent)
        self.assertEqual(profile.battery_status, "no_battery")
        self.assertEqual(profile.missing_reasons()["battery_percent"], "no_battery")
        profile = power.windows_battery_profile(base, power.WindowsPowerStatus(ac=255, flags=255, percent=255))
        self.assertEqual(profile.source, "unknown")
        self.assertIsNone(profile.plugged_in)

    def test_apple_and_linux_battery_status(self):
        with patch.object(power, "command_output", side_effect=(
            "Now drawing from 'AC Power'\n -Battery 80%; charging; 1:00 remaining\n",
            " lowpowermode 1\n",
        )):
            profile = power.apple_power_profile(power.PowerProfile())
        self.assertEqual((profile.source, profile.mode, profile.battery_percent, profile.battery_status),
                         ("ac", "low_power", 80.0, "charging"))
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "BAT0").mkdir()
            (root / "BAT0" / "type").write_text("Battery\n", encoding="ascii")
            (root / "BAT0" / "status").write_text("Discharging\n", encoding="ascii")
            self.assertEqual(power.linux_battery_status(root), "discharging")


class EnergyAdapterTests(TestCase):
    def test_macos_apple_silicon_and_windows_fallback(self):
        with (
            patch.object(energy.sys, "platform", "darwin"),
            patch.object(energy.platform, "machine", return_value="arm64"),
            patch.object(energy, "macos_counter", return_value=iter((11, 12)).__next__),
        ):
            support = energy.detect_energy_support()
        self.assertEqual((support.source, support.scope), (energy.ENERGY_SOURCE, energy.ENERGY_SCOPE))
        self.assertIsNotNone(support.read_nj)
        with patch.object(energy.sys, "platform", "darwin"), patch.object(energy.platform, "machine", return_value="x86_64"):
            self.assertEqual(energy.detect_energy_support().reason, "macos_requires_native_apple_silicon")
        with patch.object(energy.sys, "platform", "win32"):
            fallback = energy.detect_energy_support().unavailable()
        self.assertEqual(fallback.energy_reason, "windows_no_portable_energy_counter")
        self.assertIsNone(fallback.energy_joules)

    def test_powercap_selects_package_domains_and_reads_microjoules(self):
        # Keep Linux sysfs names in memory so this test also runs on Windows.
        class FakeSysfs(PurePosixPath):
            def iterdir(self):
                return iter(zone for zone in zones if zone.parent == self)

            def glob(self, pattern):
                return (zone for zone in self.iterdir() if zone.match(pattern))

            def resolve(self):
                return self

            def read_text(self, encoding):
                return contents[self]

        root = FakeSysfs("/sys/class/powercap")
        contents = {}
        zones = []
        for name, label, value in (
            ("intel-rapl:0", "package-0", 7000),
            ("intel-rapl:1", "package-1", 19000),
            ("intel-rapl:0:0", "core", 3500),
            ("intel-rapl:2", "psys", 30000),
            ("intel-rapl-mmio:0", "package-0", 7001),
        ):
            zone = root / name
            zones.append(zone)
            contents.update({zone / "name": label, zone / "max_energy_range_uj": "200000",
                             zone / "energy_uj": str(value)})
        read, reason = rapl.detect(root)
        self.assertEqual(reason, "batch_not_completed")
        self.assertEqual(read(), (7_000_000, 19_000_000))
        with patch.object(rapl, "package_counter", side_effect=PermissionError):
            self.assertEqual(rapl.detect(root), (None, "counter_permission_denied"))

    def test_rapl_batch_math_and_wrap_rejection(self):
        with TemporaryDirectory() as temporary, patch.object(energy, "MIN_BATCH_SECONDS", 0):
            root = Path(temporary)
            source = root / "source"
            source.write_bytes(b"wattoptima" * 100)
            archive = root / "result.zip"
            readings = iter(((10, 20), (1_000_000_010, 2_000_000_020)))
            support = energy.EnergySupport(readings.__next__, "test", rapl.SOURCE, rapl.SCOPE)
            result = energy.measure_batch(support, source, archive, source.stat().st_size, 6, Event())
            self.assertEqual((result.energy_batch_joules, result.energy_joules), (3, 1.5))
            self.assertEqual(result.measurement_scope, "cpu_package")
            readings = iter(((10, 1000), (9000, 1)))
            wrapped = energy.EnergySupport(readings.__next__, "test", rapl.SOURCE, rapl.SCOPE)
            with self.assertRaisesRegex(energy.EnergyUnavailable, "counter_reset_or_wrap"):
                energy.measure_batch(wrapped, source, archive, source.stat().st_size, 6, Event())
