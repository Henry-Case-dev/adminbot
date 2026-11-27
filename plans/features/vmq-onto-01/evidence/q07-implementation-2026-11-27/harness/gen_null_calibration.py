"""Q-07 calibration artifact generator (real run of the shipped code)."""
import json
import pathlib
import sys
import time

WT = pathlib.Path(r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-0049402c")
sys.path.insert(0, str(WT))

from services import mca_random_source as mrs  # noqa: E402

OUT = WT / "plans" / "features" / "vmq-onto-01" / "evidence" / "vmq-q0" / "null-calibration.json"


def cells_for(m):
    return tuple("cell:%03d" % i for i in range(m))


def measure(m, n, sims):
    cells = cells_for(m)
    fingerprint = mrs.map_fingerprint(cells)
    started = time.perf_counter()
    result = mrs.null_thresholds(observations=n, cells=m, sims=sims,
                                 fingerprint=fingerprint)
    elapsed = time.perf_counter() - started
    return {
        "M": m,
        "N": n,
        "expected": round(n / m, 4),
        "fingerprint": fingerprint,
        "quantile": round(result["quantile"], 4),
        "sims": result["sims"],
        "alpha": result["alpha"],
        "seed": result["seed"],
        "seconds": round(elapsed, 4),
    }


pairs = [(3, 20), (5, 50), (10, 100), (20, 100), (50, 500)]
rows = []
for m, n in pairs:
    mrs._FIELD_NULL_CACHE.clear()
    row = measure(m, n, 1000)
    rows.append(row)
    # Конвергентный референс (20000 реплик) — проверка метода, не payload.
    mrs._FIELD_NULL_CACHE.clear()
    reference = measure(m, n, 20000)
    row["converged_reference"] = {
        "sims": 20000,
        "quantile": reference["quantile"],
        "seconds": reference["seconds"],
    }

# Контрольное значение §3 для M=10/N=100 в 1000-реплик пути.
band = next(r for r in rows if r["M"] == 10 and r["N"] == 100)

# Ложные аномалии при alpha = 0.99 (протокол T7): 200 равномерных прогонов.
import random  # noqa: E402

cells10 = list(cells_for(10))
false_positives = 0
for run in range(200):
    rng = random.Random(9000 + run)
    counts = [0] * 10
    for _ in range(100):
        counts[int(rng.random() * 10)] += 1
    verdict = mrs.classify_field(cells=cells10,
                                 observed=dict(zip(cells10, counts)),
                                 fingerprint="prop:%03d" % run)
    if verdict["anomaly_kind"] != "blind":
        false_positives += 1

artifact = {
    "row": "Q-07",
    "slice": "VMQ-Q0",
    "policy_version": mrs.FIELD_POLICY,
    "generated_by": "services/mca_random_source.py::null_thresholds "
                    "(the shipped function, real run)",
    "command": (r".venv\Scripts\python.exe "
                r"C:\Users\main\.config\opencode\WorkspaceData\runs\c742e4de9e92c489"
                r"\vmq-onto-01-3689dd92710d\probe-b6de4b0d2f\gen_null_calibration.py"),
    "generator_code": "cells=('cell:%03d'%i for i in range(M)); fp=map_fingerprint(cells); "
                      "null_thresholds(observations=N, cells=M, sims=1000|20000, fingerprint=fp)",
    "method": {
        "null": "max_i |z_i| monte-carlo with the same N, M, p_i",
        "sims": 1000,
        "alpha": 0.99,
        "rng": "local random.Random(seed).random() only",
        "seed": "int(sha256(f'{fingerprint}|{N}|{M}|{policy_version}').hexdigest()[:16], 16)",
        "quantile": "linear interpolation on sorted replicate maxima",
        "min_expected": mrs.FIELD_MIN_EXPECTED,
    },
    "thresholds_1000_sims": rows,
    "acceptance_band_M10_N100": {"low": 3.0, "high": 3.6,
                                 "observed": band["quantile"],
                                 "in_band": 3.0 <= band["quantile"] <= 3.6},
    "contract_table_check": {
        "note": "§3 table matches the CONVERGED quantile; a 1000-replicate run "
                "is a single draw of that quantile and can differ by ~0.3 for "
                "large M (discrete z grid). Both numbers are reported honestly.",
        "pairs": [{"M": r["M"], "N": r["N"],
                   "contract_t": {3: 3.0, 5: 3.18, 10: 3.33, 20: 3.67, 50: 4.15}[(r["M"], r["N"])[0]],
                   "converged_20000": r["converged_reference"]["quantile"],
                   "single_1000_run": r["quantile"]} for r in rows],
    },
    "tests": {
        "file": "tests/test_q07_field_stats.py",
        "command": r".venv\Scripts\python.exe -m pytest tests/test_q07_field_stats.py -q",
        "runs": [
            {"date": "2026-11-27", "result": "10 passed", "seconds": 7.65},
            {"date": "2026-11-27", "result": "10 passed", "seconds": 7.30,
             "note": "final candidate run (after the last two robustness edits)"},
        ],
        "nodes": [
            {"id": "T1", "node": "tests/test_q07_field_stats.py::test_map_fingerprint_order_independent"},
            {"id": "T2", "node": "tests/test_q07_field_stats.py::test_no_data_never_anomaly", "kind": "negative_control"},
            {"id": "T3", "node": "tests/test_q07_field_stats.py::test_uncalibrated_baseline_refuses_claim", "kind": "negative_control"},
            {"id": "T4", "node": "tests/test_q07_field_stats.py::test_small_expected_not_anomaly"},
            {"id": "T5", "node": "tests/test_q07_field_stats.py::test_void_requires_eligible_cell_with_data"},
            {"id": "T6", "node": "tests/test_q07_field_stats.py::test_multiple_comparisons_not_per_cell", "kills_mutation": "M1"},
            {"id": "T7", "node": "tests/test_q07_field_stats.py::test_null_baseline_property", "false_positives": "%d/200" % false_positives},
            {"id": "T8", "node": "tests/test_q07_field_stats.py::test_truncated_and_malformed_rows_are_counted"},
            {"id": "T9", "node": "tests/test_q07_field_stats.py::test_snapshot_is_read_only_and_bounded"},
            {"id": "T10", "node": "tests/test_q07_field_stats.py::test_status_block_fail_open"},
        ],
    },
    "mutations": [
        {"id": "M1", "change": "replace `abs(z) > threshold` with `abs(z) > 2.58` (per-cell)",
         "killed_by": "test_multiple_comparisons_not_per_cell", "result": "1 failed"},
        {"id": "M2", "change": "drop the `expected >= min_expected` gate (`if False`)",
         "killed_by": "test_small_expected_not_anomaly + test_void_requires_eligible_cell_with_data",
         "result": "2 failed"},
        {"id": "M3", "change": "canonical_cells returns stored order (no sort/dedupe)",
         "killed_by": "test_map_fingerprint_order_independent", "result": "1 failed"},
    ],
    "performance": {
        "harness": "python 3.12, local sqlite, this machine (no production)",
        "t9_fixture": {"rows": 5000, "used": 2400, "maps": 6,
                       "cold_seconds": 0.1893,
                       "warm_p50_seconds": 0.061,
                       "warm_p95_seconds": 0.0678,
                       "command": "probe-b6de4b0d2f/perf_q07.py"},
        "worst_case_single_map": {"M": 50, "N": 5000,
                                  "cold_seconds": 0.2967,
                                  "warm_p50_seconds": 0.0001,
                                  "command": "probe-b6de4b0d2f/perf_q07_worst.py"},
        "note": "calibration is memoised in memory per (fingerprint, N, M, p, sims, alpha); identical deterministic result, no disk cache. Cold cost is paid once per new N/M.",
    },
    "not_verified": [
        "real attractor/void/power on production journal volume (honest no_data/insufficient_history at personal-bot volume; observed by natural accumulation)",
        "semantic topic x time cell grouping (UI-01/§6.5; math unchanged)",
        "within-run k-of-M dependence is modelled as independent (conservative under the min_expected gate)",
        "live rendered UI on the deployed admin surface (authenticated); render checked in a local harness instead",
    ],
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
               encoding="utf-8")
print(json.dumps({"written": str(OUT),
                  "thresholds": [(r["M"], r["N"], r["quantile"],
                                  r["converged_reference"]["quantile"]) for r in rows]},
                 ensure_ascii=False))
