"""BG3 measurement checks: periodic peaks at 96/128/DPR/unknown periods,
12 phases, single long edges, DOM exclusion, and empty/frozen failure."""
from __future__ import annotations

import numpy as np
import pytest

np = pytest.importorskip("numpy")

from tests.r05b.bg_measurement import (  # noqa: E402
    assess_frames,
    edge_profile,
    free_field_mask,
    long_edge_metrics,
    luminance,
    period_metrics,
    scan_periods,
)


def make_moving_bg(width=480, height=440, phases=12, seed=7,
                   tile_period=None, tile_amp=42.0, single_edge=None,
                   static=False):
    rng = np.random.default_rng(seed)
    base = rng.normal(0, 6, size=(height, width)).astype(np.float32)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    frames = []
    for t in range(phases):
        phase = 2 * np.pi * t / phases
        if static:
            phase = 0.0
        field = 34 + base * 0.45 + 10 * np.sin(xx * 0.022 + phase) + 7 * np.cos(yy * 0.031 - phase)
        if tile_period:
            # Real tile seam: a coherent boundary across the whole frame at a
            # fixed spatial phase (vertical and horizontal tile edges).
            x_edge = (np.mod(xx.astype(np.int32), tile_period) <= 0)
            y_edge = (np.mod(yy.astype(np.int32), tile_period) <= 0)
            field = field + tile_amp * (x_edge | y_edge)
        if single_edge == "vertical":
            field[:, width // 2] += 60
        elif single_edge == "horizontal":
            field[height // 2, :] += 60
        field = np.clip(field, 0, 255)
        rgb = np.stack([field, field * 0.96 + 2, field * 0.9 + 4], axis=-1)
        frames.append(rgb.astype(np.uint8))
    return np.stack(frames)


def test_periodic_tile_detected_96_128_and_dpr():
    for period in (96, 128):
        frames = make_moving_bg(tile_period=period, phases=12)
        out = assess_frames(frames, dpr=1.0)
        assert not out["ok"], f"injected {period}px tile must fail"
        axes = {i["axis"] for i in out["issues"]}
        assert axes == {"x", "y"}, out["issues"]
        assert any(period in i["css_periods"] or i["period"] == period
                   for i in out["issues"]), out["issues"]
        # Both explicit periods are reported, including their DPR scaling.
        for dpr in (2.0, 3.0, 1.25):
            frames_dpr = make_moving_bg(width=760, height=700,
                                        tile_period=period, phases=12, seed=11)
            out_d = assess_frames(frames_dpr, dpr=dpr)
            assert not out_d["ok"], (period, dpr, out_d["issues"])
            explicit = out_d["phases"][0]["axes"]["x"]["explicit"][str(period)]
            assert explicit["period"] == int(round(period * dpr))


def test_unknown_period_24_256_detected_and_random_clean():
    for period in (24, 37, 73, 181, 256):
        # Large periods need at least three interior tile lines on both axes.
        side = 1160 if period >= 181 else 700
        frames = make_moving_bg(width=side, height=side,
                                tile_period=period, phases=12)
        out = assess_frames(frames, dpr=1.0)
        assert not out["ok"], f"injected unknown {period}px period must fail"
        found = any(abs(i["period"] - period) <= 2 for i in out["issues"]
                    if i.get("axis") in ("x", "y"))
        assert found, (period, out["issues"])
    clean = make_moving_bg(width=700, height=440, phases=12)
    out = assess_frames(clean, dpr=1.0)
    assert out["ok"], out["issues"]


def test_twelve_phases_threshold_and_single_long_edge():
    frames = make_moving_bg(tile_period=128, phases=12)
    # 7 bad phases must not satisfy the 8-of-12 stability threshold.
    out7 = assess_frames(frames[:7], phases_required=8)
    assert out7["ok"], "fewer than 8 phases must not trigger periodic failure"
    out8 = assess_frames(frames[:8], phases_required=8)
    assert not out8["ok"], "8 of 12 phases with repeated peaks require review"

    edge_v = make_moving_bg(single_edge="vertical", phases=12)
    out_ev = assess_frames(edge_v, dpr=1.0)
    assert not out_ev["ok"], out_ev["issues"]
    assert any(i["axis"] == "edge" for i in out_ev["issues"]), out_ev["issues"]
    edge_h = make_moving_bg(single_edge="horizontal", phases=12)
    out_eh = assess_frames(edge_h, dpr=1.0)
    assert not out_eh["ok"] and any(i["axis"] == "edge" for i in out_eh["issues"])
    gray = luminance(edge_v[0])
    assert long_edge_metrics(gray, "vertical")["flag"]
    assert not long_edge_metrics(gray, "vertical", threshold=1000)["flag"]


def test_empty_frozen_and_contrast_fail_independently():
    empty = np.zeros((12, 160, 200, 3), dtype=np.uint8)
    out_empty = assess_frames(empty)
    assert not out_empty["ok"] and out_empty["reason"] == "contrast"

    static = make_moving_bg(static=True, phases=12)
    out_static = assess_frames(static)
    assert not out_static["ok"] and out_static["reason"] == "motion"

    frozen = make_moving_bg(phases=12)
    frozen[1:] = frozen[0]
    out_frozen = assess_frames(frozen)
    assert not out_frozen["ok"] and out_frozen["reason"] == "motion"

    # A valid moving field with contrast passes the health gate.
    live = make_moving_bg(phases=12)
    out_live = assess_frames(live)
    assert out_live["ok"] and out_live["contrast_motion"]["ok"]


def test_dom_boxes_excluded_from_seam_detection():
    frames = make_moving_bg(width=480, height=440, phases=12)
    # Inject a real DOM-like card border across many frames; with free-field
    # mask excluding that box it must not be reported as a background seam.
    y0, x0, y1, x1 = 30, 20, 290, 460
    boxed = frames.copy()
    boxed[:, y0:y1, x0:x0 + 1, :] = 200
    boxed[:, y0:y1, x1:x1 + 1, :] = 200
    boxed[:, y0:y0 + 1, x0:x1, :] = 200
    boxed[:, y1:y1 + 1, x0:x1, :] = 200
    unmasked = assess_frames(boxed)
    assert not unmasked["ok"], "unmasked DOM border is expected to look like an edge"
    mask = free_field_mask((440, 480), boxes=[(x0, y0, x1, y1)], margin=3)
    masked = assess_frames(boxed, mask=mask)
    assert masked["ok"], masked["issues"]
    # Direct profile/edge helpers also respect the free-field mask.
    gray = luminance(boxed[0])
    assert long_edge_metrics(gray, "vertical")["flag"]
    assert not long_edge_metrics(gray, "vertical", mask)["flag"]
    assert edge_profile(gray, "x", mask).size == 479
