# Восстановленный реестр продуктовой очереди (2026-12-03/05)

Источник: `20e6616a3:plans/archive/registries-2026-12-03/progress_scope.json`; восстановлен в `plans/archive/registries-2026-12-03/progress_scope.json`.

- Задач: **101** (HEAD progress_scope: 44; только в архиве: 57).
- Статусы: PENDING 34, VERIFIED 29, READY_TO_SHIP 12, DONE 5, WAITING_EXTERNAL 5, APPROVED_FOR_RELEASE_PREPARATION 5, QUEUED 4, IN_PROGRESS 2, BUILDING 2, REVIEW 2, REVIEWING 1.
- Расхождений статусов HEAD↔архив: **22**.
- owner_inputs в архиве: 125; source-секций: 68; P0: 42; без queue_position: 12; blocked_by: 4.

## 57 задач, отсутствующих в HEAD

ADAPTIVE-VOTE-01, ADMIN-BYPASS-FIX-01, ADMINBOT-TELEGRAM-E2E-01, CLEANUP-C-DISK-01, EPIC-ADMINBOT-CORRECTIVE-YM-NOST-20261108, FIX-DEPLOY-IDENTITY-STALE-01, FIX-IMAGE-EDIT-SIMPLE-TOOLS-01, FIX-MEDIA-READINESS-RACE-01, FIX-REGISTRY-PIN-676-01, HOTFIX-IBM-CRN-VALIDATION-01, HOTFIX-MODEL-PROBE-01, MODEL-ROUTING-UX-01, PANEL-ACTIVE-CANCEL-01, PANEL-FREE-COPY-01, PANEL-NAME-01, PROBE-REASONING-EMPTY-01, REGISTRY-PIN-DECOUPLE-01, SELF-DIAG-SOURCE-READER-INCIDENT-01, SHOP-ACCEPTANCE-01, SHOP-ADMIN-CONTROL-01, SHOP-AGENTIC-EXECUTION-01, SHOP-AUCTION-01, SHOP-CONFLICT-MODEL-01, SHOP-DYNAMIC-PANEL-01, SHOP-ENABLEMENT-01, SHOP-EXEC-AVATAR-01, SHOP-EXEC-IMAGE-CREDITS-01, SHOP-EXEC-MODERATION-VOTE-01, SHOP-EXEC-PERSONALITY-TASK-01, SHOP-INTERFACE-LIFECYCLE-01, SHOP-NATIVE-PANEL-01, SHOP-NATURAL-PURCHASE-01, SHOP-PRICE-FREE-SEMANTICS-01, SHOP-SCHEDULE-CALENDAR-01, SHOP-SECRET-PROVISION-01, SHOP-UI-REBUILD-01, TASK-ORDER-DELIVERY-01, fc-trust-01, llm-vision-scheduler-p0, mod-acl-ux-01, p0-dream-loop-block-01, p0-embed-503-failover, p0-embed-503-failover-postdeploy, p0-fts-index-integrity-01, p0-history-coverage-temporal-egress-01, p0-init-meme-ux-diag, p0-row-media-marker-nameerror-01, self-diag-01, smart-corrective-01, smart-execution-reliability-01, smart-module-semantic-routing-p0, speech-applicability-core-ux-01, vision-context-unify-01, vmq-memory-cognitive-research-01, vmq-onto-01, voice-transcription-recovery-01, web-search-quality-01

## Расхождения статусов

| ID | HEAD | Архив |
|---|---|---|
| add-exp-2026-10-19 | READY_FOR_LIVE | PENDING |
| asap-speech-arch | BUILDING | PENDING |
| asap2-direct-chat | BUILDING | PENDING |
| asap3-corrective | BUILDING | PENDING |
| asap5-multimodal | PENDING | VERIFIED |
| asap8-v6.3 | READY_FOR_LIVE | PENDING |
| behavior-gates-simplification-01 | BUILDING | PENDING |
| epic-memory-cognitive-02 | BUILDING | PENDING |
| evol | BUILDING | PENDING |
| factcheck-clean-publication | BUILDING | PENDING |
| hotfix-meme-publication-initiative-ui | BUILDING | PENDING |
| meme-pipeline-refactor-01 | BUILDING | VERIFIED |
| menu-01 | REVIEW | PENDING |
| p0-admin-cache-toggle-save | READY_FOR_LIVE | VERIFIED |
| p0-factcheck-media | BUILDING | PENDING |
| p0-factcheck-speech | BUILDING | PENDING |
| p0-nostalgia-rework | READY_FOR_LIVE | PENDING |
| release-then-migrate | READY_FOR_LIVE | PENDING |
| remove-legacy-rephrasing-01 | BUILDING | PENDING |
| reply-context-integrity-rci | BUILDING | VERIFIED |
| soul-1 | READY_FOR_LIVE | READY_TO_SHIP |
| unified-reply | BUILDING | PENDING |

## Приоритетные открытые направления (из REC-09)

- EPIC-LIVING-PERSONALITY: ACTIVE_EXECUTION, single_instance, blocked_by MODEL-ROUTING-UX-01; next_slice live E2E → SHOP-NATURAL-PURCHASE-01 → SHOP-ADMIN-CONTROL-01 → §§11–16 → §15.
- Moderation: 2.58.321–328/338; live-матрица V01–V18/M01–M30 и real Stars не выполнялись; whole-epic DONE нет.
- Voting: 2.58.329–339; adaptive/микрогруппы проверить; отдельного DONE нет.
- Long/indefinite tasks: calendar C2 tail, §5.5 max duration; финальная live-приёмка.
- Shop/tariffs/Stars: SHOP-ACCEPTANCE-01 IN_PROGRESS; live Stars/refund matrix.
- self-diag-01: task-статус устарел; D4/D5/D6 остатки, live-строки.
- memory-cognitive-02: MEM-02.1–02.3, 04.1/2/5/6, 05.3/4/6, MEMORY-07/08/09; карта 25 V / 120 P.
- unified-reply: 107 required PENDING; EVOL: 135 open; fc-trust/mod-acl/smart-execution/vmq — открытые RFL.

## 8 утраченных owner_inputs

06.12 direct-chat-corrective; 06.12 per-chat-commercial-isolation; 06.12 semantic-speech-memory-p0; 07.12 moderation-complete; 08.12 voting-rich-notifications; 09.12 shop-reaction-dedupe; 10.12 commercial-path-integrity-law13; 10.12 moderation-pricing-architecture. Все — `PARTIAL_SOURCE_LOST`, не DONE.

## Решение по live-БД

В `plans/workflow.db` **не импортировано**: там только 13 восстановительных задач REC-00…REC-12, focus REC-00. Продуктовая очередь подготовлена как архивный реестр + 33 карты + 135 owner_inputs. Импорт — только после отдельного разрешения владельца, одним идемпотентным вызовом `workflow_tasks` с проверкой 0 потерянных ID/0 дублей.

