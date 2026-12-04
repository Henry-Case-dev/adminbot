# Release 2.58.308 — assembly (FROZEN candidate for independent review)

**Дата:** 2026-12-04
**Ветка:** `release-2-58-308`
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-308-00a4322cd804-67da99d1`
**Линия:** production-frozen `release-2-58-307` @ `8fcc95279` (2.58.307), НЕ master.
**Статус:** FROZEN. Деплой, рестарт, live-сообщения НЕ выполнялись.

## 1. Коммиты

| Роль | Commit | Merge-родители |
|---|---|---|
| База (production 2.58.307) | `8fcc95279` | — |
| Plan delivery shape + lexical intent removal (`ec0adb85d`, LP-ARCH A / A.5) | `9ac527699` | `8fcc95279` + `ec0adb85d` |
| Pre-payment clarification (`2614b366e`) | `466ee7b31` | `9ac527699` + `2614b366e` |
| Version bump 2.58.308 + пин/аудит | `c9de978e2` | — |
| Test-maintenance (только `tests/`, этот отчёт) | freeze | — |

`git merge-base --is-ancestor 9ac527699 HEAD` = yes; `466ee7b31` = yes. Оба merge-родителя — предки базы отчёта.
Никаких новых merge сверх двух одобренных единиц не выполнялось.

## 2. Version bump

`APP_VERSION = "2.58.308"`.

`c9de978e2` добавляет строку версии в 9 файлов / 14 вхождений, из них:

- **5 файлов / 9 вхождений — собственно bump:** `config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1).
- **4 файла / 5 вхождений — комментарии пин/аудита:** `services/prompt_registry.py` (2), `tests/test_evol018_prompt_audit.py`, `tests/test_expression_isolation_followup.py`, `tests/test_p0_prompts_core.py` (по 1).

`2.58.307` остаётся только как провенанс/предыдущая версия.

## 3. Prompt seals / pins — честный пересчёт из merged registry

| Проверка | Значение |
|---|---|
| `FACTORY_SET_SHA256_12` | `2ab692443855` |
| `factory_set_fingerprint()` | `2ab692443855` (совпадает) |
| `seal_integrity()` | `{}` |
| `direct.base.l1_planner` | `('l1-planner-explicit-form', '1d3fac099fb2')` |
| `shop.task_plan` | `('shop-task-plan-05', '02654a5d4149')` |
| `shop.moderation.intent` | `('shop-moderation-intent-02', '183dbd4b7540')` |
| `shop.moderation.edit_intent` | `('shop-moderation-edit-intent-01', 'a6e3755a7738')` |
| `shop.natural_purchase.intent` | `('shop-natural-purchase-intent-01', '73485d58f344')` |

Печати сняты с фактического текста: для каждого блока `sha12(_factory_text_raw(id))` совпадает с печатью (`seal_integrity()` пуст).

**Доказательство, что пин снят из merged registry, а не переписан руками:**

- `factory_set_fingerprint()` = sha12 по `"\n".join(f"{block_id}::{sha12(text)}")` всех непустых текстов; результат равен константе, т.е. константа — детерминированный отпечаток merged текстов.
- На merge-коммитах `9ac527699` и `466ee7b31` пин набора был ещё `e7526810f638` (устаревший, от 2.58.307), а печать `l1_planner` уже `1d3fac099fb2`. То есть состояние было честно несведённым.
- `c9de978e2` меняет в `services/prompt_registry.py` **только** константу `e7526810f638 → 2ab692443855` и комментарий; ни одна другая строка реестра не изменена (`git diff 466ee7b31..c9de978e2 -- services/prompt_registry.py`).
- Значения по коммитам: base `8fcc95279` = `e7526810f638`; `ec0adb85d` = `26f77cf6ce3e`; merged+recompute `c9de978e2` = `2ab692443855`.
- Канонический текст `ec0adb85d` сохранён: `git diff ec0adb85d..HEAD -- services/chat_prompts.py` пуст (файл байт-идентичен), а печать `1d3fac099fb2` соответствует merged тексту.

## 4. Sweep удалённых символов (REL-307-F1)

```
git grep -n -E 'MAX_DELIVER_MESSAGES|explicit_form_override|build_tool_plan|tool_plan_enabled|DIRECT_TOOL_PLAN_ENABLED' \
  -- ':!tests' ':!plans' ':!docs' ':!evidence'
```

**Вывод: пусто (exit 1).** Ни одного обращения production-кода.

Удалённые публичные помощники `response_extent` также без production-вызовов:
`explicit_separate_messages`, `explicit_form_override`, `resolve_tool_name`, `build_tool_plan`, `tool_plan_enabled`, `_fetch_steps_policy` — 0 совпадений вне `tests/plans/docs/evidence`.

Остаточные упоминания — только:
- `tests/` — тесты, фиксирующие удаление (`test_lexical_intent_removal_2026_12_04.py`, `test_mca23_response_plan.py` и др.);
- `plans/`, `docs/`, `evidence/` — исторические документы.

Дополнительно:
- `config/settings.py`: удалён `DIRECT_TOOL_PLAN_ENABLED` (ClassVar), ничего не добавлено.
- В product-diff (`services handlers web config bot.py`) **нет** добавленных `re.compile`.
- **Нет** добавленных числовых ALLCAPS-констант и новых `*CAP*`-констант (найденное совпадение — длинный комментарий `APP_VERSION`, не код).

## 5. Schema — миграций НЕТ (доказано)

- `git rev-parse 8fcc95279:services/database.py` == `git hash-object services/database.py` == `afd16c5dbf6e4eee6033b45f0888783196693fe2` → **байт-идентичен**.
- В diff `8fcc95279..HEAD` по `services/ handlers/ web/ config/ bot.py` нет ни одной добавленной строки `CREATE TABLE|ALTER TABLE|DROP TABLE|CREATE INDEX|DROP INDEX|SCHEMA_VERSION=|MIGRATION_STEP` (пусто).
- `services/managed_directives.py` и `services/action_grants.py` не входят в diff; `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52` без изменений.
- Действующая схема остаётся прежней (v59, как в 2.58.307); новых `pre_migration_*.db` не будет.

**Вердикт: code-only release, schema без изменений, DDL 0, backup/restore не требуется.**

## 6. Изменённые файлы

`8fcc95279..HEAD` (включая этот отчёт и test-maintenance): **55 файлов, +2644 / −891**.

Ключевые: `services/direct_chat_service.py`, `services/direct_l1.py`, `services/chat_prompts.py`, `services/response_extent.py` (−443, удаление лексического детектора), `services/prompt_registry.py`, `services/prompt_migrations.py`, `services/shop_task_plan.py`, `services/shop_service.py`, `services/shop_panel*.py`, `handlers/shop*.py`, `web/api/shop.py`, `config/settings.py`, evidence нового контура, новые/расширенные тесты.

## 7. Тесты

### Targeted (release worktree, venv проекта)

| Набор | Результат |
|---|---|
| plan delivery shape, lexical removal, prompt audit/pins/migrations (6 файлов) | **98 passed** |
| shop prepay/web, direct L1 contracts, speech (9 файлов) | **162 passed, 1 failed** |
| mca23, extent/soul, evol, writer/tech-reasoning, evidence, clar (14 файлов) | **386 passed, 1 failed** |
| **Итого targeted** | **646 passed, 2 failed** |

Оба targeted-падения **base-identical** (воспроизведены на чистой базе `8fcc95279` по тем же node id):

1. `tests/test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit`
2. `tests/test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`

### Broad `-k "shop or direct or l1 or delivery or prompt or extent or plan or clarify or moderation or vote or grant or lexical"`

| Tree | Результат |
|---|---|
| Candidate (freeze tip) | **4758 passed, 63 failed, 8 skipped, 2 errors**, 20673 deselected (588.34 s) |
| Clean baseline `8fcc95279` (detached worktree) | **4706 passed, 64 failed, 8 skipped, 2 errors**, 20717 deselected (651.32 s) |

Сравнение множеств падений: **candidate-only = 0**. Все 63 падения candidate присутствуют на базе (2 errors — тот же parametrized node на обоих деревьях). Base-only = 1: `test_asap_fc_voice_l1_decision_profile.py::test_direct_service_l1_payload_gets_profile_from_turn_frame` (candidate проходит, т.к. этот тест обновлён в релизе).

**Test-maintenance, выполненный при сборке (не изменение продукта):**

1. `tests/test_speech_p0_core_serious.py::test_l1_rule_routes_material_to_research_and_opinion_to_answer` — тест пинил `_DIRECT_L1_PLANNER_RULES_SC12`, тогда как активный канон намеренно стал SC13 (правило 8: явная форма ответа). Обновлён на SC13: сохранены routing-проверки правила 7, байт-совпадение правил 1–3 с R3B, новая фраза явной формы и байт-совпадение хвоста с правила 9 с PA5W2.
2. `tests/test_model_routing_call_sites.py::test_direct_call_sites_use_the_documented_roles` — жёсткое окно 900 символов; фактическое `**_tool_loop_kwargs` в tool-loop-вызове теперь на смещении 907 после переформатирования. Окно заменено извлечением вызова по парным скобкам; сама проверка (`**_tool_loop_kwargs` внутри вызова) не ослаблена.

После правок оба файла: **22 passed**.

**Наблюдение (не дефект релиза):** `tests/test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas` — плавающий тест, воспроизведён и на базе (1 падение из 3 прогонов), standalone-сценарий на обоих деревьях даёт корректный `mismatch/sha_conflict`.

### Hygiene

- `git diff --check 8fcc95279` (рабочее дерево) — OK; удалена лишняя пустая строка в конце нового тест-файла `tests/test_shop_prepay_clarify_2026_12_04.py`.
- `py_compile` изменённых тестов — OK.
- `tests/test_release_manifest.py` + `version_contract.py` + `test_evol018_prompt_audit.py`: 30 passed / 1 flaky (см. выше).

## 8. Deployment (в этой задаче НЕ выполнялся)

Не деплоить до независимого review и авторизованного DevOps. После одобрения — штатный путь: exact identity, `release_manifest`, `systemctl restart admin_bot`, health/version/schema/pins, disk audit/cleanup.

## 9. Code-only rollback

- **Rollback target:** `8fcc95279` / **2.58.307**.
- Схема та же, миграций нет — restore БД не требуется.
- Branch-level revert не нужен: деплой `8fcc95279` эквивалентен и проще.

## 10. Непроверенное / честные пробелы

- Независимый review ещё не выполнялся; деплой не выполнялся.
- Broad-набор не сравнивался по каждому из 63 падений отдельным прогоном на базе; base-identity установлена сравнением полных списков падений (все 63 присутствуют на базе) и точечной проверкой двух targeted-узлов.
- 2 `ERROR` в broad — тот же parametrized узел на обоих деревьях, релизом не введён.
- Live/Telegram E2E в рамках сборки не запускался (задача — сборка, не приёмка).

## 11. Итог

Release 2.58.308 собран на production-линии `8fcc95279` (2.58.307): две одобренные единицы влиты real-merge, версия `2.58.308`, пин `2ab692443855` и печати сняты один раз из фактического merged registry (`seal_integrity()` пуст), schema без изменений (`services/database.py` байт-идентичен), удалённые символы в production-коде отсутствуют, новых капов/лексики нет. Targeted 646/2 (оба base-identical); broad candidate 4758/63 vs base 4706/64, candidate-only 0.
**Деплой не выполнялся. Ждёт независимого review и авторизованного деплоя.**
