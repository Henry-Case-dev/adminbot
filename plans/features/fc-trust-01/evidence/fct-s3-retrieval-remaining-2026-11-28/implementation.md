# FCT-S3-RETRIEVAL — остаток retrieval-строк + 2 строки S2 (Builder, 28.11.2026)

Ветка: `fix/fct-s3-retrieval-2026-11-28`
База: **deployed `release/2.58.262` @ `c0db22aa957da51ea39e75b24de3e0dbdc8c1509`**
(продуктовый `9d592ac6f`, версия 2.58.262).
Продуктовый кандидат (до evidence-коммита): `a50bcaf6ab394d66de40513e64525a748b8729a3`.

Строки: **FCT-301, FCT-303, FCT-013, FCT-192** (S3) + **FCT-191, FCT-314** (S2).
Карта, `progress_scope.json` и `workflow_state.md` не редактировались — дельта по
строкам в конце (§8).

---

## 1. База: почему не master и как проверено, что прод-код не откатывается

Задание называло базой `master 1d6a16eab`, но архитектурная проверка (и
собственная сверка блобов) показала: master — planning-линия, её продуктовые
файлы фактчека устарели относительно прода (planner blob `96a6aebed5` против
`3099bd9c30` в проде; orchestrator `f4525d6ec8` против `d1a4567f02`;
`config/settings.py` в master — `APP_VERSION = "2.58.111"`). Работа от master
откатила бы выложенный код.

Факты проверки на этом кандидате:

```
branch: fix/fct-s3-retrieval-2026-11-28
base sha: c0db22aa957da51ea39e75b24de3e0dbdc8c1509  (release/2.58.262, deployed)
git merge-base --is-ancestor c0db22aa9 HEAD  ->  exit 0 (база — предок)
git hash-object services/factcheck_planner.py     -> 3099bd9c30c8ada4b6795369788ba9d19a912f3b
git hash-object services/factcheck_orchestrator.py -> d1a4567f026c57e1fd0a480a97cbb8cf1f9bae62
```

Т.е. blobs планировщика/оркестратора на кандидате совпадают с выложенными
(`3099bd9c30` / `d1a4567f02`), diff `c0db22aa9..HEAD` не содержит «откатов»
прод-файлов (см. §2 и `raw/diff-product-stat.txt`, `raw/diff-all-files.txt`).

## 2. Что реально изменено (продуктовые файлы — 4)

```
git diff c0db22aa9..HEAD --stat -- services handlers web config
 services/factcheck_context.py |  54 +++++++++++++---
 services/factcheck_planner.py |   5 +-
 services/factcheck_service.py | 139 +++++++++++++++++++++++++++++++++++++++---
 services/param_catalog.py     |  63 ++++++++++++++++++++++++++
 4 files changed, 239 insertions(+), 22 deletions(-)
```

`services/safe_fetch.py`, `handlers/`, `web/`, `config/settings.py`,
`services/pg_db.py`, миграции — **0 изменений**. DDL Δ = 0, новых флагов,
гейтов, моделей и LLM-вызовов нет.

### 2.1 FCT-301 — run-level класс исхода берётся из закрытого `stop_reason`

`services/factcheck_service.py`:

* новые классы: `RETRIEVAL_RATE_LIMIT` (`rate_limited`), `RETRIEVAL_CANCELLED`
  (`cancelled`), `RETRIEVAL_RESOURCE_LIMIT` (`resource_limited`);
* `_stop_reason_class()` — единственный источник причины для реального прогона:
  `cancelled` / `resource_limit` / `global_deadline` / `rate_limit` /
  `provider_timeout` / `providers_unavailable` → различимый класс;
* `classify_retrieval()` больше не пересчитывает причину своим порядком
  счётчиков: при `used == 0` класс берётся из `stop_reason`, и только
  совместимый путь (внутренний поиск ветки/тестовые исходы без `stop_reason`)
  разбирает счётчики — там технический отказ проверяется **до** пустой выдачи;
* `_RETRIEVAL_CAVEAT` / `_RETRIEVAL_SITUATION` / `_RETRIEVAL_SEARCH_NOTE` —
  собственные честные формулировки для новых классов (429 назван 429-м,
  отмена — остановкой, лимит объёма — лимитом объёма, а не временем);
* `_RETRIEVAL_REASON`: `rate_limited → provider_unavailable`,
  `resource_limited → deadline_exceeded` (только существующие reason-коды;
  `cancelled` в реестр reasons не добавлен);
* `envelope_retrieval_state()`: внутренняя причина `budget`/`rate_limit` больше
  не сваливается в `search_failed`;
* `evidence_diagnostics()`: добавлены счётчики `provider_timeouts`,
  `rate_limits`, `cancelled`, `source_unreadable`, `source_extract_failed`
  (R17-safe, только числа/флаг) — коды доходят до диагностики прогона.

Успешный путь не изменён: есть evidence-map → `ok` при любом `stop_reason`
(`test_success_path_ignores_stop_reason_and_counters`).

### 2.2 FCT-303 — owner-параметры в существующей админке фактчека

`services/param_catalog.py`: 9 PG-only `ParamSpec` в **существующей** группе
`limits_factcheck` (`_FACTCHECK_RETRIEVAL_PG_ONLY`), заводские значения — уже
существующий код-канон `services.factcheck_planner.FACTCHECK_*` через
`code_source` (числа не дублируются), 4 «полезных» параметра — basic,
5 технических — advanced:

| ключ | тип | заводское | источник |
|---|---|---|---|
| `limits.factcheck_retrieval_seconds` | float | 120.0 | `FACTCHECK_BUDGET_SECONDS` |
| `limits.factcheck_retrieval_seconds_max` | float | 600.0 | `FACTCHECK_BUDGET_SECONDS_MAX` |
| `limits.factcheck_refine_calls` | int | 24 | `FACTCHECK_REFINE_CALLS` |
| `limits.factcheck_max_queries_total` | int | 64 | `FACTCHECK_QUERIES_TOTAL` |
| `limits.factcheck_search_text_chars` | int | 100000 | `FACTCHECK_SEARCH_TEXT_CHARS` |
| `limits.factcheck_page_size` | int | 20 | `FACTCHECK_PAGE_SIZE` |
| `limits.factcheck_claim_portion` | int | 32 | `FACTCHECK_CLAIM_PORTION` |
| `limits.factcheck_primary_fetches` | int | 2 | `FACTCHECK_PRIMARY_FETCHES` |
| `limits.factcheck_excerpt_chars` | int | 600 | `FACTCHECK_EXCERPT_CHARS` |

Механика (всё существующее, новых гейтов нет):
`per_chat=True` (категория limits) → чатовый override разрешён и кастуется
каталогом; `code_source` → `ConfigCache._synthetic_group_items()` (D08) уже
**сегодня** показывает карточку со «default» до первой записи; `pg_db._seed_settings_into()`
сидит строки из того же код-канона при старте (ON CONFLICT DO NOTHING —
owner-значения не перетираются). Планировщик читает те же ключи
(chat → global → default), провенанс — в `limit_sources`/`coverage_summary`.

Реестр: `REGISTRY 659 → 668`, `categorized 633 → 642`, GROUPS 121 /
`_TAB_BY_GROUP` 119 / TAB_RULES 23 — без изменений (in-place). F8-артефакты
переэмитированы штатным `tools/gen_param_registry_round1025.py`
(`--check` → OK), счётчики-пины обновлены двумя одноразовыми reissue-скриптами
(`tools/_fct303_reissue_f8.py`, `tools/_fct303_reissue_pins2.py`).

**Deploy-замечание:** при первом старте новой версии сид добавит 9 строк
`limits.factcheck_*` в `bot_settings` (значения = заводские). В deploy-evidence
это ожидаемый settings-Δ: 549 → 558; поведение не меняется (значения равны
код-дефолтам, которые и так использовались).

### 2.3 FCT-013 — сняты скрытые смысловые потолки (физические сохранены)

`services/factcheck_service.py`:

* `_server_parts()`: удалены `parts[:4]` (5-я и следующие части тезиса молча
  выпадали из разбора, вердикт выглядел полнее, чем был) и `scored[:2]`
  (третья и следующие совпавшие выдержки не попадали в основание части);
* `deterministic_temporal_report()`: удалён молчаливый `break` после 4 строк —
  публичный детерминированный отчёт печатает все части вердикта.

Физические пределы не тронуты: `services/safe_fetch.py` — 0 diff (SSRF/лимиты/
санитизация), Telegram-деление (`split_entity_safe`/`_CHUNK_LIMIT`), ёмкость
маршрута, `max_tokens`, антиспам/перегрузка, дедлайны — как были. Пределы
`limits.factcheck_*` остались физическими и теперь ещё и owner-настраиваемыми
(FCT-303). Правило «запрет самостоятельных квот инструкций» не нарушено:
инструкции/промпты не режутся, снятые потолки были именно смысловыми
(части тезиса и совпавшие выдержки).

### 2.4 FCT-314 — усечение окна названо, Reply-цель и цепочка сохранены

`services/factcheck_context.py`:

* `_render_digest()` возвращает и число вытесненных строк; фид печатает
  «ещё N сообщений хронологии не показаны (остаток ёмкости окна)»;
* предел окна 500: считается `cap_dropped`, фид печатает «ещё N сообщений за
  пределами окна … проверяемое сообщение и его Reply-цепочка сохранены»;
* Reply-цепочка: если обход упёрся в предел глубины и у самого старого звена
  известен родитель — печатается «Reply-цепочка длиннее предела N — более
  ранние сообщения не запрошены» (короткая цепочка маркера не получает);
* якорь (предмет проверки) по-прежнему едет целиком даже сверх бюджета,
  цепочка reply идёт отдельным блоком — это существующее поведение, не менялось.

Это закрывает открытый пункт контракта EVOL v5 §8 п.5
(`plans/features/evol/arch/reply-context-integrity-v5-contract.md:453`).

### 2.5 FCT-192 и FCT-191 — код не менялся (кроме 2.1–2.4), доказательства

FCT-192 (retrieval → структурный результат, claim↔passage, отсеянное не в
basis): код S3 уже закрывает детерминированную часть; изменения этого лейна
лишь усиливают basis (2.3: все совпавшие выдержки части). Доказательства —
существующие тесты (список и прогоны в §3): `test_word_overlap_only_is_not_support_with_anchor_profile`,
`test_word_overlap_only_pack_is_not_evidence_end_to_end`,
`test_claim_specific_passage_not_first_paragraph`,
`test_unmatched_document_is_marked_not_claim_passage`,
`test_provider_date_is_structured_and_not_in_support`,
`test_fetched_page_reports_full_text_and_date_source`,
`test_rejected_candidate_absent_when_others_accepted`,
`test_off_topic_candidates_do_not_reach_model_or_evidence`,
`test_low_overlap_candidate_is_typed_non_evidence_section`,
`test_assertion_type_comes_from_passage_not_claim`,
`test_displayable_relation_always_has_basis`, `test_identical_query_text_is_not_repeated`,
`test_evidence_claim_keeps_content_status_despite_technical_attempt`.
Интеграционная точка: `services/factcheck_orchestrator.py:1890-1898` —
`verdict.evidence` берётся только из `retrieval_outcome.evidence_map.refs`;
`search_text` доказательством не становится.

FCT-191 (Target/Claim структура, граница chat vs external, даты/происхождение,
Reply/forward/media): реализовано в S2 и независимо одобрено; код в этом лейне
не менялся. Артефакты: `plans/features/fc-trust-01/evidence/fct-s2-target-implementation-2026-11-27/index.md`
(sha256 `83862899c6cb6014…`), `…/review-r2.md` (`cea97295f1cde823…`),
`plans/features/fc-trust-01/evidence/release-2.58.259/delta-review-r1.md`
(`85028d66688d9a8f…`). Код-точки: `services/factcheck_planner.py:327-351`
(`ClaimUnit` provenance: `source_link`, `entities/metrics/units`,
`timeframe/timezone`, `claim_type`, `event_at`, `from_glued_request`),
`:1104` (`build_claim_units`), `RetrievalPlan.claim_anchors`;
`services/factcheck_orchestrator.py:1348-1995` (поток `run_factcheck`);
граница chat vs external — `<chat_context note="… это НЕ доказательства и НЕ
источник фактов">` (`factcheck_context.render_feed`) и evidence только из
external-поиска. GREEN: `tests/test_fc_trust_target.py` 30/30.

## 3. RED / GREEN (детерминированные)

Красное снято на чистом worktree базы `c0db22aa9` (в него скопированы только
тестовые файлы кандидата), зелёное — на кандидате `a50bcaf6a`.

| строка | RED на базе | GREEN на кандидате | raw |
|---|---|---|---|
| FCT-301 (класс) | 7 failed / 1 passed (AttributeError новых классов + реальное смешение) | 70/70 slice | `red-base-fct301.txt`, `green-slice-full.txt` |
| FCT-301 (публичный текст) | 2 failed (429 читался как «материалов не дал») | 38/38 w1 | `red-base-fct301-public-text.txt`, `green-w1-public-text.txt` |
| FCT-301 (проба) | `mixed_429_and_empty -> no_usable_results` | `-> rate_limited`; `empty_only` не изменился | `probe-fct301-base.txt`, `probe-fct301-candidate.txt` |
| FCT-013 | 3 failed (части 5–6 отсутствуют, refs=2, отчёт без части 5) | 37/37 p0_fc | `red-base-fct013.txt`, `green-p0-fc.txt` |
| FCT-314 | 3 failed / 1 passed (нет маркеров усечения/лимита окна/цепочки) | 16/16 context | `red-base-fct314.txt`, `green-context-cfg06.txt` |
| FCT-303 | 5 failed / 1 passed (ключей нет в каталоге, сид их не знает, в config нет) | 70/70 slice | `red-base-fct303.txt`, `green-slice-full.txt` |

Число тестовых файлов в рабочих прогонах:

```
tests/test_fc_trust_retrieval.py                      70 passed
tests/test_factcheck_p0_fc.py                         37 passed
tests/test_factcheck_context_cfg06.py                 16 passed
tests/test_factcheck_post_release_w1.py               38 passed
slice + service + target + corrective + rc           139 passed
factcheck-адъяцентный набор (10 файлов)              353 passed
все 59 затронутых пин-файлов                        1954 passed / 42 pre-existing failed
```

Смежные наборы (`orchestrator_cfg06`, `handlers`, `attribution_cfg06`,
`renderer_cfg06`, `resources`, `search_source_dates`,
`deep_context_round1023`, `evol_reply_context_consumers`, `caps_context`,
`asap_fc_voice01_verbalizer`) — 353/353.

### Pre-existing red, не регрессия

42 падения в 33 UI/инвентарь-файлах воспроизводятся **на базе** тем же списком
node id (`raw`-сравнение: base=42, candidate=42, NEW=∅, FIXED=∅). Причина —
дрейф `web/app.js` относительно старых UI-тестов (напр.
`test_js_mirrors_mod_vision`, `test_no_orphan_tabs`), к этому лейну отношения
не имеет. Отдельно проверены и падают на базе:
`tests/test_cfg03_param_audit.py::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented`
(недокументированные `limits.graph_hist_*`/`flags.dig_pre_gate_enabled` —
не наши ключи; наши 9 распознаны как потребляемые).

## 4. Правки тестов и их назначение

* `tests/test_factcheck_post_release_w1.py`: ожидание
  `test_mixed_failure_and_empty_is_no_results` заменено на
  `test_mixed_failure_and_empty_keeps_technical_cause` — прежний ассерт
  фиксировал ровно тот дефект, который закрывает FCT-301 (одна упавшая попытка
  гасилась соседней пустой выдачей). Полярность сохранена: чисто пустая выдача
  по-прежнему `no_usable_results`. Добавлен публичный тест 429 → текст.
* `tests/test_fc_trust_retrieval.py`: +14 тестов (FCT-301 run-level 8,
  FCT-303 6); +5 включены ранее существовавшие сценарии.
* `tests/test_factcheck_p0_fc.py`: +3 теста FCT-013.
* `tests/test_factcheck_context_cfg06.py`: +4 теста FCT-314 (3 положительных +
  1 negative control «короткая цепочка без маркера»).
* `tests/test_param_catalog.py`: `test_code_sources_resolve` расширен на
  числовые код-каноны (раньше инвариант был «только str» — теперь тип значения
  обязан совпадать с типом параметра); `test_group_counts_match_design` —
  limits 269 → 278 (санкционированная Δ FCT-303).
* 52 файла — только пины `REGISTRY 659→668` / `delta 258→267` /
  `categorized 633→642`, обновлены reissue-скриптами (механическая
  инвентаризация, без правок проверяемой логики).

Ни один тест не удалён; покрытие прежних строк сохранено.

## 5. Физические защиты (сохранены)

| защита | файл | изменение |
|---|---|---|
| SSRF/санитизация/лимиты фетча | `services/safe_fetch.py` | 0 |
| Telegram-деление/лимиты сообщения | `factcheck_renderer.split_entity_safe` | 0 |
| Дедлайн/бюджеты retrieval | `factcheck_planner` (`_budget_seconds`, `stop_reason`) | логика не менялась |
| Антиспам/перегрузка/рейт-лимиты | существующие модули | 0 |
| DDL/миграции | — | 0 |
| Новые флаги/гейты/модели/LLM-вызовы | — | 0 |

## 6. Честные ограничения

* Прод не деплоился; effective-значения флагов на проде, живые провайдеры и
  реальные 429 не проверялись (S8/live-строки).
* Модельное поведение (семантическая оценка claim↔passage, формулировки
  Writer) не является детерминированным и в этом лейне не оценивалось —
  это S4/S5. FCT-192 остаётся REVIEW по этому основанию.
* UI/UX-слой не менялся: 9 параметров появляются в **существующей** вкладке
  «Фактчек: лимиты» (новая панель не создавалась). Playwright/Browser Use не
  применялись — визуальный контракт не затрагивался; проверка — на уровне API
  `/api/config`/`ConfigCache` и каталога.
* 42 pre-existing UI-падения не чинились (вне scope, воспроизводятся на базе).
* Deploy-эффект FCT-303: +9 строк bot_settings при первом старте (549→558);
  поведение не меняется, т.к. значения равны код-дефолтам.

## 7. Воспроизведение

```
# база (чистый worktree c0db22aa9) + тестовые файлы кандидата:
python -m pytest tests/test_fc_trust_retrieval.py -k "run_level or rate_limit_run or mixed_empty or timeout_mixed or resource_limit_is_distinct or cancelled_run or envelope_internal" -q
python -m pytest tests/test_factcheck_p0_fc.py -k FCT013 -q
python -m pytest tests/test_factcheck_context_cfg06.py -k WindowLimitsAreVisible -q
python -m pytest tests/test_fc_trust_retrieval.py -k "factcheck_owner or owner_value_reaches or admin_config_shows" -q
python plans/features/fc-trust-01/evidence/fct-s3-retrieval-remaining-2026-11-28/raw/probe_fct301_class.py

# кандидат: те же селекторы + полные файлы (см. §3)
python tools/gen_param_registry_round1025.py --check     # CHECK OK: 668
```

## 8. Дельта по строкам (предложение; карту не правил)

| req_id | slice | предлагаемый статус | evidence ref | остаток |
|---|---|---|---|---|
| FCT-301 | FCT-S3-RETRIEVAL | **VERIFIED** | этот файл + `raw/red-base-fct301*.txt`, `raw/green-slice-full.txt`, `raw/green-w1-public-text.txt`, `raw/probe-fct301-*.txt` | — |
| FCT-303 | FCT-S3-RETRIEVAL | **VERIFIED** | этот файл + `raw/red-base-fct303.txt`, `raw/green-slice-full.txt`, `raw/candidate-sha256.txt` | deploy-эффект +9 строк settings (ожидаемый) |
| FCT-013 | FCT-S3-RETRIEVAL | **VERIFIED** (тракт фактчека/retrieval) | этот файл + `raw/red-base-fct013.txt`, `raw/green-p0-fc.txt` | рендер-формулировки S5 — свои строки |
| FCT-192 | FCT-S3-RETRIEVAL | **REVIEW** | этот файл + `raw/green-slice-full.txt` + S3 impl index `1803e4bd…` | семантическая оценка claim↔passage = S4/P-S3-1 |
| FCT-191 | FCT-S2-TARGET | **VERIFIED** | S2 index `83862899…`, review r2 `cea97295…`, release delta review `85028d66…`, `tests/test_fc_trust_target.py` 30/30 | — |
| FCT-314 | FCT-S2-TARGET | **VERIFIED** | этот файл + `raw/red-base-fct314.txt`, `raw/green-context-cfg06.txt` | — |

## 9. Артефакты `raw/`

`red-base-fct301.txt`, `red-base-fct301-public-text.txt`, `red-base-fct013.txt`,
`red-base-fct314.txt`, `red-base-fct303.txt`, `green-slice-full.txt`,
`green-w1-public-text.txt`, `green-p0-fc.txt`, `green-context-cfg06.txt`,
`green-adjacent-service-target.txt`, `green-broad-factcheck.txt`,
`probe_fct301_class.py`, `probe-fct301-base.txt`,
`probe-fct301-candidate.txt`, `candidate-sha256.txt`, `diff-product-stat.txt`,
`diff-all-files.txt`, `pre-existing-red-compare.txt` (base vs candidate, 42=42,
NEW=∅).
