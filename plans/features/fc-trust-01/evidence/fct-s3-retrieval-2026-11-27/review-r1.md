# FCT-S3-RETRIEVAL — независимое ревью r1 (Reviewer, 27.11.2026)

Роль: Reviewer, read-only. Продуктовый код, тесты, карты, `progress_scope.json` и очередь не менялись;
создан только этот файл и каталог `raw/`.

- Кандидат (код): `2eb9f9b617a21428606436aacffb1119932f8f13`; tip ветки `feat/fct-s3-retrieval`
  `a2e554a86777a620ba4367c76d035710f3cc1f2c` (код + evidence).
- База/деплой: `9516c912554bb1062f62a63b6689f418c1cb5425` = 2.58.257.
- Контракт: `fct-s3-s4-contract-2026-11-27.md`, sha256 `adb3bc325c4c4048d79d16b62f5b47c941a356ab4ee1c7b7953a5f3050630190` — хеш совпал.
- Аудит: sha256 `e0bcb97e2c4fb42bbdf0fe57f9d914bdd30908353a1ff5eafc51ec1643498b72` (совпал, без пробела);
  реализация Builder: `.../fct-s3-implementation-2026-11-27/index.md`, sha256
  `1803e4bd74c22360654ef14919a758beb1fe60671c52f29c76a81900a8ba68c8` (совпал).

**Вердикт: NEEDS_FIXES** — одна блокирующая находка IN_SCOPE (`FCT-S3-F1`): при смешанных попытках
(технический отказ + пустая выдача) технический исход claim схлопывается в содержательную
недостаточность `no_relevant_sources` / `insufficient_evidence`, и это регресс относительно базы.

VERIFIED не выдаётся: деплой, effective-конфигурация прода и живая выдача провайдеров не проверялись.

## 1. Что проверено (три опоры)

1. **Реализация против §2–§7 контракта.** Прочитаны полные диффы `services/factcheck_planner.py`
   (+1011/-) и `services/search_aggregator.py` (+206/-) от `9516c9125`, изменённые ассерты в 5
   существующих наборах, новые модули-потребители (`factcheck_orchestrator._claim_telemetry_row:2184`,
   `factcheck_service.classify_retrieval:1913`, `factcheck_renderer._TECHNICAL_PART_LABELS:115/:482`);
   проверены write-scope (изменены только planner+aggregator; `safe_fetch.py`, `factcheck_attribution.py`,
   `config/settings.py`, `temporal_factcheck.py`, оркестратор, промпты, рендер, `web/**` — ноль изменений),
   отсутствие новых флагов/эндпоинтов/миграций/второго retrieval.
2. **Различающая сила тестов.** Прочитаны все 45 тестов нового модуля и диффы изменённых наборов;
   отдельно проверено, что моки стоят только на внешних границах (агрегатор/`fetch_text`/LLM), а
   production-пути `run_retrieval`/`claim_relevance`/`fetch_primary_evidence`/`_make_query` исполняются
   реально; проверено, что ослабленных ассертов без заменяющего различающего кейса нет (см. §3.2).
3. **Независимые контрпримеры и мутации.** Свои сценарии (даты, проекция `search_text`, коды исходов,
   coverage vs execution, композиция запроса, basis, material_role, parity) + 14 самостоятельно
   воспроизведённых мутаций из §10 (не по логу Builder).

## 2. Фактические прогоны (все — на моей копии/чекауте, не по логам Builder)

| Прогон | Команда/условие | Результат | Raw |
|---|---|---|---|
| RED на базе (детерминированно) | `9516c9125`, temp-извлечение + только новый тест-файл | **37 failed, 8 passed** | `raw/red_base_reviewer.txt` |
| GREEN на кандидате | `tests/test_fc_trust_retrieval.py` | **45 passed** | `raw/green_slice_reviewer.txt` |
| Контрактные наборы §8 | 12 файлов (planner_cfg06, p0_fc, resources, evol_fc_evidence_style, search_*, unified_reply_*, fc_backend_corrective, factcheck_service) | **391 passed** | `raw/acceptance_reviewer.txt` |
| Широкий набор потребителей (мой выбор, 51 файл: все `test_factcheck_*`, `test_search_*`, `test_evol_evidence_*`, `test_unified_reply_*`, `test_ur*`, `test_mem08_search_read_model`, `test_smartsearch_*`, `test_mca07/20 temporal`, `test_p0_hc_temporal`, `test_rc_target_media_evidence`, `test_fc_trust_retrieval`) | `pytest -q` | **1326 passed** | `raw/broad_consumers_reviewer.txt` |
| Мутации (сам применил, 14 из 18) | текстовый патч на копии кандидата + целевой тест | **14/14 KILLED** | `raw/mutations_reviewer.json`, `raw/mutations_reviewer_extra.json` |
| Parity `claim_relevance` (default-профиль для `direct_execution`/`evidence_policy`) | 12 кейсов, база vs кандидат | **идентично** (role/score/hits/flags) | `raw/parity_base.json`, `raw/parity_candidate.json` |

Воспроизведённые мутации: M-S3-01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 12, 13, 14, 16 (каждая уронила
целевой тест). Не воспроизводил: M-S3-11, M-S3-15, M-S3-17, M-S3-18 (считаю существенную выборку
достаточной; их покрытие остаётся на логе Builder).

Свои контрпримеры (`raw/probe_candidate_full.py`): отсутствие даты → `unknown` без подстановки года;
битая дата → `unknown`, метка всё равно вырезана из support; RFC 2822 (Tavily) и ISO с `+05:00` → unix ts,
`published_at_source=provider`, метки в support нет; год в заголовке датой не становится; оффтоп-блок не
попадает ни в `search_text`, ни в `EvidenceMap`, счётчик `off_topic_sources_dropped` растёт; URL-less хит в
модельный раздел не идёт; шапка раздела присутствует; `refs_collected/citation_ids` согласованы;
`_make_query` ≤320, режет по границе слова, хвост-якорь сохраняется; basis непуст на 32 комбинациях
claim×passage; `_material_role` gov+атрибуция → `attributed_reprint`, gov+«сводка» → `summary`.

## 3. Findings

### FCT-S3-F1 — смешанные попытки отменяют технический код claim (IN_SCOPE, HIGH, блокирует)

- **Где:** `services/factcheck_planner.py:2485-2511` (`_technical_detail`, гейты
  `if run.provider_timeouts and not (run.empty or run.irrelevant)` :2501 и
  `if run.rate_limits and not (...)` :2503) и `:2514-2563` (`_finalize_claim`, ветка
  `elif run.empty or run.irrelevant:` :2556 стоит ПЕРЕД технической веткой).
- **Контракт:** §3.1/§3.2 (коды `rate_limit`, `provider_timeout`, `provider_error`), §3.3
  «Запрещено: технический код не превращается в «источник отсутствует» … или `insufficient_evidence`
  по содержанию»; строка `FCT-301` (§9 и machine-блок: «каждый исход различим … текст — без смешения»).
- **Воспроизведение (детерминированно, без сети):** `raw/probe_mixed.py`, выводы
  `raw/probe_mixed_candidate.json` и `raw/probe_mixed_base.json`. Один claim, план из одного базового
  запроса; база возвращает пустую выдачу, синтезированный refine-запрос — 429/таймаут/ошибку провайдера
  (или наоборот). 4 кейса: `empty→429`, `429→empty`, `provider_error→empty`, `empty→timeout`.
- **Ожидаемо:** claim помечен техническим исходом (`rate_limit` / `provider_timeout` / `provider_error`),
  `outcome=not_checked_technical`, `reason_code=provider_unavailable`/`deadline_exceeded`,
  `gap_note` «поиск не ответил — это не отсутствие данных» (так ведёт себя база `9516c9125`).
- **Фактически:** все 4 кейса → `status_detail=no_relevant_sources`, `outcome=insufficient_evidence`,
  `reason_code=insufficient_evidence`, `gap_note` «подходящих источников именно по этому пункту не
  нашлось»; лишь `search_status=provider_failed` и run-level счётчики (`rate_limits`, `provider_timeouts`)
  сохраняют факт. Тот же эффект на run-level: `stop_reason=no_progress` вместо `rate_limit`.
- **Почему это блокирует:** это (а) прямой запрет §3.3, (б) регресс относительно базы для
  `provider_error→empty` и `empty→timeout` (база давала технический код), (в) `gap_note` — публичный
  текст per-part строки (`factcheck_renderer`), т.е. пользователь видит «источников не нашлось» там, где
  поиск был ограничен провайдером. Ровно тот класс, который строка FCT-301 обязана устранить.
- **Почему тесты это не поймали:** в `test_rate_limit_is_distinct_from_provider_error` /
  `test_provider_timeout_*` игла отказа (`«индекс»`) присутствует и в базовом, и в синтезированном
  refine-запросе, поэтому обе попытки падают одинаково; смешанный кейс не покрыт (пробел теста).
- **Диспозиция:** вернуть Builder на исправление в `_technical_detail`/`_finalize_claim` + различающий
  тест на смешанные попытки (обе полярности). После исправления — точечное ре-ревью этого оспариваемого
  поведения и затронутых инвариантов (`FCT-301`, run-level `stop_reason`), без повторного полного аудита.

### FCT-S3-F2 — `cancelled` и claim-level `source_unreadable` достижимы только в узких путях (BACKLOG_ONLY, LOW)

- `run_retrieval(is_cancelled=...)` не имеет production-вызывающего (оркестратор по контракту не
  менялся), `CancelledError` сознательно не подавляется; claim-level `source_unreadable` достижим лишь
  когда после открытия страницы bound-кандидат снят как stale и другой фетч упал
  (`factcheck_planner.py:2485-2511`, `:2556`). Контракт §3.1 требует фиксацию отмены в `finally` — это
  расхождение осознанное и технически оправданное (нельзя глотать `CancelledError`), но коды в проде не
  наблюдаемы: тест `test_source_unreadable_code_is_reachable` вызывает `_technical_detail` напрямую.
- **Диспозиция:** BACKLOG (S4/S7: либо подключить сигнал отмены, либо честно зафиксировать, что исход
  недостижим в текущем пайплайне). Не блокирует: оба кода существуют, различаются и не смешиваются.

### FCT-S3-F3 — `material_role=original` выводится из домена при отсутствии маркеров (BACKLOG_ONLY, LOW)

- `_material_role` (`factcheck_planner.py:2428-2456`) при отсутствии маркеров возвращает `original` для
  `source_kind in ("primary","research")` с `role_basis="host:primary"`, т.е. gov/edu-домен сам по себе
  даёт `original`. Контракт §7: «Гос-домен сам по себе НЕ даёт `original`». Обязательные различающие
  кейсы строки `FCT-403` при этом выполнены (gov+пресс-сводка → `summary`/`attributed_reprint`,
  fetch роль не повышает), а тест `test_gov_own_statement_without_attribution_is_original` прямо
  закрепляет host-происхождение роли.
- **Диспозиция:** BACKLOG (S4/S7: уточнить семантику «нет маркеров → unknown» либо явно разрешить
  host-derived `original`). Не влияет на доказательную власть в S3 (поле не участвует в вердикте).

### FCT-S3-F4 — новые `status_detail` не знает per-part подпись рендера (BACKLOG_ONLY, LOW/S5)

- `factcheck_renderer._TECHNICAL_PART_LABELS:115` не содержит `rate_limit`, `provider_timeout`,
  `resource_limit`, `source_unreadable`, `cancelled`; в `:482` подпись падает в
  `_PART_LABELS["insufficient_evidence"]` («данных недостаточно»), а конкретная причина выводится рядом
  как `gap_note`. Run-level заголовок при этом корректен через `reason_code` (`provider_unavailable` и
  т.д.). Контракт относит рендер к S5 (`P-S3-3`), S3-половина (код + `gap_note`) выполнена.
- **Диспозиция:** BACKLOG (S5/S4): добавить подписи для новых кодов. Не блокирует S3.

### FCT-S3-F5 — `timeframe` как специфический якорь расширяет закрытый список §2.2 (BACKLOG_ONLY, LOW)

- `claim_relevance(..., timeframe=...)` считает совпадение ≥2 компонент периода якорем
  (`search_aggregator.py:684-696`), и `test_timeframe_anchor_allows_support` это закрепляет. Контракт
  §2.2 перечисляет сущность/имя, число+совместимая единица, цитата/ticker, латинский термин — периода в
  списке нет. Практический риск ограничен тематическим гейтом (`topic_miss`) и тем, что период — тоже
  проверяемый признак; мои контрпримеры не нашли ложного `supports` на общих словах.
- **Диспозиция:** BACKLOG (S7: подтвердить/уточнить формулировку контракта), не блокирует.

### 3.2 Замечания по тестам (не блокируют, BACKLOG_ONLY)

- В изменённом `test_factcheck_fc_r1_fix::test_run_retrieval_ranks_and_fetches_primary` новый ассерт
  порядка (`len(refs[0].claims) >= max(...)`) вырожден: в фикстуре у всех ref по одной части. Свойство
  порядка фактически не проверяется (поведение fetch проверяется). Рекомендую вернуть различающий кейс
  с разным числом частей.
- `test_factcheck_resources::test_on_search_text_is_a_100k_portion_without_losing_tail` содержит
  тавтологичный ассерт `full == portions[0] + "".join(portions[1:])`; различающими остаются длина,
  `endswith` и `search_text_total_chars`.
- Остальные правки существующих наборов кодируют именно отменённое контрактом поведение (жёсткий
  отброс low-overlap, «технический лимит» вместо `provider_timeout`, URL-less пак в модель) и
  сопровождаются заменяющими различающими проверками — ослабления без замены не нашёл.
- Покрытие `source_unreadable`/`cancelled` — см. F2: end-to-end кейса нет, только unit-вызов
  `_technical_detail`.

## 4. Row-level (13 обязательных строк; `FCT-202` в карте отсутствует — подтверждено)

| Строка | Итог S3 | Что подтверждено (кем/чем) | Что остаётся |
|---|---|---|---|
| `FCT-201` | **подтверждено** | `require_anchor=True` только в `_relevance_for`; `word_overlap_only` → `background_only` c basis; legacy-профиль байт-в-байт (12 кейсов parity); M-S3-01 убита (M-S3-17 не воспроизводил) | смысловая оценка — S4 (P-S3-1); расширение `timeframe` — F5 |
| `FCT-203` | **подтверждено** | `ClaimCoverage.queries` (claim_id/intent/purpose/provider/outcome/latency), `stop_reason`+счётчики в `coverage_summary()`, `_claim_telemetry_row` без URL/текстов (мой probe + тест); M-S3-13 убита | — |
| `FCT-301` | **НЕ подтверждено полностью** | коды созданы и различимы в одиночных сценариях, cap/дедлайн/отмена/`provider_error` проверены; mapping новых кодов только в существующие `REASON_CODES` | **F1**: смешанные попытки схлопывают код в `no_relevant_sources`; F2: `cancelled`/`source_unreadable` узки; run-level тексты — S4 (P-S3-3) |
| `FCT-302` | **подтверждено** | cap открытий распределяется по частям (`opened==2` при 3 частях, `fetch_skipped_budget==1`); `_QUERY_MAX_CHARS=320` с сохранением якоря/периода; claim-specific fragment; M-S3-14 убита | — |
| `FCT-303` | **подтверждено как сохранённый инвариант** | только существующие `limits.factcheck_*` с `sources`/`budget_source`; тест проходит и на базе; `config/settings.py` не изменён, новых тумблеров нет | показ в админке — S6/FCT-906 (P-S3-2) |
| `FCT-306` | **подтверждено** | `attempted_texts` блокирует идентичный текст; попытки ограничены планом+refine; честный partial + `stop_reason`; M-S3-12 убита | — |
| `FCT-401` | **подтверждено** | якорный профиль; низкий overlap больше не выбрасывается (`low_overlap_fallback`), доходит до claim-aware; M-S3-02 убита; потребители `search()` без `relevance_terms` не затронуты | — |
| `FCT-402` | **подтверждено** | basis непуст для displayable (мой 32-кейсовый прогон, без попадания в fallback `"anchor"`); `assertion_type` из passage; `background_only ≠ unrelated`; роль без basis невозможна | смысловая часть — S4; fallback `basis=("anchor",)` (:2617) — недостижим в моих прогонах, стоит убрать |
| `FCT-403` | **подтверждено по обязательным клаузам** | gov+атрибуция → `attributed_reprint`, gov+«сводка» → `summary`, fetch роль не повышает; M-S3-10 убита | host-derived `original` — F3 |
| `FCT-404` | **подтверждено** | claim-specific окно вместо первого абзаца; `passage_matched`, `full_text_available`, `published_at_source=page`, стабильный `evidence_version`, `snippet_only`+непрямая сила без открытия; M-S3-09 убита | санитизация/SSRF не менялись (safe_fetch 0 изменений) |
| `FCT-405` | **подтверждено** | один качественный primary даёт покрытие; копии одной публикации — одна `independence_group`, вторая `independent=False` | вердиктное использование — S4 |
| `FCT-406` | **подтверждено** | отсеянное отсутствует в `EvidenceMap`/`ClaimCoverage.evidence` и в `search_text`; типизированная шапка; пустая карта при непустом разделе → `refs_collected=0`, `citation_ids=()`; M-S3-03 убита | вердиктный guard — S4 (P-S3-4) |
| `FCT-502` | **подтверждено** | дата в `published_at`+`published_at_source=provider`, метка вырезана из support, RFC 2822 и ISO разбираются, нет даты → `unknown` без подстановки, URL сохранён, stale снимается и считается; M-S3-04/05 убиты | FCT-501 (event_at/valid_from/timezone) — S4 |

Duplicate-строки `L00123`/`L00124`/`L00125` закрываются через `FCT-203`/`FCT-302`/`FCT-306`; новых
`req_id` не вводилось — верно.

## 5. Ограничения доказательств

- Деплой не выполнялся; effective-значение `flags.factcheck_pipeline_v2` и `flags.budgets_enabled` на
  проде не перепроверялось (P-S3-7). Обе ветки планировщика и оба состояния бюджетов проверены логикой
  вызова (`_run_inner` вне `use_envelope`) и тестами, но не живым прод-прогоном.
- Живая выдача провайдеров (наличие `published_date` у Tavily/Exa, реальные 429) — необязательное
  наблюдение (P-S3-6), не проверялось.
- UI/UX-слой не затрагивается: изменены только два сервисных модуля, `web/**`, шаблоны, CSS, маршруты и
  интерактив не менялись. Playwright/Browser Use неприменимы; пользовательский эффект здесь — текст
  ответа (`gap_note`), проверенный на строковом уровне (см. F1/F4).
- Мутации M-S3-11/15/17/18 не воспроизводил; полный `tests/` не запускал (мой широкий набор — 51 файл,
  1326 passed).

## 6. Machine-readable

```json
{
  "slice": "FCT-S3-RETRIEVAL",
  "candidate": "2eb9f9b617a21428606436aacffb1119932f8f13",
  "branch_tip": "a2e554a86777a620ba4367c76d035710f3cc1f2c",
  "base": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "contract_sha256": "adb3bc325c4c4048d79d16b62f5b47c941a356ab4ee1c7b7953a5f3050630190",
  "verdict": "NEEDS_FIXES",
  "blocking_findings": ["FCT-S3-F1"],
  "backlog_findings": ["FCT-S3-F2", "FCT-S3-F3", "FCT-S3-F4", "FCT-S3-F5"],
  "rows_confirmed": ["FCT-201", "FCT-203", "FCT-302", "FCT-303", "FCT-306", "FCT-401", "FCT-402", "FCT-403", "FCT-404", "FCT-405", "FCT-406", "FCT-502"],
  "rows_partial": ["FCT-301"],
  "runs": {"red_base": "37 failed, 8 passed", "green_slice": "45 passed", "acceptance": "391 passed",
           "broad_consumers": "1326 passed", "mutations_reproduced": "14/14 KILLED",
           "legacy_relevance_parity": "identical"},
  "verified": false,
  "deploy": false
}
```