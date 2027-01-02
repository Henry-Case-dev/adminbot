# M6 defaults, emergency axis and new-chat consent — candidate `85ced0a318d4eeef8d93bab74060903e65863749`

Дата: 2026-12-25. Ветка: `mod-acl-ux-01-resume-2027-01-02`.
Проверки: реальные `services.chat_params`, `services.feature_gates`,
`handlers.chat_lifecycle` с изолированным кэшем/профилем; это симуляция
функционального контракта, не production-прогон.

## Наблюдаемые свойства

### MAC-S0-09 / MAC-AMD-02 / MAC-S2-90: заводской default и сохранённый OFF

`tests/test_mod_acl_ux_m2_capability_state.py::test_new_completed_functions_default_on_and_saved_off_preserved`:

- при отсутствии глобального ключа (`world.globals = {}`) новые/исправные
  функции каталога (`initiative`, `stories`, `character`, `experience`,
  `random`, `factcheck`, `summary`, `direct`, `search`, `web`, `transcribe`,
  `video_summary`, `images`, `checkup`, `budgets`) резолвятся как
  `desired=True`, `effective_runtime=True`;
- для чата `-200` явные сохранённые `false` в
  `flags.initiative_enabled` и `memory.experience_learning_enabled` дают
  `desired=False`, `effective_runtime=False`, `source="chat"`,
  `chat_state="off"` — прежние значения владельца не перезаписываются.

`tests/test_mod_acl_ux_m2_resolver.py::test_stored_explicit_false_is_never_rewritten`
дополнительно запрещает запись (`set_chat_params` вызывает AssertionError) при
чтении/резолве и сравнивает снимок `cache.by_chat` до/после.

### MAC-S2-90: emergency_block — отдельная ось

`tests/test_mod_acl_ux_m2_resolver.py::test_env_kill_switch_overrides_table`:

- аварийный env-kill-switch (`MCA_EXPERIENCE_LESSONS_ENABLED=False`,
  `env:initiative=False`) даёт `emergency_block=True`,
  `effective_runtime=False`, но сохраняет `desired=True` (global master и
  выбор пользователя не подменяются);
- `test_new_completed_functions_default_on_and_saved_off_preserved` подтверждает
  заводское ON исправной функции;
- `tests/js/mod_acl_ux_m4_catalog_test.js` (строка 201) проверяет, что
  `emergency_block=true` отображается как emergency, а не как OFF;
- отчёт `ui/catalog/m4a-e2e-report.json` содержит проверку
  «аварийным переключателем» для всех пяти viewport без соответствующего
  failure (см. `ui/catalog/`; полный список 55 старых design/copy-failures
  описан в `reconciliation-2026-12-25.md`).

### MAC-S2-109: политика нового чата не глушит весь каталог

`tests/test_mod_acl_ux_m2_capability_state.py::test_new_chat_policy_consent_not_whole_catalog`:

- `chat_lifecycle.ensure_gates_defaults(-300)` записывает только явные
  `gates` (`permsoc`, `dream`, `nostalgia`, `lore_auto`) = `false` и не пишет
  `gates_opt_in`;
- при глобальном ON обычная продуктовая функция `initiative` остаётся
  `desired=True`, `effective_runtime=True` (одно `gates_opt_in=false` не
  выключает каталог);
- тяжёлые функции, требующие явного согласия (`dream`, `nostalgia`,
  `lore_auto`), при `opt_in=False` остаются `desired=False`,
  `effective_runtime=False`, `chat_state="off"` — молча не включаются.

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

## Ограничения

- Это функциональная симуляция на кандидате; production-значения чатов и
  реальная TMA-сессия не проверялись. Для строк с `live_required=true`
  (MAC-S2-90 не входит: у него `live_required=false`) в gate стадии review
  действует отдельное правило proof type; здесь типы `test`/`ui` честные,
  без подмены на `live`.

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
