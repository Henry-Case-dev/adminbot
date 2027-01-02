# M2 runtime truth-table, observed axis and deferred publication — candidate `85ced0a318d4eeef8d93bab74060903e65863749`

Дата: 2026-12-25. Ветка: `mod-acl-ux-01-resume-2027-01-02`.
Проверки выполняются на реальных `services.chat_params`,
`services.feature_gates`, `services.permsoc`, `services.meme_initiative`,
реестре/адаптерах и SQLite-хранилище с изолированными профилями чатов.
Это симуляция functional acceptance по owner directive 2026-12-24, не
production-сессия и не production-лог.

## MAC-S2-TT-2 / MAC-S2-TT-3 / MAC-S2-TT-6

`tests/test_mod_acl_ux_m2_resolver.py::TRUTH_TABLE` содержит все шесть пар
`GLOBAL × CHAT`:

- `test_six_case_table_global_module` — для модуля `initiative` все 6 строк
  проверяют `desired`, `effective_runtime`, `chat_state`, `source`;
  - `GLOBAL OFF + CHAT INHERIT` → OFF, `chat_state="inherit"`, `source="global"`
    (MAC-S2-TT-2);
  - `GLOBAL ON + CHAT ON` → ON, `chat_state="on"`, `source="chat"` — явный
    chat override (MAC-S2-TT-3; фактическое поле `source` имеет значение
    `"chat"`, что и есть chat override в контракте резолвера);
  - `GLOBAL OFF + CHAT OFF` → OFF, `chat_state="off"`, `source="chat"`
    (MAC-S2-TT-6).
- `test_six_case_table_per_chat_experience` — те же шесть строк для
  per-chat `experience` и worker-гейта `jobs.learning_enabled_for_chat`.
- `test_absent_is_inherit_explicit_false_is_off` — отсутствие записи ≠
  сохранённый `false`.
- `test_global_off_chat_on_worker_runs_and_selects` — GLOBAL OFF + CHAT ON
  реально исполняется worker'ом, INHERIT-чаты остаются OFF.
- `test_stored_explicit_false_is_never_rewritten` — чтение/резолв не пишут
  настройки, сохранённые `false` не переписываются.
- `test_one_resolver_no_second_gateway` — модульный и gate-домен используют
  один резолвер и дают одинаковый `desired`/`source` для одинакового входа.

## MAC-S2-AX-05: observed подтверждается событием, а не effective_runtime

`tests/test_mod_acl_ux_m2_capability_state.py::test_observed_axis_confirmed_by_real_event_not_effective_runtime`:

- без activity provider: `desired=True`, `effective_runtime=True`, но
  `observed=None`, `last_activity_at=None` — оси не выводятся из runtime;
- при provider, вернувшем `last_activity_at="2026-11-09T09:00:00+00:00"`:
  `observed=True`, `last_activity_at` сохранён;
- при `emergency_block=True`: `effective_runtime=False`, но `observed=True`
  остаётся фактом события.

В кандидате `services/chat_params.py:resolve_capability` выставляет
`observed=True` только при фактическом `last_activity_at` от провайдера;
без события ось остаётся `None`.

## MAC-S10-20: отложенный результат не публикуется после OFF

`tests/test_mod_acl_ux_m2_inflight.py::test_deferred_meme_not_published_after_chat_off`:

- отложенный мем создан до выключения чата;
- после OFF `deliver_deferred` возвращает `published=False`,
  `reason=SKIP_INITIATIVE_DISABLED`;
- `sender` не вызывался (`sent == []`);
- активная отложенная строка закрыта терминально (`deferred_active_row is None`),
  байты артефакта удалены.

## M2 aggregate (MAC-M2-01)

Сводная веха M2 подтверждается совокупностью существующих и новых проверок:
- canonical resolver и adapters/consumers: `test_mod_acl_ux_m2_consumers.py`,
  `test_mod_acl_ux_m2_runtime_edges.py`, `test_mod_acl_ux_m2_tristate_write.py`,
  `test_mod_acl_ux_m2_inflight.py`, `test_mod_acl_ux_01_m21_gates.py`,
  `test_mod_acl_ux_01_m21_adapters.py`;
- truth table, observed, сохранённые значения и отсутствие второго gateway:
  `test_mod_acl_ux_m2_resolver.py`, `test_mod_acl_ux_m2_capability_state.py`;
- новые UI-проверки S2-81/S15-1-01/AC-02: см.
  `m2-s2-81-s15-1-01-ac-02-s2-90-rendered.md` и `ui/catalog/`.

## Команды и результаты

```
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_mod_acl_ux_m2_capability_state.py \
  tests/test_mod_acl_ux_m2_resolver.py \
  tests/test_mod_acl_ux_m2_runtime_edges.py \
  tests/test_mod_acl_ux_m2_consumers.py \
  tests/test_mod_acl_ux_m2_tristate_write.py \
  tests/test_mod_acl_ux_m2_inflight.py \
  tests/test_mod_acl_ux_01_m21_gates.py \
  tests/test_mod_acl_ux_01_m21_adapters.py
```

Результат: `122 passed, 1 warning in 6.38s` (`test-output/pytest-m2.txt`).
UI-прогон каталога: `ui/catalog/m4a-e2e-report.json` (целевые проверки
S2-81/D9/D6 проходят; 55 старых design/copy-ожиданий перечислены в
`reconciliation-2026-12-25.md`).

## Ограничения

- Это не production-наблюдение пар GLOBAL/CHAT: production-значения не
  менялись. Для строк с `live_required=true` gate стадии review требует
  proof type `live|ui|provider`; backend-доказательства здесь имеют честный
  тип `test`, UI-доказательства — `ui`. Тип `live` не подменялся.

## Перепроверка 2027-01-02 (интеграция с production-базой 2.58.392)

Кандидат пересобран merge-коммитом `85ced0a318d4eeef8d93bab74060903e65863749`
поверх production-базы `2fac582f4a396117e5c48cc0f217fe62ec74eadc` (2.58.392,
`release/2.58.392-p0`) с сохранением всех прежних коммитов ветки; добавлен
production activity provider для MAC-S2-AX-05 (см. `m2-activity-provider.md`).
Все команды ниже перепройдены на `85ced0a31`; актуальные логи — в
`test-output/` этого каталога. Исходные ограничения о симуляции и отсутствии
production live сохраняются. Статусы карты, разделение обязательной
симуляции и опционального live, а также оставшиеся REVIEW/PENDING —
в `reconciliation-2027-01-02.md`.
