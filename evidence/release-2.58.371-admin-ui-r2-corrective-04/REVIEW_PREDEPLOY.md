# Release 2.58.371 R04 — predeploy independent Reviewer confirmation

Candidate HEAD: `cc53e3ebc222a15c6c5569fbc3a1e846eef33450` (branch `release/2.58.371-r04`).
Runtime/tests product fix: `66e9ee96c1f8cbf8426107863789d7bef0270632`; heartbeat metrics fix `42e705ea7b1fd86aa37060bc4a79b92d861344e6`.
Release metadata product commit: `28234557dbd2ef56a1e6cf87e9a3f8b4e449d129` (2.58.371).
Base master: `382df005505f8198b5255a1c8a0d6b2a32d0d422` (= deployed 2.58.370 `591674872` + evidence-only delta).
Rollback: 2.58.370 `591674872`; earlier 2.58.369 `b47fe8682`, 2.58.368 `c90859206`.

Independent Reviewer predeploy verdict: **READY_TO_SHIP** (local functional + rendered acceptance; live production/Telegram pending deploy).
Confirmed: all five accepted branches merged with intended conflict resolution only (`canvas-ui/PROVENANCE.md`), combined canvas-ui/ascii-rest patches exact and rebuilt byte-identical, originals/licenses intact; integration fixes heartbeat text-rendering metrics and Shop Particle Scroll N1 verified by independent probes; version 2.58.371 consistent, schema 65/56/55 unchanged, no prompts/personality/Browser Use/CSP/cache/auth/payment changes or secrets; release README/prereqs/postdeploy/rollback accurate; evidence-only delta safe.

Independent local acceptance evidence (under `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/`):
- r04-01-round2 PASS; r04-02-fresh PASS 289/289; r04-03-round2 PASS 487/487; r04-04-round3 PASS; r04-05-fresh PASS.
- r04-06-functional PASS; r04-06-round2-functional PASS; r04-06-round2 visual PASS 636/636 incl Shop 124/124 and Scroll/Select 191/191.
- Tests: JS 27/27; Python targeted 235 pass/6 base-known; broad QRNG 403 pass/5 base-known; combined probes 164/164 / independent 636/636; provenance 26/26 + SHA256SUMS 29/29.

Visual review scopes PASSED locally for integration (official Telegram Web K live and production remain postdeploy):
1. Particle Scroll: контент-форма частиц без прямоугольной подложки и двойной отрисовки
2. Heartbeat: компактная и широкая раскладки, число/сердце/подпись/состояния
3. Particle Select / «Весь бот»: панель выбора и эффект на реальном списке desktop/mobile
4. Настройки → Случайность: выбранный режим, цепочка, действия, резерв и диагностика
5. Статус → Когнитивная карта и краткая сводка: успех, ошибка, повтор и адаптивность

Pending postdeploy/live (R04-06 acceptance): production deploy identity/health/assets/cache, R04-04 real `/api/status.random` and LfDR check/issuance through consumer without reserve change, IBM external instance access owner action / empty reserve `[]` preserved, R04-05 production cold/warm timings/cache/query plan, official Telegram Web K/Mini App live R04/R03 checks, native Android/Desktop/hardware GPU/touch limits, rollback readiness. No live/production 2.58.371 claims before deploy.
