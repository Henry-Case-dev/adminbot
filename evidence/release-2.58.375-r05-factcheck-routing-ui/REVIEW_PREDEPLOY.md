# Release 2.58.375 R05 integrated release — predeploy independent Reviewer confirmation

Candidate HEAD: `4e6dc4b044b57688e4c73b7897501679a401f419` (branch `release/2.58.375-r05`).
Product runtime commit: `4c2eb2ea1e9a45afbbb91de6efba57ed95497cca` (tree `acb30d7f34dfbc21c74a4244c939730c00acb937`); metadata/version commit `fb3ada18d` (2.58.375); test/evidence-only delta `462e46c56`/`4e6dc4b0` (runtime byte-identical).
Base / rollback: deployed 2.58.374 `96797a6dc` (master `d5adfbd45`); earlier 2.58.373 `090e3257d`, 2.58.372 `5db1a45e0`, 2.58.371 `cc53e3eb`, 2.58.370 `591674872`, etc.
Merged accepted branches: FC `742aa789e`, ROUTE `a7747fba3`, PERF `326570d52`, FX `259f276b0`, UX `f2f0039a8`.

Independent Reviewer predeploy verdict: **READY_TO_SHIP** (local integration/functional/rendered acceptance; production/live 2.58.375 pending deploy).
Confirmed: all five branches merged onto R04 2.58.374 base; UX conflicts in app.js/index.html/neural.css resolved semantically by single integrator preserving all accepted R05 and R04 fixes (vis preload early/versioned/hash, R04-04 summary/isolation/deferred/immediate LfDR, R04-01..03/06, R04 map db contract); no lost branch files/tests/evidence; version 2.58.375 consistent settings/README/CHANGELOG/meta/fixtures; schema 65/56/55, prompts/personality/Browser Use/CSP/cache/security unchanged; vendor cumulative patches/rebuilds byte-identical/originals/licenses intact; provenance 32/32 + SHA256SUMS 39; release README/prereqs/postdeploy/rollback accurate; previous evidence preserved; evidence-only/test fix B1 closed (UX test restored R04 db-count contract; 98 passed/1 skipped). Visual scopes 1-5 PASS local (own 122/122 probe, 46 shots/9 frames; Builder 86/86 audited).

Independent verification evidence under `/workspace/adminbot/evidence/review-source-inputs-adminbot-r05/`:
- fc-round7 PASS (FC 69, adjacent 1138/7 skip, live search PASS, real model skipped no LLM config).
- route-round2 PASS (stale probe + 44px targets, 559 focused/94 core).
- perf-round3 PASS (refresh/view-task, B1/B2, hidden duplicates, p90 targets; 29 targeted/230+1 base env).
- fx-round3 PASS (keyed focus/filtered selection, B1/B2, FX-01 16/16/FX-02 34/34, JS29/scope21/R04 5).
- ux-round2 PASS (models 600-1920, modules tri-state, save-failure draft, JS11/Python95/1skip).
- release375-round2 PASS (B1 UX test fixed, provenance/combined probe 86/86 verified; nonblocking FX settle wait race only), release375-visual PASS (122/122 own probe, R04+R05 combined), release375-functional initial findings closed.

Visual review scopes PASSED locally for R05 integration:
1. Фактчек: итоговые Telegram-сообщения (обычный, медиа/OCR, смешанный, недоступный, разбитие)
2. Статус/Модели и ИИ/Текстовые модели: резерв ответов, статусы, причины и подсказки
3. Вход в Telegram Mini App, ghost/оболочка/Статус: сводка, локальные ошибки и повторы
4. Particle Scroll на Статус/ИИ/Модули и Particle Select «Весь бот»
5. Админка: Статус, ИИ/подключения, Модули, адаптивность/контраст/клавиатура

Nonblocking observations retained: combined FX settle wait race (focused timing masks clear/overlay hidden, not stuck); provenance identity generation commit 462e with explicit evidence delta note; SHA256SUMS duplicate rows hygiene; PERF hidden-during-idle auxiliary loader drop nonblocking and host cold-nav borderline; pre-existing pointer-fine modal controls; R04 active fixtures remain 2.58.374 while R05/release 2.58.375; full pytest not run.

Pending postdeploy/live/blocked (R05-RELEASE acceptance): production deploy/version/health/static/preload/CSP/cache/Browser Use/disk; official Telegram Web K/Mini App live R05 FC fixture UI/message rendering (real model blocked in container no LLM config), ROUTE production effective_slots/UI/reserve probe, PERF cold/warm/slow-full/errors/20min, FX real GPU/touch/Android frames, UX native widths/keyboard/Back/Decrypt/save/RBAC; R04 regression live; real consumer issuance/IBM permission_denied empty reserve external; native Android/Desktop/WebView/hardware/touch/20min and FC real-model need separate unclosed items with exact prerequisites/next steps. No live/production claim before deploy.
