# Delta-review 2.58.259 (FCT-S3-RETRIEVAL + VMQ P-OLDROW) - Reviewer r1

- **Дата:** 2026-11-27
- **Роль:** Reviewer (independent, read-only); дельта-ревью объединённого релиза перед деплоем
- **Ветка:** `release/fct-s3-2.58.259`
- **Final tip:** `1defb4e05fc3ed5cd1566b46af4eac0abd73a814`, tree `9d80ace52e36c28199d6391287ec4c662c50e226`
- **Продуктовый tip:** `bca5563be764dd3999b0cced9011e1e945bd9c0f`, tree `dd2bd55cfc6ca9b91d643cb6c52541872fab694b`
- **База (deployed):** `886d11073cfdaa4646597c3a2b1ae09fde42c342` = 2.58.258 (UR-BAN-02)
- **ВЕРДИКТ:** **APPROVED_FOR_DEPLOY**

## 1. Идентичность и чистота

- `HEAD`/tree совпадают с заявленными; `git status --porcelain` пуст до и после моих прогонов.
- Дельта `886d11073..bca5563be` = **111** файлов:
  `services` 4, `tests` 36, `config` 1, `tools` 2, `plans` 68 — совпадает с `assembly.md` §3.
- Продуктовые изменения ровно 4 файла (`git diff --name-only` вне `plans/tests/tools/config`):
  `factcheck_planner.py`, `search_aggregator.py`, `mca_retrieval_context.py`, `direct_chat_service.py`.
- Атрибуция по коммитам подтверждена: S3 — `factcheck_planner`/`search_aggregator` (4c4c41301, e813ae11c);
  VMQ — `direct_chat_service`/`mca_retrieval_context` (b8081dbbc, bca5563be). Пересечений нет.

## 2. Байтовая идентичность reviewed-кандидатам

| Файл | release HEAD blob | reviewed ref | итог |
|---|---|---|---|
| `services/factcheck_planner.py` | `3099bd9c30c8ada4b6795369788ba9d19a912f3b` | `d12263f3` = `2c811d98` = same | identical |
| `services/search_aggregator.py` | `9a708f2c4def985ac2b168be776b741dd994911a` | `d12263f3` = `2c811d98` = same | identical |
| `services/mca_retrieval_context.py` | `1f9bca3cb2a68cb5ccf26e4803743e42b2ba87ca` | `773503147` = same | identical |
| `services/direct_chat_service.py` | `2fbf8ba30e21f2c602d458984be8bfe248e43f0e` | `773503147` = same | identical |

Носители байт-идентичны базе: `safe_fetch.py` `7e7cf0a505a9`, `factcheck_attribution.py` `bbcedf1b1db0`,
`direct_execution.py` `f138c7a737036a7cb30e354722019ba38d5c1cb3` (UR-BAN-02), `web/api/routes.py` `fa354eb402d0`.

Пре-образы подтверждены: все 4 файла в `9516c9125` (2.58.257) == в базе `886d11073` (2.58.258),
кроме `direct_execution.py` (изменён в 2.58.258 и в дельту не входит) — потери правок 2.58.258 при cherry-pick нет.

## 3. Bump, routes-пин, DDL, manifest

- Bump `baab52324`: **29** файлов, **34** вхождения, **34/34 пар отличаются только версией**, 0 прочих правок (проверено по-парно).
- `config/settings.py`: изменена одна строка `APP_VERSION 2.58.258 -> 2.58.259`; **CRLF 3665, bare LF 0**.
- Пин routes `6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30`: `web/api/routes.py` байт-идентичен
  базе; `tests/test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_file_unchanged` реально хэширует файл и **PASSED**.
- DDL Δ = 0: `services/database.py`, `services/pg_db.py`, `migrations/` не менялись -> rollback code-only.
- Manifest dry-run (`tools/release_manifest.py --dry-run`) на итоговом tip: `version=2.58.259`, `dirty_tracked=false`,
  `effect=deploy`, записи нет, дерево осталось чистым. Записанный в evidence `previous_sha=886d11073/2.58.258`
  соответствует затравке прод-состояния; `deployed_sha` в raw = продуктовый tip `bca5563be`.

## 4. Прогоны (мой независимый запуск на кандидате)

| Набор | Мой результат | Заявлено |
|---|---|---|
| FCT-S3 slice (`test_fc_trust_retrieval.py`) | **56 passed** | 56 |
| FCT-S3 контракт (12 наборов) | **399 passed** | 399 |
| VMQ новый модуль | **19 passed** | 19 |
| VMQ затронутые (11 наборов) | **211 passed, 4 failed** | 211/4 |
| UR-BAN-02 (`test_unified_reply_ur_b_search_first.py`) | **68 passed** | 68 |
| Пины/реестр (25 наборов) | **864 passed, 6 failed** | 864/6 |
| S3 широкие потребители (44 набора) | **1392 passed, 2 failed** | 1392/2 |
| Смежные контуры (21 набор) | **635 passed, 9 failed** | 635/9 |

Итого **3644 passed / 21 failed** — все 21 node id воспроизведены мной на базе `886d11073` и падают там же:
4 VMQ, 6 пинов, 2 S3-потребителя, 9 смежных. Ни один red не связан с дельтой.

## 5. Независимые риск-ориентированные проверки (сверх повтора тестов)

1. **Дифференциал общей функции `claim_relevance` base vs candidate** (6 сценариев: word_overlap, anchored,
   entity_only, off_topic, opposite, unit_conflict): role/score/word_hits/number_hits/entity_hit/**identical** на
   обеих ревизиях -> дефолтный профиль (`require_anchor=False`), которым пользуются `direct_execution`/`evidence_policy`,
   не изменился.
2. **Anchor-профиль (`require_anchor=True`)**: overlap без якоря -> `background_only` + `basis=('word_overlap_only',)`;
   якорный тезис -> `supports` с basis. Поведение соответствует контракту S3.
3. **Гейтинг `resolve_period_intent`**: явный год > subject; `operative` и current_state подавляют `subject_scope`;
   `auto` без субъекта -> прежний путь; `PERIOD_REPLACE_SOURCES` **не** расширен (`subject_scope` не даёт права замены).
4. **Негативный контроль резерва VMQ** (вариация только по привязке субъекта, фикстуры самого набора):
   обе soft-строки без привязки -> `reserved_old=0`; смешанный случай (2025 без привязки, 2024 привязана) ->
   резервируется **только** привязанная 2024, непривязанная 2025 не попадает; чужой uid -> `reserved_old=0`;
   legacy `target_user` учитывается; календарные квоты остаются 0.
5. **`reserve_period_append`**: помеченная строка доезжает, бюджет не растёт (3 из 3).
6. **Совместимость слайсов**: `factcheck_*` и `mca_retrieval_context`/`direct_chat_service` не импортируют друг друга
   (0 ссылок); все новые параметры keyword-only с дефолтами -> сторонние вызовы (`direct_execution.py:487`,
   `direct_chat_service` 12442/13217/18349) сохраняют прежнее поведение.
7. **Низкий overlap больше не «приговор»**: fallback включается только при переданных `relevance_terms`; в проекте их
   передают только `factcheck_planner`/`factcheck_service`. Путь `tool_router` (веб-сводки, «что сейчас») идёт без
   `relevance_terms` и остаётся байт-эквивалентным; при полном отказе провайдеров исключение по-прежнему бросается.
8. **A1P / «что сейчас»**: текущее состояние не подавляется (`auto` = 2026:10 в профиле); в исторической ветке один
   слот бюджета отдан старшему subject-bound периоду (2026:9 -> 2026:8 + 2024:1 + 2023:1), бюджет не вырос,
   базовый срез при `subject_scope` не замещается (`base_rows_dropped=0`).
9. **UR-BAN-02 сохранён**: маркеры `safety_steps = orchestrator_budget_for_window(...).max_steps`,
   `max_steps = explicit_steps or safety_steps`, `stop_reason = "max_steps"` присутствуют; файл байт-идентичен базе.
10. **Evidence-коммит** `1defb4e05`: только `plans/...`; `git diff bca5563be..HEAD -- services/ tests/` = пусто.
11. Целостность evidence: `assembly.md` sha256 = `901fefecd40435cf508c260055ac1837d05c7ec63099c740961097600df669d5`;
    все **19/19** записей `raw/SHA256SUMS` совпали.
12. Заметки о поведении (не дефекты): новые остановки `STOP_RESOURCE_LIMIT`/`STOP_PROVIDER_TIMEOUT` сохранены
    алиасами старых (`STOP_BUDGET_EXHAUSTED`/`STOP_TECHNICAL_LIMIT`), поэтому существующие читатели не ломаются.

## 6. Findings

Блокирующих (IN_SCOPE / CRITICAL_OUT_OF_SCOPE) — **нет**.

- **F1 (BACKLOG_ONLY, Low):** словарь единиц неполон — «120 сантиметров» против тезиса «120 мм» даёт `supports`
  с basis `number:120+unitless` (классы единиц пусты). **Воспроизведено идентично на базе `886d11073`** ->
  предсуществующее, не регрессия кандидата.
- **F2 (BACKLOG_ONLY, Low):** отрицание в источнике не распознаётся («не 120, а 20 мм» -> `supports`), идентично базе.
- **F3 (BACKLOG_ONLY, Trivial):** в `tests/test_factcheck_resources.py` продублировано утверждение остановки
  (старый и новый алиас). Безвредно; кандидат на дедупликацию.

## 7. Ограничения доказательств

- Деплой не выполнялся; прод не затрагивался; live-поведение модели не проверялось (и не требуется контрактом).
- UI/UX-гейт (Playwright + Browser Use) **не применим**: в дельте нет `web/`, шаблонов, CSS/JS и изменений
  интерактивных поверхностей; единственное пользовательское изменение — формулировка дисклеймера в ответе бота,
  покрытая детерминированными тестами (`test_factcheck_w7_acceptance_cfg06`).
- Записанный в raw манифест снят на продуктовом tip в отдельном worktree с затравкой прод-состояния; мой dry-run
  на итоговом tip подтверждает версию/чистоту, но `previous_sha` берётся из фактического `.deploy/release.json` на проде.
- 21 предсуществующий red остаётся backlog'ом (доказано на базе по node id).
