#!/usr/bin/env python3
"""Identity gate for the 255a8d14 preview re-run.

Verifies, inside the process that will import the product:
* product root equals the candidate snapshot;
* APP_VERSION is 2.58.346;
* the source tar was created from commit 255a8d14 (tar commit id);
* all 26 journey-relevant files match their exact SHA-256;
* every non-copy file is byte-identical to the 60235 J1-J5 candidate.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common as C  # noqa: E402


def main() -> int:
    expected = json.loads(
        (HERE / "identity_expected.json").read_text(encoding="utf-8"))
    identity = C.guard()
    identity["commit"] = C.EXPECTED_COMMIT
    identity["tree"] = C.EXPECTED_TREE
    identity["tar_commit_id"] = sys.argv[1] if len(sys.argv) > 1 else ""
    identity["tar_commit_ok"] = identity["tar_commit_id"] == C.EXPECTED_COMMIT
    baseline = expected["baseline_60235"]
    same = expected["compare_to_60235"]["same"]
    identity["non_copy_same_as_60235"] = {
        rel: identity["files"][rel] == baseline[rel] for rel in same}
    identity["all_non_copy_same_as_60235"] = all(
        identity["non_copy_same_as_60235"].values())
    identity["changed_vs_60235"] = {
        rel: {"60235": baseline[rel], "255a8d14": identity["files"][rel]}
        for rel in identity["files"] if baseline[rel] != identity["files"][rel]}
    identity["additional_product_files"] = expected.get(
        "additional_product_files", {})
    identity["imported_from_candidate"] = C.executed_module_hashes()
    print(json.dumps(identity, ensure_ascii=False, indent=2, sort_keys=True))
    ok = (identity["tar_commit_ok"]
          and identity["all_non_copy_same_as_60235"]
          and identity["files"]["services/shop_panel.py"] ==
          "c51ed9d3cbf101b5dafece9928457ecf41a03cc51c373556580aa4bb8a5d3b3a")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
