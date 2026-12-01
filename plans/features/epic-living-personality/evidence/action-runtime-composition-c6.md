# ACTION-RUNTIME-COMPOSITION-01 — AR-C6 evidence (observability + E2E closure)

Candidate code: `3d02018a0bfda05f130c25c9ae9aa8cac74bfb56` (tree `3465a39a5d11f36df595a159a745e90975cf1b5f`)
Base: `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (production 2.58.290; AR-C1…AR-C5 delivered)
Branch/worktree: `feat/ar-c6-observability` / `…/ar-c6-observability-6b1d4f02`
Date: 2026-12-02

Scope: inspector action layer, call-site census, deterministic E2E, additive
runtime emissions (authorized seam extension). No DDL/migrations, no
dependency/settings/keys changes, no prompt/persona edits, no second
executor/registry/queue. Version stays 2.58.290.

---

## 1. Что изменено

| File | Δ | Смысл |
|---|---|---|
| `services/execution_graph_source.py` | +~730 | action-слой `build_action_view`: goal → plan → actions → **resolved bind inputs** → **per-call policy** → outcome → receipt; bounded `bound_inputs`/`policy_decisions` (32) отдельно от 64-event журнала; R17-safe `record_action_step`; L1-goal больше не теряется |
| `services/agentic_events.py` | +~45 | `ACTION_PRODUCED` / `ACTION_DELIVERED` / `ACTION_BIND_SKIPPED` / `ACTION_BOUND` / `ACTION_POLICY` (enum 35→40) + R17-whitelists |
| `services/action_runtime.py` | +~45 | `publish_outputs(..., tool=)` → `ACTION_PRODUCED` (asset/inputs/provenance/source); `ActionAuthorization` несёт `origin/capability` |
| `services/tool_loop.py` | +~60 | `ACTION_BOUND` на успешный bind; `ACTION_BIND_SKIPPED` на cycle / bind-failure / required-block; `step`+`refs` в TOOL_CALL_* |
| `services/tool_router.py` | +~20 | `ACTION_POLICY` (allow/deny/class/reason/origin) на каждый dispatch; tool в publish_outputs |
| `services/image_generation.py` | +~40 | `ACTION_DELIVERED` (asset/message/source); receipt пишет `parent_message_ref="tg:<source>"` через существующий ledger-контракт |
| `web/api/analytics.py` | +~115 | read-model: receipts (+`parent_message_ref`), artifacts по run, `turn_trace`, declared policy; **provider шага** из `plan_meta` (nullable → «—»); fail-open |
| `web/app.js` | +~210 | inspector-блок: goal/action-узлы, **модели/провайдеры** (узел «Модели», goal axes), bound inputs, policy deny/allow, source ref, **delivery-only** строка; `index.html` не менялся |
| `tests/test_action_runtime_e2e.py` | новый | 16 E2E |
| `tests/test_agentic_events_round1026.py` | +7/−3 | осознанный пин enum 35→40 |
| `…/evidence/action-runtime-composition-c6.md` | этот файл | census + результаты + остаток |

---

## 2. Что показывает inspector (acceptance #1)

Цепочка в существующем timeline «Ответ (Pipeline)»:
`Цель → План/ревизии → Действия → План→Факт → Доставка/receipt`.

Для каждого действия видны:
- `tool`, capability/class, статус (ok/empty/failed/**denied**/skipped/unknown),
  размер, число опорных ссылок;
- **resolved inputs** (bind): `arg:from_step.output:type:ref_kind:ref_id`
  (например `claim:stt.text:text`, `url:search.text:text`,
  `source_image:s2.media:media:media:art_…`);
- **skip/block reason**: `required_dependency`, `missing_output`,
  `invalid_dependency`, `type_mismatch`, `cycle` + source step;
- **per-call policy**: `allow|deny`, `auth_class` (memory_read /
  external_read / paid_media / admin), `policy`, `origin`
  (explicit_command/ordinary/autonomous), reason (`no_user_turn`,
  `cross_chat_target`, `grant_required`, …);
- **source-media**: `source_message_id` выбранного сообщения; для доставленного
  медиа он durable в `mca_bot_outputs.parent_message_ref="tg:<id>"`;
- артефакт: `message_key` run/action, `asset_kind`, sha256, mime, размер;
- receipt: `tg_message_id`, `content_ref="artifact:<asset_id>"`, outcome.

**Модели/провайдеры (F1).** Отдельный узел «Модели» показывает каждую
реальную usage-строку: `step: model / provider`; provider берётся из
`goal.provider` (L1_PLAN) или `plan_meta->>'provider'` шага; если провайдер не
записан — честное `—` (не выдуманное значение). Goal-узел дополнительно
содержит `model`/`provider` в `axes` и в тексте ожидания. Это проверено
исполнением реальных computed `web/app.js` в node
(`test_inspector_renders_models_providers_and_placeholder`).

**Delivery-only (O6).** Если у хода есть только `delivery` (нет goal/плана/
действий), timeline не пустой: показывается одна строка «Доставка» с outcome,
каналом, `tg_message_ids` и receipt-ссылками
(`test_inspector_delivery_only_shows_delivery_row`).

Реальный фрагмент payload (синтетический прогон, поля из настоящих emitter'ов):

```json
{
 "goal": {"action": "tool", "response_act": "answer", "extent": "compact",
          "tone": "neutral", "bucket": "high", "source": "l1",
          "latency_ms": 180.0, "input_chars": 120, "model": "l1-mini",
          "provider": "prov-a", "inherited": true,
          "planned_action": "tool",
          "requested": ["web_search", "fact_check"],
          "resolved": ["execute_web_search", "fact_check"]},
 "actions": [
  {"action_id": "stt", "tool": "transcribe_video", "kind": "tool",
   "status": "ok", "round": 0, "refs": 1, "out_chars": 240},
  {"action_id": "check", "tool": "fact_check", "kind": "tool",
   "status": "ok",
   "bound_inputs": ["claim:stt.text:text"],
   "policy_decision": "allow", "auth_class": "external_read",
   "policy": "allow", "origin": "ordinary",
   "receipt_message_id": 987654, "delivery_status": "delivered"},
  {"action_id": "edit", "tool": "edit_image", "kind": "produce",
   "status": "ok", "asset_id": "art_aaaa…", "asset_kind": "edited",
   "sha256": "bbbb…64", "mime": "image/png", "byte_size": 81234,
   "source_message_id": 701,
   "bound_inputs": ["source_image:s2.media:media:media:art_src"],
   "policy_decision": "allow", "auth_class": "paid_media",
   "policy": "user_quota", "origin": "ordinary",
   "receipt_message_id": 987654, "delivery_status": "delivered"}
 ],
 "action_comparison": [
  {"key": "action:check", "label": "Действие",
   "title": "Вызов · fact_check", "planned": "evidence",
   "actual": "ok · delivered · tg:987654", "status": "match",
   "reason_ru": "Входы: claim:stt.text:text."}
 ],
 "delivery": {"outcome": "success", "channel": "text",
              "tg_message_ids": [987654],
              "receipts": [{"output_id": 1, "tg_message_id": 987654,
                            "output_kind": "media_caption",
                            "content_ref": "artifact:art_aaaa…",
                            "delivery_status": "delivered",
                            "source_message_ref": "tg:701"}]},
 "policies": [
  {"tool": "fact_check", "auth_class": "external_read", "effect": "read",
   "idempotent": true, "retryable": true,
   "decision": "allow", "policy": "allow", "origin": "ordinary"},
  {"tool": "edit_image", "auth_class": "paid_media", "effect": "transform",
   "idempotent": false, "retryable": false,
   "decision": "allow", "policy": "user_quota", "origin": "ordinary"}
 ]
}
```

Deny-пример (реальный `ToolRouter.dispatch`, пустой `query` → autonomous,
`generate_image` = paid_media): действие `status="denied"`,
`policy_decision="deny"`, `policy_reason="no_user_turn"`,
`auth_class="paid_media"`, `origin="autonomous"`; `action_comparison` → missing.

Шаблон `web/index.html` не менялся: используются существующие
`pipe-timeline`/`pipe-node`/`responsePlanComparison`; новые поля рендерятся в
`axes`/`reason_ru` action-узлов. Никаких новых публичных сообщений в чатах.

---

## 3. Census реальных call sites (что каждый теперь использует)

| Путь | Реальный вход | Что использует сейчас |
|---|---|---|
| Обычный Direct-ответ | `direct_chat_service.py:7432` → `chat_with_tools` (`tool_loop.py:1849`) | статический план + модельные раунды; bind `tool_loop.py:1612`; единственный `ToolRouter.dispatch` (`tool_router.py:2275`) → policy → handler → typed outputs; `ACTION_POLICY`/`ACTION_BOUND`/`ACTION_BIND_SKIPPED`/`ACTION_PRODUCED`/`ACTION_DELIVERED` |
| Инициатива | `direct_chat_service.py:20547` (`initiative=True`); план `:19931` | тот же Direct-контур/executor; отдельного нет |
| Image-команды | `direct_chat_service.py:16433` `maybe_handle_keyword`; `tool_router.py:8099` `_generate_image` | `image_generation.run_image_request:729` → `produce:2472`/`deliver:2487`; `ACTION_PRODUCED`/`ACTION_DELIVERED` + source ref |
| Media callbacks | `handlers/video_download.py:546/568`; `media_send`/`media_readiness` | существующий media-путь; C4 resume `task_supervisor:1185/1302` |
| Scheduler | `summary_scheduler.py:262/264`; initiative observer | summary generation (не action runtime) / initiative-turn (тот же Direct-контур); C4 maintenance sweep |
| Legacy fast tracks | `direct_execution.py:996/1245`, dispatch `:890` | тот же `ToolRouter.dispatch`/envelope |
| Factcheck | `factcheck_service.py:3990`, `checkup_service.py:719` | тот же tool-loop/dispatch |
| Memory / research | capability-tools через `CAPABILITY_TOOLS`/dispatch | существующий `ToolRouter`; второго pipeline нет |
| Delivery | `telegram_send.py:192`; `bot_output_ledger.py:80/200` | одна отправка; receipt `artifact:<id>` + `tg_message_id` + `parent_message_ref` источника |
| Admin | `get_bot_health`/`inspect_runtime`/`read_source_code` | существующие tools; declared `admin` class + per-call policy |
| Paid | `worker_budget.py:687/830/849` | один reserve/commit/release на действие; policy `paid_media` |

Emitter seams (аддитивно, fail-open):
`action_runtime.publish_outputs` → `ACTION_PRODUCED` (только при artifact);
`tool_loop` bind-success → `ACTION_BOUND`; bind/cycle/required-block →
`ACTION_BIND_SKIPPED`; `tool_router.dispatch` → `ACTION_POLICY`;
`image_generation.deliver_artifact` → `ACTION_DELIVERED` + parent ref.

---

## 4. E2E (настоящий runtime; live-чат отдельно)

`tests/test_action_runtime_e2e.py` — **16 passed**:

| Тест | Что доказывает |
|---|---|
| `test_comp07_voice_transcription_binds_claim_to_factcheck` | `transcribe_video` → `fact_check` claim из фактической расшифровки; inspector: `claim:stt.text:text` |
| `test_comp06_novel_primitive_order_needs_no_scenario_handler` | memory→search→fetch→fact_check; bind-цепочка видна в inspector; handler не добавлялся |
| `test_required_failure_blocks_downstream_with_visible_reason` | required-провал: child `skipped/required_dependency`, `from_step=root`, независимая ветка жива |
| `test_missing_output_skip_is_visible_not_silent` | пустой выход предка: consumer `skipped/missing_output`, `from_step=producer` |
| `test_per_call_policy_deny_is_visible_for_dispatched_action` | реальный `ToolRouter.dispatch`: autonomous `generate_image` → deny/no_user_turn/paid_media; action missing |
| `test_comp24_native_and_fallback_share_validation_and_executor` | native и fallback путь → одни вызовы/аргументы/исполнитель |
| `test_comp24_malformed_tool_call_fails_identically_in_both_paths` | кривой JSON одинаково отвергнут до dispatch |
| `test_comp08_archive_select_edit_deliver_and_receipt` | реальный `edit_image` + SQLite: archive → select → produce → один send → artifact+receipt; `source_message_id=701`, `parent_message_ref="tg:701"`, policy allow/paid_media |
| `test_executor_events_become_action_layer_without_extra_emitters` | TOOL_CALL-события → actions/comparison |
| `test_action_events_are_consumed_by_inspector` | `ACTION_PRODUCED/DELIVERED/BIND_SKIPPED/BOUND/POLICY` через реальный emitter → одно действие + bound input + policy |
| `test_emissions_do_not_change_executor_results` | с emissions и с no-op emitter — идентичные router.calls, финальный текст, tool_results |
| `test_inspector_renders_models_providers_and_placeholder` | реальные computed: goal.model/provider, узел «Модели» с `gpt-4o-mini / prov-b`; отсутствие provider → `—` |
| `test_inspector_delivery_only_shows_delivery_row` | delivery без actions/goal → одна строка «Доставка», без пустого timeline |
| `test_action_delivered_emission_is_a_real_oracle` | emission включён → ACTION_DELIVERED есть; выключен → оракул падает (доставка/receipt не зависят) |
| `test_action_recording_api_is_r17_safe_and_bounded` | R17/bounded контракт `record_action_step` |
| `test_census_single_executor_and_canon_tool_count_unchanged` | один dispatch, канон 19, Δ DDL=0 |

Live Telegram в «Тестовой» **не выполнялся**: MTProto-сессия недоступна, Web-
сессия разлогинена (внешний prerequisite, не имитировался). Fixture-level E2E
исполняет настоящий runtime/роутер/БД. Live-остаток: один reply-photo
stylization в «Тестовой» с проверкой одного сообщения, reply-target и receipt;
не выдаётся за выполненный.

---

## 5. Проверки

- `pytest tests/test_action_runtime_e2e.py` → **16 passed**.
- Action-runtime + graph batch (13 файлов) → **396 passed**.
- Parity batch (story/search/memory/factcheck/media/initiative + fallback +
  observability) → **387 passed, 5 failed**. Все 5 —
  `test_direct_fallback_recompose_asap32.py`; те же 5 падают на истинной базе
  `24d7c2439` без наших изменений (capacity/recompose-окружение), т.е.
  pre-existing. На той же базе `24d7c2439` подтверждены и 13 pre-existing
  падений `test_webapp_js_unit.py` (37 passed / 13 failed) — набор имён
  совпадает с кандидатом.
- Media/image suites отдельно → **154 passed**.
- `python -m compileall -q services web tests` → OK.
- `python -m tests.routes_contract --check` → `CHECK OK`.
- `node --check web/app.js` → OK.
- `git diff --check 24d7c2439..HEAD` → OK.

Поведенческая эквивалентность: `test_emissions_do_not_change_executor_results`
сравнивает прогон с реальными emissions и с no-op emitter — `router.calls`,
финальный текст и `tool_results` совпадают; единственное намеренное изменение
данных — `parent_message_ref` в durable receipt (новое поле существующей
колонки) для source-media provenance.

---

## 6. Честный остаток

1. **Live Telegram E2E** — внешний prerequisite (MTProto/Web-сессия), не
   выполнен; fixture-level E2E не выдаётся за live.
2. **Source-media durable только для доставленного медиа.** Durable-канал —
   `mca_bot_outputs.parent_message_ref`; при сбое доставки receipt'а нет,
   поэтому source остаётся только в in-memory `ACTION_PRODUCED` до TTL.
   Добавление колонки в `mca_media_assets` = DDL, запрещено задачей.
3. **Границы наблюдаемости (только display).** Action-слой — последние
   `ACTION_MAX_STEPS=16` действий; `bound_inputs`/`policy_decisions` — по 32
   строки; agentic-журнал — 64 события. На очень длинном плане (~33+ шагов)
   `L1_PLAN` может быть вытеснен, и `goal` пропадёт из inspector'а. Исполнение
   не затронуто. Эти лимиты зафиксированы комментарием в
   `execution_graph_source.py` рядом с `ACTION_MAX_STEPS`.
4. Per-call policy фиксируется для каждого dispatch; если `authorize_action`
   сам падает (fail-open default allow), решение помечается как allow без
   reason — это существующая семантика хука, не новая ветка.
5. `record_action_step`/`get_action_steps`/`get_bound_inputs`/
   `get_policy_decisions` — аддитивный runtime-API для будущих emitter'ов;
   текущий production-поток пишет через `ACTION_*` события. API покрыт
   контрактным тестом (R17/bounded), но в production пока не вызывается —
   это осознанная граница, не скрытая функциональность.

---

## 7. Инварианты

- Δ DDL = 0, Δ зависимостей = 0, Δ settings/keys = 0, Δ persona/prompt = 0.
- Один executor (`ToolRouter.dispatch`), один tool-loop, один реестр
  capability; второй registry/executor/queue не созданы.
- Канон инструментов: 19.
- R17: только id/коды/числа/шаблонные причины; `content_text` ledger'а не
  читается; байты артефактов недоступны read-model.
- Rollback: revert коммита; emissions fail-open, runtime-поведение не менялось
  (кроме намеренного `parent_message_ref` в receipt).
