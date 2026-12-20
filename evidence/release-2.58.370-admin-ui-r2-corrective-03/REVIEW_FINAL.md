# Release 2.58.370 Admin UI R2 Corrective-03 — final independent acceptance review (including live Telegram Mini App)

Task: `ADMIN-UI-R2-CORRECTIVE-03` / `ADMIN-UI-R2-CORRECTIVE-03-RELEASE-02`.
Owner corrective spec: `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC-03.md`.
Exact deployed candidate: `5916748721ed0b97a3010896b46de8d5be0dce48`
(tree `b157124eabf2d00911062e0adbd08177e1a72028`, branch `release/2.58.370-admin-ui-r2-corrective-03`).
Release metadata/product commit: `1fb36a2ed6a24fb83c1426f520cdef8e4f43d334`
(tree `639d420c2600766e4eb2fc9a9026f469544b2cdd`).
Independently verified live-fix code candidate: `4c308e7fd07b7f7e4692bc05d5550abdc416dd51`
(tree `8ddda093356f34a97d3cfeab4899bc93e455bffd`), product fix `cf6f38b21d11650e0594f2d349a11aaebeb55ac4`.
Deployed base / rollback: `b47fe8682790d2224d04da2c8050e35205934cde` (2.58.369; deploy lineage `85ebc914b`).
Earlier rollback: `c908592066de96800288947552d0ad5fdc09914e` (2.58.368).
`web/` tree of `591674872` is byte-identical to `1fb36a2ed` and live-fix `4c308e7f`/`cf6f38b21`.

Independent Reviewer final verdict: **READY_TO_SHIP** — deployed product 2.58.370 satisfies
R03-01..R03-06, matrix-01..matrix-12, release-02 acceptance scenarios and all four visual scopes,
including live Telegram Mini App. No blocking contradictions or new blocking regressions found.
Visual review: **PASSED** for all four scopes (live official Telegram Web K + local rendered evidence):
1. Статус/здоровье, Heartbeat, серверные/ресурсные полосы, загрузка и состояния.
2. Particle Scroll, Decrypt Reveal, VHS, Thread Light, Prisma и композиция слоев.
3. Все разделы/вкладки/формы/таблицы при переходах и адаптивности.
4. Telegram Mini App: живой авторизованный запуск, навигация и визуальные эффекты.

## Release/deploy verification (deployed 2.58.370 at 2026-12-20 03:26 UTC)
- One controlled `systemctl restart admin_bot`; unit active/running, new PID, old PID graceful,
  `NRestarts=0`, `ExecMainStatus=0`; logs only known pre-existing IBM QRNG error, no new errors.
- Local and public `/healthz` HTTP 200 no-store `{"status":"ok","version":"2.58.370"}`; branch/HEAD/tree
  exact `591674872`/`b157124e`; tracked tree clean; pre-existing untracked set unchanged (606 entries,
  hash `0b89e033…`); rollback refs `b47fe8682` and `c90859206` present.
- State preserved `STATE_IDENTICAL`: SQLite `user_version=65`, shop 56, votes 55, migrations 54,
  tables 171, key counts unchanged; all 9 PostgreSQL tables counts+SHA-256 unchanged; prompt
  `FACTORY_SET_SHA256_12=1ade908a92cc`, seal `{}`; no migrations/DDL.
- Public `/web/` 200 CSP/no-store, `data-neural-ui`, `data-boot-ghost`, version 2.58.370; 13 key
  versioned assets `?v=2.58.370&h=…` 200 immutable, gzip decoded==identity, plain/wrong-h no-store;
  APIs 401 no-store; zero effect-selector matches across 36 served documents. New/changed hashes match:
  `app.js 2e8b4d26…`, rendered `app.css 3bb6c43c…` (raw `27d517af…`), `neural-scene.js 6971a6c4…`,
  `ascii-rest.js 4b14defe…`.
- Browser Use service user available, tool enabled, VPS Chromium present unchanged. Existing verified
  backup reused, disk audit/cleanup no-op, 59G free (38%). Code-only rollback to 2.58.369 (and 2.58.368)
  safe; not executed. Full deploy record: `DEPLOY_FINAL.md`.

## Live 2.58.369 failure and live-fix (before 2.58.370)
- 2.58.369 (`b47fe8682`) was deployed and infrastructure-verified, then **rejected by live Telegram
  Web K acceptance** for three real defects (sanitized report `../release-2.58.369-admin-ui-r2-corrective-03/LIVE_2.58.369_FAIL.md`):
  Help horizontal overflow/clipping + 11.9px text; 320 Oversight token bar `45105/500000` displayed
  as `45105/5000`; intermittent scrolled Status→Help/Shop Decrypt cancellation race (~4–5ms destroy
  caused by programmatic `scrollTop=0` scroll event).
- Live-fix (verified code `4c308e7f`/`cf6f38b21`): Help CSS `minmax(0,1fr)`/`min-width:0`/wrap/
  12px floor preserving desktop sticky 240px TOC; owned ascii-rest `progress-bar.ts` full
  label/value/unit allocation with wrap/stack, no slice/ellipsis, min-8/post-slice removed,
  bundle rebuilt byte-identical and provenance updated; `NeuralScene` programmatic reset/restore
  notification with <=0.5px match, 120ms handoff shorten, mismatch/1px user-scroll ownership,
  `dispose()` cleanup, no new scheduler/engine; heartbeat compact columns from actual `.hb-ascii`
  client width (390/320 fit), desktop 72×15 preserved.
- Independent round-1 found remaining label truncation (`Контекст`→`Контек`) and flag-edge details;
  fixed in `cf6f38b21`; round-2 independent verification: **functional PASS** (full labels/values 10/10
  direct + rendered, race-flag edges, clean-HEAD 182/182, provenance/rebuild/tests/scope) and
  **visual PASS local 514/514** (Help 480/390/320/1440, labels 164 checks, scrolled Decrypt 72 checks,
  regressions 189 checks, 40-switch lifecycle active GL3 detached0, 36/36 route matrix).
- Metadata-only delta `4c308e7f..591674872` (12 files version/doc/evidence/provenance/fixture; `web/`
  unchanged) independently confirmed READY_TO_SHIP by metadata Reviewer.

## Live Telegram Mini App acceptance on deployed 2.58.370 (PASS)
Official Telegram Web K (`web.telegram.org/k/`), real production Mini App iframe
`https://admin-bot.duckdns.org/web/` launched from private bot `@PERMsoc_bot` via `/menu` inline
`🛠 Меню бота`; real Telegram initData present (values never stored), test account verified,
UI `LightBaller · admin`, global scope, version 2.58.370, 15/15 script + 3/3 CSS references
`v=2.58.370&h=`, 153 resources, 0 failed/foreign; `/healthz` 200 2.58.370; 22 local asset
references 200 with full-body SHA matching deploy for app.js/app.css/neural-scene/ascii-rest.
- **Defect 1 Help overflow/12px — PASS live:** 480/390/320/860 `main sw==cw` (`465/465`, `375/375`,
  `305/305`, `845/845`), layout widths `409/327/257/777`, TOC/content no overlap/clipping/outBox,
  `badFonts=0`, 34 TOC links wrap at 12.48px without ellipsis, blockquotes 12px; 860 desktop grid
  `240px 521px` + sticky TOC verified. Old `645/465`, `617px` track and `11.9px` absent.
- **Defect 2 bars/labels/values — PASS live:** Oversight 480/390/320 full real values/labels/aria
  (`77/200`, `45110/500000`; later poll `78/200`, `45127/500000`), `sw==cw` (`327/265/195`), 12px,
  in-container, legacy/gauge 0; old 320 truncation absent. Status row full `Контекст —`; Oversight
  memory context full `Контекст … —`/aria `Бюджет контекста: нет данных`, `sw=cw=221`, 12px.
- **Defect 3 scrolled-navigation Decrypt — PASS live:** 3/3 scrolled Status→Help, 3/3 Status→Shop,
  plus scrolled→Modules: single overlay 380–505 ms, block coverage 1.0, `earlyClears=[]`,
  `earlyDestroys=[]`, reset flag shortened/cleared, settled DOM clean; real wheel 1px/360px and
  touch during reveal synchronously hand ownership to Scroll with no stale mask/re-creation;
  normal routes/tabs/palette/rapid/async clean; old ~5ms destroy not reproduced.
- **R03-01..R03-05 live PASS:** heartbeat 860 full 72×15 coverage 0.913/16 distinct/real CPU/phase
  and 390/320 compact fit (`pre 293/293`, `223/223`; old 3px excess gone), tooltip/refresh/poll;
  bars/loading single indicator; Particle Scroll slow/fast/up content frontier visible, z31 over VHS
  z30 below header z45, cache <=7 blocks/708,757px, settle hidden; normal Decrypt routes/tabs/Shop/
  palette/rapid; composition/VHS/red 503 retry/reduced-motion/lifecycle (30 switches balanced);
  36/36 live viewport×route matrix no overflow/badFonts/legacy/gauge.
- **R03-06 / matrix-11 / matrix-12 — PASS live:** authorized launch, real initData, deployed version/
  assets, full visual scenarios, production smoke health/assets/CSP/cache; canonical test chat
  restored after closing Mini App; gateway attach auth/status/diagnose/messages ready, one tab,
  profile/auth untouched, no login/QR, no owned script processes left.

## Acceptance mapping
- Original task required: R03-01..R03-06, matrix-01..matrix-12, live-telegram-gateway-restored,
  visual-quality — all verified (live + local independent evidence as applicable).
- Release-02 required: release-2.58.370-candidate, metadata-review-confirmation-2.58.370,
  production-deploy-2.58.370-identity-health, state-schema-prompts-preserved,
  static-assets-cache-headers-2.58.370, live-telegram-mini-app-check-2.58.370,
  live-fix-help-overflow-12px, live-fix-bar-labels-values, live-fix-scrolled-decrypt-race,
  rollback-2.58.369-code-only-safe, visual-quality — all verified.
- Superseded 2.58.369 release vehicle (`...-RELEASE-01`, deployed `b47fe8682`, rejected live) is not
  accepted and is cancelled with preserved deployment/failure evidence; final accepted release is 2.58.370.

## Residual nonblocking / honest limits
1. Live client is official Telegram Web K desktop webview; native iOS/Android/Desktop clients,
   phone hardware, touch hardware, keyboard/fullscreen and hardware GPU smoothness/auto-recovery
   not measured. 390/320 verified by in-place iframe resize including 15px classic scrollbar.
2. SwiftShader software WebGL: after extended live session Scroll context reported lost; Stage C
   frontier frames and touch/wheel were captured before loss; late ownership probes confirm only
   Decrypt clearing/scroll and are excluded from frontier visibility evidence.
3. Live production Status `context.used=null`, so numeric Status context bar/percent absent live —
   numeric path NOT_VERIFIED live (local fixture + Oversight memory placeholder/aria verified).
4. Production Help currently has 0 `<pre>`/0 `<table>`; live covered TOC/guide/code/blockquotes;
   pre/table 12px covered by local 26-table/pre fixture.
5. Web K remembered WebApp permission: reopening from new reply opened Mini App directly without
   LAUNCH dialog; iframe/initData/version verified independently; recorded deviation.
6. Forced 860×640 live iframe screenshot partially clipped by external Web K popup container;
   inside-iframe 860 metrics correct and desktop layout confirmed by local 1440 render; live
   full-frame visual PASS refers to default 480 and 390/320.
7. Single live account/global admin scope only; non-admin/RBAC, chat scope, Stars/payments and
   moderation were not exercised live (read-only; local/simulation contracts retained).
8. Known nonblocking/pre-existing: 1440 full heartbeat 3px trailing-space; 320 token cell
   quantization; dense 320 Help table wraps; JS `round1025_hotfix7` stale APP_VERSION literal and
   3 Python base failures; production pre-existing IBM QRNG error and one cognitive-map timeout
   toast under latency.
9. Release README/CHANGELOG 'live recheck pending' wording predates this live PASS and is superseded
   by this final acceptance record. Local raw evidence is under
   `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-03/` (not committed).

## Rollback
Code-only rollback to `b47fe8682` (2.58.369) or earlier `c90859206` (2.58.368) after quiesce and
one controlled restart; schema 65/56/55 unchanged, no DB restore. Not executed.
