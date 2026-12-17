"""Audit release blobs, privacy and links. Optionally check every reachable history tree.

Git ignores cannot express a size limit. This script enforces the decimal
5 MB limit against staged or committed blob sizes before commit and push.
Ignored build products are never loaded into memory.
"""
import argparse
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
MAX_BLOB_BYTES = 5_000_000
SITE_FILES = {"docs/.nojekyll", "docs/index.html", "docs/assets/style.css",
              "docs/assets/app.js", "docs/assets/site_data.js"}
ALLOWED_IMAGES = {f"docs/figures/{n}.png" for n in
                  ("ablation_speedup", "layout_impact", "axi_backpressure",
                   "e2e_digit_accuracy_samples", "e2e_batch_speedup",
                   "npu4x4_gdsii_full", "npu4x4_gdsii_zoom", "ppa_summary")}
FILES = {"LICENSE", "NOTICE", "Makefile", ".gitignore", ".gitattributes", "pre-commit", "pre-push"}
EXTS = set(".v .sv .vlt .cpp .h .c .ld .S .py .sh .md .json .jsonl .csv .tcl .ys .constr .mk .txt .sha256".split())
PRIVATE = re.compile(
    r"(?<![a-z0-9])[a-z]:[\\/](?![/])|/(?:mnt/[a-z]|home|Users|private/var|tmp|root|Volumes)/"
    r"|(?:gh[pousr]_|github_pat_)[a-z0-9_]{20,}|-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY"
    r"|https?://[^/\s]+:[^/\s]+@|[\w.+-]+@[\w-]+(?:\.[a-z]{2,})+", re.I)
BLOCKED = re.compile(
    r"(^|/)(?:obj_dir[^/]*|build[^/]*|_build|__pycache__|tmp|temp|out|dist|target|"
    r"cmake-build-[^/]*|CMakeFiles|venv|\.venv[^/]*|\.cache|\.ssh|tests/isa|"
    r"rtl/(?:debug|utils)|sim/upgrade/pnr/tools)(/|$)", re.I)
BLOCKED_FILE = re.compile(
    r"\.(?:gds(?:ii)?|def|spef|odb|oas(?:is)?|vcd|fst|fsdb|elf|bin|o|obj|a|so|"
    r"dll|dylib|exe|lib|vvp|vpi|hex|mem|map|dump|bit|dcp|log|jou|trace|deb|whl|"
    r"tar|gz|zip|7z|xz|zst|raw|dat)(?:\..*)?$", re.I)
LINK = re.compile(r"\]\(([^)]+)\)")


def git(*args, **kw):
    return subprocess.check_output(["git", *args], cwd=ROOT, **kw)


def tree_entries(tree):
    """Parse paths NUL-safely, including spaces, without reading blob payloads."""
    entries = {}
    errors = []
    for line in git("ls-tree", "-rz", "-l", tree).split(b"\0"):
        if not line:
            continue
        fields, path = line.split(b"\t", 1)
        name = path.decode()
        mode, kind, oid, length = fields.split()
        if kind != b"blob" or mode not in (b"100644", b"100755") or int(length) > MAX_BLOB_BYTES:
            errors.append(f"{name} exceeds 5 MB or is not a regular file")
            continue
        entries[name] = (oid, int(length))
        if BLOCKED.search(name):
            errors.append(f"{name} inside a generated directory")
        if BLOCKED_FILE.search(name):
            errors.append(f"{name} forbidden build or binary artifact")
    return entries, errors


def inspect_history(quiet):
    """Check all commits reachable from local branches, tags and remote-tracking refs.

    Looking at each distinct tree checks every path of a reused blob, even if
    rev-list --objects would show it under a single representative filename.
    """
    commits = git("rev-list", "--all").splitlines()
    trees = set()
    blobs = {}
    errors = []
    for commit in commits:
        tree = git("rev-parse", commit.decode() + "^{tree}").strip().decode()
        if tree in trees:
            continue
        trees.add(tree)
        entries, problems = tree_entries(tree)
        errors.extend(f"history {commit.decode()[:12]} {p}" for p in problems)
        for oid, size in entries.values():
            blobs[oid] = size
    if errors:
        raise SystemExit("\n".join(errors))
    if not quiet:
        print(f"HISTORY_OK commits={len(commits)} trees={len(trees)} "
              f"unique_blobs={len(blobs)} blob_bytes={sum(blobs.values())}")


def inspect(ref, quiet):
    tree = git("rev-parse", "--verify", ref + "^{tree}").strip().decode() if ref else git("write-tree").strip().decode()
    entries, errors = tree_entries(tree)
    ignored = git("ls-files", "-ci", "--exclude-per-directory=.gitignore", "-z").split(b"\0") if not ref else []
    errors.extend("ignored but staged: " + p.decode() for p in ignored if p)
    data = git("cat-file", "--batch", input=b"".join(oid + b"\n" for oid, _ in entries.values()))
    cursor = 0
    for name, (_, size) in entries.items():
        pos = data.index(b"\n", cursor) + 1
        blob, cursor = data[pos:pos + size], pos + size + 1
        path = PurePosixPath(name)
        if name in ALLOWED_IMAGES and blob.startswith(b"\x89PNG\r\n\x1a\n"):
            continue
        if name not in SITE_FILES and path.name not in FILES and path.suffix not in EXTS:
            errors.append(f"{name} unexpected file type")
        try:
            body = blob.decode("utf-8-sig")
            if "\x00" in body:
                raise ValueError()
        except ValueError:
            errors.append(f"{name} unexpected binary")
            continue
        for i, line in enumerate(body.splitlines(), 1):
            # Preserve the original public Apache copyright line only.
            if "Copyright" in line and "Blue Liang" in line:
                line = re.sub(r"liangkangnan@163\.com", "", line)
            if PRIVATE.search(line):
                errors.append(f"{name}:{i} possible private path or credential")
        if path.suffix == ".md":
            for link in LINK.findall(body):
                if link.startswith(("https://", "http://", "#")):
                    continue
                target = posixpath.normpath(posixpath.join(str(path.parent), unquote(link.split("#")[0])))
                if target not in entries and not any(p.startswith(target.rstrip("/") + "/") for p in entries):
                    errors.append(f"{name} broken relative link {link}")
    if errors:
        raise SystemExit("\n".join(errors))
    if not quiet:
        print(f"RELEASE_OK files={len(entries)} bytes={sum(size for _, size in entries.values())} tree={tree}")
        for name in sorted(entries, key=lambda p: (-entries[p][1], p))[:10]:
            print(f"{entries[name][1]:9}  {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", help="inspect a commit or tag instead of the index")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--history", action="store_true", help="also check sizes and artifact paths in all reachable commits")
    args = parser.parse_args()
    inspect(args.ref, args.quiet)
    if args.history:
        inspect_history(args.quiet)
