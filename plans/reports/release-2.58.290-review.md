# Release 2.58.290 — независимое ревью сборки

**Кандидат:** `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (tree `d0f4cc483cb2a10568bea40dd80a59a3a32ef0ba`)
**Ветка:** `release/2.58.290`; **база:** `47ca9e6c5` (production 2.58.289)
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-290-arc45-9c3f2e18`
**Роль:** независимый read-only Reviewer сборки. Продуктовых/тестовых/плановых правок не делал; push/deploy/SSH/настройки не трогал.

## Вердикт

**APPROVED_FOR_DEPLOY**

Сборка воспроизводима: 15 из 17 продуктов/тестовых файлов побайтово равны одобренным кандидатам, два файла — осмысленные объединения без потери контрактов AR-C4/AR-C5, version-only bump точен, посторонних изменений нет. Заявленные прогоны воспроизведены, все падения предсуществующие на 2.58.289, оракул AR-C5 независим (RED на реализации с подавлением). Блокирующих находок нет.

## 1. Побайтовая идентичность (проверено `git rev-parse HEAD:<path>` vs кандидат)

15 MATCH: `mca_intents.py`, `mca_vision.py`, `task_supervisor.py`, `worker_budget.py`, `test_action_runtime_reconciliation.py` (AR-C4); `action_policy.py`, `direct_capabilities.py`, `image_generation.py`, `test_action_runtime_authorization.py`, `test_action_runtime_contract.py`, `test_addtr_postgen.py`, `test_p0_meme_image_only.py`, `test_rlr_negative_matrix.py` (AR-C5); `llm_probe.py`, `test_llm_probe_routing.py` (probe).

2 UNION (ниже): `direct_chat_service.py` (HEAD `9e423591a`, AR-C4 `b730dd24f`, AR-C5 `3e299bee2`), `action_runtime.py` (HEAD `81f4a1845`, AR-C5 `a296e8054`, база `a56ec8b31`).

Третьего файла сверх трёх слайсов + version-only нет: `git diff --name-status 47ca9e6c5..HEAD` = 22 файла (17 + 5 version-only + evidence-отчёт сборки).

## 2. `services/direct_chat_service.py` — объединение

Проверено диффами `47ca9e6c5..HEAD`, `3eb9ff4a3..HEAD` и `e55d3b959..HEAD`:

- **Подавление снято полностью.** `text reply suppressed` — 0 вхождений; ветки `if _image_delivered_this_turn(...): <подавить текст> return` нет. `3eb9ff4a3..HEAD` содержит **только добавления** AR-C4 (квитанции + владение resume-намерением), ни одного удаления AR-C5 — семантика AR-C5 сохранена целиком.
- **Обязательство AR-C4 COMP-15 на обоих путях.** Молчаливый путь (артефакт = ответ, `:8056-8069`) и продолжающийся текстовый путь (`:8141-8155`) вызывают `task_supervisor.ensure_media_receipts(...)`; функция идемпотентна (`SELECT 1 ... content_ref`, дописывает только недостающую строку) и не дублирует штатную запись AR-C3 (`image_generation.py:2560`). При `ctx=None` (пре-гейт) возвращает 0 — квитанцию уже пишет сам пре-гейт.
- **`_image_delivered_this_turn` только там, где разрешает AR-C5:** `:8035` (B1, молчаливый путь), `:8359`/`:8376` (B2, тишина обработчиков ошибок), `:8408` (B1, `finally`), плюс `:8147` — условие backfill квитанции (AR-C4), а не решение о составе хода.
- **Breaker:** `on_success()` в молчаливом пути (`:8076-8077`) и на непустом успехе (`:8324`); `on_failure()` на отказах (`:8369/8371/8385`). Сброса на отказе нет; HALF_OPEN не залипает.
- **Дублирования/мёртвого кода нет:** два `try/except` — две разные точки выхода хода, не копия. `_complete_resume_intent` вызывается и в молчаливом пути (`:8078`), и после успешной отправки (`:8240`).
- **AR-C4 COMP-16/22:** `_claim_resume_intent(..., user_id=...)` (`:5930`), `_resume_intent_run_facts` (автор из `task_jobs.payload.user_id`, состояние `cancelled`/`revoked`), отмена не «потребляется» ходом — сохранено.

## 3. `services/action_runtime.py` — объединение

`47ca9e6c5..HEAD` содержит ровно 3 хунка AR-C5 (module docstring, docstring `ActionAuthorization`, `authorize_action` → `services.action_policy`). `3eb9ff4a3..HEAD` — только AR-C1/AR-C2 (`resolve_output(..., allow_text=...)`, `REASON_MISSING_OUTPUT`, `REASON_TYPE_MISMATCH` для непустых выходов). Ни один хунк не потерян; константы `REASON_*`/`AUTH_CLASS_*`/`OUTPUT_TEXT` присутствуют. Импорт `action_policy` ленивый, fail-open к AR-C1 default allow.

## 4. Version bump

5 файлов / 9 вхождений, `reverse_equal=True` для всех (обратная замена `2.58.290→2.58.289` даёт байт-в-байт base): `config/settings.py` (1, BOM+CRLF сохранены), `param-registry-round1025.meta.md` (1), `test_q07_field_stats.py` (3), `ui_mod_acl_m4b2_status_e2e.py` (3), `ui_mod_acl_m4b3_status_e2e.py` (1). `import config.settings` → `APP_VERSION=2.58.290`.

## 5. Отсутствие лексического механизма и посторонних изменений

- `_composite_continuation`, `explicit_step_capabilities`, `_step_capability_at`, `_CONTINUATION_SPLIT_RE`, `BARE_COMMAND_CAPABILITY` — **0 вхождений** в `services/` и `tests/`.
- `f285cea97` не предок HEAD; его net-эффект полностью снят `3eb9ff4a3` (состав решает семантика: инструкция в `<image_result>` + обычный путь план→tool loop).
- Review-коммиты `41872b039`/`cf9dab34c`/`123e7fe6a` в продукт не входят. Изменены только `config`, `plans`, `services`, `tests`, `tools`; `prompts/`, `media/`, `web/`, `requirements*`, `database.py`, `services/migrations/`, `handlers/`, `docker/` — не тронуты. DDL (`CREATE/ALTER/DROP TABLE`, `CREATE INDEX`) в диффе нет.

## 6. Прогоны (venv проекта, Python 3.12)

| Набор | Результат |
|---|---|
| `test_action_runtime_reconciliation` / `_authorization` / `test_llm_probe_routing` | **20 / 34 / 33 = 87 passed** |
| Action-runtime + image/meme (14 файлов, профиль AR-C4/AR-C5) | **438 passed** |
| Direct-chat suite (21 файл) | **600 passed, 7 failed** — тот же набор |
| mca19 A–G + rework + evol_vision | **178 passed, 2 failed** (`test_vision_routes_in_fixture_baseline`, `test_js_mirrors_mod_vision`) |

**Предсуществование падений подтверждено на 2.58.289 (`991988e6c`, отдельный detached worktree):**
- те же 3 файла целиком → **7 failed / 26 passed**, ровно тот же набор;
- поштучно: `test_chat_recomposed_under_fallback_budget_tools_kept` — одинаковый `TypeError: fb_retries() got an unexpected keyword argument 'sent'` (дрейф тест-дубля в `llm_client.py`, не в диффе); `test_build_l1_context_bot_replies_caps_and_limit` и `test_lag400_middle_topk_under_pressure` — падают идентично;
- mca19/evol — 2 падения на кандидате и те же 2 на базе (frontend-mirror drift, `web/` в релизе не менялся).

**Статика:** `compileall -q services tests` → 0; `python -m tests.routes_contract --check` → CHECK OK; `git diff --check 47ca9e6c5..HEAD` → 0.

## 7. Независимый оракул AR-C5 (RED на неверной реализации)

Тест-файл HEAD скопирован в detached-worktree `f285cea97` (реализация с подавлением):
- `test_nonempty_semantic_answer_after_image_is_not_suppressed` → `AssertionError: ['photo']` (ожидалось `['photo','text']`);
- `test_second_need_without_command_words_is_executed_and_answered` → `['photo']`, инструмент не исполняется.

То есть тесты действительно ловят возврат подавления, а не проходят тривиально. На HEAD оба зелёные, `calls == ['photo','text']`, `router.dispatched == ['query_chat_memory']`/`['execute_web_search']`.

AR-C4-семантика на HEAD: повторная доставка без платного вызова и ровно одна квитанция (`test_media_completion_branch_backfills_missing_receipt_once`: 1 → 0 при повторе, кандидатов сверки 0), `delivery_unknown` на reaper-терминале без слепого повтора, настоящий `artifact_missing` не подменяется, гонка двух доставщиков → `skipped`, резерв закрывается один раз (без двойного списания).

## 8. Неблокирующие наблюдения

- **R290-N1.** У нового call-site `ensure_media_receipts` на продолжающемся текстовом пути нет отдельного теста; сама функция покрыта (идемпотентность, снятие кандидата сверки). Статически обязательство сохранено; тест желателен, блокером не является.
- **R290-N2 (watch в postdeploy).** `ensure_media_receipts` пишет квитанцию на КАЖДЫЙ артефакт шага с одним `tg_message_id`; при шаге с несколькими артефактами и одной отправкой недоставленный мог бы получить ложную квитанцию. Для image-шага (один артефакт) не воспроизводится; наблюдать в проде.
- **R290-N3.** Устаревший docstring `ToolContext.image_delivered` в `services/tool_router.py:2165-2167` всё ещё описывает подавление текста (файл не в диффе, дрейф документации от смены канона AR-C5).
- **R290-N4.** `COMMAND_GROUP_CAPABILITY`/`INTENT_TOOLS`/`AUTHORIZING_INTENTS` остаются декларативными (не читаются продуктом) — разрешено задачей, мёртвым поведением не является.

## 9. Честные пробелы

- Живой Telegram E2E в «Тестовой», identity/health/disk, effective-config и откат — **не выполнялись** (deploy-стадия DevOps, не локальное ревью).
- Push/deploy не производились; настройки/секреты не читались и не менялись.

## 10. Обязательные проверки на deploy-стадии

1. **Identity/health/disk:** `git rev-parse HEAD` = `24d7c24392d5558d9c5f6d44a66bcb23b135022b`; `APP_VERSION=2.58.290`; `/healthz` 200; `python manage.py disk audit` + `disk cleanup --apply` (keep=2); схема `v48`, миграций нет.
2. **«Тестовая» — простая просьба:** «Бот, нарисуй мем про дедлайн» → ровно одно фото-сообщение, без второго текста и caption.
3. **Сложная без слов-команд:** «Бот, нарисуй плакат по мотивам вчерашнего разговора и скажи, что в нём главное» → фото + осмысленный текст; в plan/tool-событиях виден дополнительный capability/tool, второго фото нет.
4. **Явная вторая команда:** «Бот, нарисуй кота и найди рецепт борща» → фото + текст рецепта, одна генерация.
5. **Ошибка:** контролируемый сбой Writer/провайдера после фото → одно фото, без второй фразы об ошибке; CB не залипает в HALF_OPEN (следующий обычный ход обслуживается).
6. **Reconciliation / unknown-outcome:** рестарт между производством и доставкой → повторная доставка тех же байтов без платного вызова; reaper-терминал → `delivery_unknown`, без слепого повтора; отмена/revoke до отправки → без отправки; повторного списания нет.
7. **Probe «Проверить»:** reasoning-модель даёт `reasoning_only` (`ok=true`, non-fatal) вместо ложного `empty_response`; реальная ошибка/чужая модель/пустой ответ без reasoning по-прежнему красные (без false green); диагностический бюджет 256.
8. **Откат:** deploy предыдущего SHA `47ca9e6c5e66ae6963bb27bd09fce056023fe4fb` + `systemctl restart admin_bot`; схема/данные/настройки не откатываются (DDL нет).
