# Release 2.58.289 — mechanical assembly (model probe + LLM client lifecycle + version bump)

**Роль:** сборка релиза из двух независимо одобренных кандидатов (`APPROVED_FOR_RELEASE_PREPARATION`) + отдельный version-only bump. Никакой продуктовой правки в этой задаче не делалось.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-289-arc45-3f6a1c2d`, ветка `release/2.58.289`.
**Дата:** 2026-12-01. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не трогались.

## Идентичность

| Роль | Значение |
|---|---|
| Base (production 2.58.288) | `e10582249745b68bb218c40dbb0fe3cd067a977d` (tree `f5d41fb8f39550e96758e8260c8f3e74f2088ecb`) |
| Кандидат 1 — probe | `e98550b8605bc35b00618c2f7b47306e423fe31b` (tree `172f75c0861291df8138e3ddbb04a0094030249c`), ветка `hotfix/model-probe` |
| Кандидат 2 — LLM client | `414bd5ed803fc444ab1ec2454ec3828a725b5f29` (tree `0002e04976ff76f085144ce67902c2c7089c39fd`), ветка `hotfix/llm-client-lifecycle` |
| Review probe (r2) | `4a536eff1` → `plans/reports/model-probe-review-r1.md` |
| Review LLM client | `375374ba8` → `plans/reports/llm-client-review-r1.md` |
| Commit сборки продукта | `5c2cc304a466172d011b5d6fbd889ad622001efa` (tree `499a9154583c80a2c494a26d2e4048d5f98c9278`) |
| Version-only commit | `bec843da558e3512e4b455ab6c6ad313be5f582b` (tree `18c2df588a1035b658c173ddea1f40f30ee35b23`) |
| Этот evidence-коммит | финальный HEAD ветки `release/2.58.289` |

## Метод сборки

Whole-commit cherry-pick не использовался: ветка probe содержит review-коммит `6f92dab8f` (`docs(review): model-probe review-r1 — NEEDS_FIXES`), который в релиз не входит. Взяты только точные review-файлы кандидатов: `git checkout <candidate> -- <paths>` (index + worktree получают blob кандидата). Наборы файлов двух кандидатов не пересекаются, поэтому порядок применения значения не имеет.

Проверка непересечения: `git diff --name-status e10582249..e98550b86`, `git diff --name-status e10582249..414bd5ed8` — общих путей нет (5 и 4 файла соответственно).

## Побайтовая идентичность (HEAD)

Blob каждого продукт/тест-файла в HEAD равен blob того же файла в кандидате (сверка `git rev-parse <cand>:<path>` == `git rev-parse HEAD:<path>` — все 9 совпали, работа/индекс/кандидат совпадали и до коммита):

```
services/llm_probe.py                    bd3896200ff099d3298867ec3291ee86b3d96bd8   (probe)
services/model_slots.py                  307879b0272edbea9c51188eef810152a0f60bd6   (probe)
tests/test_llm_probe_routing.py          9608a48155df5f54348927e597e6ae1f9b79d47c   (probe)
tests/test_round106_ia_smoke.py          87b360b6092ce5cbb694ac205bda044e33c7ecbb   (probe)
tests/test_status_service.py             ebff8b4761e38a4361b88ecf54c9d187d20aaf2f   (probe)
services/llm_client.py                   1b4b633d74cdf5b6ed1dfb103c6c01f0ecb2afc6   (llm-client)
services/mca_experience_jobs.py          897ed8d6a08c030774bf99b602e25acd99a7bc32   (llm-client)
services/model_capacity.py               8bb4a55c6df25d4e6176547b09eda0b12e7d09a3   (llm-client)
tests/test_llm_client_lifecycle_258289.py d7f72cd78497147edf4272d603424d1168438355  (llm-client)
```

### Сравнение деревьев `services` + `tests`

- `git diff --name-only e98550b86 HEAD -- services tests` = ровно 4 файла LLM-client кандидата **плюс** `tests/test_q07_field_stats.py` (version-only bump; см. ниже). Ни одного файла probe-кандидата в diff нет.
- `git diff --name-only 414bd5ed8 HEAD -- services tests` = ровно 5 файлов probe-кандидата **плюс** `tests/test_q07_field_stats.py` (version-only bump). Ни одного файла LLM-client кандидата в diff нет.
- До version-bump (на коммите сборки) эти два diff состояли **строго** из чужих 4/5 файлов, без третьих путей.
- Дерево `services` в HEAD отличается от `services` каждого кандидата только файлами второго кандидата; дерево `tests` — теми же файлами плюс version-only `test_q07_field_stats.py`.

## Version bump 2.58.288 → 2.58.289

Тот же паттерн, что и у 2.58.288 (`git show 36c3cc82b --stat`: 5 файлов / 9 вхождений, +9/−9). Отдельный коммит `bec843da5`, `5 files changed, 9 insertions(+), 9 deletions(-)`.

```
config/settings.py                          base b1e1054c63c0854d0a6726afab39d4f5e4873395 -> 87127f1d14dfd1c79bb713654d3ac51e1b4ff134
plans/docs/param-registry-round1025.meta.md base 7d2488f6dbc07f6362c702f1f0b879839fab35d5 -> ddda3dacb8cddb3a914a247ae98504b374f0bb7d
tests/test_q07_field_stats.py               base 7097defaafb8e0625f013a032e1538df02529c89 -> d83acf5cfc3194504cd8ac9826f1377dd5bcd353
tools/ui_mod_acl_m4b2_status_e2e.py         base 8f21accce9a9c697ebb46ab0b54ea8de3821112a -> 6c5f648ebb8665d858f3d610a06acd72852ebeac
tools/ui_mod_acl_m4b3_status_e2e.py         base 1ca25e42d5ab77456175c04de23aaa4e8107bf97 -> a570d4bd07acc26576afa0b7c604dd03768a9921
```

Вхождения: `settings.py` 1, meta 1, `test_q07_field_stats.py` 3, `ui_mod_acl_m4b2_status_e2e.py` 3, `ui_mod_acl_m4b3_status_e2e.py` 1 — итого 9.

Доказательство «только литерал»: замена выполнена байтово (`bytes.replace`) с контролем числа вхождений; обратная замена `2.58.289 -> 2.58.288` в каждом из 5 файлов даёт blob, **побайтово равный** base. Word-diff с `--word-diff-regex='[0-9.]+'` даёт ровно 9 хунков, в каждом только `[-2.58.288-]{+2.58.289+}`. BOM/переносы строк не менялись (`config/settings.py` сохраняет свой BOM, остальные — без BOM).

## Прогоны (venv проекта, Python 3.12)

| Набор | Результат | Комментарий |
|---|---|---|
| `test_llm_probe_routing.py` + `test_llm_client_lifecycle_258289.py` | **41 passed** | 29 + 12 — как ожидалось |
| `test_round106_ia_smoke.py` + `test_status_service.py` | **85 passed, 3 failed** | предсуществующие на base: `test_youtube_gate_only_summary`, `test_modules_exactly_11`, `test_access_windows` |
| `test_webapp_api.py` + `test_param_catalog.py` | **211 passed** | совпадает с review probe |
| LLM-client focused: `test_llm_client`, `test_llm_completion_metadata_ur18`, `test_p0_llm_transport_258206`, `test_hotfix3_llm_timeout_metrics_round1025`, `test_hot_config` + новый файл | **198 passed, 1 failed** | `test_p0_llm_transport_258206::TestAdminContract::test_llm_guard_is_visible_policy_group` (порядок в `web/app.js`, файл не менялся) |
| Routing/capacity/model: 9 файлов review LLM-client | **173 passed, 2 failed** | `test_p0_l1_model_switch` ×2 — ровно как у review |
| Experience: 5 файлов review LLM-client | **67 passed, 1 failed** | `test_deep_sleep_not_mixed_with_lessons` (`graph_facts` docstring) |
| Embed/factcheck/role/summary/circuit: 8 файлов | **104 passed** | совпадает |
| Tool loop/direct/key: 7 файлов | **221 passed, 6 failed** | `test_direct_fallback_recompose_asap32` ×5, `test_chat_keys::test_parallel_generate_usage_attributed_per_chat` — ровно те же, что у review |
| Probe model-routing group: 11 файлов | **209 passed, 2 failed** | `test_webapp_round1011_ui::test_zones`, `test_webapp_round109_ui::test_no_forbidden_jargon` — ровно как у review |

Ни один из этих отказов не связан с собранным диффом: каждый подтверждён авторами review на base `e10582249`, а все файлы соответствующих наборов либо не менялись вовсе (base), либо байт-идентичны уже отревьюенному кандидату.

**Расхождение только в количестве собранных тестов** (не в результате): в группе LLM-client собрано 199 тестов против 200 у review, в группе tool loop/direct/key — 227 против 233. Набор файлов в отчёте review назван теми же именами; при побайтовой идентичности кода сборка не может влиять на collection, значит разница — в фактическом выборе файлов review. Идентичность падений полная; новых отказов нет.

## Статические проверки

- `python -m compileall -q services tests` → exit 0.
- `python -m tests.routes_contract --check` → `CHECK OK` (`tests/fixtures/routes_contract.json` соответствует `web/api/routes.py`).
- `git diff --check e10582249..HEAD` → exit 0, whitespace-ошибок нет.

## Границы изменения

- Всего в `e10582249..HEAD` 14 файлов: 9 продуктов/тестовых от двух кандидатов + 5 version-only.
- Затронутые каталоги: `config`, `plans`, `services`, `tests`, `tools`.
- Нет изменений в `prompts/` (промпты), `media/`, `migrations/`, `requirements*`, `web/`, `handlers/`, `docker/`.
- Нового DDL нет: в diff по `services/` нет `CREATE TABLE`/`ALTER TABLE`/`DROP TABLE`/`CREATE INDEX`/`migration` (0 совпадений). Схема не меняется (`v48`, DDL 0), как и заявлено обоими review.
- `config/settings.py`: единственное изменение — литерал `APP_VERSION = "2.58.289"` (1 строка); остальной файл байт-идентичен base.
- Сохранённые настройки/ключи не затрагивались: изменены только репозиторные файлы, runtime-данные не читались и не писались; рабочее дерево чистое (`git status --porcelain` пуст).

## Откат

`e10582249745b68bb218c40dbb0fe3cd067a977d` (production 2.58.288). Откат — deploy предыдущего SHA; схема БД, данные, настройки и секреты не меняются, миграций нет.

## Остаётся DevOps (не входило в эту задачу)

- Deploy `release/2.58.289` на production по штатной процедуре, проверка фактической identity/версии (`APP_VERSION=2.58.289`), health и свободного места.
- Живая проверка probe в браузере/через UI на реальных ключах: service-блок с собственным ключом, `not_configured` без ключа, отсутствие наследования answers-ключа.
- Живая проверка нового fallback/retry на настоящих провайдерах (fresh client после transport failure, типизированная ошибка вместо `RuntimeError: Cannot send a request, as the client has been closed.`).
- Проверка effective-state каталога/маршрутизации и реальных fallback-цепочек после выката.
