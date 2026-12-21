# Release 2.58.374 R04 — final independent acceptance review (R04-01..06, live Web K + production postdeploy)

Tasks: `R04-01`, `R04-02`, `R04-03`, `R04-04`, `R04-05`, `R04-06`; epic `EPIC-ADMIN-UI-R2-CORRECTIVE-04`.
Owner spec: `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC-04.md`.
Deployed candidate: `96797a6dc46364b21508398b10d932fd54c3ee6c` (tree `050087d4580f44e420f3e94c52b6634960a1c04c`, branch `release/2.58.374-r04`).
Release metadata/product: `65b86d78f28f01335b747ff16f5f948834d515a4` (2.58.374); product integration merge `2bea4f9051de69735543663415f766371ecfd5a6`.
Verified fixes: R04-05 vis preload `83884936925b6a403534a9ae6e7572a7263e3494`; R04-04 summary/index/isolation `202b7e699`/`ee97be393`; prior 2.58.371–373 fixes preserved.
Base: `382df005505f8198b5255a1c8a0d6b2a32d0d422`; rollback 2.58.373 `090e3257d`, earlier 2.58.372 `5db1a45e0`, 2.58.371 `cc53e3ebc`, 2.58.370 `591674872`, etc.

Independent Reviewer final verdict: **READY_TO_SHIP** — deployed product 2.58.374 and independent local/rendered + production live official Telegram Web K + postdeploy backend evidence satisfy R04-01..R04-06 and all five visual scopes per available evidence; no blocking contradictions/new blocking regressions. Full quantum path, native Android/Desktop and hardware GPU are explicitly not claimed.

## Acceptance mapping
- **R04-01 Particle Scroll — PASS:** content-shaped source/live Shop/Status (opaque/full-width opaque 0, outside/gap alpha 0), no rectangular backing/double draw, native controls/inputs preserved, masks only drawn content, settle hides; cold/warm/in-flight/structural invalidation/recovery, quality 0/1/2/0, reduced motion, 11 widths; independent live Web K + Chromium layers/frames.
- **R04-02 Heartbeat — PASS:** wide/compact geometry, compact heart +8/topR empty row/bottom margin, self-hosted mono equal glyph advance 7.234375px spread0, fits 375/718/293/223, 12/13px, no collision/overlap any phase/state; phase sync to trace peak, preserved on update/resize/layout; big CPU same Server sample; tooltip mouse/touch, states 0/7/10/44/51/88/99/100/missing/stale/disabled/503; local 289/289 + live sync all widths.
- **R04-03 Particle Select — PASS:** single real #scope-panel/list, passive BODY portal zero roles/inputs/events, panel/rows <=0.05px, closing anchored <=0.03px after label-width change, selection/filter/clear/Enter/Escape/Back/focus/rapid10/route, common selects; independent 487/487 + live Web K.
- **R04-04 QRNG diagnostics — PASS for allowed behavior:** cold Random summary-only reliable (3/3 3.6–4.0s, 0 full status), scope 4/4, deferred field/uses honest summary + real full fields/uses; real LfDR HTTP200/530ms immediate coherent badge/state/lastcheck/row/summary, durable reload, pools IBM0/ANU1053/LfDR1023 and refills unchanged, deposited=false, 0 config POST; production summary index plan SEARCH idx_mca_events_chat_component 72–353ms 8/8; real consumer issuance via mca_exploration.choose_conversation_alternative in canonical test chat: source=pseudorandom provider=python-random fallback_reason=provider_unavailable skip ibm_quantum:reserve_empty effective [ibm_quantum], fallback_order=[]; draw/random_fallback/random_uses events; pools/refills unchanged, no QPU. IBM remains permission_denied/reserve0/quarantined339 external owner action; full quantum restoration not claimed. UI composition/chain/actions/reserve reset/inherit/local→quantum/scope/narrow no clipping/12px verified.
- **R04-05 Cognitive map/summary — PASS:** cold global core live 1729/1688/949/1337ms, chat 851/436ms <=8000ms under slow full status; one detail=core then one detail=full via Show More, 404/900->764/2400 and 65/6->155/6 missing0/0; early versioned immutable vis preload `?v=2.58.374&h=f53f833ddb9b` 688911B before app.js one request; warm/search/fullscreen/local 503/timeout/retry/leave/20cycles pass; production read-only profile global full201? corrected 501.6ms/core524.6ms, chat full75.6ms/core8.85ms, warm ~0.01ms; cache TTL15/cap16/rights/isolation; summary independent of map; full `/api/status` latency remains R05-PERF separate.
- **R04-06 Integration/deploy — PASS:** clean merge preserving accepted fixes, version 2.58.374 consistent settings/README/CHANGELOG/meta/fixtures, provenance 37/37 + SHA256SUMS/patches/esbuild rebuilds/originals/licenses intact; deployed exact 96797a6dc/tree/050087d4, one restart, health 2.58.374, state/schema 65/56/55/PG/SQLite/prompts unchanged, public CSP/no-store/assets/preload/cache/gzip/immutable verified, Browser Use/disk cleanup/rollback verified; JS28/28, R04-05 group130, R04-04 25/459+5 base-known, combined204/3 base-known; integration audit129/129, combined196/196, independent probe39/39; live Web K smoke/identity/assets/composition/VHS/red/reduced/Decrypt/12px/cleanup canonical Тестовая; gateway/auth one tab preserved.

## Visual scopes (5) — PASSED
1. Particle Scroll content shape/no backing/double draw.
2. Heartbeat compact/wide geometry/number-heart/labels/states.
3. Particle Select real panel/list desktop/mobile.
4. Settings→Random chosen mode/chain/actions/reserve/diagnostics.
5. Status→Cognitive map/brief summary success/error/retry/adaptivity.

## Residual nonblocking / honest limits
1. IBM external permission_denied/reserve0/quarantined339; only allowed local fallback consumer issuance confirmed; ANU1053/LfDR1023 untouched, keys/config/paid mode/QPU unchanged; requires owner-side IBM key/CRN/instance/reserve action; local PRNG random_uses registry filter omits actual_provider but draw row provider=python-random/actual_source pseudorandom; no full quantum restoration claim.
2. Full `/api/status` latency 10.7–30s remains separate R05-PERF scope, not fixed by 2.58.374; UI shows honest partial/detail error; full fields/uses verified read-only production code/DB.
3. Native Android WebView/Telegram Desktop/iOS, hardware GPU/touch/keyboard/Back/orientation/fullscreen NOT_VERIFIED; live official Telegram Web K headless Chromium/SwiftShader only; live 860 frames partially clipped by outer Web K popup while layout confirmed DOM/local.
4. Production map filters absent in payload (communities=0); search/fullscreen live, filters local; vis/503/timeout/leave fault probes local-only; synthetic fault fixture version noted.
5. Minor observations: 320 heartbeat tooltip touches bottom 5px without overlap; 860 mouse tooltip not fired; Scroll 320 quick active sample missed (cold readable/recovery 1.454%); transient vis other-frame events with one active request; one production cognitive-map timeout toast under full-status latency; pre-existing background errors/base failures retained honestly; README predeploy live-pending wording superseded by this final record.
6. Pre-existing base-known failures: 5 expanded21, 3 combined, 8 extras; full repository pytest not run; evidence-only commits after deployed runtime do not change runtime/tests.

## Rollback
Code-only rollback to `090e3257d` (2.58.373) or earlier `5db1a45e0`/`cc53e3eb`/`591674872`/etc; schema unchanged 65/56/55, no DB restore. Not executed.
