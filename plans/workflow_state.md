# Workflow State

Task: **FC-TRUST-01: S1-контракт (FCT-112 ClaimUnit / FCT-113 assertion-kind), S4 evidence/verdict и сборка релиза 2.58.273** — две корректирующие полосы в работе (release/test barriers F-BAR-01..03; U1 FCT-U1-R1-F1), затем релиз S7-харнесса + admission-fix + barriers
Task source: plans/owner_inputs/2026-11-11-fc-trust-01-current-task-excerpt.md; plans/owner_inputs/2026-11-28-delivery-reconciliation-and-release-overhead.md; plans/owner_inputs/2026-11-28-unified-personality-architecture.md; plans/owner_inputs/2026-11-26-p0-direct-trigger-l1-media.md; plans/owner_inputs/2026-11-25-bounded-acceptance-rule.md; очередь — plans/progress_scope.json
Status: in_progress
Primary phase: **durable queue** — пауза владельца от 28.11 снята поручением «resume + cleanup + continuous execution»; FC-TRUST-01 (P0) продолжается с фактической точки: два узких исправления по ревью, затем релиз 2.58.273 и дальнейшие S1/S4-строки
Active feature: достоверный фактчек — выпуск исправления ложного года и доказательный вердикт
Active lanes: DevOps релиз 2.58.273 (`ses_dde724e6affenJQ5Jz7h0tYENk`); Builder barriers r3 (`ses_dde8d07ccffe0214l4gAf2jOd6`) по F-BAR-08/09; Reviewer S4 reliability (`ses_dde595109ffeWrsmQWodzFB4jT`) по кандидату `dc6703a8f`/tip `585240d0d`; U1 r2 APPROVED (`10652fea4`)
Join barriers: нет
Last completed: релиз с достоверным фактчеком выкачен и проверен на сервере — сводка доказательств и компактная панель работают, откат возможен | evidence: plans/features/fc-trust-01/evidence/release-2.58.272/
Last verified: **2.58.272 @ `a2195fe3f`** (см. выше); 6 старых bump-line тестовых падений идентичны на базе и закрыты barriers-кандидатом (6/6 green на кандидате)
Acceptance: задач 26/65 done (очередь 39 открытых); требований 5388/7675; срезов 388/642; delivery certified 26/65 (legacy); FC-TRUST map: 33 VERIFIED / 49 REVIEW / 9 READY_FOR_LIVE / 70 PENDING из 161; S7-строки — 27 REVIEW, 7 PENDING, 1 READY_FOR_LIVE по отчёту r2
Next unlocks: идёт выпуск 2.58.273 (харнесс приёмки, исправление допуска, исправление ложного года); параллельно защита контрактов барьеров и сборка надёжности; затем контракт утверждений и доказательный вердикт
Next execution: awaiting_children (DevOps release 2.58.273 + barriers F-BAR-07 + S4 reliability)
Review: S7-харнесс r2 = APPROVED_FOR_RELEASE_PREPARATION (`plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/review-r2.md`, 165 passed/7 skipped по 9 файлам, RV-S7-01..08 закрыты); admission-fix r1 = APPROVED_FOR_RELEASE_PREPARATION (`plans/features/release-test-barriers-2026-11-28/review-r1.md` §6, eab570fe0); barriers r1 = NEEDS_FIXES (F-BAR-01/02/03), r2 = NEEDS_FIXES (F-BAR-07: `can_access_chat` не распознавался guard-эвристикой, 7 chat-isolation маршрутов); corrective выполнен (`114c6b4b4`, tip `0ecefb806`: `^can_`/`^guard_` + явные `can_access_chat`/`gate_authorization`/`guard_*`/`validate_permissions`/`match_permission`, узкое callback-правило, +23 теста, X1–X6 RED, M1–M9 RED, манифест 78==78, 25 маршрутов уточнены), идёт r3. r3 = NEEDS_FIXES: F-BAR-08 (blocking — одноимённый helper-guard маскирует удаление прямого: X1b/X1d/X1e GREEN) и F-BAR-09 (аргумент `match_permission` не фиксируется, P2 GREEN); corrective выполняется тем же Builder'ом. U1 r1 = NEEDS_FIXES (FCT-U1-R1-F1: `time:year_conflict` на денежной сумме «2025 рублей» → ложный insufficient_evidence). U1 corrective выполнен (`0fc7201ea`, tip `49d8a5111`, `_year_is_quantity` фильтр сумм, 207 passed, мутации A/B RED, RED на базе); **U1 r2 = APPROVED_FOR_RELEASE_PREPARATION** (`plans/features/fc-trust-01/evidence/fct-u1-2026-11-28/review-r2-f1.md`, коммит `10652fea4`; F1 закрыт, 32/51/207 passed, 62-файловый прогон 6 failed идентичны базе; N1–N3 в backlog).
Production: 2.58.272 — Достоверный фактчек со сводкой доказательств и компактной панелью, проверка включена по умолчанию | evidence: deployed a2195fe3f; healthz/identity/schema проверены, откат на 3a78484b9, plans/features/fc-trust-01/evidence/release-2.58.272/
Human gate: none
External observation: QRNG saved fallback_order=[] держит все выборы на локальном PRNG с 24.11 19:59Z (соответствует контракту владельца, восстановление только через UI при необходимости); IBM QPU rows ждут owner key/CRN (blocked_external, не блокирует остальную очередь); owner QA не назначается — агенты владеют проверками
Progress scope: plans/progress_scope.json | задач 26/65; требований 5388/7675; срезов 388/642; очередь 39 записей; convergence needs_arbiter []; open external proof 0
Cleanup 2026-11-28 (кратко, по поручению владельца): удалены 9 завершённых worktree (ветки сохранены): fct-s6-u3, p0-fts-base, release-2.58.271, ur-ban02-release, fix-fts-index-integrity, p0-dream-loop-block, release-2.58.270, p0-row-media-marker, speech-applicability; удалены 8 старых scratch-diff/pin-файлов из worktrees root; intelligence-кэш сжат 67→36 каталогов (13.8→5.6 GB, реконструируем); удалён неиндексированный plans/plans.zip (снимок 01.11, дубль git-истории); 14 отчётов октября → plans/archive/reports/ (disk-analysis возвращён по ссылке AGENTS.md), owner-obs-diagnostics-2026-10-21 → plans/archive/. Сохранено: активные worktree (u1, barriers, s7, admission, release-2.58.272, loop-lag-watchdog, mod-acl-corrective, p0/hc-accept, release-2.58.260 с уникальными raw, ur-e-accept с review-r1-raw, vmq-*), WorkspaceData/backups, accept/p0-hc snapshot 4.5GB (нужен для пере-измерения P0-HC ACCEPT), грязные деревья. Дальнейшей массовой чистки temp не выполнять: серия удалений совпала с перезапусками сервера, остаток — реконструируемый кэш.
Authority note 2026-11-27: канонический план/очередь/доказательства — этот planning checkout (C:\Code\Python\adminbot, master). plans/ внутри release-снимков и production checkout — замороженная старая копия, не читать как текущее состояние.
History: предыдущая полная версия чекпоинта (462 KB, до сжатия 2026-11-28) — `git show b563046ed:plans/workflow_state.md`; не восстанавливать как рабочее состояние.

## Constraints (join barriers)
- Проверяющий не правит продукт и тесты; вердикт — только после независимой проверки фактического кандидата.
- Выпуск — только после независимой проверки точного SHA; разработчик не пишет в production; не трогать C3/ACL-файлы.

## Durable queue (после текущей полосы)
- fc-trust-01 (P0, BUILDING) — текущий эпик; S6-U3 в проде 2.58.272, S7-приёмка на релиз, S1/S4 строки далее.
- web-search-quality-01 (P0) — blocked_by fc-trust-01.
- unified-reply (P0) — ready; UR-BAN02 в линии 2.58.258, UR-E accept-полоса имеет незакоммиченные review-r1-raw в worktree (сохранить).
- mod-acl-ux-01 (P0), vmq-onto-01 (P0), self-diag-01 (P0), smart-execution-reliability-01 (P0) — ready.
- pvr-fc-corrective-01 (P1) — blocked_by unified-reply; behavior-gates-simplification-01 (P1) — blocked_by unified-reply + pvr.
- P1/P2/P3 ready: soul-1, asap8-v6.3, add-exp-2026-10-19, p0-nostalgia-rework, release-then-migrate, evol, epic-memory-cognitive-02, smart-module-semantic-routing-p0, factcheck-clean-publication, EPIC-ADMINBOT-CORRECTIVE-YM-NOST-20261108, evol-reply-context-integrity-01, asap-fc-voice-01, asap-evol-anticliche-memory-admin-ux, epic-experience-learning-performance-help, epic-cm-visual-01, goodmorning-quantum-media, remove-legacy-rephrasing-01, menu-01, asap-speech-arch, asap2-direct-chat, asap3-corrective, p0-factcheck-speech, p0-factcheck-media, hotfix-meme-publication-initiative-ui, vision-context-unify-01.
- WAITING_EXTERNAL: llm-vision-scheduler-p0, smart-corrective-01, p0-followup-nostalgia, p0-factcheck-post-release, p0-history-coverage-temporal-egress-01.

## Key durable decisions
- PET_PROJECT: готовые проверенные функции включаются штатным релизом без отдельных согласований; технические проверки и быстрый откат сохраняются.
- Bounded acceptance (2026-11-25): инженерная приёмка конечна; субъективные долгосрочные качества не становятся гейтами; новые циклы — только при конкретном дефекте/нарушении контракта.
- Owner is not mandatory QA (2026-11-10): QA — на агентах; owner — только материальный продуктовый выбор/недоступный доступ.
- Запрет самостоятельных квот на инструкции LLM (2026-10-24, ADDENDUM #3 §2.10).
- НЕ СРАТЬ НА PRODUCTION (P0-PROD-DISK-01): временные артефакты удаляются владельцем работы; retention/cleanup lifecycle обязателен.
- FC-TRUST S1-решения заморожены: `plans/features/fc-trust-01/evidence/fct-contract-decisions-2026-11-28/decisions.md` (sha 69b3ed93…d0af); S7-матрица — validation evidence, не гейт.
- Barriers: контракт routes обязан ловить дубль пути и любые inline-guard'ы (F-BAR-01/02), CLI переэмиссии обязателен (F-BAR-03).
- U1: year-conflict только для настоящего года; суммы/количества («2025 рублей/млн/тыс. тонн») годом не считаются.
