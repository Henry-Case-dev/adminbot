# Release 2.58.291 — независимое ревью сборки (AR-C3 image-edit + AR-C6 observability + FCT221-R3-F1)

**Роль:** независимый Reviewer релизной сборки. Продукт не правился; проверялись байтовая идентичность трёх одобренных кандидатов, единственный union-файл `services/tool_router.py`, version-only bump и отсутствие незаявленных изменений.

**Кандидат релиза:** `bfea4f1646adf9f678f3070f08d6b447dafb2aa6` (tree `f02f9666d7a86b05bfac030dabba29daa8005bf2`), ветка `release/2.58.291`.
**База / production 2.58.290:** `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (tree `d0f4cc483cb2a10568bea40dd80a59a3a32ef0ba`, `APP_VERSION=2.58.290`).
**Одобренные входы:** image-edit `7ae5d2734` (review `32b814d80`), AR-C6 `3d02018a0` (review R2 `6e6f21ee8`), FCT221-R3-F1 `a320c4180` (review `7341727d6`).
**Дата:** 2026-12-02.

## Вердикт

**APPROVED_FOR_DEPLOY** — блокирующих находок нет. Продуктовые блобы равны одобренным кандидатам, единственное ручное объединение проверено в обе стороны и поведенчески, version bump обратим побайтово, набор падений профилей совпадает с базой по именам.

Одобрение — для уровня кода. Фактическая identity на проде, inspector на реальном прогоне и live Telegram остаются стадийными проверками (ниже, §6); локальный код не выдаётся за проверенный деплой.

---

## 1. Байтовая идентичность

`git diff --name-status 24d7c2439..HEAD` = 27 файлов (26 продуктовых/плановых + этот отчёт). Для каждого изменённого пути сравнены blob'ы HEAD с blob'ами кандидатов:

| Группа | Файлов | Результат |
|---|---|---|
| image-edit `7ae5d2734` (6 файлов; `tool_router` — union) | 6 | blob HEAD == blob кандидата |
| AR-C6 `3d02018a0` (10 продуктов/тестов) | 10 | blob HEAD == blob кандидата |
| FCT221-R3-F1 `a320c4180` (3 файла) | 3 | blob HEAD == blob кандидата |
| plans/evidence AR-C6 (2 документа) | 2 | blob HEAD == blob `6e6f21ee8` (R2-голова) |
| version-only | 5 | см. §3 |
| union `services/tool_router.py` | 1 | см. §2 |

Проверено, что кандидаты не потеряли файлов:
- `e10582249..7ae5d2734` = ровно 7 путей; `e10582249..24d7c2439` по этим 7 путям **пуст** (базы 2.58.288/2.58.290 в них не различаются) → взяты блобы кандидата.
- `24d7c2439..3d02018a0` = 12 путей (10 продуктов/тестов + 2 plans): все 10 взяты, 2 документа заменены на R2-голову.
- `24d7c2439..a320c4180` = 3 пути, все взяты; map/evidence-коммит не переносился.

**Замена двух документов AR-C6:**

```
git diff --name-status 3d02018a0..6e6f21ee8
M plans/features/epic-living-personality/evidence/action-runtime-composition-c6.md
M plans/reports/ar-c6-review-r1.md
git diff --numstat 3d02018a0..6e6f21ee8  → 1/1 + 111/0 = 2 files, +112/−1
```

Оба пути — только `plans/` (evidence + review), продуктовых блобов diff не касается; `3d02018a0` — предок `6e6f21ee8`. В HEAD evidence пиннит `3d02018a0bfd...`, плейсхолдера `__CANDIDATE_SHA__` в дереве нет. Замена не меняет одобренный продуктовый кандидат.

## 2. Union `services/tool_router.py` — проверка в обе стороны (code review)

Blob union: `44feecbbadb0048a46fac7b4b8a132641e6ede6e`.

| Направление | Факт | Соответствие кандидату |
|---|---|---|
| `git diff 7ae5d2734..HEAD -- services/tool_router.py` | 2 хунка, +21/−1: эмиссия `_ae.ACTION_POLICY` в `dispatch` перед handler'ом; `publish_outputs(ctx, step, outputs, tool=tool)` | нормализованный патч **равен** `git diff 24d7c2439..3d02018a0` по этому файлу (сравнение без `@@`/`index`) |
| `git diff 3d02018a0..HEAD -- services/tool_router.py` | 4 хунка, +54/−8: `_EDIT_VARIANT_PRIORITY`, сортировка+дедуп по `tg_message_id`, дедуп референсов по `asset_id`+`sha256`, гейт `await _icap.resolve_capabilities_verified(...)` | нормализованный патч **равен** `git diff 24d7c2439..7ae5d2734` по этому файлу |

Счётчики вхождений в HEAD-файле: `ACTION_POLICY` = 1 (стр. 2339, внутри единственного `dispatch`), `emit_agentic_event` = 1, `resolve_capabilities_verified` = 1 (стр. 8665), `publish_outputs(ctx` = 1 (стр. 8511), `_EDIT_VARIANT_PRIORITY` = определение + одно использование. Дублей/потерь нет.

Поведение: решение политики по-прежнему принимается один раз (`authorize_action`), deny-ветка возвращает тот же текст после аддитивной эмиссии (эмиссия в `try/except` и не влияет на результат); image-edit-гейт по-прежнему идёт в verified-резолвер, дедуп источников и `references_available = max_input_images − 1` не тронуты. Аргументы эмиссии входят в R17-whitelist `agentic_events` (`step/tool/status/allowed/reason/auth_class/policy/origin/capability`), `publish_outputs(..., tool=)` — существующая сигнатура keyword-параметра.

**Независимый runtime-пробел, закрытый пробой:** прямого теста на эмиссию `ACTION_POLICY` из реального `ToolRouter.dispatch` нет (`test_emissions_do_not_change_executor_results` патчит `tool_loop.emit_agentic_event` и использует TypedRouter). Поэтому выполнен отдельный временный пробник на union-дереве: `ToolRouter.dispatch` с подменёнными `_diagnostic_guard`/`authorize_action` (deny) и spy поверх настоящего `agentic_events.emit_agentic_event`.
Результат: `ACTION_POLICY` ровно **1** событие, `status=denied, allowed=False`, поля `reason/policy/auth_class/origin/capability/tool/step` переданы корректно, handler не вызван, возврат — прежняя строка `ОШИБКА <tool>: действие отклонено (...)`. Пробник удалён, в дерево не входит.

## 3. Version 2.58.290 → 2.58.291

5 файлов / 9 вхождений, обратная замена побайтово равна базовому blob'у:

| Файл | 2.58.291 | reverse_equal |
|---|---|---|
| `config/settings.py` | 1 | True |
| `plans/docs/param-registry-round1025.meta.md` | 1 | True |
| `tests/test_q07_field_stats.py` | 3 | True |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 | True |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 | True |

`git diff --word-diff-regex='[0-9.]+'` по 5 файлам: только `−2.58.290 / +2.58.291` (8 пар + settings), иных правок нет. Runtime: импорт `config.settings` из checkout'а релиза даёт `APP_VERSION='2.58.291'`; `24d7c2439` и `bac929b20` (ветка 2.58.290) — `2.58.290`. Тесты version-pins (`test_q07_field_stats`, `test_release_manifest`, `test_deploy_identity`) — 68 passed.

## 4. Границы изменения

- 27 путей; каталоги `config`, `plans`, `services`, `tests`, `tools`, `web`. Ни одного пути сверх трёх слайсов (+2 plans R2) и version-only набора.
- `prompts/`, `media/`, `requirements*.txt`, `database.py`, `services/migrations/`, `docker/`, `handlers/` — diff пуст.
- `web/` — только `web/app.js` и `web/api/analytics.py`; `web/index.html` и CSS не менялись (изменение UI — только computed-данные/поля inspector'а).
- DDL в diff по `services/` — 0 вхождений `CREATE TABLE|ALTER TABLE|DROP TABLE|CREATE INDEX|DROP INDEX|ADD COLUMN`.
- `config/settings.py` — 1 строка (+1/−1), только литерал версии; новых флагов/ключей нет.
- Отклонённый `f285cea97` (AR-C5, ветка `feat/ar-c5-authorization`) не предок HEAD; AR-C5-маркеров в HEAD нет (`services/direct_capabilities.py` не менялся, `tests/test_action_runtime_authorization.py` не менялся; в `image_generation.py` только pre-existing комментарий, AR-C5-правки строк 2608/2615 отсутствуют).
- Review-коммиты (`32b814d80`, `6e6f21ee8`, `7341727d6`) трогают только `plans/reports/*`; продуктовых путей от них нет.
- Новый endpoint inspector'а (`GET /api/analytics/execution/latest`) остаётся под `requires_global_admin()`; SQLite-выборки read-only, `LIMIT 8`, `content_text` не выбирается, `turn_trace` — только коды/id.
- Откат: `24d7c2439` — deploy предыдущего SHA, code-only: DDL/миграций/новых флагов/секретов нет, схема и данные не меняются.

## 5. Тесты и прогоны (venv проекта, Python 3.12, реальный checkout релиза)

| Прогон | HEAD 2.58.291 | База `24d7c2439` | Вывод |
|---|---|---|---|
| `test_ar_c3_image_edit_capability` + `test_action_runtime_e2e` + `test_fc_trust_fct221_r3_top_refuted` | **50 passed** (21+16+13) | — | ровно как в трёх review |
| Image/media/action-runtime профиль (40 файлов: 6 `test_action_runtime_*`, agentic_events, summary_execution_graph, 13 `*image*`, 20 `*media*`) | **1085 passed, 4 failed** | **1048 passed, 4 failed** | имена падений идентичны (`test_youtube_video_media.py`: `test_document_checks_size_only`, `test_fetch_failure_phrase`, `test_document_video_mime_transcribed`, `test_media_trigger_consumed_before_reactions`); дельта +37 = 21 AR-C3 + 16 AR-C6 |
| Factcheck профиль (44 файла: 16 `test_fc_trust_*` + 28 `test_factcheck_*`) | **980 passed, 7 skipped, 7 failed** | **967 passed, 7 skipped, 7 failed** | 7 падений — `test_factcheck_two_call_round1022.py`, набор имён идентичен; дельта +13 = новый FCT221-файл |
| `test_factcheck_two_call_round1022.py` отдельно | **9 passed** | — | падения только при совместном прогоне 44 файлов (предсуществующее межфайловое загрязнение) |
| `test_direct_fallback_recompose_asap32` + `test_webapp_js_unit` + `test_round1025_f8_registry` | **21 failed, 66 passed** | **21 failed, 66 passed** | `Compare-Object` по именам → **IDENTICAL FAILURE SET** |
| version-pins (`q07`, `release_manifest`, `deploy_identity`) | **68 passed** | — | |
| `compileall -q services tests web` | exit 0 | — | |
| `python -m tests.routes_contract --check` | `CHECK OK` | — | |
| `node --check web/app.js` | exit 0 | — | |
| `git diff --check 24d7c2439..HEAD` | exit 0 | — | |

Новых падений нет: каждое падение воспроизведено на истинной базе с теми же именами. Затронутые слайсом файлы в этих наборах не отказывают. Удалённых тестов нет (name-status: только A/M).

## 6. Честные границы (не выполнено локально)

1. **Live Telegram заблокирован** (сессия тестового аккаунта недоступна). Живые single-image edit, 2 references и reply-photo `edit_image` в «Тестовой» **не выполнялись** и не выдаются за выполненные.
2. **Inspector на реальном прогоне и браузерная проверка** (Playwright детерминированно + независимый Browser Use rendered inspection, desktop/laptop/mobile, loading/empty/error) **не выполнялись**: до деплоя нет реального direct-прогона с durable receipt/artifact-слоем. Детерминированное поведение реальных computed-функций `web/app.js` на реальном `build_graph` исполнено (5 inspector-тестов в 50-pass наборе), разметка/CSS не менялись; это доказательство уровня данных, а не рендера.
3. **Factcheck «честный insufficient» на реальном неоткрытом сниппете** проверен только fixture-level (13 тестов), не наблюдался live.

## 7. Наблюдения (не блокируют, не veto)

- O1. Эмиссия `ACTION_POLICY` из `ToolRouter.dispatch` не покрыта постоянным тестом; закрыто разовым независимым пробником (§2). Кандидат на будущий контрактный тест — не условие этого релиза.
- O2. Предсуществующие падения вне scope: 4 `test_youtube_video_media`, 7 `test_factcheck_two_call_round1022` (только в совместном прогоне 44 файлов), 21 в trio fallback/js_unit/registry — идентичны базе; 13 падений `test_webapp_js_unit` означают, что этот набор не даёт сигнала по `app.js` (компенсировано e2e-исполнением реальных computed-функций).
- O3. `plans/reports/ar-c6-review-r1.md` содержит R1-заголовок `NEEDS_FIXES` и добавленный R2-раздел `APPROVED_FOR_RELEASE_PREPARATION` — документ одобренной головы, продуктового влияния нет.

## 8. Deploy-stage (обязательно, DevOps)

- Identity: deployed SHA `bfea4f164`, `APP_VERSION=2.58.291`, health, схема/DDL без изменений, свободное место (`disk audit` + `disk cleanup --apply`, deploy-пул keep=2).
- Inspector на реальном прогоне: goal → «Модели» → actions → «Входы» → policy/deny → tg-receipt; **Playwright + Browser Use** на desktop/laptop/mobile, loading/empty/error.
- Live Telegram в «Тестовой»: single-image edit, 2 references, reply-photo `edit_image` — при появлении рабочей сессии.
- Factcheck: честный `insufficient_evidence` на неоткрытом сниппете.
- Откат: `24d7c2439` (code-only) при провале любой из проверок.
