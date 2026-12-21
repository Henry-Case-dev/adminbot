"""R05B §5/BG3 background metrics: periodic repeat peaks and long edges.

Pure NumPy helpers used by capture_motion.py and self-testable:
- `sampled_metric(grid, periods)` computes the mean absolute luminance
  difference between adjacent columns/rows and periodicity ratio for each
  candidate period per §BG3.
- `period_report(phases, axis)` flags periods with ratio > 1.5 on >=3 lines
  in >=8 of 12 phases.
- `long_edges(rgb)` finds long straight horizontal/vertical brightness edges
  that could be a seam.
"""
from __future__ import annotations
import numpy as np


def luminance(rgb: np.ndarray) -> np.ndarray:
    a = rgb.astype(np.float32)
    return 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]


def adjacent_energy(img: np.ndarray, axis: int) -> np.ndarray:
    lum = luminance(img)
    d = np.abs(np.diff(lum, axis=axis))
    # Diff along rows (axis=0) -> per-row-boundary average over columns.
    # Diff along cols (axis=1) -> per-col-boundary average over rows.
    return d.mean(axis=1) if axis == 0 else d.mean(axis=0)


def periodicity(energy: np.ndarray, period: int) -> dict:
    """Compare boundary-line energy at multiples of period against the median
    energy of the axis and local neighbouring shifts (§BG3)."""
    n = len(energy)
    if period >= n:
        return {"period": period, "ratio": 0.0, "peaks": 0}
    base_idx = np.arange(period, n, period)
    pair_vals = []
    line_hits = 0
    neigh_pool = []
    for k in base_idx:
        j0 = k - 1
        pair = [float(energy[j]) for j in (j0, k) if 0 <= j < n]
        if not pair:
            continue
        pv = max(pair)
        pair_vals.append(pv)
        local = []
        for off in (-5, -4, -3, -2, 2, 3, 4, 5):
            for base in (j0, k):
                j = base + off
                if 0 <= j < n and j not in (j0, k):
                    local.append(float(energy[j]))
        neigh_pool.extend(local)
        local_med = float(np.median(local)) if local else 0.0
        if pv > max(local_med * 1.5, float(np.median(energy)) * 1.5, 1e-3):
            line_hits += 1
    baseline = float(np.median(energy)) if n else 0.0
    med_pair = float(np.median(pair_vals)) if pair_vals else 0.0
    ratio = med_pair / max(baseline, 1e-3) if med_pair > 1e-3 else 0.0
    return {"period": int(period), "ratio": round(ratio, 3),
            "max_ratio": round(float(max(pair_vals) / max(baseline, 1e-3)), 3) if pair_vals else 0.0,
            "peaks": int(line_hits), "lines": int(len(base_idx))}


def period_report(frames: list[np.ndarray], axes=(0, 1),
                  periods=tuple(range(24, 257, 1))) -> dict:
    """§BG3: flag stable repeat period in >=8/12 phases with ratio > 1.5."""
    out = {"phases": len(frames), "candidate_periods": [96, 128],
           "axes": {}, "flagged": []}
    focus = (96, 128)
    for axis in axes:
        name = "rows" if axis == 0 else "cols"
        energies = [adjacent_energy(f, axis) for f in frames]
        stats = {}
        for p in sorted(set(focus) | {x for x in periods if x >= 16}):
            ok = 0
            lines_total = 0
            ratios = []
            for e in energies:
                r = periodicity(e, p)
                ratios.append(r["ratio"])
                if r["ratio"] > 1.5 and r["peaks"] >= 3:
                    ok += 1
                    lines_total = max(lines_total, r["peaks"])
            stats[str(p)] = {"phases_over": ok, "ratio_median": round(float(np.median(ratios)), 3),
                             "ratio_max": round(float(max(ratios)), 3)}
            if ok >= max(8, int(np.ceil(len(frames) * 2 / 3))) and p not in (96, 128):
                out["flagged"].append({"axis": name, "period": p, "phases": ok})
        for p in focus:
            st = stats[str(p)]
            if st["phases_over"] >= max(8, int(np.ceil(len(frames) * 2 / 3))):
                out["flagged"].append({"axis": name, "period": p, "phases": st["phases_over"]})
        out["axes"][name] = {"focus": {str(p): stats[str(p)] for p in focus},
                             "unknown_flagged": [k for k, v in stats.items()
                                                 if int(k) not in focus and v["phases_over"] >= 8]}
    return out


def long_edges(rgb: np.ndarray, min_len: int = 120, threshold: float = 18.0) -> dict:
    lum = luminance(rgb)
    dy = np.abs(np.diff(lum, axis=0))
    dx = np.abs(np.diff(lum, axis=1))
    def runs(mask_row):
        if not mask_row.any():
            return []
        padded = np.concatenate(([False], mask_row, [False]))
        d = np.diff(padded.astype(np.int8))
        st = np.flatnonzero(d == 1)
        en = np.flatnonzero(d == -1)
        return [(int(s), int(e)) for s, e in zip(st, en) if e - s >= min_len]
    hruns = []
    for y in range(dy.shape[0]):
        for s, e in runs(dy[y, :] >= threshold):
            hruns.append({"kind": "horizontal_edge", "y": int(y), "x0": s, "len": e - s})
    vruns = []
    for x in range(dx.shape[1]):
        for s, e in runs(dx[:, x] >= threshold):
            vruns.append({"kind": "vertical_edge", "x": int(x), "y0": s, "len": e - s})
    return {"long_horizontal": hruns[:40], "long_vertical": vruns[:40],
            "counts": {"long_horizontal": len(hruns), "long_vertical": len(vruns)}}


def luma_mean(rgb: np.ndarray) -> float:
    return round(float(luminance(rgb).mean()), 3)


if __name__ == "__main__":
    # Self-test: injected 128px tile must be flagged; flat/noise control must not.
    # Smooth 64px tile with a strong seam at each tile boundary.
    yy, xx = np.mgrid[0:64, 0:64]
    base = 20 + (yy / 63.0) * 35 + (xx / 63.0) * 15
    tile = np.stack([base, base * 0.9, base * 1.1], axis=-1).astype(np.uint8)
    frames = []
    for phase in range(12):
        img = np.tile(tile, (12, 12, 1))[:720, :1280].astype(np.float32)
        img = np.clip(img + phase * 1.2, 0, 255).astype(np.uint8)
        frames.append(img)
    rep = period_report(frames, periods=range(24, 257, 4))
    flagged = {(f["axis"], f["period"]) for f in rep["flagged"]}
    assert ("rows", 64) in flagged or ("cols", 64) in flagged, rep
    # 128px CSS tile at DPR1: inject block structure with strong 128 edge.
    tile128 = np.full((768, 1348, 3), 30, np.uint8)
    tile128[::128, :] = 200
    frames2 = [tile128.copy() for _ in range(12)]
    rep2 = period_report(frames2, periods=range(24, 257, 4))
    assert any(f["period"] == 128 for f in rep2["flagged"]), rep2
    tile128v = np.full((768, 1348, 3), 30, np.uint8)
    tile128v[:, ::128] = 200
    rep3 = period_report([tile128v] * 12, periods=range(24, 257, 4))
    assert any(f["axis"] == "cols" and f["period"] == 128 for f in rep3["flagged"]), rep3
    flat = [np.full((768, 1348, 3), 40, np.uint8) for _ in range(12)]
    assert not period_report(flat, periods=range(24, 257, 4))["flagged"]
    edges = long_edges(tile128, min_len=200)
    edges_v = long_edges(tile128v, min_len=200)
    assert edges["counts"]["long_horizontal"] >= 1, edges
    assert edges_v["counts"]["long_vertical"] >= 1, edges_v
    print("BG metrics self-test OK")
