"""Typed chart renderer: verified numeric rows -> deterministic PNG artifact.

No generative image model is involved and no arbitrary code from the model is
executed: the caller passes structured series/points, the renderer validates
numbers and draws axes/bars/lines with labels, units and legend.
"""
from __future__ import annotations

import math
import struct
import zlib
from typing import Any, Mapping

_FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01111", "10000", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "J": ("00111", "00010", "00010", "00010", "10010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "11110", "10001", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00110", "00110"),
    ",": ("00000", "00000", "00000", "00000", "00110", "00100", "01000"),
    ":": ("00000", "00110", "00110", "00000", "00110", "00110", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "%": ("11001", "11010", "00010", "00100", "01000", "01011", "10011"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    "_": ("00000", "00000", "00000", "00000", "00000", "00000", "11111"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "?": ("01110", "10001", "00001", "00110", "00100", "00000", "00100"),
}
_PALETTE = ((31, 119, 180), (255, 127, 14), (44, 160, 44),
            (214, 39, 40), (148, 103, 189), (140, 86, 75))


def _text_ascii(value: Any) -> str:
    text = str(value or "")
    try:
        from cyrtranslit import to_latin
        text = to_latin(text)
    except Exception:
        pass
    allowed = []
    for ch in text.upper():
        allowed.append(ch if ch in _FONT else " ")
    return "".join(allowed)


class _Canvas:
    def __init__(self, width: int, height: int):
        self.width = int(width)
        self.height = int(height)
        self.buf = bytearray([255] * (self.width * self.height * 3))

    def pixel(self, x: int, y: int, color) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            i = (y * self.width + x) * 3
            self.buf[i:i + 3] = bytes(color)

    def rect(self, x0, y0, x1, y1, color, fill=True) -> None:
        x0, x1 = sorted((int(x0), int(x1)))
        y0, y1 = sorted((int(y0), int(y1)))
        if fill:
            for y in range(max(0, y0), min(self.height, y1 + 1)):
                for x in range(max(0, x0), min(self.width, x1 + 1)):
                    self.pixel(x, y, color)
        else:
            for x in range(x0, x1 + 1):
                self.pixel(x, y0, color)
                self.pixel(x, y1, color)
            for y in range(y0, y1 + 1):
                self.pixel(x0, y, color)
                self.pixel(x1, y, color)

    def line(self, x0, y0, x1, y1, color) -> None:
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            self.pixel(x0, y0, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def text(self, x: int, y: int, value: Any, color=(30, 30, 30),
             scale: int = 2) -> None:
        text = _text_ascii(value)
        cursor = int(x)
        for ch in text:
            glyph = _FONT.get(ch, _FONT[" "])
            for row, bits in enumerate(glyph):
                for col, bit in enumerate(bits):
                    if bit == "1":
                        for sy in range(scale):
                            for sx in range(scale):
                                self.pixel(cursor + col * scale + sx,
                                           int(y) + row * scale + sy, color)
            cursor += 6 * scale

    def png(self) -> bytes:
        raw = bytearray()
        stride = self.width * 3
        for y in range(self.height):
            raw.append(0)
            raw.extend(self.buf[y * stride:(y + 1) * stride])

        def chunk(tag: bytes, data: bytes) -> bytes:
            return (struct.pack(">I", len(data)) + tag + data +
                    struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
                chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
                chunk(b"IEND", b""))


def _unit_key(value: Any) -> str:
    """Formal unit equality key: whitespace/case only, never a synonym map."""
    return " ".join(str(value or "").strip().split()).casefold()


def _resolve_units(top_unit_raw: Any,
                   series_unit_raw: list[Any]) -> tuple[str, list[str], str]:
    """Return (common_axis_unit, per_series_effective_units, error).

    Scale integrity: incomparable units must never share one numeric axis.
    A shared top-level unit is inherited by series without
    an explicit unit; two explicit/unknown units are a conflict rather than a
    silent common scale.  Unit strings are compared literally (casefold +
    whitespace only), never through a synonym/phrase dictionary.
    """
    top_unit = str(top_unit_raw or "").strip()
    top_key = _unit_key(top_unit)
    keys = [_unit_key(item) for item in series_unit_raw]
    if top_key:
        if any(key and key != top_key for key in keys):
            return "", [], "chart_unit_conflict"
        effective = [str(item or "").strip() or top_unit
                     for item in series_unit_raw]
        return top_unit, effective, ""
    nonempty = {key for key in keys if key}
    nonempty_units = [str(item or "").strip()
                      for item in series_unit_raw if _unit_key(item)]
    if len(nonempty) > 1:
        return "", [], "chart_unit_conflict"
    if len(nonempty) == 1:
        common = nonempty_units[0]
        # Unlabelled series beside a labelled one are not proven to share its
        # scale; refuse instead of guessing a common unit.
        if any(not key for key in keys) and len(keys) > 1:
            return "", [], "chart_unit_conflict"
        effective = [str(item or "").strip() or common
                     for item in series_unit_raw]
        return common, effective, ""
    return "", ["" for _ in keys], ""


def normalize_spec(raw: Any) -> tuple[dict | None, str]:
    if not isinstance(raw, Mapping):
        return None, "invalid_chart"
    chart_type = str(raw.get("chart_type") or raw.get("type") or "bar").lower()
    if chart_type not in ("bar", "line"):
        return None, "invalid_chart_type"
    series_raw = raw.get("series")
    if series_raw is None and isinstance(raw.get("points"), (list, tuple)):
        series_raw = [{"label": raw.get("label") or "data",
                       "points": raw.get("points")}]
    if not isinstance(series_raw, (list, tuple)) or not series_raw:
        return None, "chart_series_required"
    for item in series_raw:
        if not isinstance(item, Mapping):
            return None, "invalid_series"
    common_unit, effective_units, unit_error = _resolve_units(
        raw.get("unit"),
        [item.get("unit") for item in series_raw])
    if unit_error:
        return None, unit_error
    series = []
    for index, item in enumerate(series_raw):
        points_raw = item.get("points") or item.get("values") or ()
        points = []
        if isinstance(points_raw, (list, tuple)):
            for point in points_raw:
                if isinstance(point, Mapping):
                    x = point.get("x", point.get("label"))
                    has_y = "y" in point or "value" in point
                    y = point.get("y", point.get("value"))
                    source = str(point.get("source") or "")
                elif isinstance(point, (list, tuple)) and len(point) >= 2:
                    x, y = point[0], point[1]
                    has_y = True
                    source = ""
                else:
                    return None, "invalid_chart_point"
                missing = (not has_y or y is None
                           or (isinstance(y, str) and not y.strip()))
                y_num = None
                if not missing:
                    if isinstance(y, bool):
                        return None, "invalid_chart_value"
                    try:
                        y_num = float(y)
                    except (TypeError, ValueError):
                        return None, "invalid_chart_value"
                    if not math.isfinite(y_num):
                        return None, "invalid_chart_value"
                entry = {
                    "x": str(x if x is not None else len(points) + 1),
                    "y": y_num,
                    "source": source,
                }
                if missing:
                    entry["missing"] = True
                points.append(entry)
        if not points or not any(not p.get("missing") for p in points):
            return None, "chart_points_required"
        series.append({
            "label": str(item.get("label") or item.get("name")
                         or f"series {index + 1}"),
            "unit": effective_units[index],
            "points": points,
        })
    return {
        "chart_type": chart_type,
        "title": str(raw.get("title") or ""),
        "x_label": str(raw.get("x_label") or raw.get("x_axis") or ""),
        "y_label": str(raw.get("y_label") or raw.get("y_axis") or ""),
        "unit": common_unit,
        "series": series,
    }, ""


def render_png(spec: Mapping[str, Any], *, width: int = 960,
               height: int = 600) -> bytes:
    spec = dict(spec)
    raw_series = spec.get("series")
    if not isinstance(raw_series, (list, tuple)) or not raw_series:
        raise ValueError("chart_series_required")
    for item in raw_series:
        if not isinstance(item, Mapping):
            raise ValueError("invalid_series")
    common_unit, effective_units, unit_error = _resolve_units(
        spec.get("unit"),
        [item.get("unit") for item in raw_series])
    if unit_error:
        raise ValueError(unit_error)
    spec["series"] = [
        {**dict(item), "unit": effective_units[index]}
        for index, item in enumerate(raw_series)]
    spec["unit"] = common_unit or str(spec.get("unit") or "").strip()
    width = max(320, int(width))
    height = max(240, int(height))
    canvas = _Canvas(width, height)
    all_y = [float(p["y"]) for s in spec["series"] for p in s["points"]
             if p.get("y") is not None and not p.get("missing")]
    if not all_y:
        raise ValueError("chart_points_required")
    y_min = min(min(all_y), 0.0)
    y_max = max(all_y)
    if y_max == y_min:
        y_max = y_min + 1.0
    pad = (y_max - y_min) * 0.08
    y_min = y_min - pad if y_min < 0 else y_min
    y_max = y_max + pad
    left, right, top, bottom = 90, 40, 70, 90
    plot_w = width - left - right
    plot_h = height - top - bottom
    # Title and axis labels.
    if spec["title"]:
        canvas.text(left, 22, spec["title"], scale=2)
    canvas.line(left, top, left, top + plot_h, (40, 40, 40))
    canvas.line(left, top + plot_h, left + plot_w, top + plot_h, (40, 40, 40))
    for tick in range(5):
        value = y_min + (y_max - y_min) * tick / 4
        y = int(top + plot_h - (value - y_min) / (y_max - y_min) * plot_h)
        canvas.line(left - 6, y, left, y, (40, 40, 40))
        canvas.text(max(2, left - 80), y - 5, f"{value:.2f}", scale=1)
    unit = spec["unit"] or next((s["unit"] for s in spec["series"]
                                 if s.get("unit")), "")
    y_label = (spec["y_label"] + (f" ({unit})" if unit else "")).strip()
    if y_label:
        canvas.text(left, top - 18, y_label, scale=1)
    x_labels = []
    for s in spec["series"]:
        for p in s["points"]:
            if p["x"] not in x_labels:
                x_labels.append(p["x"])
    if spec["x_label"]:
        canvas.text(left, height - 28, spec["x_label"], scale=1)
    if x_labels:
        step = max(1, len(x_labels) // 7)
        for idx, label in enumerate(x_labels):
            if idx % step != 0 and idx != len(x_labels) - 1:
                continue
            x = int(left + (plot_w * (idx + 0.5) / max(1, len(x_labels))))
            canvas.text(x - 10, top + plot_h + 10, label, scale=1)
    # Series (bar groups or line per series).
    groups = max(1, len(x_labels))
    group_w = plot_w / groups
    if spec["chart_type"] == "bar":
        bar_count = max(1, len(spec["series"]))
        bar_w = max(2, int(group_w * 0.75 / bar_count))
        for s_idx, series in enumerate(spec["series"]):
            color = _PALETTE[s_idx % len(_PALETTE)]
            for p in series["points"]:
                if p.get("y") is None or p.get("missing"):
                    continue
                try:
                    g_idx = x_labels.index(p["x"])
                except ValueError:
                    continue
                x_center = left + group_w * (g_idx + 0.5)
                x0 = int(x_center - (bar_count * bar_w) / 2 + s_idx * bar_w)
                zero_y = top + plot_h - (0 - y_min) / (y_max - y_min) * plot_h
                y = top + plot_h - (p["y"] - y_min) / (y_max - y_min) * plot_h
                canvas.rect(x0, min(y, zero_y), x0 + bar_w - 2,
                            max(y, zero_y), color)
    else:
        for s_idx, series in enumerate(spec["series"]):
            color = _PALETTE[s_idx % len(_PALETTE)]
            segments: list[list[tuple[int, int]]] = []
            current: list[tuple[int, int]] = []
            previous_g_idx: int | None = None
            for p in series["points"]:
                if p.get("y") is None or p.get("missing"):
                    if current:
                        segments.append(current)
                        current = []
                    previous_g_idx = None
                    continue
                try:
                    g_idx = x_labels.index(p["x"])
                except ValueError:
                    continue
                if previous_g_idx is not None and g_idx != previous_g_idx + 1:
                    if current:
                        segments.append(current)
                        current = []
                x = int(left + group_w * (g_idx + 0.5))
                y = int(top + plot_h - (p["y"] - y_min) / (y_max - y_min) * plot_h)
                current.append((x, y))
                canvas.rect(x - 3, y - 3, x + 3, y + 3, color)
                previous_g_idx = g_idx
            if current:
                segments.append(current)
            for segment in segments:
                for a, b in zip(segment, segment[1:]):
                    canvas.line(a[0], a[1], b[0], b[1], color)
    # Legend.
    lx = left
    ly = height - 22
    for s_idx, series in enumerate(spec["series"]):
        color = _PALETTE[s_idx % len(_PALETTE)]
        canvas.rect(lx, ly, lx + 12, ly + 10, color)
        canvas.text(lx + 18, ly - 2, series["label"], scale=1)
        lx += 190
    return canvas.png()


__all__ = ["normalize_spec", "render_png"]
