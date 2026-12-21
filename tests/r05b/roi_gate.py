"""R05B §7.2 M1: ROI-проверка покрытия кадров (NumPy) + самотест.

on/off: RGB uint8 [t,h,w,3]; targets: id -> bool [t,h,w];
valid: id -> bool [t] — видимость в проверяемой зоне по геометрии DOM.
Runner обязан завершаться ошибкой, если хотя бы один report[key]['ok'] ложен.
Самотест проверяет только математику и не является приёмкой продукта.
"""
import numpy as np


def assess(on, off, targets, valid, threshold=12):
    """on/off: RGB uint8 [t,h,w,3]. targets: id -> bool [t,h,w].
    valid: id -> bool [t], видимость в проверяемой зоне по геометрии."""
    assert on.shape == off.shape and on.ndim == 4 and on.shape[-1] == 3
    assert targets and set(targets) == set(valid)
    diff = np.max(np.abs(on.astype(np.int16) - off.astype(np.int16)), axis=-1)
    report = {}
    for key, roi in targets.items():
        assert roi.shape == diff.shape and roi.dtype == np.bool_
        area = roi.sum((1, 2))
        idx = np.flatnonzero(valid[key])
        assert len(idx) >= 5 and (area[idx] >= 32).all(), ("INVALID", key)
        ratio = ((diff >= threshold) & roi).sum((1, 2)) / np.maximum(area, 1)
        hits = idx[ratio[idx] >= 0.015]
        runs = np.split(hits, np.flatnonzero(np.diff(hits) != 1) + 1)
        longest = max(map(len, runs)) if len(runs) else 0
        report[key] = dict(hit=int(len(hits)), eligible=int(len(idx)),
                           peak=float(ratio[idx].max()), run=int(longest),
                           ok=bool(longest >= 3 and len(hits) >= .35 * len(idx)))
    return report


def require_all_ok(report):
    """Fail-loud gate for runners importing assess()."""
    failed = [k for k, v in report.items() if not v.get("ok")]
    if failed:
        raise AssertionError("ROI gate failed: " + ", ".join(sorted(failed)))
    return True


if __name__ == "__main__":
    base = np.zeros((10, 50, 24, 3), np.uint8)
    rows = {i: np.zeros(base.shape[:3], bool) for i in range(5)}
    for i, mask in rows.items():
        mask[:, 10 * i:10 * i + 10, :] = True
    visible = {i: np.ones(10, bool) for i in rows}
    for height, frames, expected in [(0, 10, 0), (10, 10, 1), (50, 1, 0), (50, 6, 5)]:
        fx = base.copy()
        fx[:frames, :height, ::5] = 100
        out = assess(fx, base, rows, visible)
        assert sum(v["ok"] for v in out.values()) == expected
    print("ROI self-test OK")
