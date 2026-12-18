'use strict';
/* B03 atlas verification: decode the generated PNG cells and prove all 64
 * rendered frames are pixel-unique (no symmetric duplicates), with dimensions
 * and decoded RGBA buffer size. Run: node evidence/scripts/b03_atlas_uniqueness.js */
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const crypto = require('crypto');
const ROOT = path.resolve(__dirname, '..', '..', '..', '..', '..');
const ATLAS = path.join(ROOT, 'web/static/neural/brain/prisma-atlas.png');
const STATIC = path.join(ROOT, 'web/static/neural/brain/prisma-static.png');
function decode(file) {
  const b = fs.readFileSync(file);
  let pos = 8, w = 0, h = 0; const idat = [];
  while (pos < b.length) {
    const len = b.readUInt32BE(pos);
    const type = b.slice(pos + 4, pos + 8).toString('ascii');
    const data = b.slice(pos + 8, pos + 8 + len);
    if (type === 'IHDR') { w = data.readUInt32BE(0); h = data.readUInt32BE(4); }
    if (type === 'IDAT') idat.push(data);
    pos += 12 + len;
  }
  const raw = zlib.inflateSync(Buffer.concat(idat));
  const stride = w * 4 + 1; const rows = [];
  for (let y = 0; y < h; y++) {
    if (raw[y * stride] !== 0) throw new Error('unexpected PNG filter');
    rows.push(raw.slice(y * stride + 1, (y + 1) * stride));
  }
  return { width: w, height: h, bytes: b.length, rows };
}
const FW = 320, FH = 280, COLS = 8, ROWS = 8;
const atlas = decode(ATLAS);
const still = decode(STATIC);
const hashes = [];
for (let i = 0; i < COLS * ROWS; i++) {
  const col = i % COLS, row = Math.floor(i / COLS);
  const hh = crypto.createHash('sha256');
  for (let y = 0; y < FH; y++) {
    const r = atlas.rows[row * FH + y];
    hh.update(r.slice(col * FW * 4, (col + 1) * FW * 4));
  }
  hashes.push(hh.digest('hex'));
}
const unique = new Set(hashes).size;
let adjacentDuplicates = 0;
for (let i = 0; i < hashes.length; i++) {
  if (hashes[i] === hashes[(i + 1) % hashes.length]) adjacentDuplicates++;
}
const out = {
  atlas: { path: 'web/static/neural/brain/prisma-atlas.png', width: atlas.width,
    height: atlas.height, bytes: atlas.bytes,
    frames: COLS * ROWS, grid: COLS + 'x' + ROWS, cell: FW + 'x' + FH,
    uniqueFrames: unique, adjacentDuplicates,
    decodedRgbaBytes: COLS * ROWS * FW * FH * 4,
    decodedRgbaMiB: +(COLS * ROWS * FW * FH * 4 / 1048576).toFixed(2),
    frameHashes: hashes },
  static: { path: 'web/static/neural/brain/prisma-static.png', width: still.width,
    height: still.height, bytes: still.bytes,
    matchesAtlasFrame0: (() => {
      const hh = crypto.createHash('sha256');
      for (let y = 0; y < FH; y++) {
        hh.update(still.rows[y].slice(0, FW * 4));
      }
      return hh.digest('hex') === hashes[0];
    })() }
};
console.log(JSON.stringify(out, null, 2));
