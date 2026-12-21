"""Minimal dependency-light PNG RGB decoder for R05B frame analysis.

Uses ImageMagick `convert` when available (fast), else a pure-Python 8-bit
non-interlaced PNG decoder (RGB/RGBA) from the project's existing evidence
scripts. Returns numpy uint8 [h,w,3].
"""
from __future__ import annotations
import shutil
import struct
import subprocess
import tempfile
import zlib
import numpy as np


def _decode_pure(data: bytes) -> np.ndarray:
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not png"
    pos = 8
    width = height = color = None
    idat = bytearray()
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, depth, color, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk)
            assert depth == 8 and interlace == 0, "unsupported png"
        elif ctype == b"IDAT":
            idat += chunk
        elif ctype == b"IEND":
            break
    raw = zlib.decompress(bytes(idat))
    bpp = 4 if color == 6 else 3
    stride = width * bpp
    out = bytearray(width * height * bpp)
    prev = bytearray(stride)
    ip = 0
    for y in range(height):
        f = raw[ip]
        ip += 1
        line = bytearray(raw[ip:ip + stride])
        ip += stride
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        out[y * stride:(y + 1) * stride] = line
        prev = line
    arr = np.frombuffer(bytes(out), dtype=np.uint8).reshape(height, width, bpp)
    return arr[:, :, :3].copy()


def decode_png_bytes(data: bytes) -> np.ndarray:
    conv = shutil.which("convert")
    if conv:
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            f.write(data)
            f.flush()
            p = subprocess.run([conv, f.name, "-depth", "8", "rgb:-"],
                               capture_output=True)
        if p.returncode == 0 and len(p.stdout) % 3 == 0 and p.stdout:
            # Width is needed to reshape: read IHDR.
            w, h = struct.unpack(">II", data[16:24])
            arr = np.frombuffer(p.stdout, dtype=np.uint8)
            if arr.size == w * h * 3:
                return arr.reshape(h, w, 3).copy()
    return _decode_pure(data)


def decode_png(path) -> np.ndarray:
    with open(path, "rb") as f:
        return decode_png_bytes(f.read())
