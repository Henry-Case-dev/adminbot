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
  ROOT, 'plans/features/admin-ui-r2-corrective-01/evidence/brain');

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
  // Owner amendment §6.4: strict side silhouette. Camera looks along Z, so
  // X is the anterior(+)/posterior(-) long axis and Z is brain width.
  const sp = Math.sin(phi), cp = Math.cos(phi);
  let x = 1.16 * sp * Math.cos(theta);
  let y = 0.70 * cp;
  let z = 0.68 * sp * Math.sin(theta);
  // frontal lobe fuller and higher at +X; occipital taper at -X
  if (x > 0.15) {
    const f = Math.min(1, (x - 0.15) / 0.9);
    y += 0.055 * f * Math.max(0, cp + 0.15);
    z *= 1 + 0.05 * f;
  } else {
    const o = Math.min(1, (0.15 - x) / 1.0);
    y -= 0.055 * o;
    z *= 1 - 0.10 * o;
  }
  // temporal lobe shelf low-mid, sloping underside
  if (y < -0.30) y = -0.30 + (y + 0.30) * 0.55;
  if (y > 0.60) y = 0.60 + (y - 0.60) * 0.48;
  const shelf = Math.pow(Math.max(0, -y - 0.02), 0.78) *
                Math.max(0, 1 - Math.abs((x - 0.10) / 0.62));
  const sx = x < 0 ? -1 : 1;
  x += sx * 0.11 * shelf;
  // widen temporal region slightly in Z
  z *= 1 + 0.07 * Math.max(0, -y) * Math.max(0, 1 - Math.abs(x - 0.1));
  // gyri: two interfering fold systems with sharp sulci between them
  const a = 8.2 * theta + 2.7 * Math.sin(3.0 * phi + 0.6) +
            1.4 * Math.sin(5.0 * theta);
  const b = 6.8 * phi + 2.1 * Math.sin(2.4 * theta + 1.1) +
            1.2 * Math.sin(4.0 * phi);
  const fold = Math.sin(a) * Math.sin(b);
  const ridge = 1 - Math.abs(fold);            // 1 on crest, 0 in sulcus
  const groove = Math.pow(1 - ridge, 2.4);     // narrow deep creases
  const g2 = Math.sin(14.0 * theta - 3.0 * phi + 2.0) *
             Math.sin(11.0 * phi + 2.2 * theta + 0.3);
  const g3 = Math.sin(19.0 * theta + 7.0 * phi + 1.0) *
             Math.sin(13.0 * phi - 4.0 * theta);
  const fine = fbm(x * 7.0 + 11, y * 7.0 + 5, z * 7.0 + 7) - 0.5;
  let disp = 0.040 * g2 + 0.018 * g3 + 0.034 * fine
             - 0.105 * groove + 0.020 * ridge;
  // midline longitudinal fissure (only on the upper part)
  const fissure = Math.exp(-Math.pow((y - 0.26) / 0.055, 2)) *
                  Math.max(0, 1 - Math.abs(x) * 0.55) * (z > -0.05 ? 1 : 0.25);
  disp -= 0.13 * fissure;
  // Preserve the elongated side-view proportions; displacement scales the
  // base surface instead of re-normalising it to a sphere.
  const r = 1 + disp;
  return [x * r, y * r, z * r, r, fissure + groove * 0.7];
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
      verts.push([x, y, z, rr, 0.08 * Math.max(0, cp)]);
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

function renderFrame(mesh, yaw, pitch) {
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const P = mesh.verts.map((v) => {
    // yaw around Y, then pitch around X
    let x = v[0] * cy + v[2] * sy;
    let z = -v[0] * sy + v[2] * cy;
    let y = v[1];
    const y2 = y * cp - z * sp;
    const z2 = y * sp + z * cp;
    return [x, y2, z2, v[3], v[4]];
  });
  const N = mesh.normals.map((n) => {
    let x = n[0] * cy + n[2] * sy;
    let z = -n[0] * sy + n[2] * cy;
    const y = n[1];
    const y2 = y * cp - z * sp;
    const z2 = y * sp + z * cp;
    return [x, y2, z2];
  });
  const S = FIT_SCALE;              // fitted once for all angles (no clipping)
  const cx = RW / 2, cyy = RH * 0.5;
  const proj = P.map((p) => {
    const persp = 3.4 / (3.4 + p[2]);
    return [cx + p[0] * S * persp, cyy - p[1] * S * persp, p[2]];
  });
  const zbuf = new Float32Array(RW * RH).fill(1e9);
  const lum = new Float32Array(RW * RH);
  const cav = new Float32Array(RW * RH);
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
        // half-vector specular for icy wet highlights
        const hx = LIGHT[0], hy = LIGHT[1], hz = LIGHT[2] - 1.0;
        const hl = Math.hypot(hx, hy, hz) || 1;
        const spec = Math.pow(Math.max(0, (nX * hx + nY * hy + nZ * hz) / hl), 18);
        const spec2 = Math.pow(Math.max(0, -(nX * 0.8 - nY * 0.4 - nZ * 0.5)), 30);
        const cavity = P[a][4] + (P[b][4] - P[a][4]) * u +
                       (P[c][4] - P[a][4]) * v;
        let l = 0.05 + 0.98 * key + 0.14 * fill + 0.52 * rim +
                0.34 * spec + 0.16 * spec2;
        l *= 1 - 0.74 * Math.min(1, cavity * 1.9);
        l = Math.pow(Math.max(0, l), 0.92);
        lum[off] = l;
        cav[off] = cavity;
        hit[off] = 1;
      }
    }
  }

  // downsample to FW x FH, build RGBA
  const rgba = new Uint8ClampedArray(FW * FH * 4);
  const smallL = new Float32Array(FW * FH);
  const smallA = new Float32Array(FW * FH);
  for (let y = 0; y < FH; y++) {
    for (let x = 0; x < FW; x++) {
      let sum = 0, n = 0;
      for (let sy = 0; sy < SS; sy++) {
        for (let sx = 0; sx < SS; sx++) {
          const o = (y * SS + sy) * RW + (x * SS + sx);
          if (hit[o]) { sum += lum[o]; n++; }
        }
      }
      const i = y * FW + x;
      smallL[i] = n ? sum / n : 0;
      smallA[i] = n / (SS * SS);
    }
  }
  // restrained bloom from brightest pixels (box blur, 2 passes)
  const bright = new Float32Array(FW * FH);
  for (let i = 0; i < bright.length; i++) {
    if (smallA[i] > 0.2) bright[i] = Math.max(0, smallL[i] - 0.72);
  }
  let blur = bright;
  for (let pass = 0; pass < 2; pass++) {
    const out = new Float32Array(FW * FH);
    const rad = 7;
    for (let y = 0; y < FH; y++) {
      for (let x = 0; x < FW; x++) {
        let s = 0, c = 0;
        for (let dy = -rad; dy <= rad; dy += 2) {
          const yy = Math.min(FH - 1, Math.max(0, y + dy));
          for (let dx = -rad; dx <= rad; dx += 2) {
            const xx = Math.min(FW - 1, Math.max(0, x + dx));
            s += blur[yy * FW + xx]; c++;
          }
        }
        out[y * FW + x] = s / c;
      }
    }
    blur = out;
  }

  for (let y = 0; y < FH; y++) {
    for (let x = 0; x < FW; x++) {
      const i = y * FW + x;
      const a = smallA[i];
      if (a < 0.04) {
        rgba[i * 4 + 3] = 0;
        continue;
      }
      let l = Math.pow(Math.max(0, smallL[i]), 0.64) * 1.16 + blur[i] * 1.05;
      // ordered dither (8x8) + fine deterministic grain, denser white/ice
      const b = BAYER[y & 7][x & 7] / 64 - 0.5;
      const grain = hash3(x * 13 + 7, y * 17 + 3, 5) - 0.5;
      const sparkle = hash3(x * 3 + 1, y * 3 + 2, 9) - 0.5;
      l += b * 0.30 + grain * 0.10 + sparkle * 0.20;
      if (sparkle > 0.30) l += 0.16;
      l = Math.max(0, Math.min(1.22, l));
      // palette: near-black blue -> deep blue -> ice -> restrained white
      let r, g, bl;
      if (l < 0.18) {
        const t = l / 0.18;
        r = 2 + 5 * t; g = 5 + 14 * t; bl = 15 + 34 * t;
      } else if (l < 0.40) {
        const t = (l - 0.18) / 0.22;
        r = 7 + 26 * t; g = 19 + 62 * t; bl = 49 + 90 * t;
      } else if (l < 0.68) {
        const t = (l - 0.40) / 0.28;
        r = 33 + 104 * t; g = 81 + 120 * t; bl = 139 + 80 * t;
      } else {
        const t = Math.min(1, (l - 0.68) / 0.42);
        r = 137 + 112 * t; g = 201 + 48 * t; bl = 219 + 34 * t;
      }
      // scanlines and subtle horizontal signal jitter
      if (y % 2 === 0) { r *= 0.86; g *= 0.90; bl *= 0.95; }
      const bEdge = BAYER[y & 7][x & 7] / 64 - 0.5;
      const edge = Math.pow(1 - a, 1.6);
      rgba[i * 4] = r;
      rgba[i * 4 + 1] = g;
      rgba[i * 4 + 2] = Math.min(255, bl + edge * 32);
      const ragged = a > 0.55 ? 1 : (a + bEdge * 0.55 > 0.34 ? 1 : 0);
      rgba[i * 4 + 3] = ragged ? 255 : Math.round(180 * Math.max(0, a - 0.18));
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
  const yaw = (18 * Math.PI / 180) * Math.sin(phase);
  const pitch = (-2 * Math.PI / 180) +
    (1.2 * Math.PI / 180) * Math.cos(phase);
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
  const targetW = FW * 0.76 * SS;
  const targetH = FH * 0.82 * SS;
  return Math.min(targetW / (2 * maxAbsX), targetH / (2 * maxAbsY));
}
const FIT_SCALE = fitProjection();
const AW = FW * COLS, AH = FH * ROWS;
const atlas = Buffer.alloc(AW * AH * 4);
const previews = [];
let staticFrame = null;
let whiteFraction = 0, midFraction = 0, totalOpaque = 0;
for (let i = 0; i < COUNT; i++) {
  const { yaw, pitch } = poseForFrame(i);
  const frame = renderFrame(mesh, yaw, pitch);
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
  if (i === 0 || i === 16 || i === 32 || i === 48) {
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
  'midtones', (100 * midFraction / Math.max(1, totalOpaque)).toFixed(1) + '%');
