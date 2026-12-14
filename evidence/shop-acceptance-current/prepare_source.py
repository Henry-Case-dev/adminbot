#!/usr/bin/env python3
"""Prepare an exact, runnable snapshot of the current shop candidate.

Product bytes are a `git archive` of the candidate commit. Only the published
test-support virtual-stand overlay (commit 030696fc8: populated virtual chat +
independent virtual Stars economy) and the accepted r5 one-hunk catalog restart
handoff are written over `tests/support`; nothing outside --dest is touched and
no product file is patched.

Usage:
    python prepare_source.py --dest /scratch/.../src --repo <worktree>
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

CANDIDATE = "5c4d86729ddad27c97e064be6534ef2963542c40"
HARNESS = "030696fc8eab0a359cfa241ba7996f1ef2b79648"
OVERLAY = (
    "tests/__init__.py",
    "tests/support/virtual_telegram_sim.py",
    "tests/support/virtual_telegram_log.py",
    "tests/support/virtual_semantic.py",
    "tests/support/virtual_semantic_scenario.py",
    "tests/support/vote_simulation.py",
    "tests/support/grant_clock.py",
)
R5_OVERLAY = ("tests/support/virtual_telegram_sim.py",)
#: Files that are test support, not product code; the rest must be archive bytes.
SUPPORT_PREFIX = "tests/support/"
SUPPORT_ROOT = "tests/__init__.py"


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(repo: Path, dest: Path) -> dict:
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"destination is not empty: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    tree = _git(repo, "rev-parse", f"{CANDIDATE}^{{tree}}").decode().strip()
    head = _git(repo, "rev-parse", "HEAD").decode().strip()
    archive = _git(repo, "archive", "--format=tar", CANDIDATE)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        tar.extractall(dest, filter="data")
    overlay_hashes = {}
    for rel in OVERLAY:
        data = _git(repo, "show", f"{HARNESS}:{rel}")
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        overlay_hashes[rel] = hashlib.sha256(data).hexdigest()
    base_overlay_hashes = dict(overlay_hashes)
    r5_hashes = {}
    overlay_root = Path(__file__).resolve().parent / "overlay"
    for rel in R5_OVERLAY:
        source = overlay_root / rel
        if not source.exists():
            raise SystemExit(f"r5 overlay missing: {source}")
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        r5_hashes[rel] = _sha256(target)
        overlay_hashes[rel] = r5_hashes[rel]
    binding = {
        "candidate": CANDIDATE,
        "candidate_tree": tree,
        "worktree_head": head,
        "harness_overlay_commit": HARNESS,
        "base_overlay_files": base_overlay_hashes,
        "r5_overlay_files": r5_hashes,
        "overlay_files": overlay_hashes,
        "source_root": str(dest.resolve()),
        "product_files_unchanged": True,
        "note": ("Product bytes are git archive of CANDIDATE; tests/support is "
                 "the HARNESS overlay plus the r5 one-hunk catalog handoff."),
    }
    (dest / "SOURCE_BINDING.json").write_text(
        json.dumps(binding, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return binding


def verify(repo: Path, src: Path) -> dict:
    """Prove every non-support file in --src is the candidate's Git blob.

    The prepared tree is hashed with the product's own Git object IDs in one
    batch; no file content is rewritten or normalised.
    """
    listing = _git(repo, "ls-tree", "-r", CANDIDATE).decode().splitlines()
    expected: dict[str, str] = {}
    for line in listing:
        if not line.strip():
            continue
        meta, rel = line.split("\t", 1)
        sha = meta.split()[2]
        if rel == SUPPORT_ROOT or rel.startswith(SUPPORT_PREFIX):
            continue
        expected[rel] = sha
    present: list[str] = []
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(src).as_posix()
        if rel == "SOURCE_BINDING.json" or rel == SUPPORT_ROOT \
                or rel.startswith(SUPPORT_PREFIX):
            continue
        present.append(rel)
    missing = [rel for rel in expected if rel not in set(present)]
    extra = [rel for rel in present if rel not in expected]
    proc = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "--stdin-paths"],
        input="\n".join(str(src / rel) for rel in present) + "\n",
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    actual = proc.stdout.splitlines()
    mismatch = [rel for rel, got in zip(present, actual)
                if got != expected.get(rel)]
    return {"candidate": CANDIDATE,
            "product_files_checked": len(present),
            "product_blobs_expected": len(expected),
            "mismatch": mismatch, "missing": missing, "extra": extra,
            "result": "PASS" if not mismatch and not extra and not missing
                      else "FAIL"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--verify-out")
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    dest = Path(args.dest).resolve()
    binding = prepare(repo, dest)
    print(json.dumps(binding, ensure_ascii=False, indent=2))
    if args.verify_out:
        verification = verify(repo, dest)
        Path(args.verify_out).write_text(
            json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(json.dumps(verification, ensure_ascii=False, indent=2))
        return 0 if verification["result"] == "PASS" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
