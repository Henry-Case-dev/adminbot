# Release 2.58.374 R04 cold-map live-fix — predeploy independent Reviewer confirmation

Candidate HEAD: `96797a6dc46364b21508398b10d932fd54c3ee6c` (branch `release/2.58.374-r04`).
Release metadata product commit: `65b86d78f28f01335b747ff16f5f948834d515a4` (2.58.374).
Integration merge: `2bea4f9051de69735543663415f766371ecfd5a6` (feature/r04-05-cognitive-map `83884936925b6a403534a9ae6e7572a7263e3494`).
Base/rollback: 2.58.373 `090e3257d` (release lineage `966acf994`); earlier 2.58.372 `5db1a45e0`, 2.58.371 `cc53e3eb`, 2.58.370 `591674872`, etc.

Independent Reviewer predeploy verdict: **READY_TO_SHIP** (local integration/functional/rendered acceptance; production/live 2.58.374 pending deploy).
Confirmed: clean merge preserves 2.58.371-373 fixes; early versioned/hashed/immutable vis-network preload in head before CSS/app.js, ensureVisNetwork reuses exact href/promise no duplicate, vis failure honest renderer_failed/no canvas; version 2.58.374 consistent settings/README/CHANGELOG/meta/fixtures; previous evidence preserved; provenance 37/37, SHA256SUMS/patches/rebuilds/originals/licenses intact; no prompts/personality/schema/Browser Use/CSP/cache/security/secrets/privacy; README/prereqs/postdeploy/rollback accurate; evidence-only delta safe.

Independent verification evidence under `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/`:
- release374-verify PASS: audit 129/129, combined probe 196/196 independent rerun, own probe 39/39 cold map 1.2-2.7s <=8s under delayed full status, preload versioned/immutable/early one request, vis failure honest, R04-04/R04-05/R04-01..03 regressions, JS28, R04-05 130, R04-04 459/5 base-known, provenance 37/37.
- r04-05-preloadfix PASS: baseline reproduces live-373 fail; candidate map ready 2.43s under delayed full/vis; tests 130/JS13; provenance.
- live-373 report preserved: R04-01/02/03/04/06 PASS, real LfDR immediate/pools invariant, map data/subset PASS; R04-05 cold core 14.2-20.1s FAIL due lazy unversioned/no-store vis delay under slow full status.

Visual review scopes PASSED locally for 2.58.374 integration:
1. Particle Scroll: контент-форма частиц без прямоугольной подложки и двойной отрисовки
2. Heartbeat: компактная и широкая раскладки, число/сердце/подпись/состояния
3. Particle Select / «Весь бот»: панель выбора и эффект на реальном списке desktop/mobile
4. Настройки → Случайность: выбранный режим, цепочка, действия, резерв и диагностика
5. Статус → Когнитивная карта и краткая сводка: успех, ошибка, повтор и адаптивность

Nonblocking observations retained: failed vis preload one same-URL lazy retry both fail honest; preload 688911B every boot HTML tradeoff; local cold map timings 0.68-2.7s all <=8s; full `/api/status` latency 20-60s remains R05-PERF scope not claimed fixed; production filters absent payload; inherited live observations.

Pending postdeploy/live (R04-06 acceptance): production deploy/version 2.58.374/health/static/preload/CSP/immutable exact vis bytes/preload before app.js; official Telegram Web K/Mini App cold Status global/chat map core ready <=8s under slow full status, one early versioned preload request, Show More full strict subset 0 missing, vis honest, R04-04 summary/deferred/immediate LfDR/pool invariant preserved, R04-01..03/R04-06 smoke/cleanup; real production consumer issuance/reserve movement (IBM permission_denied/empty reserve preserved); R04-05 production HTTP timings/cache; native Android/Desktop/WebView/hardware GPU/touch NOT_VERIFIED; rollback readiness.
