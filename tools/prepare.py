"""Restore only verified, untracked build inputs from a pinned TinyRISC-V revision."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "tools/upstream.json").read_text(encoding="utf-8"))
REV = LOCK["commit"]
URL = f"https://raw.githubusercontent.com/liangkangnan/tinyriscv/{REV}/"
SOURCE = os.environ.get("TINYRISCV_SRC")
# CPU regression uses upstream RIB and SoC. The NPU builds use the lab versions.
ORIGINALS = {"rtl/core/rib.v", "rtl/soc/tinyriscv_soc_top.v"}


def read_blob(name):
    if SOURCE:
        return subprocess.check_output(["git", "-C", SOURCE, "cat-file", "blob", f"{REV}:{name}"])
    for attempt in range(3):
        try:
            with urlopen(URL + name, timeout=20) as response:
                return response.read(5_000_001)
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt)


def restore(name):
    path = (ROOT / "build/upstream" if name in ORIGINALS else ROOT) / name
    digest = LOCK["sha256"][name]
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Checksum error, refusing to overwrite {path.relative_to(ROOT)}")
        return 0
    data = read_blob(name)
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f"Unexpected upstream SHA-256 for {name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(path)
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isa", action="store_true", help="also prepare the original SoC and ISA fixtures")
    args = parser.parse_args()
    names = [p for p in LOCK["sha256"] if args.isa or (p not in ORIGINALS and not p.endswith(".bin"))]
    with ThreadPoolExecutor(max_workers=4) as workers:
        fetched = sum(workers.map(restore, names))
    print(f"UPSTREAM_OK revision={REV[:7]} checked={len(names)} fetched={fetched}")
