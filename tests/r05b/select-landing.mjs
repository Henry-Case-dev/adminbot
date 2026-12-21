// R05B §7.1: быстрая регрессия открытия Particle Select.
// Node >= 24 (или Node с module.stripTypeScriptTypes), из корня проекта.
// Проверяет исходные функции вендора: сетка 292x250, шаг 3, все 5 зон, MAE < 1.
import { readFileSync } from "node:fs";
import { stripTypeScriptTypes } from "node:module";
import assert from "node:assert/strict";

const src = readFileSync("web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts", "utf8");
const part = (start, end) => {
  const i = src.indexOf(start), j = src.indexOf(end, i + start.length);
  assert(i >= 0 && j > i, "Нужен новый якорь " + start);
  return src.slice(i, j);
};
const extracted = [
  part("function createRandom(", "let probeCtx"),
  part("const clamp01 =", "const hash01 ="),
  part("const MODE_HOME =", "function pickConfig("),
  part("function speed()", "function effectsDisabled()"),
  part("function focusGridBounds()", "function measure()"),
  part("function buildGrid()", "let glyphAtlas"),
  part("function origin(", "function beginClose("),
  part("function currentShadow(", "function beginMorph(")
].join("\n");
const run = new Function("h", "side", `
const LAND = 0.12, MAX_CELLS = 16000;
let config={mode:"particle",particleSize:3,speed:1,spread:.5,turbulence:.5,overlay:true},surfaceOnly=true,focusRect={x:4,y:46,w:292,h},valueRect=focusRect, pw=300,ph=300,hostX=-40,hostY=-40,PAD=40,popupRadius=0, random=createRandom(0x9e3779b9 ^ 0x85ebca6b);
let cell,cols,rows,mask,count,cellOf,cornerCells,homeX,homeY,far,rand,shadeC,mode,wasHome,t0,dur,ax,ay,c1x,c1y,c2x,c2y,bx,by,spin,startTex,startSize,shadowStart=0,shadowDur=0,shadowFrom=0,shadowTo=0;

${stripTypeScriptTypes(extracted)}
buildGrid(); beginOpen(0);
let bands = new Set(), mae = 0;
for (let i = 0; i < count; i++) {
  evaluate(i, t0[i] + dur[i]);
  mae += Math.abs(state.y - homeY[i]);
  bands.add(Math.floor((state.y - 46) / 50));
}
return { count, bands: bands.size, mae: mae / count };
`);
let failed = false;
for (const side of [1, -1]) {
  const result = run(250, side);
  console.log(side, result);
  try {
    assert(result.bands === 5 && result.mae < 1);
  } catch (err) {
    failed = true;
    console.error("FAIL side=" + side + ": " + err.message);
  }
}
if (failed) process.exit(1);
console.log("PASS select-landing: all 5 zones reached for both sides");
