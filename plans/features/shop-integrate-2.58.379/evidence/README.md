# SHOP-INTEGRATE-2.58.379 — интеграция личных окон магазина в R06-релиз 2.58.378

## Идентичность и границы

- Ветка интеграции: `release/2.58.379-shop`.
- База (HEAD до merge): `607474712601bcf9208727fae4e7fcc2077e234b`
  (production release 2.58.378 R06 evidence HEAD; deployed release commit
  `a793ed63f68785b340c278657f6b29dae2489d4b`; кодовая база R06 —
  `60589314862a6b55cf62f9d89d8f7e37e69168e0`).
- Вливаемый проверенный shop-кандидат:
  `fa98a45dd86a07bbce0d31e643aa4d51e4a6a998`
  (`feature/shop-private-windows-2026-12-23`, база 2.58.377
  `08a7af46d6b45f15c4cd11cda49784a2917b62df`).
- Merge выполнен в `release/2.58.379-shop` без force push; интеграционный
  merge-коммит содержит разрешения конфликтов, адаптацию R06-тестов под
  личные окна shop и этот evidence.
- Никаких изменений версии, production, deploy, реального Telegram/Stars,
  секретов, PERMsoc, owner prompts/personality/Style/settings/purchase/
  initiative не выполнялось. Owner audit и PERMsoc exception в `AGENTS.md`
  совпадают с базой байт-в-байт.

## Конфликты и решения на границе владельца

1. **`handlers/shop_service_cancel.py`** — R06 оборачивает короткий статус
   отмены в `prompt_composer.authorial_template` с сохранением
   `ProtectedText`/`/paysupport`, shop-ветка отправляла ответ через личную
   доставку `handlers.shop_panel._reply` вместо публичного `message.answer`.
   Решение: сначала применяется R06-озвучивание с защищёнными фактами, затем
   доставка идёт через общую личную доставку shop; минимальные тестовые
   двойники без транспорта (`from_user`/bot отсутствуют) получают уже
   озвученный точный текст через `message.answer`, поэтому R06-тесты не
   ломаются, а реальный Telegram-путь остаётся приватным.
2. **`tests/support/vote_simulation.py`** — R06 добавляет структурную
   provenance-метаразметку `current_delivery_meta` к `SendMessage`, shop-ветка
   добавляет эфемерные сообщения/`seq` для личных окон. Решение: объединённый
   `SendMessage`: ephemeral-ветка пишет `ephemeral_messages` с `seq` (и
   `delivery`, если мета есть), обычная — `messages` с `message_id`,
   `text`, `reply_markup`, `seq` и provenance `delivery`; сохранены все
   ephemeral edit/delete методы и R06 SendPhoto/rich-метаданные.

## Семантические пересечения после auto-merge

- `bot.py`: сохранены оба изменения — R06 `set_default_chat_llm` на
  startup/shutdown и shop startup-закрытие старых публичных окон +
  `full_identity=True` в addressee roster.
- `services/direct_chat_service.py`: сохранены R06 authorial-реплики/
  продолжения/инициатива и очистка shop-служебных фраз про списание;
  `handle_initiative` и `plan_initiative_decision` относительно базы
  `607474712` не изменены.
- `services/prompt_registry.py`: изменены только shop-метки/печати
  (`shop.task_plan`/`shop.moderation.intent`) проверенным shop-кандидатом;
  owner speech/style/genre/factory prompt-файлы
  (`chat_prompts`, `checkup_prompts`, `dream_prompts`, `factcheck_prompts`,
  `lore_prompts`, `mca_expression`, `nostalgia_prompts`,
  `prompt_style_blocks`, `summary_prompts`, `youtube_prompts`) не изменены
  относительно базы 2.58.378.
- `services/managed_directives.py` (R06) добавляет system-сообщение
  `<Speech_Base>` для loop-ответов; `tests/test_shop_task_event_context_01.py`
  адаптирован проверять весь набор сообщений loop-LLM (наличие Speech_Base
  system и данных события в user-сообщении), без отката R06-поведения.
- Shop-ответы отмены/оплаты теперь доставляются лично/eph; R06 симулятор
  (`tests/support/r06_real_world.py`, `tests/support/r06_personality_scenarios.py`)
  учитывает `ephemeral_messages`, эфемерные callback-кнопки и личную доставку
  как доставленный ответ; публичные ответы остаются в `messages`.
- `tests/test_shop_live_corrective_01.py`: два теста, менявшие глобальный
  `chat_params` cache, теперь восстанавливают предыдущий cache в `finally`;
  это устраняет утечку состояния в последующие personality-тесты (R06 читает
  cache первым и уважает monkeypatch `_chat_override` только без cache).

## Схема и сохранность состояния

- База R06: schema constants `65/56/55` (без DDL-миграции).
- Shop: аддитивная миграция v66
  (`shop_window_deliveries_v66`, таблицы `shop_panel_deliveries` и
  `shop_panel_links`); шаги миграций: `64 directive_event_content_v64`,
  `65 incident_job_evidence_v65`, `66 shop_window_deliveries_v66`.
- Probe: база, эмулированная на v65 (v66-таблицы удалены, запись в
  `schema_migrations(66)` удалена, `user_version=65`) с существующей старой
  строкой `shop_panel_windows(message_id=777)`, после `DatabaseService.initialize()`
  получила `user_version=66`, обе таблицы созданы, старая строка сохранена.
  `tests/test_lp_combined_integration_01.py` подтверждает набор шагов и
  schema-константы.

## Совмещённые проверки

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_shop*.py` | **2437 passed, 2 failed** — только 2 известных исторических дефекта базы: `test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`, `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout` |
| `pytest -q tests/test_shop_private_windows_2026_12_23.py` | **54 passed** (включая B1 exact edge, B3/B11 old-public-with-active-delivery, M01–M22, stable repeated-notice event keys) |
| `pytest -q tests/test_r06_personality_all_replies.py` | **26 passed**, включая 73-ID/231 матрицу |
| `python evidence/r06-personality-all-replies/scripts/run_r06_sim.py --out-dir /tmp/...` | **73 IDs / 231 runs / 231 PASS / 0 FAIL** |
| `python evidence/r06-personality-all-replies/scripts/owner_audit_probe.py . --out /tmp/...` | семантически совпадает с reviewed `owner-audit-probe.json` (отличается только измеренный timing float) |
| `python evidence/r06-personality-all-replies/scripts/baseline_compare.py` | **7/7 baseline fixed, 0 candidate failures** |
| `python evidence/r06-personality-all-replies/scripts/collect_invariance.py` | owner prompt files unchanged; shop-only `prompt_registry` seals changed by reviewed shop candidate; против базы 2.58.378 `handle_initiative`/`plan_initiative_decision` — 0 изменённых строк |
| `python evidence/r06-personality-all-replies/scripts/behavioral_eval.py` | честный **`blocked_no_product_llm`** (72 samples, no configured product LLM) |
| `pytest -q tests/test_lp_combined_integration_01.py tests/test_shop_private_windows_2026_12_23.py tests/test_r04_04_qrng_matrix.py tests/test_p0_prompts_core.py` | **93 passed** |
| Focused P0 factcheck / R05B non-browser smoke (`test_p0_fc_*`, `test_p0_r05_fc_*`, `test_r05b_qrng_consumers`, `test_r05b_scroll_contract`, `test_r05b_layout`) | **251 passed, 2 skipped** |
| `tests/test_prompt_versioning_enforcement.py`, `tests/test_release_manifest.py`, `tests/test_round1025_f8_registry.py` | **77 passed** |
| `python tools/gen_param_registry_round1025.py --check` | **CHECK OK** (768 == REGISTRY, R5/R17 OK) |
| JS: `tests/js/shop_*.js` + `moderation_preview_selector_test.js` | все OK (12/12) |
| `python -m compileall -q .`; `node --check web/app.js`; `git diff --check` | OK |
| Рендер Chromium fixed/tier-grid (1280×900, 390×844) | **PASS** (`planned features/shop-private-windows-2026-12-23/evidence/ui-fixed-price-check.json`, перезапуск на интегрированной ветке, 4 сценария ok=true) |
| Schema probe v65→v66 + state preservation | PASS (`user_version=66`, таблицы созданы, старая строка `shop_panel_windows` сохранена) |

## Release-validation blocker fix (после `4f4681e10`)

Release validation остановил выкладку на дефекте `handlers/shop_panel.py`:
`_reply` формировал `notice:{chat}:{user}:{id(message)}`, а CPython повторно
использует адрес объекта после GC. Разные запросы отмены/уведомления в том же
чате/пользователе получали один `logical_window`, и `deliver_owner` правил
предыдущее активное уведомление (или возвращал `not_modified`) вместо нового
сообщения; R06 P08 `repeat_cancel_notifications` падал недетерминированно.

Исправление на границе владельца:

- `handlers/shop_panel.py::_event_delivery_key` строит стабильный ключ
  события из доверенной идентичности Telegram: `callback.id` (хеш), затем
  `message_id`, `ephemeral_message_id`, `update_id`, а при отсутствии
  транспортной идентичности — уникальный серверный nonce (`uuid4`);
  `id(obj)` не используется.
- `_reply` использует `notice:<chat>:<user>:m<message_id>` (или иной
  стабильный ключ события): отдельные сообщения создают отдельные доставки,
  повторная доставка того же события с тем же `message_id` сохраняет
  идемпотентность (редактирование/без второго видимого сообщения).
- Аналогичный `logical_suffix or id(target)` в `send_personal_message`
  заменён на тот же `_event_delivery_key(target)`.
- Регрессия
  `tests/test_shop_private_windows_2026_12_23.py::test_repeated_shop_notices_use_stable_event_keys_not_object_ids`:
  реальный путь `shop_service_cancel.cancel_active_service` ×3 для одного
  chat/user с искусственно зафиксированным reused Python id даёт 3 разных
  `logical_window`, 3 новых ephemeral-сообщения и ни одного `edited`;
  отдельные уведомления и `send_personal_message` без suffix также различны;
  true duplicate того же `message_id` не создаёт второго сообщения.
- `tests/test_shop_ui_backend.py::fake_message` теперь выдаёт уникальный
  `message_id` на сообщение (инвариант Telegram: id сообщения уникален в
  чате), чтобы разные тестовые события не выглядели true duplicate.

Проверки после исправления:

- Focused P08 (`run_all_scenarios only={'P08'}`): **5/5 прогонов + ещё 3/3**
  все `P08 O/A/B` PASS, ключи `notice:...:m1001/m1002/...` различны.
- Полная R06 матрица `run_r06_sim.py`: **73 IDs / 231 runs / 231 PASS /
  0 FAIL**; `tests/test_r06_personality_all_replies.py`: **26 passed**.
- Targeted shop private/window/cancel/panel/votes/natural: **265 passed**;
  `test_shop_private_windows_2026_12_23.py` + `test_shop_cancel_intent.py`:
  **86 passed**; `test_shop_ui_backend.py`: **33 passed**.
- Полный `pytest -q tests/test_shop*.py`: **2437 passed, 2 failed** (только
  те же два исторических дефекта базы).
- `compileall`, `node --check`, JS 12/12, `git diff --check` — OK.

## Известные/внешние ограничения и residual

- Полный wildcard `tests/test_p0*.py` содержит исторические/env-зависимые
  падения вне focused smoke (vision UI Playwright требует отсутствующий
  chromium build, часть P0-тестов имеет baseline drift); целевой non-browser
  P0/R05B smoke выше зелёный. `tests/test_cfg03_param_audit.py` имеет 4
  падения по несвязанному списку dead-knobs, не входящему в release smoke
  и не изменённому этой интеграцией; параметрический реестр `--check` и
  `test_round1025_f8_registry` проходят.
- Live Telegram с тремя реальными аккаунтами, официальные клиентские
  ephemeral-наблюдения, реальные Stars/платежи и реальный LLM semantic
  behavioral acceptance не запускались: behavioral harness честно
  `blocked_no_product_llm`; это внешний residual, не PASS.
- Версия/релизная финализация не менялись: `APP_VERSION` остаётся 2.58.378
  до отдельного решения Orchestrator/DevOps; деплой и release finalization не
  выполнялись.
