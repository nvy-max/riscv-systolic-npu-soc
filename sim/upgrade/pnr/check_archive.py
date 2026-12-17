"""Compare a completed 4x4 run with the original, independently archived results."""
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
REF = HERE / "reference"
# Digest of the accepted SPEF after omitting its single *DATE header.
# The unmodified, date-specific digest remains in reference/outputs.sha256.
SPEF_NO_DATE = "f71aa17d2beb85a7ef01ea5911e468f55689bf5c34a119d14cfc4a35a7d006c8"


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as f:
        if path.suffix == ".spef":
            result.update(f.readline())  # *SPEF
            result.update(f.readline())  # *DESIGN
            if not re.fullmatch(rb'\*DATE "[^"\r\n]+"\r?\n', f.readline()):
                raise SystemExit("Unexpected SPEF date header")
        for chunk in iter(lambda: f.read(1 << 20), b""):
            result.update(chunk)
    return result.hexdigest()


def check(run):
    expected = json.loads((REF / "summary.json").read_text())
    actual = json.loads((run / "summary.json").read_text())
    # Process RSS depends on the runtime environment.
    for data in (actual, expected):
        data.pop("peak_kib")
    if actual != expected:
        keys = [k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k)]
        raise SystemExit(f"Post-route summary mismatch in {sorted(keys)}")
    if (run / "route.drc").stat().st_size:
        raise SystemExit("Nonempty final route.drc")
    hashes = {name: value for value, name in
              (line.split() for line in (REF / "outputs.sha256").read_text().splitlines())}
    hashes["npu_top.spef"] = SPEF_NO_DATE
    for name in ("npu_top.gds", "npu_top.def", "routed.v", "npu_top.spef"):
        if digest(run / name) != hashes[name]:
            raise SystemExit(f"Post-route checksum mismatch in {name}")
    print("PNR_ARCHIVE_PASS summary=match drc=0 gds=match def=match netlist=match spef=match_except_date")


if __name__ == "__main__":
    selected = (HERE / "build/selected").read_text().strip()
    if selected not in {"43", "38", "35"}:
        raise SystemExit("Unexpected implementation selection")
    check(HERE / "build" / selected)
