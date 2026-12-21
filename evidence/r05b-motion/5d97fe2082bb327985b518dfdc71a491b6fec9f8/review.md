# R05B MOTION baseline review (independent reviewer/harness owner)

**Verdict for product/candidate:** NOT APPLICABLE / NOT ACCEPTED — this is an
old-base (`5d97fe2082bb327985b518dfdc71a491b6fec9f8`) baseline measurement only.
No product fix candidate has been reviewed, deployed, or accepted. Harness
self-tests are not product acceptance.

## What is baseline measurement (actually observed)

1. `select-landing.mjs` fails on old vendor math: 8051 particles, 2/5 bands,
   MAE 85.75 (side=1) / 85.06 (side=−1) vs required 5 bands and MAE<1.
2. 5-row scope menu (fixture extension) opening: rows 2–4 receive **0/12**
   particle frames (peak diff 0), only rows 0–1 animate; search field clean and
   no outside-panel cloud detected in this deterministic capture.
3. Scroll independent target coverage fails:
   - Status: status cells (`OK —`) 0/20/16/18 hits; copy actions 0 hits despite
     ancestor mask.
   - Modules: toolbar filters 0 hits (toolbar excluded); card open buttons 0
     hits (descendant control exclusion); card states/titles run<3; search
     input stays native clean.
   - AI: all 10 "Настроить" actions 0 hits; long task card is one 1066×1059.5
     block; cold first gesture had 0 masks on this route.
   - Cold first gesture evidence: status cache 1/19 blocks; modules 2/2 blocks
     1 mask; ai_llm 1/7 cache, 0 masks.
4. Background isolation: WebGL engine active has no periodic tile flags in
   Thread-only; VHS redraws 9 panel boxes/3 headings/10 strokes and leaves
   stale geometry positions after scroll without draw; toggling
   `data-scroll-effect` changes background-only luma by −12.25%
   (opacity .68→.4216, VHS .24→.12); Canvas2D/no-WebGL fallback has
   `has-engine=false` and CSS `vhs-grain.png` at 128px 128px; 128px periodicity
   flagged at 12/12 phases (rows ratio 4.996, cols 3.062). Injected 128 tile
   control flagged; flat empty control failed motion/contrast.
5. Layout: Modules 5-card group at 1600 is [4,1] with fifth alone and +52px
   header/list width mismatch; Status gaps summary→models 170–532px depending
   width; heartbeat tip clipped by viewport/scroller/ancestor on all 4 sizes;
   4× "Измерение не подтверждено" repeated; no horizontal overflow in tested
   sizes.
6. Performance (headless SwiftShader only): cold app-ready median 780.8ms,
   warm 736.3ms, distinct rAF p50 116.6 / p95 233.4ms, long tasks 2 (376ms
   total), input p95 269.3ms, 17/19 blocks uncached at end, 7 webgl2 / 134 2d
   getContext calls. These are baseline numbers; no >10% regression comparison
   exists yet and this is not Android.

## What is NOT yet verified / gaps in this pass

- No merged candidate fixes exist here; P1/P2/M1/S1–S4/B1–B3/layout fixes are
  not tested.
- Full §7.3 matrix: sizes 360×800, 390×844, 768×1024, 1366×768, 1600×1000
  were partially covered for layout (all four; 768×1024 not run); DPR 2/3 and
  125% scaling not run; Android WebView not available; S03 fast directional
  swipes S08 delayed html2canvas/eviction S09 decrypt overlap S10 polling/filter
  changes P02–P07 selector types/fixtures and B02 GPU-loss/restore not run yet.
- Background fallback 12-phase report emits many unknown-period flags; these
  need triage (4px CSS scanline/grain aliases vs true repeats), not treated as
  confirmed independent seams. WebGL software rendering (SwiftShader) may
  differ from owner GPU; no live production/Telegram capture was performed.
- Selector registry: template has 110 `<select>` tags; fixture mounts only 12
  select instances (1 distinct id) and no multiple/size>1; full P04/P05/P06
  registry enforcement still needs broader route/modal fixtures.
- §7.4 real mutations M01–M11 were not injected into product surfaces yet;
  only M1/synthetic gate controls were proven. Positive/negative particle
  neighborhood (3–32 CSS px ring), contrast-over-final-background, double-text
  checks, and popup 80px mutation must be added before accepting candidate.
- No owner live acceptance; none requested. This task remains baseline harness
  and evidence only; workflow task is not finished.
