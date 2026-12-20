#!/usr/bin/env python3
"""Recompute open-frame alpha region metrics from saved canvas PNG frames.

Canvas PNG frames are written by probe_r0403.py at the first visible rAF.
Pure stdlib PNG decode (RGBA8 non-interlaced from canvas.toDataURL).
"""
from __future__ import annotations
import json, pathlib, struct, sys, zlib


def read_png_rgba(path: pathlib.Path):
    data = path.read_bytes()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not png')
    pos = 8
    width = height = bit = ctype = interlace = None
    idat = []
    while pos + 8 <= len(data):
        ln = struct.unpack('>I', data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b'IHDR':
            width, height, bit, ctype, _c, _f, interlace = struct.unpack('>IIBBBBB', body)
        elif typ == b'IDAT':
            idat.append(body)
        elif typ == b'IEND':
            break
    if bit != 8 or interlace != 0:
        raise ValueError(f'unsupported png bit={bit} interlace={interlace}')
    if ctype == 6:
        ch = 4
    elif ctype == 2:
        ch = 3
    elif ctype == 0:
        ch = 1
    else:
        raise ValueError(f'unsupported ctype {ctype}')
    raw = zlib.decompress(b''.join(idat))
    stride = width * ch
    out = bytearray(width * height * ch)
    prev = bytearray(stride)
    p = 0
    for y in range(height):
        f = raw[p]; p += 1
        row = bytearray(raw[p:p + stride]); p += stride
        for i in range(stride):
            a = row[i - ch] if i >= ch else 0
            b = prev[i]
            c = prev[i - ch] if i >= ch else 0
            if f == 1:
                row[i] = (row[i] + a) & 255
            elif f == 2:
                row[i] = (row[i] + b) & 255
            elif f == 3:
                row[i] = (row[i] + ((a + b) >> 1)) & 255
            elif f == 4:
                pa = abs(b - c); pb = abs(a - c); pc = abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 255
            elif f != 0:
                raise ValueError(f'bad filter {f}')
        out[y * stride:(y + 1) * stride] = row
        prev = row
    return width, height, ch, out


def region_counts(frame, canvas_rect, target_rect, ch, w, h, cvw, cvh):
    if not target_rect or not canvas_rect or canvas_rect[2] <= 0 or canvas_rect[3] <= 0:
        return None
    cr = canvas_rect
    x0 = max(0, int((target_rect[0] - cr[0]) / cr[2] * cvw))
    y0 = max(0, int((target_rect[1] - cr[1]) / cr[3] * cvh))
    x1 = min(cvw, int((target_rect[0] + target_rect[2] - cr[0]) / cr[2] * cvw + 0.999999))
    y1 = min(cvh, int((target_rect[1] + target_rect[3] - cr[1]) / cr[3] * cvh + 0.999999))
    x1 = max(0, min(cvw, x1)); y1 = max(0, min(cvh, y1))
    if x1 <= x0 or y1 <= y0:
        return {'any': 0, 'bright': 0, 'total': 0}
    any_n = bright = total = 0
    for y in range(y0, y1):
        row = y * cvw * ch
        for x in range(x0, x1):
            total += 1
            a = frame[row + x * ch + (3 if ch == 4 else 0)]
            if a > 10: any_n += 1
            if a > 100: bright += 1
    return {'any': any_n, 'bright': bright, 'total': total}


def attach(ev: pathlib.Path, tag: str):
    path = ev / 'raw' / f'probe_{tag}.json'
    if not path.exists():
        return
    rep = json.loads(path.read_text())
    updated = []
    for w, run in rep.get('widths', {}).items():
        frame_info = run.get('open_frame') or {}
        rel = frame_info.get('canvas_frame')
        if not rel:
            continue
        fp = ev / rel
        if not fp.exists():
            continue
        fw, fh, ch, bytes_ = read_png_rgba(fp)
        mid = run.get('open_mid') or {}
        eff = mid.get('effect') or {}
        canvas_rect = eff.get('canvasRect')
        panel = mid.get('panel') or {}
        trig = mid.get('trigger')
        any_n = bright = 0
        for i in range(0, len(bytes_), ch):
            a = bytes_[i + (3 if ch == 4 else 0)]
            if a > 10: any_n += 1
            if a > 100: bright += 1
        pixels = {
            'source': 'open_frame_png',
            'any': any_n, 'bright': bright, 'sampled': fw * fh,
            'pixelSize': [fw, fh],
            'inPanel': region_counts(bytes_, canvas_rect, panel.get('rect'), ch, fw, fh, fw, fh),
            'inTrigger': region_counts(bytes_, canvas_rect, trig, ch, fw, fh, fw, fh),
        }
        if eff:
            eff['pixels'] = pixels
        frame_info['pixels'] = pixels
        updated.append(w)
    path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + '\n')
    print(tag, 'updated widths', updated)


if __name__ == '__main__':
    ev = pathlib.Path(__file__).resolve().parents[1]
    for tag in (sys.argv[1:] or ['before', 'after']):
        attach(ev, tag)
