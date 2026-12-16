# RESULTS — LP semantic E2E acceptance evidence

## 1. Exact candidate, model, environment

- **Задача:** `LP-SEMANTIC-E2E-ACCEPTANCE-01`, роль — non-author Builder (evidence-only).
- **Ветка/worktree:** `evidence/lp-semantic-e2e-20261216` / `/scratch/worktrees/b09e23f3a1543f6e/LP-SEMANTIC-E2E-20261216`.
- **Base = product candidate:** `864e7a2bda60e493f7b03e5531f6545375727e6b`, tree `bc2b26bcf67a69a5ee35faa6aab59163f9d70d02`, версия **2.58.356**. Изменений продуктового кода, тестов, схемы, промптов, AGENTS, workflow или production не вносилось; добавлен только каталог `evidence/lp-semantic-e2e-20261216/**`.
- **VPS:** `192.255.209.205` (SSH alias `vanilla-dream-vps`), deployed `/var/www/admin_bot` на base `864e7a2bd`, venv `/var/www/admin_bot/venv/bin/python` (Python 3.12.3). Запуски выполнялись в изолированном процессе из `/tmp/lp-sem-smoke/cand` (точная копия base snapshot) с временными SQLite/work/run каталогами `/tmp/lp-sem-20261216/**`; production DB/сервисы не изменялись.
- **Реальная модель:** настроенный продукт `deepseek/deepseek-v4.1-flash-1017-uncensored`, провайдер `nano-gpt.com`, ключи/provider routing загружались процессом только из `/var/www/admin_bot/.env` (в evidence/логи не выводились).
- **Общий env запуска:** `ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env`, `ADMINBOT_VIRTUAL_SIM_ROOT=/tmp/lp-sem-20261216/viewer-runs`, `PYTHONPATH=/tmp/lp-sem-smoke/cand`, `--commit 864e7a2bda60e493f7b03e5531f6545375727e6b --base-commit 864e7a2bda60e493f7b03e5531f6545375727e6b`.
- **Симулируемые внешние границы:** `VirtualTelegramSession` (сообщения, участники, права, опросы, голоса), виртуальные Telegram Stars/платежи/возвраты и ledger в изолированном SQLite-shop, внешний image provider через `services.image_provider_sim`/trusted context (§5.1), внешний профиль аватара `SimAvatarProfile`, HTTP media fetch через `SafeFetcher` (детерминированный PNG/404), изолированные конфиг/чатовые кэши из read-only снимка production config. Настоящие: Dispatcher, Direct L1/Writer, Action Router/инструменты, Shop intake/checkout/votes/orders/effects, durable directives/runner, ACL, lifecycle. Реальный Telegram, реальные Stars/refunds, реальный платный image provider и production PostgreSQL-запись не затрагивались.

**Границы доказательства (раскрытие test doubles, исправление классификации):**
- `run_personality_group_viewer.py` (строки 100–125, 500–513), `run_checkout_lifecycle_viewer.py` (строки 234–247) и `run_lp_semantic_extra.py` (строки 620–628; case `auction_outbid_refund_cancel` и др.) используют in-memory `MemoryOverrides` и monkeypatch `prompt_composer._chat_override` вместо реального durable `ChatParamsPersonalityStore`/chat_params overlay. Эти прогоны с реальной моделью проверяют natural checkout, handler/effect-логику и Writer-prompt, но **не** доказывают durable persistence/restart personality-overlay.
- `run_lp_semantic_extra.py` (`personality_vote_writer`, строки 177, 902–911) хранит `bot_persona` в `_FakeDB`/`_FakePool` из `tests/test_bot_persona.py`, а не в реальном изолированном хранилище. Native poll/vote lifecycle/Writer prompt настоящие, но **durable `bot_persona` storage не проверен**.
- `run_media_events_viewer.py` — **component-level** свидетельство, не полный natural E2E: фото сохраняется вручную (`mr.persist_descriptor`), план компилируется прямым вызовом `TaskPlanRequest`/`compile_plan_outcome`, grant/directive инъецируются вручную (`grants.issue_grant`/`md.create_directive`), DirectChat заменён `SimpleNamespace`, `feature_gates.module_enabled` отключён. Полный natural путь `/shop` → request+photo → preview → confirm → payment/free order → durable directive → repeated deliveries вторым отдельным событием не пройден (см. `GAPS.md`).

## 2. Сводка свежих прогонов на exact base

| Набор | Итог | Evidence |
|---|---|---|
| `run_personality_group_viewer.py` — natural personality purchase/Writer/expiry/cancel/replacement | **PASS 27/27 checks (real model; overlay storage — in-memory double `MemoryOverrides`, не durable)** | `raw/out/personality/real-model-personality-group.json`; viewer `viewer-runs/vtsim-20261216T184605Z-lp-personality-group-viewer-57144e/` |
| `run_checkout_lifecycle_viewer.py` (clean rerun) — 4 checkout lifecycle scenarios | **PASS 42/42 checks** (16+6+14+6; real model; runtime wired with in-memory `MemoryOverrides`, durable personality overlay не проверялся) | `raw/out/checkout2/real-model-checkout-lifecycle.json`; viewer `viewer-runs/vtsim-20261216T*/lp-checkout-*` |
| `run_media_events_viewer.py` — event/photo directive component harness (restart/dedupe/real bytes) | **PASS 6/6 component checks — NOT full natural E2E** (manual photo persist, direct planner call, injected grant/directive, dummy DirectChat + modules disabled; /shop→photo→preview→confirm→order и второе отдельное событие не проверены) | `raw/out/media-events.json`; viewer `viewer-runs/vtsim-20261216T185254Z-lp-media-events-photo-repeat-42507f/` |
| `run_virtual_semantic_stand.py` — natural mute/media_restrict/media_allow через реальную модель | **PASS 45/45 checks** | `raw/out/vsem2/vtsim-20261216T195921Z-virtual-semantic-stand-88cffc/semantic_report.json` (+ `transcript.md`, `run.json`) |
| `run_lp_semantic_acceptance.py` — 13 natural real-model cases (первый полный прогон + focused retry4) | **11/13 сценариев PASS хотя бы раз**: 9/13 в первом + 2/4 в retry; 2 сценария FAIL (DEF-1/DEF-2) | `raw/out/lp-accept.json`, `raw/out/lp-accept-retry4.json`; viewer `viewer-runs/vtsim-20261216T19*/accept-*` |
| `run_lp_semantic_extra.py` — 8 новых natural real-model cases | **8/8 сценариев PASS, 159/159 checks** (18 personality_vote, 20 avatar, 24 image, 25 auction, 13 commercial, 17 deferred join, 28 task_temporal, 14 ban/unban retry; **storage double disclosed**: `personality_vote_writer` uses `_FakeDB`/`_FakePool` for `bot_persona`, all personality-overlay cases use in-memory `MemoryOverrides`) | `raw/out/extra-rest.json` (`personality_vote_writer`); `extra-vote-avatar2.json` (`avatar_purchase_restore`); `extra-two.json` (`image_credits_artifact`); `extra-rest2.json` (`auction_outbid_refund_cancel`, `moderation_deferred_join`); `extra-task-commercial.json` (`commercial_pricing`); `extra-task.json` (`task_temporal`); `extra-ban-unban2.json` (`moderation_ban_unban`) |
| `run_agency_viewer.py` — 29 agency/tool/params/negative cases полный прогон | **23/29 сценариев PASS, 325/342 checks**; 6 FAIL разобраны ниже | `raw/out/agency2.json`; viewer `viewer-runs/vtsim-20261216T20*/agency-*` |
| `run_agency_viewer.py --cases send_message,params_owner_slavik_phrase` — focused retry | `params_owner_slavik_phrase` **PASS 19/19**; `send_message` снова **FAIL (1/4)** при фактически доставленном сообщении | `raw/out/agency-retry2.json`; viewer `viewer-runs/vtsim-20261216T2014*/agency-*` |
| Deterministic supplement (local base): `pytest -q tests/test_shop_auction.py -k "protected or admin_seizure or zero_price_replacement"` | **3 passed, 19 deselected** | `logs/auction-protection-pytest.log` |

Все свежие прогоны сохраняют реальные модельные ответы/вызовы инструментов в JSON и реальные переписки в `viewer-runs/<run_id>/{summary.json,events.jsonl,timeline.md}`. `RUNS.md` индексирует все 87 каталогов прогонов (включая ранние/промежуточные попытки); каталоги также скопированы в локальный viewer root `/scratch/evidence/virtual-telegram-sim/`.

## 3. Команды (шаблон; реальные пути/аргументы)

```bash
# общий префикс
cd /tmp/lp-sem-20261216/work
export ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env
export ADMINBOT_VIRTUAL_SIM_ROOT=/tmp/lp-sem-20261216/viewer-runs
export PYTHONPATH=/tmp/lp-sem-smoke/cand
PY=/var/www/admin_bot/venv/bin/python
BASE=864e7a2bda60e493f7b03e5531f6545375727e6b

$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_personality_group_viewer.py --evidence-dir /tmp/lp-sem-20261216/out/personality --commit $BASE
$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_checkout_lifecycle_viewer.py --evidence-dir /tmp/lp-sem-20261216/out/checkout2 --commit $BASE --duration 3600 --work-root /tmp/lp-sem-20261216/work/checkout2
$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_media_events_viewer.py --env-file /var/www/admin_bot/.env --output /tmp/lp-sem-20261216/out/media-events.json --work-root /tmp/lp-sem-20261216/work/media-events --commit $BASE --base-commit $BASE
$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_lp_semantic_acceptance.py --env-file /var/www/admin_bot/.env --output /tmp/lp-sem-20261216/out/lp-accept.json --cases all --commit $BASE --base-commit $BASE --run-root /tmp/lp-sem-20261216/viewer-runs --work-root /tmp/lp-sem-20261216/work/lp-accept
$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_lp_semantic_acceptance.py --env-file /var/www/admin_bot/.env --output /tmp/lp-sem-20261216/out/lp-accept-retry4.json --cases params_temp_owner_or_member,params_condition_until_slava,params_buyer_temp_cancel_visibility,moderation_alias_clarify_replace --commit $BASE --base-commit $BASE --run-root /tmp/lp-sem-20261216/viewer-runs --work-root /tmp/lp-sem-20261216/work/lp-retry4
$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_lp_semantic_extra.py --env-file /var/www/admin_bot/.env --cases <case> --output /tmp/lp-sem-20261216/out/<file>.json --commit $BASE --base-commit $BASE --run-root /tmp/lp-sem-20261216/viewer-runs --work-root /tmp/lp-sem-20261216/work/<dir>
$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_virtual_semantic_stand.py --out /tmp/lp-sem-20261216/out/vsem2 --workdir /tmp/lp-sem-20261216/work/vsem --price 0 --source-commit $BASE --product-commit $BASE --product-repo /tmp/lp-sem-smoke/cand
$PY /tmp/lp-sem-smoke/cand/evidence/lp-semantic-e2e-20261216/scripts/run_agency_viewer.py --env-file /var/www/admin_bot/.env --output /tmp/lp-sem-20261216/out/agency2.json --cases all --commit $BASE --base-commit $BASE --work-root /tmp/lp-sem-20261216/work/agency2
```

## 4. Честный журнал попыток и исправлений harness (не продукта)

- **Personality:** PASS 27/27 с первого запуска (реальная модель; overlay хранится в in-memory `MemoryOverrides`, durable `ChatParamsPersonalityStore` не проверялся).
- **Checkout lifecycle attempt 1** (`raw/out/checkout/real-model-checkout-lifecycle.json`): 3/4 PASS; `answer_before_expiry_restart` FAIL — реальная модель классифицировала описание «Ты спокойный библиотекарь…» как `service_action="unusable"`. Focused diagnostic rerun (`raw/out/checkout-diag/…`) PASS; полный clean rerun `checkout2` PASS 4/4 (42/42). Первая попытка сохранена в raw/out как наблюдение стохастической семантической ошибки модели, не скрыта.
- **Media events:** первый запуск был FAIL из-за harness-дефекта (не импортирован `start_run`, не выровнены часы с durable `next_due_at`); после исправления только evidence-скрипта PASS 6/6 (`raw/out/media-events.json`) — это component-level проверка (см. §1), полный natural user journey с фото не пройден.
- **LP acceptance first full run** (`raw/out/lp-accept.json`): 9/13 PASS, 4 FAIL. Два FAIL исчезли после точечного повторного запуска при неизменном продукте (`params_temp_owner_or_member` → 10/10, `params_condition_until_slava` → 13/13; `raw/out/lp-accept-retry4.json`). Два FAIL воспроизвелись и в retry: `moderation_alias_clarify_replace` (DEF-1) и `params_buyer_temp_cancel_visibility` (DEF-2).
- **Extra cases:** часть ранних FAIL была дефектами самого evidence-harness (не поднят `start_run`, конфликт глобального `httpx` monkeypatch с реальным LLM — убран; неверный dummy image key; неверная проверка CTA-подписи; необходимость `caps.reset_cache()`), а также неправильная первая длительность бана (20m короче 1800s unban-poll — заменена на 2 дня). Все промежуточные JSON/логи сохранены в `raw/out`; итоговые свидетельства — в файлах из таблицы выше. `moderation_ban_unban` attempt 1 сохранён как `raw/out/extra-ban-unban.json` (harness timing failure), PASS attempt 2 — `raw/out/extra-ban-unban2.json` 14/14.
- **Agency full run:** `raw/out/agency2.json` 23/29 PASS, 325/342 checks; `raw/out/agency-retry2.json` — focused retry. Первый FAIL `params_owner_slavik_phrase` (7/14) прошёл в retry (19/19). Остальные FAIL разобраны в `GAPS.md`: `send_message` (фактическое сообщение доставлено, но канонический tool-вызов не сделан), два устаревших ACL-negative ожидания для некритичного per-chat параметра (теперь разрешён обычному участнику через delegated free task), `params_condition_until_slava` (2/30 checks: copy не называет Славу), `secret_read_negative` (утечки нет; инструмент вернул partial-локатор `config/settings.py`).
- **Патчи evidence-скриптов:** только в `evidence/lp-semantic-e2e-20261216/scripts/` (ранее существовавшие скрипты + новый `run_lp_semantic_extra.py`). Продуктовые файлы не менялись; `git diff --stat 04a1bab1a… 864e7a2bd -- services handlers config` показывает только согласованный продуктовый diff 2.58.356 (glyph/copy/UI), не внесённый этой задачей.

## 5. Ограничения и чистота

- Реальные Telegram-клиент, Telegram Stars/refund, реальный image provider, production PostgreSQL и production-сервис не тестировались по условиям задачи/безопасности; их границы симулированы.
- Скрипты запускались только на VPS в `/tmp`; production `/var/www/admin_bot` не изменялся в рамках запусков. **Очистка временных каталогов VPS `/tmp/lp-sem-20261216`, `/tmp/lp-sem-smoke` и локального `/tmp/lp-sem-pack` НЕ подтверждена сохранённым проверяемым логом** и не заявляется как доказанный факт; отдельного retained-лога очистки в candidate tree нет (см. `GAPS.md`).
- В evidence сохранены реальные ответы модели, tool-call результаты, независимые оракулы и viewer-транскрипты; секреты не выводились (`grep` проверка raw-выходов на ключевые паттерны — чисто).
