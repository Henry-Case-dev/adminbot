#!/usr/bin/env python3
"""Fail closed unless the product code is the exact frozen candidate.

The branch tip may contain the evidence commit itself, so the check compares
the non-evidence tree to the frozen product commit (and requires a clean
checkout).  This keeps the harness valid both on the code commit and on the
following evidence commit.
"""
from __future__ import annotations

import subprocess
import sys

PRODUCT_CANDIDATE = "265d49c0bafb78a5fa3065f93a3d5523807225b5"
PRODUCT_TREE = "82a8abd84f35b6842db463fac5a801eac6bc70c8"
EVIDENCE = "evidence/epic-lp-final-release"


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def main() -> int:
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    product_tree = git("rev-parse", f"{PRODUCT_CANDIDATE}^{{tree}}")
    dirty = git("status", "--porcelain", "--", ".", ":(exclude)evidence")
    evidence_dirty = git("status", "--porcelain", "--", "evidence")
    code = subprocess.run(
        ["git", "diff", "--quiet", PRODUCT_CANDIDATE, "HEAD", "--", ".",
         ":(exclude)evidence"], text=True)
    ok = (product_tree == PRODUCT_TREE and code.returncode == 0
          and not dirty)
    print(f"head={head}")
    print(f"head_tree={tree}")
    print(f"product_candidate={PRODUCT_CANDIDATE}")
    print(f"product_tree={product_tree}")
    print(f"code_matches_product={code.returncode == 0}")
    print(f"product_dirty={bool(dirty)}")
    print(f"evidence_untracked_or_dirty={bool(evidence_dirty)}")
    if not ok:
        print("REFUSING: product code is not the exact clean frozen candidate",
              file=sys.stderr)
        return 2
    print("CANDIDATE-BOUND OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
