# FCT-S3-S4-CONTRACT — заморозка retrieval-контракта S3 и общего слоя доказательности S3/S4 (Architect, 27.11.2026)

Роль: Architect, read-only. Продуктовый код, тесты, карты, `progress_scope.json` и очередь не менялись.
Создан только этот файл.

База контракта: **production `9516c912554bb1062f62a63b6689f418c1cb5425` = 2.58.257**. Планировочный
checkout (`master`) — линия документации и от прода расходится; все file:line ниже проверены через
`git show 9516c9125:<path>`. Слой S1 (`evidence/fct-s1-contract-2026-11-27.md`) и S2 (2.58.257)
считаются замороженными и не переоткрываются. Контракт UR-SRC-DATE (`unified-reply`, выкат 2.58.184,
`release-2.58.184-ur-src-date.md`) **переиспользуется**, второй механизм дат не создаётся.

Срез: `FCT-S3-RETRIEVAL`. Строки: `FCT-201`, `FCT-203`, `FCT-301`, `FCT-302`, `FCT-303`, `FCT-306`,
`FCT-401`, `FCT-402`, `FCT-403`, `FCT-404`, `FCT-405`, `FCT-406`, `FCT-502`.

**Поправка к формулировке задачи (факт, не переоткрытие):** строки `FCT-202` в
`requirements-map.json` нет и не было. Строки источника 10861–10863 (`L00123`, `L00124`, `L00125`)
имеют `disposition=duplicate` (`duplicate_of: FC-02.2`, `FC-02.3`, обе VERIFIED) и выполняются
этим же срезом без нового `req_id`. Поэтому обязательных строк в срезе **13**, а не 14; выдумывать
`FCT-202` запрещено. Машиночитаемый блок ниже перечисляет 13 строк + 3 duplicate-строки отдельно.

---

## 1. Нормативный путь S3: порядок и точные символы

Порядок вызовов заморожен S1 (§2) и не меняется:

```
run_factcheck (factcheck_orchestrator.py:1259)
 → _run_inner (:1348)
 → fsp.build_retrieval_plan (:1809)                  [план: claim units + запросы]
 → fsp.run_retrieval (:1858)                         [единый retrieval-контур]
     → SearchAggregator.search_relevant (search_aggregator.py:843) / search (:724)
     → evidence_refs_from_search (factcheck_planner.py:1305)   [кандидаты из пака]
     → claim-aware relation (claim_relevance, search_aggregator.py:545)
     → fetch_primary_evidence (factcheck_planner.py:1367) → SafeFetcher.fetch_text (safe_fetch.py:847)
     → _assemble (factcheck_planner.py:1404) / _finalize_claim (:1975)
 → check_claim / check_claim_envelope (factcheck_service.py:3093 / :3564)   [Analyst → Verdict, S4]
 → Presentation/Delivery (S5)
```

Границы решений внутри S3:

| Шаг | Владелец | Что решается | Что НЕ решается |
|---|---|---|---|
| `build_claim_units` (`factcheck_planner.py:898`) / `_build_plan_inner` (`:1081`) | S3 | какие тезисы проверяются и какими запросами (структура + recall-термы) | смысл тезиса, LLM-переформулировка (это существующий вход `decision.claim_items`) |
| `_claim_terms` / `_entities` / `_numeric_phrases` / `_years` / `topic_stems` / `content_terms` | S3 | **только** формирование запроса и recall-префильтр | приписывание роли доказательства |
| `is_relevant_result` (`search_aggregator.py:291`), `search_relevant` (`:843`) | S3 | recall: не терять корректный перефразированный материал | доказательность (не судья) |
| `claim_relevance` (`:545`) в профиле `require_anchor=True` | S3 | claim-aware отношение конкретного passage к конкретному claim по проверяемым якорям + основание | финальный вердикт по ходу в целом |
| `claim_relevance` без профиля (по умолчанию) | S3 | байт-паритет существующих потребителей (`direct_execution._contradicts:1990`, `evidence_policy._supported:1064`) | — |
| `_finalize_claim` (`:1975`) | S3 | покрытие ОДНОГО claim (coverage) и причина пробела | общий вердикт, публичный текст |
| `check_claim*` / `merge_claim_coverage` (`factcheck_service.py:2537`) / `_downgrade` guard (`:2664`) | S4 | Evidence→Verdict basis, общий enum, публичный текст | retrieval-объём, даты провайдера, коды исходов |

Все элементы retrieval детерминированы и **никогда не бросают** наружу (`run_retrieval`,
`evidence_refs_from_search`, `_finalize_claim`, `fetch_primary_evidence` — fail-open). Новый LLM-вызов
в S3 не добавляется: смысловая оценка остаётся у существующего Analyst (S4), LLM-переформулировки
запросов — существующий вход, не S3.

---

## 2. Три уровня: Candidate / Evidence / Verdict basis

Уровни разделены **полями и владельцем**, а не намерением. Один и тот же предмет не может быть
одновременно кандидатом и доказательством.

### 2.1 Candidate (владелец S3, recall)

- Что это: один хит провайдера, привязанный к запросу и (после claim-aware прохода) к claim.
- Поля: `url`, `title`, `snippet`/`passage` (сырой фрагмент), `provider`, `query_id`, `claim_id`,
  `recall_role` ∈ {`on_topic`, `low_overlap`, `off_topic`}, `recall_anchors` (какие якоря совпали),
  `provider_published_at` (только то, что сообщил провайдер), `snippet_only`.
- Власть: **нулевая доказательная**. Кандидат не попадает в `EvidenceMap`, не даёт `citation_ids`,
  не участвует в `CLAIM_OUTCOME_TO_VERDICT`. `claim_relevance` с ролью `background_only`/`irrelevant`
  — это по-прежнему кандидат-контекст, а не доказательство.
- Кто понижает: recall-гейт (`topic_miss` — нет ни одной тематической основы, ни якоря) → `off_topic`,
  кандидат не рендерится в модель (см. §6).
- Лексика (`_claim_terms`, `_entities`, `topic_stems`, `is_relevant_result`) живёт **только здесь**.

### 2.2 Evidence (владелец S3 для отношения, S4 для семантики; closed set)

- Что это: `(claim_id, evidence_id)` с отношением **конкретного passage** к **конкретному claim**:
  `supports` | `contradicts` | `qualifies` | `background_only` | `unrelated` (существующие константы
  `search_aggregator.py:338-351`).
- Обязательные поля `ClaimEvidence` (`factcheck_planner.py:251`) — существующие плюс аддитивные:
  `role`, `strength` (direct/indirect), `opened`, `published_at`, `title`, `note`, и новые:
  - `basis` — **объяснимое основание**: перечень фактически совпавших якорей
    (`entity:<...>`, `number:<...>+<unit>`, `quoted:<...>`, `causal_link`, `opposite_direction`,
    `word_overlap_only`). Пустой basis запрещён для displayable-ролей.
  - `assertion_type` — тип утверждения **самого passage**: `report_fact` | `attributed_quote` |
    `opinion` | `causal_claim` | `statistic` | `legal_status` | `unknown` (детерминированные маркеры,
    без LLM; при отсутствии маркеров — `unknown`, а не догадка).
  - `snippet_only` — страница не открывалась; `full_text_available` — открыта и текст длиннее
    выдержки; `evidence_version` — стабильный хеш нормализованного passage+url+даты.
  - `independence_group` / `independent` — см. §7 (FCT-405).
- **Правило повышения (FCT-401, обязательное):** роль `supports`/`contradicts` выдаётся только при
  наличии **специфического якоря** (сущность/имя, число с совместимой единицей, цитата/ticker,
  латинский термин). Совпадение только общих слов (`word_hits>=2` без якоря) — `background_only`
  (контекст) или `qualifies`, но **не** доказательство. Это приводит код в соответствие с его же
  заявленным контрактом (`factcheck_planner.py:59-61`: «ссылка привязывается к claim только при
  подтверждении ЯКОРЯ»), не создавая второго оценщика.
- Кто понижает: lexical-only совпадение → `background_only`; устаревшая публикация
  (`_is_stale:1891`) → снятие; расхождение единиц/направления (`number_mismatch`/`opposite`) →
  `qualifies`/`contradicts`, не `supports`.
- Кто повышает до семантики: только S4 (Analyst) — семантическое подтверждение/опровержение и
  «объяснимое основание» уровня смысла. S3 не подменяет его и не выдаёт свои basis за смысловые.

Совместимость: `claim_relevance` получает keyword-профиль `require_anchor: bool = False`. Значение
`True` передаёт **только** фактчековый путь (`factcheck_planner._relevance_for:1902`). Профиль по
умолчанию сохраняет байт-паттерн для `direct_execution` и `evidence_policy` (другой продуктовый
контур, его регресс не входит в S3).

### 2.3 Verdict basis (владелец S4)

- Что это: evidence, реально использованные для вывода, с цепочкой `claim_id ↔ evidence_id ↔ verdict`.
- Правила (замораживаются здесь, исполняются в S4):
  1. Только `evidence_id` из allowlist текущего прогона (`_assemble`) могут быть `citation_ids`;
     произвольный id модели отклоняется существующим валидатором.
  2. `supported`/`mixed` без хотя бы одной displayable-роли `supports` невозможны (существующий
     guard `factcheck_service.py:2664-2682`, `positive_without_direct_support`). Лексический recall
     и `search_text` этого требования не обходят.
  3. Кандидаты в статусе `snippet_only` могут учитываться только как indirect/`qualifies`; прямое
     подтверждение требует открытого claim-specific passage.
  4. S4 не повышает `unsupported → supported/mixed` текстом модели и не переразрешает цель S2.

---

## 3. Коды исходов: закрытый словарь, путь до диагностики и публичного текста

Владелец требует различать `resource_limit`, `provider_timeout`, `global_deadline`, `rate_limit`,
`cancelled`, `claim_not_searched`, `no_relevant_result`, `source_unreadable`
(ТЗ 10868). Словарь размещается в **машинных полях планировщика**, не в реестре `reason_code`:
в `mca_events.REASON_CODES` нет `cancelled`/`source_unreadable`, а расширение реестра — не S3.

### 3.1 Run-level: `RetrievalOutcome.stop_reason` (закрытый набор)

Существующие значения (`factcheck_planner.py:2071-2079`) сохраняются, добавляются точные:

| Код | Условие | Источник факта |
|---|---|---|
| `sufficient_evidence` | все claim settled | существующее |
| `no_progress` | запросы были, пригодных кандидатов нет | существующее |
| `providers_unavailable` | все вызовы упали (не пустая/нерелевантная выдача) | существующее |
| `resource_limit` | исчерпан продуктовый cap запросов/фетчей/символов/порции claim | `total_limit`/`fetch_limit`/`search_text_chars`/`claim_portion` |
| `global_deadline` | истёк wall-clock бюджет (`_budget_seconds:1711`) | `deadline` |
| `provider_timeout` | per-call транспортный таймаут провайдера | `trace.reason=="timeout"` / `httpx.TimeoutException` |
| `rate_limit` | провайдер ответил 429/квотой | `httpx.HTTPStatusError.status_code==429` → `reason="rate_limit"` |
| `cancelled` | прогон отменён вызывающим (CancelledError/явная отмена) | фиксируется в `finally`, не бросает |
| `paths_exhausted` | ресурсы есть, содержательных путей больше нет | существующее |
| `unexplained_stop` | остановка без отслеженной причины | существующее |
| `not_started` | план не исполнялся | существующее |

`budget_exhausted: bool` сохраняется как **совместимый агрегат** (`resource_limit` или
`global_deadline`) для существующих потребителей (`classify_retrieval:1913`,
`_evidence_context_note:549`), но сам по себе больше не является единственной причиной.

### 3.2 Claim-level: `ClaimCoverage.search_status` / `status_detail` / `outcome`

Существующие значения сохраняются. Добавляются точные `status_detail`:

| Требуемый код | `status_detail` | Смысл | Публичная фраза (`_gap_note`, S3) |
|---|---|---|---|
| `claim_not_searched` | `search_not_started` | запроса по части не было | «пункт не проверялся» (существующая) |
| `no_relevant_result` | `no_relevant_sources` | поиск был, пригодного по этому пункту нет | существующая |
| `source_unreadable` | `source_unreadable` (**новый**) | страницу не удалось получить/прочитать | «источник найден, но страницу не удалось прочитать — технический исход, а не отсутствие данных» |
| `provider_timeout` | `provider_timeout` (**новый**) | таймаут провайдера по части | «поиск не ответил вовремя — пункт не проверен» |
| `rate_limit` | `rate_limit` (**новый**) | 429/квота провайдера | «провайдер ограничил частоту запросов — пункт не проверен» |
| `resource_limit` | `resource_limit` (**новый**) | часть не проверена из-за cap | «исчерпан лимит поиска/источников — пункт не проверен полностью» |
| `global_deadline` | `deadline_exceeded` | часть не проверена по времени | существующая |
| `cancelled` | `cancelled` (**новый**) | прогон отменён | «проверка отменена — пункт не проверен» |

`source_extract_failed` остаётся отдельным кодом (страница открыта, но passage не извлечён) — это не
`source_unreadable`. `provider_error` остаётся общим для прочих отказов провайдера.

`reason_code` (`CLAIM_OUTCOME_REASON:111`) продолжает отображаться **только** в существующие
`REASON_CODES`; новые `status_detail` маппятся на существующие коды (`source_unreadable` →
`source_missing`, таймаут/429 → `provider_unavailable`, resource/global deadline →
`deadline_exceeded`). Новых reason-кодов не вводится.

### 3.3 Путь и запрет смешения

- **Приватная диагностика (обязательно):** `status_detail`/`outcome`/`provider_status` уже уходят в
  событие `factcheck_claims` через `_claim_telemetry_row` (`factcheck_orchestrator.py:2184`) и
  `coverage_summary()` → `entity_ids` (`:2280`). S3 добавляет поля только в `RetrievalOutcome`/
  `ClaimCoverage` — правок оркестратора не требуется; новые run-level поля обязаны попасть в
  `coverage_summary()` (иначе тест падает).
- **Публичный текст:** per-claim — `gap_note` (`_gap_note:1933`, рендерится существующим Renderer);
  run-level — существующие `_RETRIEVAL_CAVEAT`/`_RETRIEVAL_SITUATION`/`_RETRIEVAL_SEARCH_NOTE`
  (`factcheck_service.py:1868-1904`, S4) для `rate_limit`/`provider_timeout` расширяются там.
- **Запрещено:** технический код не превращается в «источник отсутствует», «факт опровергнут» или
  `insufficient_evidence` по содержанию; код не печатается в публичный ответ; `outcome` claim не
  выводится из run-level лимита.

---

## 4. Даты провайдера (FCT-502) — переиспользование UR-SRC-DATE

Причина дефекта: `evidence_refs_from_search` (`factcheck_planner.py:1305-1347`) строит
`EvidenceRef(..., published_at=None)` (`:1346`), хотя пак уже содержит дату отдельной строкой
(`search_aggregator.PUBLISHED_LABEL = "дата публикации:"`, `search_aggregator.py:58`,
`_format_hits:984-1005`).

Замороженное правило:

1. Формат пака и константа `PUBLISHED_LABEL` **не меняются** (это контракт UR-SRC-DATE, 2.58.184,
   потребитель `direct_execution._parse_search_sources:1953`).
2. В `evidence_refs_from_search` строка `PUBLISHED_LABEL` распознаётся структурно:
   - дата нормализуется существующей `search_aggregator.normalise_publication_date:61`
     (внутри — `temporal_factcheck._parse_date_value:1298`, второго парсера дат нет);
   - в `snippet`/`support` дата-строка **не входит** (метаданные о «когда», не утверждение);
   - результат пишется в `EvidenceRef.published_at` (unix ts) + `published_at_source="provider"`.
3. URL не теряется: URL остаётся последней строкой блока и попадает в `EvidenceRef.url`; если
   провайдер дал несколько URL — берётся URL блока, остальные не выдумываются.
4. Дата не сообщена → `published_at=None`, `date_status="unknown"` (никакой подстановки now()/года
   «по смыслу»). Год/дата не синтезируются никогда.
5. Добор из прочитанной страницы/метаданных — существующий
   `fetch_primary_evidence:1398` (`tf.parse_publication_date`) + существующий
   `tf.enrich_evidence_dates` (вызывается в S4); S3 не создаёт второй путь.
6. `_is_stale` (`:1891`) начинает работать на провайдерских датах; снятие старого кандидата
   считается в `stale_sources_dropped`, а не молча.
7. `event_at`/`claim_valid_from/to`/`timezone`/`timestamp_confidence` — FCT-501 (S4); S3 их не
   заполняет и не подменяет.

---

## 5. coverage vs execution_status, объём работы, честный partial, отсутствие бесконечных ретраев

- **Раздельно и не выводимо одно из другого:**
  - coverage = `ClaimCoverage` (по claim: `search_status`, `outcome`, `status_detail`, `reason_code`,
    `queries_count`, `candidates`, `opened`, `evidence`, `citation_ids`, `gap_note`);
  - execution_status = run-level (`stop_reason`, `budget_exhausted`, `queries_attempted/used`,
    `provider_failures`, `empty_results`, `irrelevant_results`, `fetch_errors`,
    `fetch_skipped_budget/deadline`, `budgets_enabled`, `budget_source`, `limit_sources`).
  - Часть без попытки получает `claim_not_searched`, а не `no_relevant_result`; часть с evidence
    сохраняет evidence при любом run-level лимите (частичный честный результат).
- **Объём от claim coverage, не «вслепую»:** число базовых запросов = числу существенных частей
  (`_build_plan_inner:1129-1235`, порция 32); уточнения — только непокрытым (`:2326-2358`); фетчи —
  только сильным recall-кандидатам и не более `min(limits.primary_fetches, max(1, len(claims)))` при
  ON (OFF — без продуктового cap). Потолки `_QUERY_MAX_CHARS=200`, `_EXCERPT_MAX_CHARS=600`,
  `_MAX_PRIMARY_FETCHES=2` перепроектируются: длина запроса режется по границе слова и не отрезает
  якоря/метрики/период (обоснованный верхний предел композиции, ≤320); excerpt — claim-specific окно
  (см. §7 FCT-404), а не первый абзац. Увеличение «вслепую» и новые пользовательские тумблеры
  запрещены.
- **Owner-параметры (FCT-303):** используются только существующие ключи `limits.factcheck_*`
  (`factcheck_planner.py:1471-1479`) через существующий `worker_settings.resolve_setting_with_source`
  (chat → global → default) и `FactcheckLimits.sources`/`limit_sources`; origin значения виден в
  `coverage_summary()`. Новые тумблеры не создаются, `config/settings.py` не меняется. Показ в
  админке — FCT-906/S6 (см. парки).
- **Нет бесконечных ретраев:** проходы фиксированы (базовый проход один раз на запрос, уточнения ≤
  `refine_limit`, фетчи ≤ cap, общий дедлайн/бюджет). Повтор идентичного текста запроса запрещён
  (`attempted_texts:2352`); после исчерпания — промежуточный честный результат и `stop_reason`, чат не
  подвешивается. Ожидание прироста доказательности выражается `stop_reason`
  (`no_progress`/`paths_exhausted`), а не дополнительным циклом.

---

## 6. FCT-406: два канала и доказательная власть

Сегодня (`factcheck_planner.py:2261`, `:2482-2484`) `search_text` = конкатенация **сырых** блоков всех
вызовов, включая блоки, все кандидаты которых отсеяны как `off_topic`; этот текст уходит в
legacy-ветку как `search_results` (`factcheck_orchestrator.py:1878-1885`) и разбирается
`tf.evidence_rows_from_results` (потенциально с URL). Это и есть дефект: отсеянный результат
возвращается «в другой форме».

Заморожено:

1. **Канал Evidence:** `EvidenceMap.refs` и `ClaimCoverage.evidence` строятся только из кандидатов с
   displayable-ролью; отсеянный кандидат не попадает туда ни при каких условиях (в т.ч. `snippet_only`
   с `background_only`).
2. **Канал model-context (`search_text`/`search_text_portions`)** становится **проекцией
   кандидатов**, а не сырым паков:
   - включаются только хиты, привязанные хотя бы к одному claim и не отсеянные recall-гейтом;
   - каждый блок: `title`, claim-specific passage, дата (если известна), URL;
   - текст начинается **фиксированной типизированной шапкой** (module-константа), явно помечающей
     раздел как «непроверенные кандидаты — не доказательства; проверяемые ссылки только в
     EvidenceMap»;
   - отсеянные кандидаты в текст не попадают вообще; их число — только в
     `off_topic_sources_dropped`/`irrelevant_results`.
3. **Пустая EvidenceMap при непустом кандидатском тексте:** `evidence_map is None`,
   `refs_collected==0`, у claim нет displayable-ролей, `citation_ids==()`; шапка присутствует.
   Уверенный положительный вердикт в этом состоянии невозможен: его держит существующий guard
   `positive_without_direct_support` (S4) — S3 обязан гарантировать отсутствие evidence, а не
   имитировать вердикт.
4. S4 обязан сохранить типизацию раздела при построении payload (не переводить его в `<evidence>`),
   и не выводить `supported/mixed` из этого раздела. Это общая граница S3/S4.

---

## 7. Остальные строки: что именно замораживается

- **FCT-402 (passage→claim):** закрытый набор ролей уже есть; S3 добавляет `basis` (перечень реально
  совпавших якорей/признаков) и `assertion_type` **passage** (не claim) с `unknown` по умолчанию.
  Роль без basis запрещена. Смысловая (LLM) оценка отношения — S4.
- **FCT-403 (официальность ≠ первичность):** `classify_source_kind:677` остаётся для совместимости;
  добавляется **вторая ось** `material_role` ∈ {`original`, `reprint`, `attributed_reprint`,
  `summary`, `unknown`} с `role_basis` (маркеры первоисточника/перепечатки/пресс-сводки). Гос-домен
  сам по себе **не** даёт `original`; независимая перепечатка публичной цитаты →
  `attributed_reprint` (secondary, не «протокол»). Успешный fetch не повышает роль (FC-03.3
  сохраняется).
- **FCT-404 (релевантный фрагмент):** `_excerpt_from_html:1350` заменяется выбором claim-specific
  окна (лучшее совпадение якорей/метрик внутри открытого текста; при отсутствии — первый
  содержательный фрагмент с явной пометкой). Сохраняются: URL, title, найденный passage,
  `snippet_only`/`full_text_available`, источник времени (`published_at_source`), `evidence_version`.
  Санитизация SafeFetcher не ослабляется; SSRF-политика не меняется.
- **FCT-405 (независимость):** ни один путь S3 не требует ≥2 источников; один качественный primary
  достаточен для покрытия. Копии одной публикации группируются детерминированно
  (`independence_group` = нормализованный домен+ядро заголовка+маркеры синдикации), `independent`
  выставляется по группе; подсчёт независимых подтверждений — S4. Новый «счётчик источников» как
  требование не вводится.

---

## 8. Write scope S3, пересечения и порядок

Разрешённая запись S3 (5 путей):

| Путь | Ожидание |
|---|---|
| `services/factcheck_planner.py` | основная работа: кандидатский канал, evidence-профиль, basis/assertion_type/material_role, даты, коды, объём, фрагмент, проекция `search_text`, stop_reason |
| `services/search_aggregator.py` | `require_anchor`-профиль `claim_relevance`, мягкий recall в `search_relevant` (без жёсткого отбрасывания по overlap), `rate_limit`/`timeout` в причинах уровня, `material_role`/`independence_group`; формат пака не меняется |
| `services/safe_fetch.py` | **ожидается ноль изменений**; допустимо только чтение существующих `SafeFetchError.code/stage` для `source_unreadable`. Транспорт/SSRF/лимиты не трогать |
| `services/factcheck_attribution.py` | **ожидается ноль изменений**; трогать только если код исхода не должен утекать в атрибуцию — аддитивно |
| `tests/test_fc_trust_retrieval.py` | новый файл; фикстуры **внутри** модуля (без нового каталога фикстур) |

Пересечения и порядок:

- S2 (`handlers/factcheck.py`, `factcheck_context.py`, `factcheck_suitability.py`,
  `factcheck_orchestrator.py`) — **не пересекается**: S3 не правит оркестратор, поля читаются им
  аддитивно.
- S4 (`factcheck_service.py`, `factcheck_prompts.py`, `evidence_policy.py`, `relation_evidence.py`) —
  S4 зависит от S3 и перебазируется; S3 не трогает эти файлы. S4 обязан: типизировать кандидатский
  раздел, расширить run-level тексты для `rate_limit`/`provider_timeout`, учитывать `independence_group`
  и `snippet_only` при вердикте.
- S6 (`usage_events.py`, `pipeline_analytics.py`, `param_catalog.py`, `web/**`) — S3 не трогает;
  регистрация/показ `limits.factcheck_*` в админке — S6 (FCT-906).
- S5 (`factcheck_renderer.py`) — не трогается; `gap_note` уже рендерится существующим путём.
- `services/temporal_factcheck.py`, `config/settings.py` — **запрещены** (переиспользование только
  импортом).
- Запрещено: новые флаги/эндпоинты/сущности, второй SearchAggregator/FactCheck, новый общий
  LLM-пайплайн, LLM-судья, перестройка эмбеддингов, правки промптов/рендера/админки, любые
  изменения дефолтов флагов.
- Изменение существующих тестов — только там, где ассерт кодирует отменяемое поведение, с поимённым
  обоснованием в evidence и без ослабления без заменяющего различающего кейса. Обязательные прогоны:
  `tests/test_factcheck_planner_cfg06.py`, `tests/test_factcheck_p0_fc.py`,
  `tests/test_factcheck_resources.py`, `tests/test_evol_fc_evidence_style.py`,
  `tests/test_search_aggregator.py`, `tests/test_search_short_tokens.py`,
  `tests/test_search_source_dates.py`, `tests/test_unified_reply_*`, `tests/test_direct_*`,
  `tests/test_evol_evidence_*`.
- Активация: новых флагов нет; поведение S3 действует при любом состоянии
  `flags.factcheck_pipeline_v2` (планировщик исполняется в обеих ветках, `_run_inner:1854`).
  Приёмка — на effective-конфигурации прода (фиксирует S0/релиз) + альтернативном состоянии флага +
  `flags.budgets_enabled` ON и OFF. Заводские дефолты не меняются.
- Откат: revert коммита; схем/миграций/записей нет; событийная поверхность аддитивна.

---

## 9. Приёмка по строкам и контрпример Reviewer

| Строка | Наблюдаемая приёмка S3 | Мутация, которая обязана уронить тест | Закрытие |
|---|---|---|---|
| `FCT-201` | лексические эвристики дают только recall/якоря; в evidence-профиле роль `supports/contradicts` без специфического якоря невозможна; механическое извлечение строк/чисел/дат не решает смысл | planner передаёт `require_anchor=False` → кандидат с `word_overlap_only` становится `supports` | S3 |
| `FCT-203` | по прогону видно: исходный тезис, запросы с `claim_id`/`intent`/`purpose`, фактический провайдер/исход/латентность каждого, `stop_reason`; только приватно (без URL/текстов в событии) | убрать `claim_id`/`purpose` из журнала запросов или не отдать `stop_reason` в `coverage_summary()` | S3 |
| `FCT-301` | каждый исход различим: `resource_limit`, `global_deadline`, `provider_timeout`, `rate_limit`, `cancelled`, `claim_not_searched`, `no_relevant_result`, `source_unreadable`; коды в приватной диагностике, текст — без смешения | схлопнуть `rate_limit → provider_error`; отдать `global_deadline` как `insufficient/no_relevant_result`; часть без попытки пометить `no_relevant_sources` | S3 (run-level тексты — S4) |
| `FCT-302` | объём = f(число claims, provider cap, coverage): запрос на часть, уточнения только непокрытым, фетчи ≤ адаптивного cap, длина запроса не режет якоря/метрики, excerpt claim-specific; при нехватке — честный partial | вернуть фиксированные 2 фетча/200 символов с обрезкой якоря; увеличить все числа без привязки к claims | S3 |
| `FCT-303` | все knobs — существующие `limits.factcheck_*` с chat→global→default и источником в `limit_sources`/`coverage_summary`; новых тумблеров нет | захардкодить лимит в обход PG/hot; добавить новый пользовательский флаг | S3 (админка — S6/FCT-906) |
| `FCT-306` | число попыток ограничено планом+refine; идентичный запрос не повторяется; после исчерпания — честный partial и `stop_reason`; чат не висит | разрешить повтор того же текста запроса в refine-цикле (тест на счётчик) | S3 |
| `FCT-401` | support/contradicts требуют якоря; `word_overlap_only` → `background_only`; низкий overlap пака не отбрасывается в `search_relevant` (перефразированный корректный материал доходит до claim-aware оценки) | вернуть жёсткое отбрасывание по `is_relevant_result`; разрешить `supports` по 2 общим словам | S3 |
| `FCT-402` | у каждого displayable-отношения есть `basis` с конкретными якорями/признаками и `assertion_type` самого passage; `background_only` отличим от `unrelated`; пустой basis невозможен | обнулить `basis`; взять `assertion_type` из claim вместо passage; слить `background_only` в `unrelated` | S3 (смысловая часть — S4) |
| `FCT-403` | `material_role` отделён от домена: гос-страница с чужой пресс-сводкой не `original`; независимая перепечатка → `attributed_reprint`; fetch не повышает роль | `gov`-домен → `original`; успешный fetch → `original` | S3 |
| `FCT-404` | из открытого документа берётся claim-specific фрагмент (не первый абзац); сохранены URL/title/passage/`snippet_only`/`full_text_available`/источник даты/`evidence_version`; санитизация не ослаблена | вернуть «первый абзац ≥80 символов» | S3 |
| `FCT-405` | ни один путь не требует двух источников; один качественный primary даёт покрытие; копии одной публикации в одной `independence_group`, `independent=False` | потребовать 2 источника; посчитать копии независимыми | S3 (вердиктное использование — S4) |
| `FCT-406` | отсеянный кандидат не входит ни в `EvidenceMap`/`ClaimCoverage.evidence`, ни в `search_text`; `search_text` — типизированный раздел «непроверенные кандидаты»; пустая EvidenceMap при непустом тексте даёт `refs_collected=0`, `citation_ids=()`, нет displayable-ролей | вернуть конкатенацию сырых блоков (off-topic блок снова в тексте); снять типизированную шапку | S3 (вердиктный guard — S4, покрыт `positive_without_direct_support`) |
| `FCT-502` | дата провайдера доходит структурно (`published_at` + `published_at_source=provider`), не входит в support; URL не теряется; нет даты → `unknown`, год не выдумывается; добор из страницы — существующий путь | вернуть `published_at=None` при наличии даты в паке; подставить now()/год | S3 |

Duplicate-строки (нового `req_id` нет): `L00123`→`FC-02.3` (попытка по каждой существенной части —
покрывается `FCT-203`/`FCT-302`), `L00124`→`FC-02.2` (смысловые переформулировки — существующий вход
плана, S3 не подменяет), `L00125`→`FC-02.3` (refinement без петель — `FCT-306`).

---

## 10. Мутации Reviewer (сводно)

`M-S3-01` require_anchor=False в плане; `M-S3-02` жёсткое отбрасывание low-overlap в
`search_relevant`; `M-S3-03` сырые блоки обратно в `search_text`; `M-S3-04` снятие разбора
`PUBLISHED_LABEL`; `M-S3-05` подстановка now()/года вместо unknown; `M-S3-06` `rate_limit` →
`provider_error`; `M-S3-07` `global_deadline` → `insufficient_evidence`; `M-S3-08` часть без попытки
→ `no_relevant_sources`; `M-S3-09` первый абзац вместо claim-specific фрагмента; `M-S3-10` гос-домен →
`original`; `M-S3-11` требование/подсчёт 2 источников; `M-S3-12` повтор идентичного запроса;
`M-S3-13` потеря attribution/`stop_reason` в диагностике; `M-S3-14` фиксированные фетчи/200 символов;
`M-S3-15` хардкод лимита в обход PG; `M-S3-16` `outcome` claim из run-level бюджета;
`M-S3-17` promotion роли через `topic_stems`/`is_relevant_result` вне claim-aware профиля.

Каждая мутация должна ронять конкретный тест нового модуля и/или названных существующих наборов;
мутация без падения = непокрытая приёмка.

---

## 11. Исключения среза

Не входят: семантическая (LLM) оценка отношения и assertion-типов (S4); вердикт/coverage-агрегация
и публичные run-level оговорки (S4); рендер/доставка (S5); админка/счётчики/эффективные настройки UI
(S6); 30 сценариев §5 (S7); релиз (S8); цель/reply/forward/медиа (S2); tool/UI-ingress; второй
FactCheck/SearchAggregator; новые сабагенты; новый общий LLM-пайплайн; LLM-судья; OpenSpec;
перестройка эмбеддингов; массовая чистка памяти/промптов; любые флаги/эндпоинты/миграции; ручные
проверки владельца.

---

## 12. Честные парки (не блокируют S3 и не выдаются за сделанное)

- **P-S3-1.** Смысловое (LLM) подтверждение/опровержение и объяснение уровня смысла — S4 (Analyst).
  S3 даёт детерминированное claim-aware отношение с basis; оно не называется семантическим.
- **P-S3-2.** Показ owner-параметров в существующей админке (FCT-303) — S6/FCT-906; S3 гарантирует
  только фактическое чтение существующих ключей и происхождение значения.
- **P-S3-3.** Run-level публичные формулировки для `rate_limit`/`provider_timeout` — S4 (существующие
  `_RETRIEVAL_*`); S3 даёт коды и per-claim `gap_note`.
- **P-S3-4.** Вердиктное «пустая EvidenceMap + непустой кандидатский текст не даёт уверенного
  вердикта» — существующий guard `positive_without_direct_support` (S4) и S7-приёмка; S3 доказывает
  свою половину (нет evidence, нет displayable-ролей, типизированный раздел).
- **P-S3-5.** Полная цепочка синдикации глубже детерминированных маркеров — наблюдение S7; S3
  группирует по домену/заголовку/маркерам.
- **P-S3-6.** Живая выдача провайдеров (например, Tavily без `include_published_date`) —
  необязательное наблюдение; приёмка детерминированными фикстурами пака и страниц.
- **P-S3-7.** Effective-значение `flags.factcheck_pipeline_v2` на проде в этой read-only работе не
  перепроверялось — фиксирует S0/релиз; приёмка идёт на записанной конфигурации + альтернативном
  состоянии флага (как S1 P1).
- **P-S3-8.** `FCT-202` в карте отсутствует; строки 10861–10863 закрыты как duplicate
  (`FC-02.2`/`FC-02.3`) и исполняются этим срезом. Новый id не вводится.

---

## 13. Машиночитаемый блок

```json
{
  "slice": "FCT-S3-RETRIEVAL",
  "contract": "FCT-S3-S4-CONTRACT",
  "base_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "base_version": "2.58.257",
  "task_id": "fc-trust-01",
  "ticket": "FC-TRUST-01",
  "row_id_correction": {
    "requested_but_absent": ["FCT-202"],
    "reason": "requirements-map.json has no FCT-202; source lines 10861-10863 are disposition=duplicate of FC-02.2/FC-02.3 and are executed by this slice without a new req_id",
    "required_rows_count": 13
  },
  "normative_pipeline": [
    "factcheck_orchestrator.run_factcheck:1259 -> _run_inner:1348",
    "factcheck_planner.build_retrieval_plan:538 -> build_claim_units:898 / _build_plan_inner:1081",
    "factcheck_planner.run_retrieval:2094 -> search_aggregator.search_relevant:843 -> evidence_refs_from_search:1305 -> claim_relevance:545(require_anchor=True) -> fetch_primary_evidence:1367 -> safe_fetch.SafeFetcher.fetch_text:847 -> _assemble:1404 -> _finalize_claim:1975 -> coverage_summary:1814",
    "factcheck_service.check_claim:3093 / check_claim_envelope:3564 -> merge_claim_coverage:2537 -> positive_without_direct_support guard:2664",
    "factcheck_renderer (existing gap_note path) -> delivery"
  ],
  "levels": {
    "candidate": {
      "owner": "S3",
      "authority": "none",
      "fields": ["url", "title", "snippet_passage", "provider", "query_id", "claim_id", "recall_role", "recall_anchors", "provider_published_at", "snippet_only"],
      "recall_roles": ["on_topic", "low_overlap", "off_topic"],
      "lexical_helpers_confined_here": ["content_terms", "topic_stems", "is_relevant_result", "claim_relevance(legacy profile)"]
    },
    "evidence": {
      "owner": "S3 relation, S4 semantics",
      "relations": ["supports", "contradicts", "qualifies", "background_only", "unrelated"],
      "fields": ["claim_id", "evidence_id", "url", "role", "strength", "published_at", "published_at_source", "date_status", "note", "title", "opened", "basis", "assertion_type", "snippet_only", "full_text_available", "evidence_version", "independence_group", "independent"],
      "promotion_rule": "supports/contradicts require a specific anchor (entity, number+compatible unit, quote/ticker, latin term); word overlap only -> background_only/qualifies",
      "demotion_rules": ["off_topic recall drop", "stale publication", "unit or direction mismatch"],
      "assertion_types": ["report_fact", "attributed_quote", "opinion", "causal_claim", "statistic", "legal_status", "unknown"]
    },
    "verdict_basis": {
      "owner": "S4",
      "rules": [
        "only current-run allowlisted evidence_id may be cited",
        "supported/mixed impossible without a displayable supports role (existing positive_without_direct_support guard)",
        "snippet_only may count only as indirect/qualifies",
        "no upgrade from model text alone; no re-resolution of S2 target"
      ]
    }
  },
  "outcome_codes": {
    "run_level_field": "RetrievalOutcome.stop_reason",
    "run_level_values": ["sufficient_evidence", "no_progress", "providers_unavailable", "resource_limit", "global_deadline", "provider_timeout", "rate_limit", "cancelled", "paths_exhausted", "unexplained_stop", "not_started"],
    "compat_aggregate": "budget_exhausted = resource_limit or global_deadline (kept for existing consumers; not a sole cause)",
    "claim_level_field": "ClaimCoverage.status_detail",
    "claim_level_map": {
      "claim_not_searched": "search_not_started",
      "no_relevant_result": "no_relevant_sources",
      "source_unreadable": "source_unreadable",
      "provider_timeout": "provider_timeout",
      "rate_limit": "rate_limit",
      "resource_limit": "resource_limit",
      "global_deadline": "deadline_exceeded",
      "cancelled": "cancelled"
    },
    "kept_distinct": ["source_extract_failed (page opened, passage not extracted)", "provider_error (other provider failures)", "evidence_insufficient_for_exact_number"],
    "reason_code_policy": "reason_code stays within mca_events.REASON_CODES; new status_detail values map to existing reason codes; no new registry codes",
    "diagnostics_path": ["_claim_telemetry_row:2184 fields", "coverage_summary:1814 -> factcheck_claims entity_ids:2280"],
    "public_text_path": {"per_claim": "_gap_note:1933 -> renderer existing", "run_level": "S4 _RETRIEVAL_CAVEAT/_RETRIEVAL_SITUATION/_RETRIEVAL_SEARCH_NOTE (factcheck_service.py:1868-1904)"},
    "forbidden": ["technical code rendered as no-source/refuted", "code strings in public answer", "claim outcome derived from run-level limit"]
  },
  "provider_dates": {
    "reuses": ["search_aggregator.PUBLISHED_LABEL:58", "search_aggregator.normalise_publication_date:61", "temporal_factcheck._parse_date_value:1298", "temporal_factcheck.parse_publication_date:1325", "direct_execution._parse_search_sources:1953 (contract owner, not modified)"],
    "rules": ["date line excluded from support text", "EvidenceRef.published_at unix ts + published_at_source=provider", "url preserved as block url", "missing date -> None + date_status=unknown", "no now()/year substitution", "page/meta fallback stays existing fetch_primary_evidence:1398 + enrich_evidence_dates"],
    "not_in_scope": ["FCT-501 field set (S4)"]
  },
  "coverage_vs_execution": {
    "coverage": "ClaimCoverage per claim (search_status, status_detail, outcome, reason_code, queries_count, candidates, opened, evidence, citation_ids, gap_note)",
    "execution_status": "RetrievalOutcome run-level (stop_reason, counters, budgets_enabled, budget_source, limit_sources, fetch_skipped_*)",
    "invariants": ["not derivable from each other", "claim without attempt -> claim_not_searched", "claim with evidence keeps evidence under any run-level limit"]
  },
  "volume_contract": {
    "queries": "one base query per claim unit; refinements only for uncovered claims (bounded by refine_limit)",
    "fetch": "min(limits.primary_fetches, max(1, claims)) when budgets ON; no product cap when OFF",
    "query_chars": "hard boundary by word; documented composition bound <=320; anchors/metrics/timeframe not cut",
    "excerpt": "claim-specific window instead of first paragraph",
    "owner_params": ["limits.factcheck_retrieval_seconds", "limits.factcheck_retrieval_seconds_max", "limits.factcheck_refine_calls", "limits.factcheck_max_queries_total", "limits.factcheck_search_text_chars", "limits.factcheck_page_size", "limits.factcheck_claim_portion", "limits.factcheck_primary_fetches", "limits.factcheck_excerpt_chars"],
    "owner_params_policy": "existing keys only via worker_settings.resolve_setting_with_source; origin exposed; no new toggles; config/settings.py untouched",
    "no_infinite_retries": ["fixed passes", "no duplicate query text", "hard deadline/budget", "honest partial after exhaustion"]
  },
  "fct406": {
    "evidence_channel": "EvidenceMap.refs and ClaimCoverage.evidence only from displayable candidates",
    "model_context_channel": "search_text/search_text_portions is a candidate projection: only recall-surviving hits bound to at least one claim; typed header 'unverified candidates, not evidence; verified links only in EvidenceMap'; rejected candidates excluded entirely (counters only)",
    "empty_map_rule": "evidence_map None + refs_collected=0 + no displayable roles + citation_ids=() while candidate text present",
    "s4_obligation": "keep the section typed as non-evidence; never derive supported/mixed from it"
  },
  "rows": [
    {"id": "FCT-201", "closing": "S3", "acceptance": "lexical helpers only recall/anchors; evidence profile forbids supports/contradicts without a specific anchor; string/number/date extraction does not decide meaning", "mutation": "M-S3-01", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_search_aggregator.py", "tests/test_factcheck_planner_cfg06.py"]},
    {"id": "FCT-203", "closing": "S3", "acceptance": "per-run private diagnostics show source thesis, queries with claim_id/intent/purpose, actual provider/outcome/latency, and stop_reason; no URL/chat text in the event", "mutation": "M-S3-13", "evidence": ["tests/test_fc_trust_retrieval.py"]},
    {"id": "FCT-301", "closing": "S3 (run-level text S4)", "acceptance": "all eight codes distinguishable in machine fields and private diagnostics; no mixing with content insufficiency", "mutation": "M-S3-06,M-S3-07,M-S3-08,M-S3-16", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_factcheck_p0_fc.py"]},
    {"id": "FCT-302", "closing": "S3", "acceptance": "work volume is a function of claim count, provider cap and coverage; query length keeps anchors; excerpt is claim-specific; shortfall returns honest partial", "mutation": "M-S3-14", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_factcheck_resources.py"]},
    {"id": "FCT-303", "closing": "S3 (admin S6)", "acceptance": "existing limits.factcheck_* keys resolved chat->global->default with origin in limit_sources/coverage_summary; no new toggles", "mutation": "M-S3-15", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_factcheck_resources.py"]},
    {"id": "FCT-306", "closing": "S3", "acceptance": "attempts bounded by plan+refine; no duplicate query text; honest partial with stop_reason; no hang", "mutation": "M-S3-12", "evidence": ["tests/test_fc_trust_retrieval.py"]},
    {"id": "FCT-401", "closing": "S3", "acceptance": "support/contradicts require an anchor; word overlap only -> background_only; low-overlap provider pack is not discarded at cascade level (paraphrase reaches claim-aware evaluation)", "mutation": "M-S3-02,M-S3-17", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_search_short_tokens.py", "tests/test_unified_reply_*"]},
    {"id": "FCT-402", "closing": "S3 (semantic S4)", "acceptance": "every displayable relation has concrete basis and passage assertion_type; background_only distinct from unrelated; empty basis impossible", "mutation": "M-S3-18", "evidence": ["tests/test_fc_trust_retrieval.py"]},
    {"id": "FCT-403", "closing": "S3", "acceptance": "material_role separate from domain authority: gov press digest is not original; independent reprint is attributed_reprint; fetch does not upgrade role", "mutation": "M-S3-10", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_fc_backend_corrective.py"]},
    {"id": "FCT-404", "closing": "S3", "acceptance": "claim-specific fragment extracted instead of first paragraph; url/title/passage/snippet_only/full_text_available/date source/evidence_version preserved; sanitization unchanged", "mutation": "M-S3-09", "evidence": ["tests/test_fc_trust_retrieval.py"]},
    {"id": "FCT-405", "closing": "S3 (verdict use S4)", "acceptance": "no path requires two sources; one quality primary suffices; copies of one publication share independence_group and are not independent", "mutation": "M-S3-11", "evidence": ["tests/test_fc_trust_retrieval.py"]},
    {"id": "FCT-406", "closing": "S3 (verdict guard S4)", "acceptance": "rejected candidates absent from evidence and from model-facing text; search_text is a typed non-evidence section; empty EvidenceMap with non-empty candidate text yields refs_collected=0 and no displayable roles", "mutation": "M-S3-03", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_factcheck_p0_fc.py"]},
    {"id": "FCT-502", "closing": "S3", "acceptance": "provider date delivered structurally (published_at + source), excluded from support text; url preserved; missing date stays unknown with no invented year; page/meta fallback uses existing path", "mutation": "M-S3-04,M-S3-05", "evidence": ["tests/test_fc_trust_retrieval.py", "tests/test_search_source_dates.py"]}
  ],
  "duplicate_rows": [
    {"source_id": "L00123", "duplicate_of": ["FC-02.3"], "covered_by_rows": ["FCT-203", "FCT-302"]},
    {"source_id": "L00124", "duplicate_of": ["FC-02.2"], "covered_by_rows": ["FCT-203"]},
    {"source_id": "L00125", "duplicate_of": ["FC-02.3"], "covered_by_rows": ["FCT-306"]}
  ],
  "write_scope": [
    "services/factcheck_planner.py",
    "services/search_aggregator.py",
    "services/safe_fetch.py",
    "services/factcheck_attribution.py",
    "tests/test_fc_trust_retrieval.py"
  ],
  "write_scope_notes": {
    "services/safe_fetch.py": "expected zero changes; only read existing SafeFetchError.code/stage; no transport/SSRF/limit changes",
    "services/factcheck_attribution.py": "expected zero changes",
    "compile_time_note": "fixtures inline in the test module; no new fixture directory",
    "existing_test_updates": "only where an assertion encodes superseded behavior; per-test justification in evidence; no weakening without a replacement discriminating case"
  },
  "cross_slice": {
    "S2": "no file overlap; orchestrator reads new fields additively",
    "S4": "depends on S3 and rebases; must type the candidate section, extend run-level text for rate_limit/provider_timeout, use independence_group and snippet_only in verdict; S3 does not edit S4 files",
    "S5": "no changes; gap_note rendering is existing",
    "S6": "no changes; admin exposure of limits.factcheck_* is FCT-906"
  },
  "activation": {
    "new_flag": false,
    "factory_defaults_changed": false,
    "applies_under": ["flags.factcheck_pipeline_v2 hot/env/factory (both branches)", "flags.budgets_enabled ON and OFF"],
    "acceptance_configs": ["effective production configuration recorded by S0/release", "opposite state of flags.factcheck_pipeline_v2", "budgets ON", "budgets OFF"],
    "rollback": "revert commit; no schema/migration/data writes; additive event fields"
  },
  "exclusions": [
    "semantic LLM relation and assertion types (S4)",
    "verdict/coverage aggregation and run-level public caveats (S4)",
    "rendering and delivery (S5)",
    "admin UI, counters, effective settings UI (S6)",
    "30-scenario acceptance (S7)",
    "release (S8)",
    "target/reply/forward/media (S2)",
    "tool/UI ingress",
    "second FactCheck or SearchAggregator, subagents, new LLM pipeline, LLM judge",
    "new flags, endpoints, entities, migrations",
    "settings.py, temporal_factcheck.py, renderer, prompts, web",
    "owner manual checks"
  ],
  "parks": [
    "P-S3-1 semantic relation explanation is S4",
    "P-S3-2 admin exposure of owner params is S6/FCT-906",
    "P-S3-3 run-level public wording for rate_limit/provider_timeout is S4",
    "P-S3-4 verdict-side empty-map guarantee is the existing S4 guard, verified in S4/S7",
    "P-S3-5 full syndication chains beyond deterministic markers are S7 observation",
    "P-S3-6 live provider date behavior is optional observation",
    "P-S3-7 production effective flags are recorded by S0/release",
    "P-S3-8 FCT-202 does not exist; lines 10861-10863 are duplicates"
  ],
  "mutations": [
    {"id": "M-S3-01", "mutation": "require_anchor=False in planner"},
    {"id": "M-S3-02", "mutation": "hard low-overlap discard in search_relevant"},
    {"id": "M-S3-03", "mutation": "raw blocks back into search_text"},
    {"id": "M-S3-04", "mutation": "drop PUBLISHED_LABEL parsing"},
    {"id": "M-S3-05", "mutation": "substitute now() or year for unknown date"},
    {"id": "M-S3-06", "mutation": "collapse rate_limit into provider_error"},
    {"id": "M-S3-07", "mutation": "report global_deadline as insufficient_evidence"},
    {"id": "M-S3-08", "mutation": "unsearched claim reported as no_relevant_sources"},
    {"id": "M-S3-09", "mutation": "first paragraph instead of claim-specific fragment"},
    {"id": "M-S3-10", "mutation": "gov domain mapped to original"},
    {"id": "M-S3-11", "mutation": "require or count two sources"},
    {"id": "M-S3-12", "mutation": "repeat identical query text"},
    {"id": "M-S3-13", "mutation": "drop attribution or stop_reason from diagnostics"},
    {"id": "M-S3-14", "mutation": "fixed fetch count/200 chars with anchor cut"},
    {"id": "M-S3-15", "mutation": "hardcode limit bypassing PG/hot"},
    {"id": "M-S3-16", "mutation": "derive claim outcome from run-level budget"},
    {"id": "M-S3-17", "mutation": "promote role via topic_stems/is_relevant_result outside claim-aware profile"},
    {"id": "M-S3-18", "mutation": "empty basis or assertion_type taken from claim instead of passage"}
  ],
  "acceptance_commands": [
    "python -m pytest tests/test_fc_trust_retrieval.py -q",
    "python -m pytest tests/test_factcheck_planner_cfg06.py tests/test_factcheck_p0_fc.py tests/test_factcheck_resources.py tests/test_evol_fc_evidence_style.py -q",
    "python -m pytest tests/test_search_aggregator.py tests/test_search_short_tokens.py tests/test_search_source_dates.py -q",
    "python -m pytest tests/test_unified_reply_ur_b_search_first.py tests/test_ur_search_first.py tests/test_evol_evidence_routing.py -q",
    "python -m pytest tests/test_fc_backend_corrective.py tests/test_factcheck_service.py -q"
  ]
}
```

---

## 14. Итог для Builder / Reviewer / Orchestrator

- **Builder** начинает от deployed SHA `9516c9125` (не от master), реализует §1–§7, не меняет флаги,
  промпты, рендер, `config/settings.py`, `temporal_factcheck.py`, `factcheck_service.py` и
  оркестратор; пишет только 5 путей §8. Каждая строка §9 закрывается тестом нового модуля плюс
  названные существующие наборы.
- **Reviewer** проверяет три столпа: фактическую реализацию против §2–§7; различающую силу тестов
  (не тавтологии, не моки вместо поведения); собственную мутацию из §10, которая обязана уронить
  тест. Лексическая «поддержка» без якоря, сырой `search_text` в модели, потерянная дата провайдера
  и смешение кодов — блокирующие находки.
- **Оркестратор**: S3 не блокируется S4/S6 — только вердиктные и админские половины строк
  (`FCT-301/303/402/405/406`) закрываются совместно, как указано в §9. Парки §12 не выдаются за
  сделанное и не становятся отдельными задачами.
