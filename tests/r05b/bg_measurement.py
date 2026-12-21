"""BG3 background seam/periodicity/motion measurement helpers.

Pure NumPy measurement over uncompressed RGB frames. The checks are independent
of the product implementation: positive fixtures inject a real tiled seam or
single long edge into otherwise moving/random fields; negative fixtures cover
empty, frozen, random noise and legitimate DOM box boundaries.

Run the self-test:
    python tests/r05b/test_bg_measurement.py
"""
from __future__ import annotations

import numpy as np

DEFAULT_MIN_CSS = 24
DEFAULT_MAX_CSS = 256
EXPLICIT_CSS = (96, 128)


def luminance(rgb: np.ndarray) -> np.ndarray:
    """Brightness 0..255 from RGB uint8/float array [..., 3]."""
    arr = np.asarray(rgb, dtype=np.float32)
    if arr.ndim < 1 or arr.shape[-1] != 3:
        raise ValueError("expected [..., 3] RGB array")
    return arr[..., 0] * 0.2126 + arr[..., 1] * 0.7152 + arr[..., 2] * 0.0722


def free_field_mask(shape_hw, boxes=(), margin: int = 0) -> np.ndarray:
    """True for free background pixels outside the real DOM boxes.

    boxes: iterable of (x0, y0, x1, y1) in frame pixels. DOM box borders and
    their anti-aliased margin are excluded instead of being mistaken for seams.
    """
    h, w = int(shape_hw[0]), int(shape_hw[1])
    mask = np.ones((h, w), dtype=bool)
    for x0, y0, x1, y1 in boxes or ():
        ax0 = max(0, int(np.floor(x0)) - int(margin))
        ay0 = max(0, int(np.floor(y0)) - int(margin))
        ax1 = min(w, int(np.ceil(x1)) + int(margin))
        ay1 = min(h, int(np.ceil(y1)) + int(margin))
        if ax1 > ax0 and ay1 > ay0:
            mask[ay0:ay1, ax0:ax1] = False
    return mask


def edge_profile(gray: np.ndarray, axis: str, mask: np.ndarray | None = None) -> np.ndarray:
    """Mean absolute adjacent-line brightness difference.

    axis='x': profiles of adjacent columns (detects vertical seams/periods in x),
    indexed at column boundary x=1..W-1.
    axis='y': profiles of adjacent rows (detects horizontal seams/periods in y),
    indexed at row boundary y=1..H-1.
    """
    g = np.asarray(gray, dtype=np.float32)
    if g.ndim != 2:
        raise ValueError("expected 2-D brightness frame")
    if axis not in ("x", "y"):
        raise ValueError("axis must be 'x' or 'y'")
    if mask is None:
        valid = np.ones(g.shape, dtype=bool)
    else:
        valid = np.asarray(mask, dtype=bool)
        if valid.shape != g.shape:
            raise ValueError("mask shape must match frame")
    if axis == "x":
        d = np.abs(g[:, 1:] - g[:, :-1])
        both = valid[:, 1:] & valid[:, :-1]
        count = both.sum(axis=0)
        total = (d * both).sum(axis=0)
        out = np.divide(total, count, out=np.zeros_like(total), where=count > 0)
        return out.astype(np.float32)
    d = np.abs(g[1:, :] - g[:-1, :])
    both = valid[1:, :] & valid[:-1, :]
    count = both.sum(axis=1)
    total = (d * both).sum(axis=1)
    out = np.divide(total, count, out=np.zeros_like(total), where=count > 0)
    return out.astype(np.float32)


def _peak_shape(profile: np.ndarray):
    p = np.asarray(profile, dtype=np.float32)
    med = float(np.median(p)) if p.size else 0.0
    mad = float(np.median(np.abs(p - med))) if p.size else 0.0
    peaks = np.maximum(p - med, 0.0)
    return peaks, med, mad


def _line_count(peaks: np.ndarray, med: float, mad: float, period: int,
                tol: int = 2) -> int:
    n = peaks.size
    if n < 3 or period < 2:
        return 0
    p = np.asarray(peaks)
    thr = med + max(0.5, 2.5 * 1.4826 * mad)
    # Local maxima above a robust threshold.
    mid = p[1:-1]
    cand = np.flatnonzero((mid >= thr) & (mid >= p[:-2]) & (mid > p[2:])) + 1
    if cand.size < 2:
        return 0
    matched = set()
    lo = period - tol
    hi = period + tol
    j = 0
    for i_pos, i in enumerate(cand):
        if j < i_pos + 1:
            j = i_pos + 1
        while j < cand.size and cand[j] - i < lo:
            j += 1
        k = j
        while k < cand.size and cand[k] - i <= hi:
            matched.add(int(i))
            matched.add(int(cand[k]))
            k += 1
    return len(matched)


def _autocorr_energies(peaks: np.ndarray, max_lag: int) -> np.ndarray:
    """Mean autocorrelation energy E[lag] = mean(peaks[:-lag]*peaks[lag:]).

    Computed in one FFT pass for every scanned period/neighbor shift.
    """
    n = peaks.size
    max_lag = max(0, min(int(max_lag), n - 1))
    if n == 0:
        return np.zeros(1, dtype=np.float32)
    size = 1 << max(1, (2 * n - 1)).bit_length()
    f = np.fft.rfft(peaks.astype(np.float64), n=size)
    ac = np.fft.irfft(f * np.conj(f), n=size)
    counts = np.maximum(1, n - np.arange(max_lag + 1))
    return (ac[:max_lag + 1] / counts).astype(np.float32)


def period_metrics(profile: np.ndarray, period: int,
                   neighbor_window: int = 8, energies: np.ndarray | None = None) -> dict:
    """Compare repeated-peak lag energy at `period` with neighboring shifts.

    Returns ratio (period energy / median neighbor shift energy), matched line
    count, flag (ratio > 1.5 and >=3 repeated lines) and raw lag energy.
    """
    p = int(round(period))
    profile = np.asarray(profile, dtype=np.float32)
    n = profile.size
    if p < 2 or n <= p + 2:
        return {"period": p, "ratio": 0.0, "lines": 0, "flag": False, "energy": 0.0}
    peaks, med, mad = _peak_shape(profile)
    if energies is None:
        max_lag = min(n - 1, p + neighbor_window, p + 2)
        energies = _autocorr_energies(peaks, max_lag)
    e_p = float(energies[p]) if p < energies.size else 0.0
    lags = []
    for q in range(max(2, p - neighbor_window), min(n - 2, p + neighbor_window) + 1):
        if abs(q - p) <= 2 or q >= energies.size:
            continue
        lags.append(float(energies[q]))
    baseline = float(np.median(lags)) if lags else 0.0
    if baseline <= 1e-9:
        ratio = 1e6 if e_p > 1e-9 else 0.0
    else:
        ratio = e_p / baseline
    lines = _line_count(peaks, med, mad, p)
    return {
        "period": p,
        "ratio": ratio,
        "lines": lines,
        "flag": bool(ratio > 1.5 and lines >= 3),
        "energy": e_p,
    }


def scan_periods(profile: np.ndarray, dpr: float = 1.0,
                 min_css: int = DEFAULT_MIN_CSS,
                 max_css: int = DEFAULT_MAX_CSS,
                 explicit_css=EXPLICIT_CSS,
                 neighbor_window: int = 8) -> dict:
    """Scan all device periods corresponding to CSS periods in [min_css, max_css].

    Includes explicit 96/128 CSS px and their DPR scaling; also detects unknown
    periods across the whole range.
    """
    profile = np.asarray(profile, dtype=np.float32)
    n = profile.size
    dpr = float(dpr) if dpr and dpr > 0 else 1.0
    css_periods = set(range(int(min_css), int(max_css) + 1))
    css_periods.update(int(x) for x in explicit_css)
    device_periods = {}
    for css in css_periods:
        pd = int(round(css * dpr))
        if 2 <= pd < n - 2:
            device_periods.setdefault(pd, []).append(css)
    if not device_periods:
        return {"profile_len": int(n), "dpr": dpr, "flagged": [],
                "max_ratio": 0.0, "explicit": {str(c): {"period": int(round(c * dpr)),
                                                        "ratio": 0.0, "lines": 0,
                                                        "flag": False, "energy": 0.0}
                                                for c in explicit_css},
                "results": []}
    peaks, med, mad = _peak_shape(profile)
    max_needed = min(n - 1, max(device_periods) + neighbor_window + 2)
    energies = _autocorr_energies(peaks, max_needed)
    results = []
    for pd in sorted(device_periods):
        m = period_metrics(profile, pd, neighbor_window=neighbor_window, energies=energies)
        m["css_periods"] = device_periods[pd]
        results.append(m)
    flagged = [m for m in results if m["flag"]]
    explicit = {}
    for css in explicit_css:
        pd = int(round(css * dpr))
        explicit[str(css)] = next((m for m in results if m["period"] == pd),
                                  {"period": pd, "ratio": 0.0, "lines": 0,
                                   "flag": False, "energy": 0.0})
    return {
        "profile_len": int(n),
        "dpr": dpr,
        "flagged": flagged,
        "max_ratio": max((m["ratio"] for m in results if m.get("lines", 0) >= 3), default=0.0),
        "explicit": explicit,
        "results": results,
    }


def long_edge_metrics(gray: np.ndarray, axis: str,
                      mask: np.ndarray | None = None,
                      threshold: float = 12.0,
                      min_run_ratio: float = 0.55) -> dict:
    """Detect a single long straight seam edge (vertical/horizontal).

    axis='vertical' scans column-boundary differences over rows; axis='horizontal'
    scans row-boundary differences over columns. Returns the longest contiguous
    strong-edge run and whether it spans at least min_run_ratio of valid length.
    """
    g = np.asarray(gray, dtype=np.float32)
    if axis not in ("vertical", "horizontal"):
        raise ValueError("axis must be 'vertical' or 'horizontal'")
    if mask is None:
        valid = np.ones(g.shape, dtype=bool)
    else:
        valid = np.asarray(mask, dtype=bool)
        if valid.shape != g.shape:
            raise ValueError("mask shape must match frame")
    if axis == "vertical":
        d = np.abs(g[:, 1:] - g[:, :-1])
        both = valid[:, 1:] & valid[:, :-1]
        strong = (d >= threshold) & both
        max_len = g.shape[0]
        valid_len = np.maximum(1, both.sum(axis=0))
        best = 0
        best_col = -1
        for x in range(strong.shape[1]):
            col = strong[:, x]
            if not col.any():
                continue
            runs = np.diff(np.concatenate(([0], col.view(np.int8), [0])))
            starts = np.flatnonzero(runs == 1)
            ends = np.flatnonzero(runs == -1)
            if starts.size:
                lens = ends - starts
                k = int(np.argmax(lens))
                if int(lens[k]) > best:
                    best = int(lens[k])
                    best_col = x
        ratio = best / max(1, int(valid_len[max(0, min(best_col, len(valid_len) - 1))]))
    else:
        d = np.abs(g[1:, :] - g[:-1, :])
        both = valid[1:, :] & valid[:-1, :]
        strong = (d >= threshold) & both
        max_len = g.shape[1]
        valid_len = np.maximum(1, both.sum(axis=1))
        best = 0
        best_row = -1
        for y in range(strong.shape[0]):
            row = strong[y]
            if not row.any():
                continue
            runs = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
            starts = np.flatnonzero(runs == 1)
            ends = np.flatnonzero(runs == -1)
            if starts.size:
                lens = ends - starts
                k = int(np.argmax(lens))
                if int(lens[k]) > best:
                    best = int(lens[k])
                    best_row = y
        ratio = best / max(1, int(valid_len[max(0, min(best_row, len(valid_len) - 1))]))
    info = {
        "run_px": int(best),
        "ratio": float(ratio),
        "threshold": float(threshold),
        "index": int(best_col if axis == "vertical" else best_row),
        "flag": bool(best > 0 and ratio >= min_run_ratio),
    }
    return info


def contrast_motion_metrics(frames: np.ndarray,
                            mask: np.ndarray | None = None) -> dict:
    """Contrast and temporal-motion health for live background frames.

    frames: [T, H, W, 3] RGB. Empty/low-contrast and frozen/static captures fail
    independently of the seam metric.
    """
    arr = np.asarray(frames)
    if arr.ndim != 4 or arr.shape[-1] != 3:
        raise ValueError("expected [T, H, W, 3] frames")
    t = arr.shape[0]
    lum = luminance(arr)
    if mask is not None:
        m = np.asarray(mask, dtype=bool)
        if m.shape != lum.shape[1:]:
            raise ValueError("mask shape must match frame")
        vals = lum[:, m]
    else:
        vals = lum.reshape(t, -1)
    if vals.size == 0:
        return {"contrast_std": 0.0, "contrast_range": 0.0,
                "motion_mean": 0.0, "motion_changed": 0.0,
                "contrast_ok": False, "motion_ok": False, "ok": False}
    per_frame_std = vals.std(axis=1)
    contrast_std = float(per_frame_std.mean())
    if mask is not None:
        vals_all = lum[:, mask]
    else:
        vals_all = lum.reshape(t, -1)
    p95 = np.percentile(vals_all, 95, axis=1)
    p5 = np.percentile(vals_all, 5, axis=1)
    contrast_range = float((p95 - p5).mean())
    if t >= 2:
        diffs = np.abs(lum[1:] - lum[:-1])
        if mask is not None:
            diffs = diffs[:, mask]
        else:
            diffs = diffs.reshape(t - 1, -1)
        motion_mean = float(diffs.mean())
        motion_changed = float((diffs > 1.0).mean())
    else:
        motion_mean = 0.0
        motion_changed = 0.0
    contrast_ok = contrast_std >= 1.5 and contrast_range >= 4.0
    motion_ok = t >= 2 and motion_mean >= 0.05 and motion_changed >= 1e-4
    return {
        "contrast_std": contrast_std,
        "contrast_range": contrast_range,
        "motion_mean": motion_mean,
        "motion_changed": motion_changed,
        "contrast_ok": bool(contrast_ok),
        "motion_ok": bool(motion_ok),
        "ok": bool(contrast_ok and motion_ok),
    }


def assess_frames(frames: np.ndarray, mask: np.ndarray | None = None,
                  dpr: float = 1.0, phases_required: int = 8,
                  require_motion: bool = True) -> dict:
    """Full BG3 assessment over temporal phases (one frame per phase)."""
    arr = np.asarray(frames)
    if arr.ndim != 4 or arr.shape[-1] != 3:
        raise ValueError("expected [T, H, W, 3] frames")
    t = arr.shape[0]
    masks = None if mask is None else np.asarray(mask, dtype=bool)
    cm = contrast_motion_metrics(arr, mask=masks)
    if not cm["contrast_ok"] or (require_motion and not cm["motion_ok"]):
        return {"ok": False, "reason": "contrast" if not cm["contrast_ok"] else "motion",
                "contrast_motion": cm, "phases": [], "issues": []}
    phase_reports = []
    bad_counts = {}
    for i in range(t):
        gray = luminance(arr[i])
        rep = {"phase": i, "axes": {}}
        for axis in ("x", "y"):
            prof = edge_profile(gray, axis, masks)
            scan = scan_periods(prof, dpr=dpr)
            rep["axes"][axis] = {
                "max_ratio": scan["max_ratio"],
                "flagged": [(m["period"], m["css_periods"], m["ratio"], m["lines"])
                            for m in scan["flagged"]],
                "explicit": scan["explicit"],
            }
            for m in scan["flagged"]:
                key = (axis, m["period"], tuple(m["css_periods"]))
                bad_counts[key] = bad_counts.get(key, 0) + 1
        edge_v = long_edge_metrics(gray, "vertical", masks)
        edge_h = long_edge_metrics(gray, "horizontal", masks)
        rep["edges"] = {"vertical": edge_v, "horizontal": edge_h}
        phase_reports.append(rep)
    issues = []
    for (axis, period, css_list), count in bad_counts.items():
        if count >= phases_required:
            issues.append({"axis": axis, "period": period,
                           "css_periods": list(css_list), "phases": count})
    # Single long edge repeated at the same spatial position across phases
    # (transient animated interference lines must not be mistaken for a seam).
    edge_positions = {}
    for p in phase_reports:
        for axis_name in ("vertical", "horizontal"):
            e = p["edges"][axis_name]
            if not e.get("flag"):
                continue
            idx = int(e.get("index", -1))
            if idx < 0:
                continue
            key = None
            for existing in list(edge_positions):
                if existing[0] == axis_name and abs(existing[1] - idx) <= 2:
                    key = existing
                    break
            if key is None:
                key = (axis_name, idx)
                edge_positions[key] = 0
            edge_positions[key] += 1
    for (axis_name, idx), count in edge_positions.items():
        if count >= phases_required:
            issues.append({"axis": "edge", "edge_axis": axis_name,
                           "index": idx, "phases": count})
    return {
        "ok": len(issues) == 0,
        "reason": "periodic" if issues else "ok",
        "contrast_motion": cm,
        "phases": phase_reports,
        "issues": issues,
    }
