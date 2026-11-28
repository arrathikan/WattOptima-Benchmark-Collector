"""Versioned sample generation and a timed, verified ZIP workload."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import perf_counter, process_time
from zipfile import ZIP64_LIMIT, ZIP_DEFLATED, BadZipFile, ZipFile

SAMPLE_VERSION = "mixed-shake256-v1"
SEED = 20260413
BENCHMARK_VERSION = "zip-deflate-v1"
COMPRESSION_METHOD = "ZIP_DEFLATED"
COMPRESSION_LEVEL = 6
DEFAULT_INPUT_BYTES = 25_000_000

RECIPE_BLOCK_BYTES = 65_536
REPEAT_BYTES = 49_152
RECORD = b"wattoptima|generated|sensor=42|value=0032\n"
REPEATED_DATA = (RECORD * (REPEAT_BYTES // len(RECORD) + 1))[:REPEAT_BYTES]
IO_CHUNK_BYTES = 262_144
MEMBER_NAME = "sample.bin"


class BenchmarkCancelled(Exception):
    """A cancellation request interrupted the attempt."""


@dataclass(frozen=True)
class ZipMeasurement:
    runtime_seconds: float
    output_bytes: int
    process_cpu_seconds: float


def check_cancelled(cancel: Event) -> None:
    if cancel.is_set():
        raise BenchmarkCancelled


def generate_sample(path: Path, input_bytes: int, cancel: Event) -> None:
    """Write fixed blocks of repeated ASCII followed by deterministic noise.

    Each block uses SHAKE-256 of the seed and zero-based block number (both
    unsigned 64-bit big-endian integers). Truncate the last block to size.
    """
    seed_bytes = SEED.to_bytes(8, "big")
    with path.open("wb") as sample:
        for block_number, offset in enumerate(range(0, input_bytes, RECIPE_BLOCK_BYTES)):
            check_cancelled(cancel)
            size = min(input_bytes - offset, RECIPE_BLOCK_BYTES)
            sample.write(REPEATED_DATA[:size])
            if size > REPEAT_BYTES:
                digest = hashlib.shake_256(seed_bytes + block_number.to_bytes(8, "big"))
                sample.write(digest.digest(size - REPEAT_BYTES))


def verify_archive(source: Path, archive: Path, cancel: Event) -> None:
    """Read to EOF to verify ZIP integrity and compare every input byte."""
    with source.open("rb") as sample, ZipFile(archive) as compressed:
        if compressed.namelist() != [MEMBER_NAME]:
            raise BadZipFile("Unexpected archive members")
        if compressed.getinfo(MEMBER_NAME).compress_type != ZIP_DEFLATED:
            raise BadZipFile("Unexpected archive compression method")
        with compressed.open(MEMBER_NAME) as member:
            while True:
                check_cancelled(cancel)
                chunk = sample.read(IO_CHUNK_BYTES)
                if member.read(IO_CHUNK_BYTES) != chunk:
                    raise BadZipFile("Archive contents differ from the generated sample")
                if not chunk:
                    return


def benchmark(directory: Path, input_bytes: int, cancel: Event) -> ZipMeasurement:
    source = directory / MEMBER_NAME
    archive = directory / "sample.zip"
    generate_sample(source, input_bytes, cancel)

    with source.open("rb") as sample:
        check_cancelled(cancel)
        cpu_started = process_time()
        started = perf_counter()
        with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=COMPRESSION_LEVEL) as compressed:
            with compressed.open(MEMBER_NAME, "w", force_zip64=input_bytes >= ZIP64_LIMIT) as member:
                while chunk := sample.read(IO_CHUNK_BYTES):
                    check_cancelled(cancel)
                    member.write(chunk)
        runtime_seconds = perf_counter() - started
        process_cpu_seconds = process_time() - cpu_started

    verify_archive(source, archive, cancel)
    output_bytes = archive.stat().st_size
    check_cancelled(cancel)
    return ZipMeasurement(runtime_seconds, output_bytes, process_cpu_seconds)
