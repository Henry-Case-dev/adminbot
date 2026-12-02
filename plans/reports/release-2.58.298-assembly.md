# Release 2.58.298 — сборка пяти shop-кандидатов

Статус: **кандидат собран и заморожен, ожидает независимого ревью. Push и deploy
НЕ выполнялись** (ни эта сборка, ни ветки кандидатов не отправлены на сервер;
production/SSH не затрагивались).

## 1. База и входные кандидаты

| Параметр | Значение |
|---|---|
| База | `0c71bf462` (production 2.58.297, schema v57) |
| Ветка сборки | `release-2-58-298` (локальная) |
| Рабочее дерево | изолированный worktree `.../worktrees/c742e4de9e92c489/release-2-58-298-675cd77931f8-7f133722` |
| Кандидат (продуктовый HEAD) | `5c3322a13` |
| Дерево кандидата | `ed828bebf1bc53e2115709d36bc017827d90e854` |
| Tip ветки (кандидат + этот отчёт) | docs-only коммит сверху; review смотрит содержимое `5c3322a13` |
| Объём | 52 файла, +8562 / −519 |

| # | Ветка | Tip | Продуктовый коммит | Миграция |
|---|---|---|---|---|
| 1 | `shop-task-delivery-state` (TASK-ORDER-DELIVERY-01) | `82f39c08d` | `329cf449d` | нет |
| 2 | `shop-interface-lifecycle` (SHOP-INTERFACE-LIFECYCLE-01) | `13d41f49c` | — | **v58 (единственная)** |
| 3 | `shop-adaptive-vote` (ADAPTIVE-VOTE-01) | `d0041b4c5` | — | нет (v55-таблицы) |
| 4 | `shop-admin-control` (SHOP-ADMIN-CONTROL-01) | `7904d9171` | `a8dfae51a` | нет |
| 5 | `shop-natural-purchase` (SHOP-NATURAL-PURCHASE-01) | `f703e8f99` | `87eb9f477` | нет |

Все пять веток проверены: `git merge-base <branch> 0c71bf462` = `0c71bf462`
для каждой; рабочее дерево на старте чистое.

## 2. Порядок слияний

| Шаг | Merge-коммит | Конфликты |
|---|---|---|
| 1 | `3a8467e14` merge TASK-ORDER-DELIVERY-01 | нет |
| 2 | `513279990` merge SHOP-INTERFACE-LIFECYCLE-01 | нет (auto-merge `bot.py`, `handlers/shop_panel.py`, `services/shop_panel.py`) |
| 3 | `305b05684` merge ADAPTIVE-VOTE-01 | нет |
| 4 | `1dbe3a59d` merge SHOP-ADMIN-CONTROL-01 | нет (auto-merge `web/api/shop.py`, `web/app.js`, `services/shop_vote_lifecycle.py`) |
| 5 | `a2ee4091d` merge SHOP-NATURAL-PURCHASE-01 | **3 файла / 5 ганков** (см. §3) |

## 3. Конфликты и разрешения (сохранены оба поведения)

### `bot.py` (1 ганк)
- HEAD: `_setup_shop_panel(_shop_service, store=_shop_panel_store)`
  (durable drafts, SHOP-INTERFACE-LIFECYCLE-01).
- natural: `_setup_shop_panel(_shop_service, llm=_llm_client)`.
- **Решение:** один вызов с обоими аргументами —
  `_setup_shop_panel(_shop_service, store=_shop_panel_store, llm=_llm_client)`;
  сигнатура расширена до `setup_shop_panel(service, *, store=None, llm=None)`.

### `handlers/shop_panel.py` (2 ганка)
1. Второй `def setup_shop_panel`: HEAD ставил durable store в `_sessions`,
   natural — `_natural_llm`. **Решение:** одна функция с `store` и `llm`,
   выставляет оба глобала.
2. Гварды стадий в `confirm`: HEAD — `expired → _show_expired`, natural —
   `awaiting_duration → «Сначала выберите срок»`. **Решение:** оба гварда
   подряд, каждый со своим `return` (истёкший черновик показывается, а незакрытый
   вопрос о сроке не проваливается в «Оформление устарело»).

### `services/shop_panel.py` (2 ганка)
1. Парсер `sp:`-callback: HEAD добавил `"o" → order_refresh` (admin-control),
   natural — новый `sp:nd:<token>:<seconds>` (`duration`). **Решение:** сначала
   разбор `nd`, затем `kind in ("st", "oc", "o")`; обе ветки диспетчера
   (`duration` и `order_refresh`) сохранены.
2. `__all__`: сохранены и `duration_choice_view`, и `expired_view`.

## 4. Интеграционные правки сборки (поведение, а не только текст)

1. **`services/shop_panel_store.py`: стадия `awaiting_duration` теперь истекает.**
   Natural-purchase добавляет стадию ожидания срока, а durable-store
   (interface-lifecycle) перечисляет истекающие стадии явным SQL-списком.
   Без правки брошенный черновик `awaiting_duration` жил бы вечно на SQLite,
   тогда как in-memory store (до слияния) его истекал. Добавлена в
   `_expire_due`; схема v58 не менялась (правка Python-списка, DDL тот же).
   RED→GREEN: `tests/test_shop_release_258298.py::test_awaiting_duration_ages_out_on_both_stores`
   падает на версии без правки (`1 failed`), проходит с ней (`2 passed`).

2. **Паспорт prompt-аудита приведён к собранному дереву.**
   Два кандидата добавили по `services/*.py` (`shop_panel_store.py`,
   `shop_natural_purchase.py`), поэтому фактических файлов под аудитом 366,
   а не 365. Пин обновлён `365 → 366`, §5 `docs/prompt-versioning-contract.md`
   пересчитан на кандидат 2.58.298: **366 файлов / 84 кандидата / 82 закрыто
   code_source / 2 allowlist / 0 вне реестра** (число prompt-кандидатов не
   изменилось: `shop_panel_store.py` prompt-констант не содержит). Семантика
   аудита не ослаблена — пин по-прежнему падает при дрейфе.

3. Добавлен `tests/test_shop_release_258298.py` (2 теста) — сквозной шов
   «natural purchase × durable draft store»: черновик с распознанным описанием
   и стадией `awaiting_duration` переживает перезапуск (новый экземпляр store на
   том же файле), выбор срока даёт preview, подтверждение создаёт ровно один
   заказ, повторное — честное «уже оформлен». Плюс паритет истечения стадии на
   обоих store.

## 5. Миграция v58 (единственная в релизе)

- `services/database.py`: `_SCHEMA_VERSION_SHOP_PANEL_DRAFTS = 58`,
  `MigrationStep(... shop_panel_drafts_v58)`, DDL — из
  `services.shop_panel_store.SHOP_PANEL_DRAFTS_DDL` (CREATE TABLE IF NOT EXISTS +
  2 индекса). Других добавленных шагов/версий в diff нет (только +33 строки).
- Прогон на temp-БД (реальный `DatabaseService.initialize()`):
  - fresh DB → `user_version=58`, таблица `shop_panel_drafts` + индексы
    `idx_shop_panel_drafts_owner`, `idx_shop_panel_drafts_expiry`,
    `schema_migrations` 1..58 ровно по одному разу;
  - копия v57 (удалены артефакты v58, `user_version=57`) → первый старт:
    `version=58`, таблица+индексы появились, строки v52..v57 сохранены
    (57 → 58 записей, `v52..v57 preserved: True`); второй старт — no-op
    (`identical=True`, `v58_count=1`);
  - копия v52 (старый production-бейзлайн) → `version=58`, все записи 1..58.
- Повторяемость: `tests/test_shop_panel_lifecycle_58.py` (12 тестов) включает
  fresh→v58, повторный `initialize()` без дубля, v57-copy → v58 без изменения
  заказов. `tests/test_shop_release_258297.py` (v52→v57, `>=57`) продолжает
  проходить.

## 6. Версия 2.58.297 → 2.58.298

По образцу предыдущего version-only bump (`d5733d652`, 292: 5 файлов / 9
вхождений):

| Файл | Вхождений |
|---|---|
| `config/settings.py` (`APP_VERSION`) | 1 |
| `plans/docs/param-registry-round1025.meta.md` | 1 |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Итого **9 вхождений / 5 файлов** (`18a6eb4b7`). Runtime-проверка:
`config.settings.APP_VERSION == "2.58.298"`. Исторические упоминания 2.58.297 в
комментариях/отчётах не переписывались.

## 7. Тестовая матрица (реальные прогоны, точные счётчики)

| Прогон | Результат |
|---|---|
| Пять целевых наборов + новый release-тест (`task_delivery`, `panel_lifecycle_58`, `adaptive_votes`, `natural_purchase`, `release_258298`) | **69 passed** |
| Широкий shop-набор `tests/test_shop_*.py` + `test_shop_web`, `test_action_grants`, `test_managed_directives`, `test_prompt_field_audit`, `test_evol018_prompt_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_direct_chat`, `test_direct_chat_handlers` | **879 passed, 5 failed** (все 5 — pre-existing, см. §8) |
| Только `tests/test_shop_*.py` (16 файлов до добавления release-теста) | 539 passed, 4 failed (те же pre-existing) |
| `py -3.12 -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `node tests/js/shop_ui_test.js` | `SHOP-UI-OK`, exit 0 |
| `py -3.12 -m tests.routes_contract --check` | `CHECK OK` для `routes_contract.json` и `shop_routes_contract.json`, exit 0 |
| `git diff --check` | exit 0 |
| Migration proof (temp v57/v52/fresh) | см. §5 |

Фокусные счётчики по кандидатам: task delivery 18, panel lifecycle 12,
adaptive votes 19, natural purchase 18, admin/web 40, release-сборка 2.
`pytest.ini` предупреждает о неизвестных опциях `timeout`/`timeout_method`
(плагин pytest-timeout не установлен в этой среде) — предупреждение, не ошибка.

## 8. Известные падения и base-identity (не регрессии релиза)

Каждое из 5 падений воспроизведено на чистой базе `0c71bf462` (checkout базы в
том же worktree, тот же интерпретатор/окружение), т.е. **не введено сборкой**:

| Тест | На базе | На кандидате |
|---|---|---|
| `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants` | FAILED | FAILED |
| `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute` | FAILED | FAILED |
| `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds` | FAILED | FAILED |
| `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds` | FAILED | FAILED |
| `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer`) | FAILED | FAILED |

`test_evol018_prompt_audit.py::test_grep_audit_counts_are_stable` на базе
проходил (364/364) и падал на сборке только из-за честного пересчёта файлов
(365→366) — исправлено пином по фактическому дереву, см. §4.2; после правки
проходит.

Причина 4 union-падений (`grant_unavailable`) в этой среде одинакова на базе и
кандидате; это существующий дефект окружения/фикстуры, а не поведение релиза,
и он не относится к пяти кандидатам. Non-blocking для приёмки релиза, отдельный
follow-up.

## 9. Что осталось независимым шагам (честно)

- Визуальные изменения web (`web/index.html`, `web/app.js`, `web/api/shop.py`)
  требуют **Playwright + Browser Use** на репрезентативных состояниях/вьюпортах —
  это делает независимое ревью/DevOps на этом кандидате; Builder браузерные
  прогоны не выполнял.
- Реальный Telegram E2E (`/shop`, natural purchase, adaptive vote, admin
  refund/cancel) не запускался: нет live-деплоя кандидата и не разрешалось
  трогать production. Юнит/интеграционные прогоны используют реальные
  entrypoints и реальный SQLite.
- Реальные Stars/деньги не использовались.

## 10. Фиксация

- Кандидат (продуктовое содержимое): `5c3322a13`; дерево
  `ed828bebf1bc53e2115709d36bc017827d90e854` (ветка `release-2-58-298`,
  локальная). Этот отчёт — docs-only коммит поверх кандидата (как в 2.58.297,
  где evidence-коммиты шли после кандидата `ce28a2943`).
- Изменённые файлы (52): см. `git diff --name-status 0c71bf462..5c3322a13` (5
  сервисов/1 новый сервис/1 новый store, `bot.py`, `handlers/shop_panel.py`,
  `handlers/shop_votes.py`, `web/*`, 13 тестовых файлов + 1 новый release-тест,
  4 отчёта кандидатов, `docs/prompt-versioning-contract.md`, 2 tool-пина).
- Удалённых файлов нет; `media/**`, `.env.example`, секреты и пользовательские
  значения не менялись.
- **No push. No deploy. No production/SSH. No real Stars.** Следующий шаг —
  независимое ревью кандидата `5c3322a13`.
