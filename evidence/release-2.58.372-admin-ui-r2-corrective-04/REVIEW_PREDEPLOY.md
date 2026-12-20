# Release 2.58.372 R04 live-fix — predeploy independent Reviewer confirmation

Candidate HEAD: `5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a` (branch `release/2.58.372-r04`).
Release metadata product commit: `cce4ccd5688763724b8c75b81be3564cf2ab6810` (2.58.372).
Runtime/tests final integration fix: `5d4dc38013db94abf70879c23281057279ffbcf1`; intermediate fixes `6656ceb55996351598fee5142f3cde5da2e360b8`, merged R04-04 `df0e88d39e2e91134f9ea0316730a0d98731663b` / R04-05 `e2127d566f8ab22aa9d096b208a16f768e92df94`.
Base/rollback: 2.58.371 `cc53e3ebc222a15c6c5569fbc3a1e846eef33450`; earlier 2.58.370 `5916748721ed0b97a3010896b46de8d5be0dce48`, 2.58.369 `b47fe8682`, 2.58.368 `c90859206`.

Independent Reviewer predeploy verdict: **READY_TO_SHIP** (local integration/rendered acceptance; production/live 2.58.372 pending deploy).
Confirmed: R04-04/R04-05 live-fix branches merged preserving all accepted R04-01..05 behavior; integration fixes random-only summary without logs path and Particle Scroll MutationObserver ignoring 25fps ASCII heartbeat updates verified behaviorally; provenance 27/27 and 30/30 SHA256SUMS, vendor patches/rebuilds byte-identical, originals/licenses intact; version 2.58.372 consistent, schema 65/56/55 unchanged, no prompts/personality/Browser Use/CSP/cache/security/secrets/privacy regressions; release README/prereqs/postdeploy/rollback accurate; previous 2.58.371 evidence preserved; evidence-only delta safe.

Independent verification evidence under `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/`:
- r04-04-livefix PASS (cold Random summary-only; immediate coherent LfDR success/failure/reload; pools/config invariant).
- r04-05-livefix-round2 PASS (core strict subset of full 0 missing; isolated read-only DB/single-flight/detail cache; production read-only core/full timings).
- release372-functional PASS (JS 28/28, R04-04 23, R04-05 97/53+base-known, Shop/R04-01 5, combined probe 175/175 independent rerun, provenance/version/scope/privacy).
- release372-visual PASS (R04-04 cold Random 1.64-2.13s 0 full status/immediate LfDR 301ms/pool invariant; R04-05 core 420/900->full 800/2400 0 missing; integration Scroll cache/heartbeat/select/effects/20 cycles; 83 shots/19 frames).

Visual review scopes PASSED locally for 2.58.372 integration:
1. Particle Scroll: контент-форма частиц без прямоугольной подложки и двойной отрисовки
2. Heartbeat: компактная и широкая раскладки, число/сердце/подпись/состояния
3. Particle Select / «Весь бот»: панель выбора и эффект на реальном списке desktop/mobile
4. Настройки → Случайность: выбранный режим, цепочка, действия, резерв и диагностика
5. Статус → Когнитивная карта и краткая сводка: успех, ошибка, повтор и адаптивность

Nonblocking observations retained: cold deep-link pre-registry Sleep request / Random viewer log request aborted before summary-only load; map remains not_loaded after summary 503 retry until explicit map retry; scope loading briefly shows previous lines; ASCII observer regression regex plus behavioral probes; combined probe duplicate names; inherited live observations (R04-02 compact tooltip near bottom, no production communities/filters, transient scroll fallback).

Pending postdeploy/live (R04-06 acceptance): production deploy identity/health/version 2.58.372/assets/cache/Browser Use/disk; official Telegram Web K Mini App live R04-01..06 incl cold Random summary + real LfDR immediate state/pool invariance/0 config POST, R04-05 production global+chat core/full <8s + Show More subset, R04-06 smoke/cleanup; production consumer issuance/reserve movement with IBM external permission_denied and explicit empty reserve preserved; R04-05 production HTTP timings/cache/rights; native Android/Desktop/WebView/hardware GPU/touch NOT_VERIFIED; rollback readiness.
