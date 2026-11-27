"""Q-07 mutation harness: apply M1/M2/M3, run the killing tests, restore."""
import subprocess
import sys
import pathlib

WT = pathlib.Path(r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-0049402c")
TARGET = WT / "services" / "mca_random_source.py"
PY = r"C:\Code\Python\adminbot\.venv\Scripts\python.exe"
BACKUP = TARGET.with_suffix(".py.q07bak")

MUTATIONS = {
    "M1_per_cell_threshold": (
        "        if abs(z) > threshold:\n            above.append((ref, observed_i, exp, z))",
        "        if abs(z) > 2.58:\n            above.append((ref, observed_i, exp, z))",
        ["tests/test_q07_field_stats.py::test_multiple_comparisons_not_per_cell"],
    ),
    "M2_drop_min_expected_gate": (
        "    if min(expected) < float(min_expected):\n        out[\"state\"] = FIELD_STATE_INSUFFICIENT",
        "    if False:\n        out[\"state\"] = FIELD_STATE_INSUFFICIENT",
        ["tests/test_q07_field_stats.py::test_small_expected_not_anomaly",
         "tests/test_q07_field_stats.py::test_void_requires_eligible_cell_with_data"],
    ),
    "M3_cells_not_canonicalised": (
        "    return tuple(sorted(set(refs)))",
        "    return tuple(refs)",
        ["tests/test_q07_field_stats.py::test_map_fingerprint_order_independent"],
    ),
}


def main() -> int:
    original = TARGET.read_text(encoding="utf-8")
    BACKUP.write_text(original, encoding="utf-8")
    rc = 0
    try:
        for name, (old, new, tests) in MUTATIONS.items():
            assert original.count(old) == 1, (name, original.count(old))
            TARGET.write_text(original.replace(old, new, 1), encoding="utf-8")
            proc = subprocess.run(
                [PY, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"] + tests,
                cwd=str(WT), capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=300)
            tail = [ln for ln in proc.stdout.splitlines() if ln.strip()][-1]
            print("%-28s rc=%d  %s" % (name, proc.returncode, tail))
            if proc.returncode == 0:
                print("  !! MUTATION NOT KILLED")
                rc = 1
    finally:
        TARGET.write_text(original, encoding="utf-8")
        BACKUP.unlink(missing_ok=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
