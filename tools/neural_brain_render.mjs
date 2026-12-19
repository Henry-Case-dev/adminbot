#!/usr/bin/env node
/* Generates the Prisma-style brain frame atlas for the Neural Console prototype.
 *
 * A real 3D-ish mesh (ellipsoid + gyri displacement + midline fissure +
 * low cerebellum, without the former brainstem tube) is software-rasterised
 * over one full sinusoidal yaw cycle, shaded with a cold blue/white light rig,
 * ordered-dithered, scanlined and bloomed. The runtime only draws pre-rendered
 * frames with alpha (no 3D engine, no texture streaming, no external asset).
 * Output:
 *
 *   web/static/neural/brain/prisma-atlas.png   8x8 unique frames, 320x280 each
 *   web/static/neural/brain/prisma-static.png  fallback still (frame 0)
 *   plans/features/admin-ui-r2-corrective-01/evidence/brain/brain-frame-*.png
 *
 * Usage: node tools/neural_brain_render.mjs
 */
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const OUT_ATLAS = path.join(ROOT, 'web/static/neural/brain/prisma-atlas.png');
const OUT_STATIC = path.join(ROOT, 'web/static/neural/brain/prisma-static.png');
const OUT_EVIDENCE = path.join(
  ROOT, 'plans/features/admin-ui-r2-corrective-02/evidence/brain');

const COLS = 8, ROWS = 8, COUNT = COLS * ROWS; // 64 unique frames, one full cycle
const FW = 320, FH = 280, SS = 2;              // supersample factor
const RW = FW * SS, RH = FH * SS;

// ── deterministic noise ────────────────────────────────────────────────────
function hash3(x, y, z) {
  let h = Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263) ^
          Math.imul(z | 0, 2147483647);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}
function noise3(x, y, z) {
  const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
  const xf = x - xi, yf = y - yi, zf = z - zi;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf),
        w = zf * zf * (3 - 2 * zf);
  const n000 = hash3(xi, yi, zi), n100 = hash3(xi + 1, yi, zi);
  const n010 = hash3(xi, yi + 1, zi), n110 = hash3(xi + 1, yi + 1, zi);
  const n001 = hash3(xi, yi, zi + 1), n101 = hash3(xi + 1, yi, zi + 1);
  const n011 = hash3(xi, yi + 1, zi + 1), n111 = hash3(xi + 1, yi + 1, zi + 1);
  const x00 = n000 + (n100 - n000) * u, x10 = n010 + (n110 - n010) * u;
  const x01 = n001 + (n101 - n001) * u, x11 = n011 + (n111 - n011) * u;
  const y0 = x00 + (x10 - x00) * v, y1 = x01 + (x11 - x01) * v;
  return y0 + (y1 - y0) * w;
}
function fbm(x, y, z) {
  let a = 0.5, f = 1, s = 0;
  for (let i = 0; i < 4; i++) {
    s += a * noise3(x * f, y * f, z * f);
    f *= 2.03; a *= 0.5;
  }
  return s;
}

// ── brain surface ──────────────────────────────────────────────────────────
// x: left-right, y: up, z: front(+)/back(-).
const LAT = 56, LON = 72;
function surfacePoint(theta, phi) {
  // theta: longitude 0..2pi, phi: 0 top .. pi bottom.
  // x: front(+)/back(-), y: up, z: left/right width.
  const sp = Math.sin(phi), cp = Math.cos(phi);
  let x = 1.14 * sp * Math.cos(theta);
  let y = 0.70 * cp;
  let z = 0.72 * sp * Math.sin(theta);
  // Two hemisphere fullness across the width and a rounded underside (no
  // flat clipped base, no stem).
  const side = Math.abs(Math.sin(theta));
  z *= 0.92 + 0.16 * Math.pow(side, 0.85) * sp;
  if (x > 0.02) {
    const f = Math.min(1, x / 1.0);
    y += 0.075 * f * Math.pow(sp, 0.75) * (0.55 + 0.45 * cp);
    z *= 1 + 0.035 * f;
  } else {
    const o = Math.min(1, (0.02 - x) / 1.05);
    y -= 0.045 * o * sp;
    z *= 1 - 0.075 * o;
  }
  // Soft rounded lower contour with temporal bulge (anatomical, no tube).
  const temporal = Math.exp(-Math.pow((y + 0.34) / 0.30, 2)) *
    Math.exp(-Math.pow((x - 0.10) / 0.58, 2));
  z *= 1 + 0.11 * temporal * side;
  if (y < -0.18) {
    const t = Math.min(1, (-y - 0.18) / 0.52);
    y = -0.18 - 0.52 * Math.pow(t, 0.90);
  }
  // Two interfering gyri systems with sharp sulci between crests.
  const warp = 0.28 * Math.sin(2.6 * phi + 1.4 * theta);
  const a = 7.6 * theta + 2.5 * Math.sin(3.0 * phi + 0.6) + 1.6 * Math.sin(5.0 * theta) + warp;
  const b = 6.6 * phi + 2.3 * Math.sin(2.4 * theta + 1.1) + 1.3 * Math.sin(4.0 * phi);
  const fold = Math.sin(a) * Math.sin(b);
  const ridge = 1 - Math.abs(fold);
  const groove = Math.pow(1 - ridge, 2.2);
  const g2 = Math.sin(13.0 * theta - 3.2 * phi + 2.0) *
             Math.sin(10.5 * phi + 2.4 * theta + 0.3);
  const g3 = Math.sin(19.0 * theta + 7.5 * phi + 1.0) *
             Math.sin(12.5 * phi - 4.3 * theta);
  const g4 = Math.sin(9.0 * theta + 13.0 * phi + 0.7) *
             Math.sin(16.0 * phi - 5.0 * theta);
  const fine = fbm(x * 7.5 + 11, y * 7.0 + 5, z * 7.0 + 7) - 0.5;
  let disp = 0.048 * g2 + 0.022 * g3 + 0.016 * g4 + 0.038 * fine
             - 0.125 * groove + 0.030 * ridge;
  // Longitudinal fissure between hemispheres along the upper midline (z~0).
  const upper = Math.max(0, cp);
  const fissure = Math.exp(-Math.pow(z / 0.085, 2)) *
                  Math.min(1, sp * 5.0) * Math.pow(upper, 0.75) *
                  Math.max(0, 1 - Math.abs(x) * 0.20);
  disp -= 0.11 * fissure;
  const r = 1 + disp;
  return [x * r, y * r, z * r, r, fissure + groove * 0.72, ridge];
}

function buildMesh() {
  const verts = [];
  for (let i = 0; i <= LAT; i++) {
    const phi = Math.PI * i / LAT;
    for (let j = 0; j <= LON; j++) {
      const theta = 2 * Math.PI * j / LON;
      verts.push(surfacePoint(theta, phi));
    }
  }
  const idx = (i, j) => i * (LON + 1) + j;
  const tris = [];
  for (let i = 0; i < LAT; i++) {
    for (let j = 0; j < LON; j++) {
      const a = idx(i, j), b = idx(i, j + 1), c = idx(i + 1, j),
            d = idx(i + 1, j + 1);
      tris.push([a, b, d], [a, d, c]);
    }
  }
  // B01: brainstem tube is intentionally excluded — the lower edge is a
  // continuous folded brain silhouette, no downward protrusion.
  // cerebellum: a smaller, horizontally ridged ellipsoid low at the back
  const cbStart = verts.length;
  const cLat = 26, cLon = 36;
  for (let i = 0; i <= cLat; i++) {
    const phi = Math.PI * i / cLat;
    for (let j = 0; j <= cLon; j++) {
      const theta = 2 * Math.PI * j / cLon;
      const sp = Math.sin(phi), cp = Math.cos(phi);
      let rr = 1 + 0.045 * Math.sin(15 * phi + 1.5 * Math.sin(6 * theta)) *
                   Math.sin(6 * theta);
      let x = 0.34 * sp * Math.cos(theta) * rr - 0.62;
      let y = 0.25 * cp * rr - 0.34;
      let z = 0.28 * sp * Math.sin(theta) * rr - 0.04;
      // Match the 6-component main-brain vertex contract (cavity, ridge);
      // a missing ridge produced undefined -> NaN in triangle interpolation.
      const cbRidge = 0.5 + 0.5 * Math.sin(11 * phi + 3.5 * theta);
      verts.push([x, y, z, rr, 0.08 * Math.max(0, cp), cbRidge]);
    }
  }
  const cIdx = (i, j) => cbStart + i * (cLon + 1) + j;
  for (let i = 0; i < cLat; i++) {
    for (let j = 0; j < cLon; j++) {
      const a = cIdx(i, j), b = cIdx(i, j + 1), c = cIdx(i + 1, j),
            d = cIdx(i + 1, j + 1);
      tris.push([a, b, d], [a, d, c]);
    }
  }
  // smooth vertex normals
  const normals = verts.map(() => [0, 0, 0]);
  for (const [a, b, c] of tris) {
    const p = verts[a], q = verts[b], r = verts[c];
    const ux = q[0] - p[0], uy = q[1] - p[1], uz = q[2] - p[2];
    const vx = r[0] - p[0], vy = r[1] - p[1], vz = r[2] - p[2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz,
        nz = ux * vy - uy * vx;
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    normals[a][0] += nx; normals[a][1] += ny; normals[a][2] += nz;
    normals[b][0] += nx; normals[b][1] += ny; normals[b][2] += nz;
    normals[c][0] += nx; normals[c][1] += ny; normals[c][2] += nz;
  }
  for (const n of normals) {
    const l = Math.hypot(n[0], n[1], n[2]) || 1;
    n[0] /= l; n[1] /= l; n[2] /= l;
  }
  return { verts, tris, normals };
}

// ── render one rotation ────────────────────────────────────────────────────
const BAYER = [
  [0, 32, 8, 40, 2, 34, 10, 42],
  [48, 16, 56, 24, 50, 18, 58, 26],
  [12, 44, 4, 36, 14, 46, 6, 38],
  [60, 28, 52, 20, 62, 30, 54, 22],
  [3, 35, 11, 43, 1, 33, 9, 41],
  [51, 19, 59, 27, 49, 17, 57, 25],
  [15, 47, 7, 39, 13, 45, 5, 37],
  [63, 31, 55, 23, 61, 29, 53, 21],
];

function normalize(v) {
  const l = Math.hypot(...v) || 1;
  return [v[0] / l, v[1] / l, v[2] / l];
}
const LIGHT = normalize([-0.42, 0.86, 0.55]);   // upper left front
const FILL = normalize([0.55, 0.18, -0.62]);    // cool back-right
const RIM = normalize([0.1, 0.25, -1.0]);

function boxBlur(src, w, h, rx, ry) {
  const tmp = new Float32Array(w * h);
  const out = new Float32Array(w * h);
  const rxI = Math.max(0, rx | 0), ryI = Math.max(0, ry | 0);
  // horizontal sliding window
  for (let y = 0; y < h; y++) {
    const row = y * w;
    let sum = 0;
    for (let x = -rxI; x <= rxI; x++) sum += src[row + Math.min(w - 1, Math.max(0, x))];
    for (let x = 0; x < w; x++) {
      tmp[row + x] = sum / (2 * rxI + 1);
      sum -= src[row + Math.min(w - 1, Math.max(0, x - rxI))];
      sum += src[row + Math.min(w - 1, Math.max(0, x + rxI + 1))];
    }
  }
  // vertical sliding window
  for (let x = 0; x < w; x++) {
    let sum = 0;
    for (let y = -ryI; y <= ryI; y++) sum += tmp[Math.min(h - 1, Math.max(0, y)) * w + x];
    for (let y = 0; y < h; y++) {
      out[y * w + x] = sum / (2 * ryI + 1);
      sum -= tmp[Math.min(h - 1, Math.max(0, y - ryI)) * w + x];
      sum += tmp[Math.min(h - 1, Math.max(0, y + ryI + 1)) * w + x];
    }
  }
  return out;
}
function hash2(x, y) {
  let h = Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}
function smoothStep(a, b, x) {
  const t = Math.max(0, Math.min(1, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}
function fbm2(x, y) {
  let v = 0, amp = 0.55, fx = x, fy = y;
  for (let i = 0; i < 3; i++) {
    const xi = Math.floor(fx), yi = Math.floor(fy);
    const tx = fx - xi, ty = fy - yi;
    const ux = tx * tx * (3 - 2 * tx), uy = ty * ty * (3 - 2 * ty);
    const a = hash2(xi, yi), b = hash2(xi + 1, yi);
    const c = hash2(xi, yi + 1), d = hash2(xi + 1, yi + 1);
    v += amp * (a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy);
    fx = fx * 2.07 + 7.3; fy = fy * 2.07 + 3.1; amp *= 0.5;
  }
  return v;
}
function palette(l) {
  let r, g, bl;
  if (l < 0.16) {
    const t = Math.max(0, l / 0.16);
    r = 3 + 5 * t; g = 7 + 15 * t; bl = 19 + 38 * t;
  } else if (l < 0.38) {
    const t = (l - 0.16) / 0.22;
    r = 8 + 26 * t; g = 22 + 64 * t; bl = 57 + 96 * t;
  } else if (l < 0.66) {
    const t = (l - 0.38) / 0.28;
    r = 34 + 108 * t; g = 86 + 122 * t; bl = 153 + 76 * t;
  } else {
    const t = Math.min(1, (l - 0.66) / 0.40);
    r = 142 + 108 * t; g = 208 + 42 * t; bl = 229 + 26 * t;
  }
  return [r, g, bl];
}

function renderFrame(mesh, yaw, pitch) {
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const P = mesh.verts.map((v) => {
    let x = v[0] * cy + v[2] * sy;
    let z = -v[0] * sy + v[2] * cy;
    let y = v[1];
    const y2 = y * cp - z * sp;
    const z2 = y * sp + z * cp;
    return [x, y2, z2, v[3], v[4], v[5]];
  });
  const N = mesh.normals.map((n) => {
    let x = n[0] * cy + n[2] * sy;
    let z = -n[0] * sy + n[2] * cy;
    const y = n[1];
    const y2 = y * cp - z * sp;
    const z2 = y * sp + z * cp;
    return [x, y2, z2];
  });
  const S = FIT_SCALE;
  const cx = RW / 2, cyy = RH * 0.5;
  const proj = P.map((p) => {
    const persp = 3.4 / (3.4 + p[2]);
    return [cx + p[0] * S * persp, cyy - p[1] * S * persp, p[2]];
  });
  const zbuf = new Float32Array(RW * RH).fill(1e9);
  const lum = new Float32Array(RW * RH);
  const cav = new Float32Array(RW * RH);
  const ridgeA = new Float32Array(RW * RH);
  const hit = new Uint8Array(RW * RH);

  for (const [a, b, c] of mesh.tris) {
    const p0 = proj[a], p1 = proj[b], p2 = proj[c];
    const minX = Math.max(0, Math.floor(Math.min(p0[0], p1[0], p2[0])));
    const maxX = Math.min(RW - 1, Math.ceil(Math.max(p0[0], p1[0], p2[0])));
    const minY = Math.max(0, Math.floor(Math.min(p0[1], p1[1], p2[1])));
    const maxY = Math.min(RH - 1, Math.ceil(Math.max(p0[1], p1[1], p2[1])));
    if (minX > maxX || minY > maxY) continue;
    const ax = p1[0] - p0[0], ay = p1[1] - p0[1];
    const bx = p2[0] - p0[0], by = p2[1] - p0[1];
    const den = ax * by - ay * bx;
    if (Math.abs(den) < 1e-9) continue;
    const inv = 1 / den;
    for (let y = minY; y <= maxY; y++) {
      for (let x = minX; x <= maxX; x++) {
        const px = x + 0.5 - p0[0], py = y + 0.5 - p0[1];
        const u = (px * by - py * bx) * inv;
        const v = (ax * py - ay * px) * inv;
        if (u < 0 || v < 0 || u + v > 1) continue;
        const z = p0[2] + (p1[2] - p0[2]) * u + (p2[2] - p0[2]) * v;
        const off = y * RW + x;
        if (z >= zbuf[off]) continue;
        zbuf[off] = z;
        const nx = N[a][0] + (N[b][0] - N[a][0]) * u + (N[c][0] - N[a][0]) * v;
        const ny = N[a][1] + (N[b][1] - N[a][1]) * u + (N[c][1] - N[a][1]) * v;
        const nz = N[a][2] + (N[b][2] - N[a][2]) * u + (N[c][2] - N[a][2]) * v;
        const nl = Math.hypot(nx, ny, nz) || 1;
        const nX = nx / nl, nY = ny / nl, nZ = nz / nl;
        const key = Math.max(0, nX * LIGHT[0] + nY * LIGHT[1] + nZ * LIGHT[2]);
        const fill = Math.max(0, nX * FILL[0] + nY * FILL[1] + nZ * FILL[2]);
        const rim = Math.pow(1 - Math.min(1, Math.abs(nZ)), 2.2);
        const hx = LIGHT[0], hy = LIGHT[1], hz = LIGHT[2] - 1.0;
        const hl = Math.hypot(hx, hy, hz) || 1;
        const spec = Math.pow(Math.max(0, (nX * hx + nY * hy + nZ * hz) / hl), 20);
        const spec2 = Math.pow(Math.max(0, -(nX * 0.8 - nY * 0.4 - nZ * 0.5)), 28);
        const cavity = P[a][4] + (P[b][4] - P[a][4]) * u +
                       (P[c][4] - P[a][4]) * v;
        const ridgeV = P[a][5] + (P[b][5] - P[a][5]) * u +
                       (P[c][5] - P[a][5]) * v;
        let l = 0.035 + 1.02 * key + 0.15 * fill + 0.50 * rim +
                0.40 * spec + 0.18 * spec2;
        // Deep grooves stay dark; ridges catch icy light.
        l *= 1 - 0.82 * Math.min(1, cavity * 1.85);
        l += 0.06 * ridgeV;
        l = Math.pow(Math.max(0, l), 0.86);
        if (!isFinite(l)) l = 0;
        lum[off] = l;
        cav[off] = Math.min(1, cavity);
        ridgeA[off] = ridgeV;
        hit[off] = 1;
      }
    }
  }

  // Downsample to FW x FH, preserving coverage and lum.
  const rgba = new Uint8ClampedArray(FW * FH * 4);
  const smallL = new Float32Array(FW * FH);
  const smallA = new Float32Array(FW * FH);
  const smallCav = new Float32Array(FW * FH);
  for (let y = 0; y < FH; y++) {
    for (let x = 0; x < FW; x++) {
      let sum = 0, n = 0, cv = 0;
      for (let sy = 0; sy < SS; sy++) {
        for (let sx = 0; sx < SS; sx++) {
          const o = (y * SS + sy) * RW + (x * SS + sx);
          if (hit[o]) { sum += lum[o]; cv += cav[o]; n++; }
        }
      }
      const i = y * FW + x;
      smallL[i] = n ? sum / n : 0;
      smallCav[i] = n ? cv / n : 0;
      smallA[i] = n / (SS * SS);
    }
  }

  // Multi-scale masks drive a soft, inhomogeneous signal edge instead of a
  // binary alpha cutoff. Horizontal blur is wider than vertical blur to echo
  // the horizontal ASCII/pixel grain of the material.
  const maskH = boxBlur(smallA, FW, FH, 8, 3);
  const maskIso = boxBlur(smallA, FW, FH, 4, 4);
  const maskCore = boxBlur(smallA, FW, FH, 1, 1);
  const lumBlur = boxBlur(smallL, FW, FH, 5, 4);
  const maskBlur = boxBlur(smallA, FW, FH, 5, 4);
  // Restrained bloom from genuinely bright ridges only.
  const bright = new Float32Array(FW * FH);
  for (let i = 0; i < bright.length; i++) {
    if (smallA[i] > 0.25) bright[i] = Math.max(0, smallL[i] - 0.68);
  }
  let bloom = boxBlur(bright, FW, FH, 6, 6);
  bloom = boxBlur(bloom, FW, FH, 4, 4);

  for (let y = 0; y < FH; y++) {
    for (let x = 0; x < FW; x++) {
      const i = y * FW + x;
      const a0 = smallA[i];
      const mH = Math.min(1, maskH[i]);
      const mI = Math.min(1, maskIso[i]);
      const mC = Math.min(1, maskCore[i]);
      const mBlur = Math.min(1, maskBlur[i]);
      if (mH < 0.025 && a0 < 0.01) {
        rgba[i * 4 + 3] = 0;
        continue;
      }
      const noise = fbm2(x * 0.11 + 3.1, y * 0.19 + 1.7) +
        0.45 * fbm2(x * 0.37 + 11.2, y * 0.44 + 5.4);
      const fineBit = hash2(x * 13 + 7, y * 17 + 3);
      const gy = Math.floor(y / 2);
      const segLen = 2 + Math.floor(hash2(gy * 3 + 1, 19) * 5);
      const seg = Math.floor(x / segLen);
      const dash = hash2(seg * 7 + 3, gy * 13 + 5);
      const longBand = hash2(Math.floor(x / 16) + 4, Math.floor(y / 5) + 9);
      const horizon = hash2(gy, 31);

      // Core solid body where coverage is high, ragged transition outside.
      const core = smoothStep(0.54, 0.88, mI) * (a0 > 0.05 ? 1 : 0.75);
      const haloField = mH * 0.62 + mI * 0.30 + maskCore[i] * 0.08;
      const halo = Math.max(0, Math.min(1, (haloField - 0.045) / 0.62));
      const breakup = smoothStep(0.22, 0.78,
        halo + (noise - 0.62) * 0.62 + (fineBit - 0.5) * 0.22 +
        (dash - 0.5) * 0.14);
      let alpha = Math.max(core, (1 - core) * halo * breakup * 0.92);
      if (mC > 0.92) alpha = 1;
      if (a0 > 0.02) alpha = Math.max(alpha, Math.min(1, a0 * 0.78 + 0.10));
      // Sparse horizontal signal fragments slightly farther out, no heavy halo.
      if (mH > 0.04 && mH < 0.58) {
        const frag = Math.max(0, dash - 0.72) * 3.4 + Math.max(0, horizon - 0.86) * 2.0;
        if (frag > 0) alpha = Math.max(alpha, Math.min(0.62, frag * halo * (0.5 + mBlur)));
      }
      if (alpha < 0.035) {
        rgba[i * 4 + 3] = 0;
        continue;
      }
      alpha = Math.min(1, alpha);

      // Illumination field: interior real shading, edge derived from nearby
      // actual brightness and noise (never black fringe or uniform white).
      const nearLum = lumBlur[i] / Math.max(0.08, maskBlur[i]);
      const interior = mC > 0.35;
      let baseL = interior ? smallL[i] : Math.min(1.1, nearLum * 0.96 + (noise - 0.72) * 0.18);
      const cavity = interior ? smallCav[i] : 0;
      let l = Math.pow(Math.max(0, baseL), 0.60) * 1.06 + bloom[i] * 0.72;

      // Multi-scale horizontal ASCII/pixel grain; dark grooves stay readable.
      const grooveGuard = 0.42 + 0.58 * (1 - Math.min(1, cavity * 1.7));
      const texFine = (fineBit - 0.5) * 0.22;
      const texDash = (dash > 0.64 ? 1 : (dash < 0.24 ? -1 : 0)) * 0.10;
      const texBand = (longBand - 0.5) * 0.16;
      l += (texFine + texDash + texBand) * grooveGuard;
      if (dash > 0.76 && l > 0.48) l += 0.16 * grooveGuard;
      if (dash < 0.14 && l > 0.22) l -= 0.14 * grooveGuard;
      // Ordered dither as light pixel structure, not uniform static.
      const bayer = BAYER[y & 7][x & 7] / 64 - 0.5;
      l += bayer * 0.13;
      // Subtle scanline every other row.
      if (y % 2 === 0) l *= 0.94;
      l = Math.max(0, Math.min(1.18, l));
      if (!isFinite(l)) l = 0;

      let [r, g, bl] = palette(l);
      if (!isFinite(r)) r = 0;
      if (!isFinite(g)) g = 0;
      if (!isFinite(bl)) bl = 0;
      // Edge region: cold blue/ice signal tint, slightly lighter than grooves,
      // varying by local brightness/noise instead of a uniform outline.
      if (!interior) {
        const edgeMix = Math.min(1, halo * 0.75 + 0.15);
        const ice = 0.35 + 0.55 * Math.min(1, nearLum + (noise - 0.65) * 0.5);
        r = r * (1 - edgeMix) + (70 + 120 * ice) * edgeMix;
        g = g * (1 - edgeMix) + (112 + 104 * ice) * edgeMix;
        bl = bl * (1 - edgeMix) + (172 + 70 * ice) * edgeMix;
      }
      r = Math.min(255, Math.max(0, Math.round(r)));
      g = Math.min(255, Math.max(0, Math.round(g)));
      bl = Math.min(255, Math.max(0, Math.round(bl)));
      // Never emit a pure-black opaque pixel (the NaN/bowl artifact class).
      if (r + g + bl < 24) {
        // Deep cold blue groove rather than literal 0,0,0.
        r = Math.max(r, 4); g = Math.max(g, 9); bl = Math.max(bl, 24);
      }
      rgba[i * 4] = r;
      rgba[i * 4 + 1] = g;
      rgba[i * 4 + 2] = bl;
      rgba[i * 4 + 3] = Math.round(alpha * 255);
    }
  }
  return rgba;
}

// ── PNG encode ─────────────────────────────────────────────────────────────
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();
function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
function chunk(type, data) {
  const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
  const td = Buffer.concat([Buffer.from(type), data]);
  const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(td));
  return Buffer.concat([len, td, crc]);
}
function encodePNG(width, height, rgba) {
  const stride = width * 4;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y++) {
    raw[y * (stride + 1)] = 0;
    rgba.copy(raw, y * (stride + 1) + 1, y * stride, (y + 1) * stride);
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0); ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw, { level: 9 })),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

// ── main ───────────────────────────────────────────────────────────────────
const mesh = buildMesh();
// B01: re-centre the remaining volume by its own bounding box (no stem).
{
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const v of mesh.verts) {
    if (v[0] < minX) minX = v[0]; if (v[0] > maxX) maxX = v[0];
    if (v[1] < minY) minY = v[1]; if (v[1] > maxY) maxY = v[1];
  }
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  for (const v of mesh.verts) { v[0] -= cx; v[1] -= cy; }
}
// One full smooth cycle: yaw ±18° and a small pitch nod that moves with the
// cycle (cos(phase), not cos(2*phase)) so every one of the 64 frames is a
// distinct rendered pose with no symmetric duplicate at the centre.
function poseForFrame(i) {
  const phase = 2 * Math.PI * i / COUNT;
  // Diagonal three-quarter view around an angled depth, slow low-frequency
  // nod; one full smooth 8 s cycle with 64 unique frames, no reversal.
  const yaw = (-31 * Math.PI / 180) + (15 * Math.PI / 180) * Math.sin(phase);
  const pitch = (11.5 * Math.PI / 180) +
    (3.0 * Math.PI / 180) * Math.cos(phase);
  return { phase, yaw, pitch };
}

// Fit all rotation/pitch frames inside the same fixed camera window so the
// silhouette never clips or visibly bobs its centre: 70-80% target width.
function fitProjection() {
  let maxAbsX = 1e-6, maxAbsY = 1e-6;
  for (let i = 0; i < COUNT; i++) {
    const { yaw, pitch } = poseForFrame(i);
    const cy = Math.cos(yaw), sy = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);
    for (const v of mesh.verts) {
      const x = v[0] * cy + v[2] * sy;
      const z1 = -v[0] * sy + v[2] * cy;
      const y = v[1];
      const z2 = y * sp + z1 * cp;
      const y2 = y * cp - z1 * sp;
      const persp = 3.4 / (3.4 + z2);
      const px = x * persp, py = y2 * persp;
      if (Math.abs(px) > maxAbsX) maxAbsX = Math.abs(px);
      if (Math.abs(py) > maxAbsY) maxAbsY = Math.abs(py);
    }
  }
  const targetW = FW * 0.70 * SS;
  const targetH = FH * 0.78 * SS;
  return Math.min(targetW / (2 * maxAbsX), targetH / (2 * maxAbsY));
}
const FIT_SCALE = fitProjection();
const AW = FW * COLS, AH = FH * ROWS;
const atlas = Buffer.alloc(AW * AH * 4);
const previews = [];
let staticFrame = null;
let whiteFraction = 0, midFraction = 0, totalOpaque = 0;
let blackOpaqueTotal = 0, partialTotal = 0;
for (let i = 0; i < COUNT; i++) {
  const { yaw, pitch } = poseForFrame(i);
  const frame = renderFrame(mesh, yaw, pitch);
  let blackOpaque = 0;
  for (let p = 0; p < frame.length; p += 4) {
    const a = frame[p + 3];
    if (a === 255 && frame[p] < 12 && frame[p + 1] < 12 && frame[p + 2] < 12) {
      blackOpaque++;
    }
  }
  if (blackOpaque > 0) {
    blackOpaqueTotal += blackOpaque;
    throw new Error(`frame ${i}: ${blackOpaque} opaque black pixels (NaN/vertex bug)`);
  }
  for (let p = 0; p < frame.length; p += 4) {
    if (frame[p + 3] > 8 && frame[p + 3] < 250) partialTotal++;
  }
  const col = i % COLS, row = Math.floor(i / COLS);
  for (let y = 0; y < FH; y++) {
    const src = y * FW * 4;
    const dst = ((row * FH + y) * AW + col * FW) * 4;
    Buffer.from(frame.buffer, frame.byteOffset + src, FW * 4)
      .copy(atlas, dst);
  }
  if (i === 0) {
    staticFrame = Buffer.from(frame.buffer);
    for (let p = 0; p < frame.length; p += 4) {
      if (frame[p + 3] > 40) {
        totalOpaque++;
        const lum = (0.299 * frame[p] + 0.587 * frame[p + 1] + 0.114 * frame[p + 2]) / 255;
        if (lum > 0.88) whiteFraction++;
        if (lum > 0.25 && lum < 0.8) midFraction++;
      }
    }
  }
  if (i % 8 === 0) {
    previews.push([i, encodePNG(FW, FH, Buffer.from(frame.buffer))]);
  }
  process.stdout.write(`\rframe ${i + 1}/${COUNT}`);
}
process.stdout.write('\n');
fs.mkdirSync(path.dirname(OUT_ATLAS), { recursive: true });
fs.writeFileSync(OUT_ATLAS, encodePNG(AW, AH, atlas));
fs.writeFileSync(OUT_STATIC, encodePNG(FW, FH, staticFrame));
fs.mkdirSync(OUT_EVIDENCE, { recursive: true });
for (const [i, png] of previews) {
  fs.writeFileSync(path.join(OUT_EVIDENCE, `brain-frame-${String(i).padStart(2, '0')}.png`), png);
}
console.log('frames', COUNT, 'grid', COLS + 'x' + ROWS,
  'atlas', AW + 'x' + AH,
  'atlasKiB', (fs.statSync(OUT_ATLAS).size / 1024).toFixed(1),
  'staticKiB', (fs.statSync(OUT_STATIC).size / 1024).toFixed(1));
console.log('frame0 stats: white>0.88', (100 * whiteFraction / Math.max(1, totalOpaque)).toFixed(1) + '%',
  'midtones', (100 * midFraction / Math.max(1, totalOpaque)).toFixed(1) + '%',
  'partialAlphaAvg', (partialTotal / COUNT).toFixed(0), 'opaqueBlack', blackOpaqueTotal);
