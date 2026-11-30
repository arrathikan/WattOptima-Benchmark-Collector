"""Select a local energy counter and measure ZIP batches in its declared scope."""

import ctypes
import hashlib
import os
import platform
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import perf_counter
from uuid import uuid4

from wattoptima_collector.benchmarks.zip_compression import (
    check_cancelled,
    compress_archive,
    verify_archive,
)
from wattoptima_collector.collectors import rapl
from wattoptima_collector.schemas.attempt import Energy


ENERGY_SOURCE = "macos_proc_pid_rusage_v6"
ENERGY_SCOPE = "collector_process_cpu"
MIN_BATCH_SECONDS = 1.0
RUSAGE_INFO_V6 = 6


class RusageInfoV6(ctypes.Structure):
    # Darwin's public sys/resource.h places ri_energy_nj after the UUID and
    # 40 uint64 fields. Reserve space for the rest of the fixed v6 ABI.
    _fields_ = [
        ("uuid", ctypes.c_uint8 * 16),
        ("prefix", ctypes.c_uint64 * 40),
        ("energy_nj", ctypes.c_uint64),
        ("suffix", ctypes.c_uint64 * 85),
    ]


class EnergyUnavailable(Exception):
    """A batch did not yield a usable CPU energy delta."""


def macos_counter() -> Callable[[], int]:
    library = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    read_usage = library.proc_pid_rusage
    read_usage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    read_usage.restype = ctypes.c_int

    def read() -> int:
        usage = RusageInfoV6()
        if read_usage(os.getpid(), RUSAGE_INFO_V6, ctypes.byref(usage)) != 0:
            raise OSError(ctypes.get_errno(), "Could not read the process CPU energy counter")
        return usage.energy_nj

    return read


@dataclass(frozen=True)
class EnergySupport:
    read_nj: Callable[[], int | tuple[int, ...]] | None
    reason: str
    source: str | None = None
    scope: str | None = None

    def unavailable(self, reason: str | None = None) -> Energy:
        return Energy(
            energy_reason=reason or self.reason,
            measurement_source=self.source,
            measurement_scope=self.scope,
        )


def detect_energy_support() -> EnergySupport:
    if sys.platform == "linux":
        read_rapl, reason = rapl.detect()
        return EnergySupport(read_rapl, reason, rapl.SOURCE, rapl.SCOPE)
    if sys.platform == "win32":
        return EnergySupport(None, "windows_no_portable_energy_counter")
    if sys.platform != "darwin":
        return EnergySupport(None, "platform_unsupported")
    if platform.machine() != "arm64":
        return EnergySupport(None, "macos_requires_native_apple_silicon")
    try:
        read = macos_counter()
        before = read()
        # CPU energy is posted on context switches. Join the probe thread so
        # its final accounting has completed before reading the counter again.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(hashlib.pbkdf2_hmac, "sha256", b"wattoptima", b"counter", 100_000).result()
        after = read()
    except AttributeError:
        return EnergySupport(None, "counter_unsupported", ENERGY_SOURCE, ENERGY_SCOPE)
    except PermissionError:
        return EnergySupport(None, "counter_permission_denied", ENERGY_SOURCE, ENERGY_SCOPE)
    except OSError:
        return EnergySupport(None, "counter_unreadable", ENERGY_SOURCE, ENERGY_SCOPE)
    if after <= before:
        return EnergySupport(None, "counter_did_not_advance", ENERGY_SOURCE, ENERGY_SCOPE)
    return EnergySupport(read, "batch_not_completed", ENERGY_SOURCE, ENERGY_SCOPE)


def measure_batch(
    support: EnergySupport,
    source: Path,
    archive: Path,
    input_bytes: int,
    level: int,
    cancel: Event,
) -> Energy:
    read_nj = support.read_nj
    if read_nj is None:
        raise EnergyUnavailable(support.reason)

    def read_domains() -> tuple[int, ...]:
        try:
            values = read_nj()
        except PermissionError as exc:
            raise EnergyUnavailable("counter_permission_denied") from exc
        except (OSError, ValueError) as exc:
            raise EnergyUnavailable("counter_unreadable") from exc
        domains = (values,) if isinstance(values, int) else values
        if not domains or any(value < 0 for value in domains):
            raise EnergyUnavailable("counter_unreadable")
        return domains

    def compress_repeatedly() -> int:
        deadline = perf_counter() + MIN_BATCH_SECONDS
        operations = 0
        while operations < 2 or perf_counter() < deadline:
            check_cancelled(cancel)
            compress_archive(source, archive, input_bytes, level, cancel)
            operations += 1
        return operations

    initial = read_domains()
    started = perf_counter()
    with ThreadPoolExecutor(max_workers=1) as pool:
        operations = pool.submit(compress_repeatedly).result()
    seconds = perf_counter() - started
    final = read_domains()
    if len(initial) != len(final):
        raise EnergyUnavailable("counter_domains_changed")
    deltas = [after - before for before, after in zip(initial, final, strict=True)]
    # A decrease could be a wrap or an external reset. Discard the batch.
    if any(delta < 0 for delta in deltas):
        raise EnergyUnavailable("counter_reset_or_wrap")
    delta_nj = sum(deltas)
    if delta_nj <= 0:
        raise EnergyUnavailable("counter_did_not_advance")

    verify_archive(source, archive, cancel)
    check_cancelled(cancel)
    joules = delta_nj / 1_000_000_000
    return Energy(
        energy_joules=joules / operations,
        energy_status="batch_estimate",
        energy_reason=None,
        measurement_source=support.source,
        measurement_scope=support.scope,
        energy_batch_id=uuid4(),
        energy_batch_seconds=seconds,
        energy_batch_operations=operations,
        energy_batch_joules=joules,
    )
