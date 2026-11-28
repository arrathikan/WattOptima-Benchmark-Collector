"""Manifest of the fixed, synthetic inputs shipped with the collector."""

from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from shutil import copyfileobj


FILE_SAMPLE_VERSION = "bundled-inputs-v1"
FILE_BENCHMARK_VERSION = "zip-file-deflate-v1"
FILE_LEVELS = (1, 6, 9)


@dataclass(frozen=True)
class BundledInput:
    input_id: str
    input_type: str
    label: str
    input_bytes: int
    sha256: str

    def copy_to(self, path: Path) -> None:
        resource = files("wattoptima_collector").joinpath("fixtures", f"example.{self.input_type}")
        with resource.open("rb") as source, path.open("wb") as snapshot:
            copyfileobj(source, snapshot)
        if path.stat().st_size != self.input_bytes:
            raise ValueError("Bundled input size differs from its manifest")


BUNDLED_INPUTS = (
    BundledInput(
        "wattoptima-txt-v1", "txt", "TXT sample", 480_000,
        "112a2045b3b8805cc009ac2b73338dac09a665be04ffa46f25321dfa203c75fa",
    ),
    BundledInput(
        "wattoptima-csv-v1", "csv", "CSV sample", 313_352,
        "2f7d54646b3a54d6fba3f6cae93392323039ef2da97eb60831c8a64398d8da5b",
    ),
    BundledInput(
        "wattoptima-jpeg-v1", "jpg", "JPEG sample", 144_638,
        "99ecbf3825e167473d3115ee0b405a587ad7a463ce55e2c2f503079095737399",
    ),
)
