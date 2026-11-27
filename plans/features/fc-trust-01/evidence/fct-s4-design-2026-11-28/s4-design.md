# FCT-S4-EVIDENCE-VERDICT — дизайн-фиксация (Architect, 28.11.2026)

Read-only по продукту. Изменён только этот каталог evidence. `requirements-map.json`,
`progress_scope.json`, `workflow_state.md` и код не редактировались.

Собственный sha256 — в `s4-design.md.sha256` рядом (хеш этого файла после записи).

---

## 0. База и обязательная поправка к входным данным

| Что | Факт |
|---|---|
| Выложенный коммит | `4cdd72e17` (release 2.58.263 assembly) |
| Продуктовый tip | `ed935443e`, `APP_VERSION = "2.58.263"` |
| Предыдущий прод | `c0db22aa9` = 2.58.262 |
| Проверка | все file:line ниже — по blob'ам `ed935443e` (файлы фактчека в `4cdd72e17` и `ed935443e` побайтово совпадают) |
| `master` | продуктовые файлы фактчека отличаются от 2.58.263; как якорь не используется |

**Что реально выложено в 2.58.263.** Релиз содержит только S3-remaining: `f238e0a1e` (FCT-301),
`8f5811360` (FCT-013), `4b391b1ff` (FCT-314), `23589653a` (FCT-303), `81bd15777` (тест FCT-301).
Продуктовый диф — 4 файла: `factcheck_service.py` (+129/−10), `factcheck_context.py` (+44/−10),
`param_catalog.py` (+63/−0), `factcheck_planner.py` (+3/−2, комментарий). `factcheck_orchestrator.py`,
`renderer`, `prompts`, `safe_fetch`, `handlers/`, `config/`, миграции — 0 изменений
(`plans/features/fc-trust-01/evidence/release-2.58.263/assembly.md`).

**Поправка к формулировке входа.** В 2.58.263 **нет** factcheck-поля `assertion_kind` и нет новых
полей `ClaimUnit`. `assertion_kind` существует в другом контуре — память/провенанс:
`services/provenance.py:67-70` (`biographical|preference|event|relation|opinion|world_knowledge|unknown`),
`services/claim_envelope.py:147` (`ClaimEnvelope.assertion_kind`), БД `services/database.py:456`.
В `services/factcheck_planner.py:327-351` `ClaimUnit` по-прежнему без `assertion_kind` и без
полей S1 (subject/predicate/object/negation/author/anchor/provenance). То есть «выложенный
`assertion_kind`» — это **провенанс-таксономия памяти, не контракт фактчека**. Смешивать их
нельзя: значения `biographical/...` не отвечают на вопрос «атрибуция публичного заявления /
статус решения / нормативное состояние / содержимое изображения». Это решение D1 (§7).

**Срез S4 в графе.** `slice-graph.json` пишет write scope S4 как `factcheck_service.py`,
`factcheck_prompts.py`, `evidence_policy.py`, `relation_evidence.py`,
`tests/test_fc_trust_verdict.py`. Фактические швы S4 шире: нужен `factcheck_orchestrator.py`
(`CheckedVerdict`, сборка вердикта, обе ветки), `factcheck_planner.py` (`ClaimEvidence`/`ClaimCoverage`/
`CLAIM_OUTCOME_TO_VERDICT`) и `factcheck_renderer.py` (публикация). `evidence_policy.py` — политика
«нужна ли внешняя проверка» (`ASAP-EVIDENCE-ROUTING-01`), `relation_evidence.py` — доказательства
рёбер памяти (MEMORY-03); к вердикту фактчека они не относятся и в S4 переписываться не должны.
Это расхождение графа и кода — решение D4 (§7), не самовольное расширение.

---

## 1. Границы S4: 24 строки по группам

Группы: **E** — сбор EvidenceMap/claim↔passage; **V** — вердикт (support/refute/insufficient/
technical); **P** — публикация/рендер; **O** — аналитика/наблюдаемость. Одна строка может
принадлежать двум группам; первая — основная.

| req_id | source_id | Группа | Что уже есть в 2.58.263 (file:line) | Чего не хватает | Юнит | Дельта |
|---|---|---|---|---|---|---|
| FCT-023 | L00045 | E+P | `classify_source_kind` — 4 вида: primary/research/reference/secondary (`search_aggregator.py:794-824`); рендер-подписи (`renderer.py:97-103`) | Нет preprint / press_release / journal_article / interpretation; «различие отражается в доказательности» не выражено; renderer не имеет подписей | U1+U3 | **REVIEW** |
| L00075 (dup FC-07.2/FC-05.3) | L00075 | E | SafeFetcher/SSRF (`safe_fetch.py`), timeout/fail-open (`planner.py:1678-1739`) | Своего acceptance нет; следует за owner-строками | — | без дельты |
| FCT-305 | L00134 | V+P+O | `budget_exhausted` есть в `RetrievalOutcome` (`planner.py:2089+`), `_gap_note` и `status_detail=resource_limit`; `_evidence_context_note` (`service.py:549-571`); метрики (`orchestrator.py:2116-2154`) | `CLAIM_OUTCOME_REASON[RESOURCE_LIMIT]="deadline_exceeded"` (`planner.py:134`) — бюджет поиска выдаётся за истёкшее время; renderer не знает `resource_limit` (`renderer.py:115-129`); сравнение скорости/объёма не оформлено | U2+U3 | **REVIEW** |
| FCT-501 | L00148 | E | `published_at`/`event_at` (`planner.py:374-424`), `retrieved_at` в evidence-строках (`temporal_factcheck.py:1436-1449`), envelope `original_published_at`/`claim_period_*`/`date_source`/`date_precision`/`date_timezone` (`temporal_factcheck.py:173-181`) | Нет полей `claim_valid_from/to`, `retrieved_at` (в `ClaimEvidence`), `original_posted_at`, `timezone`, `timestamp_source`, `timestamp_confidence`; часть есть только в envelope/строках, не в Evidence-контракте | U1 | **REVIEW** |
| FCT-503 | L00150 | V+P | Даты/период раздельно (`temporal_factcheck.py:173-181,944-955`); `assertion_type=legal_status` — свойство passage (`planner.py:187,2407-2425`); temporal_status отдельно (`temporal_factcheck.py:70-71`) | «Предложение ≠ принято», «календарь 2027 ≠ текущий статус» — семантический кейс; детерминированного различителя нет | U2 + live | **READY_FOR_LIVE** |
| FCT-504 | L00151 | V | Один envelope-путь для датных и бездатных тезисов: `build_envelope` → `check_claim_envelope`; дата — поля, не отдельная логика; legacy — только миграционный fallback при `MCA_TEMPORAL_FACTCHECK_ENABLED=off` (`handlers/factcheck.py:1397-1404`) | Нет теста паритета «тот же смысл, с датой и без»; формулировка «temporal/non-temporal» не закреплена как «envelope vs legacy» | U2 | **READY_FOR_LIVE** (scope D5) |
| FCT-601 | L00155 | V+O | Публичный enum `FACTUAL_VERDICTS` (`temporal_factcheck.py:69`); `TEMPORAL_STATUSES` отдельно (`:70-71`); coverage по claim `ClaimCoverage` (`planner.py:453-499`); телеметрия (`orchestrator.py:2184-2213`) | **Нет `execution_status`** (complete/partial/technical_unverified) ни в `CheckedVerdict` (`orchestrator.py:180-209`), ни в `TemporalVerdict` (`temporal_factcheck.py:252-272`); нет структурной причины исполнения отдельно от factual | U2 | **REVIEW** |
| L00156 (dup FC-04.2..5) | L00156 | V | Определения вердиктов и агрегация: `_aggregate_factual_verdict` (`temporal_factcheck.py:684-743`), `merge_claim_coverage` (`service.py:2654-2807`) | Своего acceptance нет | — | без дельты |
| L00157 (dup C1.7) | L00157 | V | `proof_basis=logical` через `uncertainty["basis*"]` (`temporal_factcheck.py:699,733`; тест `test_fc_backend_corrective.py:638`) | Отдельного поля `proof_basis` нет — только соглашение `basis*` | — | без дельты (owner C1.7) |
| L00158 (dup FC-04.7/C1.9) | L00158 | V | Validator применяет corrected только через `verdict_from_payload` (`temporal_factcheck.py:898-941`); апгрейд unsupported запрещён (`service.py:2772-2799`) | Своего acceptance нет | — | без дельты |
| FCT-602 | L00159 | V+P | Подтверждённые части сохраняются (`service.py:2654-2764`); технические заголовки/уведомления (`renderer.py:69-86,266-306`) | Нет единого `execution_status`; риск дублирования «технического» и «недостаточно данных»; «коротко и конкретно» не закреплено структурно | U2+U3 | **REVIEW** |
| FCT-603 | L00160 | V+P+O | `CLAIM_OUTCOME_TECHNICAL` существует (`planner.py:106`), но маппится в `insufficient_evidence` (`:120`); reason-коды (`:126-140`); technical headline по reason (`renderer.py:69-86`), по частям (`:113-129,344-364`) | Нет обязательного технического статуса, который renderer не спутает с содержательной недостаточностью; `rate_limit` схлопывается в `provider_unavailable` (`planner.py:131`), `resource_limit` — в `deadline_exceeded` (`:134`) | U2+U3 | **REVIEW** |
| FCT-604 | L00161 | V+P | Позитив разрешён при прямом `supports` (`service.py:2781-2799`); `basis*` не понижается (`temporal_factcheck.py:733`); тест `test_c17_logical_proof_basis_not_forced_insufficient` | Нет доказательства на реальной истинной новости; постоянный insufficient не исключён эмпирически | U2 + live | **READY_FOR_LIVE** |
| L00165 (dup FC-01.1) | L00165 | E | OCR/Vision/транскрипт — материал, не тезис (`ClaimMediaMaterial`, `service.py:643-710`; `element_segments`) | Своего acceptance нет | — | без дельты |
| FCT-702 | L00167 | E+P | Media-оговорка на публикацию (`ClaimPublication._notice_parts`, `service.py:1094+`; `notice()`), `media_dependency()`; гейты pending/unchecked (`orchestrator.py:1597-1653`) | Нет per-claim/part `unverified_media`; оговорка не привязана к затронутой части; текстовая проверка не обнуляется, но это не зафиксировано структурно | U1+U3 | **REVIEW** |
| FCT-1001 | L00191 | V+O | Каскад провайдеров и fallback (`search_aggregator.py:924-1009`); бюджет/таймаут (`:904-933`); кооперативная отмена (`planner.py:2777-2831`); cooldown + refund (`handlers/factcheck.py:556-632`); LLM backoff (`llm_client.py:1089-1092`) | В поисковом каскаде backoff/retry нет (только переход к следующему провайдеру); single-flight — через per-chat pool/дедуп, отдельного теста нет | U2 (тесты) | **READY_FOR_LIVE** (scope D8) |
| L00192 (dup FC-07.2) | L00192 | E | SafeFetcher/SSRF, prompt-injection boundary (`safe_fetch.py`; evidence — данные) | Своего acceptance нет | — | без дельты |
| L00193 (dup FC-05.1/05.2) | L00193 | V | Технические классы различимы (`planner.py:2486-2511`; `_technical_detail`) | Своего acceptance нет | — | без дельты |
| FCT-1002 | L00194 | E+O | Evidence/coverage/verdict — per-run объекты; gate-кэш per chat (`factcheck_suitability.py:1232-1272`); verdict-кэш удалён (`temporal_factcheck.py:675-679`) | Нет теста параллельных чатов; глобальные `_RUNTIME`/`anticliche_cache` не являются evidence, но это надо доказать | U2 (тест) | **READY_FOR_LIVE** |
| L00195 (dup FC-05.3) | L00195 | E+O | `evidence_version` (`planner.py:414-415`); версионная инвалидация настроек — существующая | Своего acceptance нет | — | без дельты |
| MAN-FCT-20 (dup FCT-603) | MAN-FCT-20 | V | То же, что FCT-603 | — | U2+U3 | без отдельной дельты (следует за FCT-603) |
| FCT-315 | MAN-FCT-22 | V+E | Envelope-путь: `chat_context` — отдельный контейнер (`service.py:3668,4282`), помечен «НЕ доказательства» (`:4209`); legacy/RAG: `rag` добавляется **сырым префиксом** в user-content (`service.py:3291-3302`) | RAG не обёрнут в `<chat_context>`; anchor-сбор (`:3408-3409`) считает RAG «trusted»; нет теста «RAG не в `<evidence>` и не даёт вердикт» | U2 | **REVIEW** |
| FCT-114 | MAN-FCT-31 | V | Нет списков фамилий/слов (grep пуст); `claim_relevance` требует anchor, не только overlap (`search_aggregator.py:736-788`); attribution — regex-парсер речи (`factcheck_attribution.py:86`), не список фамилий | Семантическая часть («понимание смысла») детерминированно не доказуема; нужен live-кейс | U2 + live | **READY_FOR_LIVE** |
| FCT-193 | MAN-FCT-40 | V+P+O | Ложный mixed гасится (`temporal_factcheck.py:684-743`; `service.py:2772-2799`); технические классы (`planner.py:2486-2511`); off-topic recall-гейт (`planner.py:2932-2942`); egress `strip_service_tokens` (`renderer.py:307-309`) | Нет единого acceptance-прогона: false mixed, technical под маской «не найдено», убедительная ложь с off-topic, «технический мусор», характер | U2+U3 + live | **READY_FOR_LIVE** |

Итог по 15 required-строкам: **8 REVIEW** (023, 305, 501, 601, 602, 603, 702, 315),
**7 READY_FOR_LIVE** (503, 504, 604, 1001, 1002, 114, 193). 9 duplicate-строк своего
acceptance не имеют и следуют за owner-строками; в дельту не включаются.

---

## 2. Контракт вердикта (замораживается здесь)

### 2.1 Оси, которые нельзя смешивать

1. **`factual_verdict`** — публичный enum: `supported | refuted | mixed | insufficient_evidence`
   (`temporal_factcheck.py:69`). Никаких новых значений.
2. **`temporal_status`** — `current | outdated | old_but_valid | misleading_reuse | unknown`
   (`:70-71`). Отдельная ось, не вердикт истинности.
3. **`execution_status`** — **новое обязательное структурное поле**:
   `complete | partial | technical_unverified | unknown`.
   * `complete` — все claim-части получили содержательный исход (supported/refuted/
     insufficient по evidence), технических обрывов нет;
   * `partial` — часть частей проверена, часть нет (лимит/дедлайн/провайдер/отмена/усечение
     выдачи), подтверждённые части сохранены;
   * `technical_unverified` — содержательной проверки нет из-за технической причины
     (поиск/LLM/парсинг/отмена), даже если модель написала текст;
   * `unknown` — только совместимость со старыми конструкторами; production-пути обязаны
     выставлять конкретное значение (тест).
   Рядом — **`execution_cause`** (одно из существующих `status_detail`:
   `provider_error | provider_timeout | rate_limit | deadline_exceeded | resource_limit |
   source_unreadable | source_extract_failed | cancelled | claim_unidentified | ""`).
   `reason_code` остаётся существующим кодом реестра (`mca_events.REASON_CODES`); новые
   reason-коды не вводятся. `execution_cause` — это не reason-код, а структурная причина
   исполнения, которую нельзя потерять при маппинге в enum.
4. **`coverage`** — по каждому claim: существующий `ClaimCoverage`
   (`claim`, `search_status`, `status_detail`, `outcome`, `reason_code`, `gap_note`,
   `citation_ids`, `evidence`). Остаётся отдельно от `execution_status`.
5. **`parts`** — по каждой части: `part_id`, `text`, `factual_verdict`, `evidence_refs`,
   `claim_id`, `status_detail`, `gap_note`, `validator_suppressed`, `unverified_media`.
6. **`evidence_refs`** — только ID текущего прогона (allowlist `ev-N`); `EvidenceMap` —
   единственный источник ссылок рендера.

`CheckedVerdict` расширяется аддитивно: `execution_status: str = "unknown"`,
`execution_cause: str = ""`, `proof_basis: str = "evidence"` (`evidence|logical`).
`TemporalVerdict` получает те же поля аддитивно (или они вычисляются в оркестраторе —
см. D3). Существующие поля/имена не меняются.

### 2.2 Правило «basis только из реально использованного evidence»

Замораживается в том виде, в котором уже реализовано, плюс один обязательный фикс:

* часть может ссылаться только на evidence своего claim:
  `parts[i].evidence_refs ⊆ coverage[claim_id].citation_ids`
  (`service.py:2726-2734`);
* верхний `evidence_refs ⊆ allowlist` текущего прогона
  (`temporal_factcheck.py:795-810`);
* `supported` части требует хотя бы одного evidence с ролью `supports`
  (`service.py:2738-2739`); `refuted` — `contradicts`; `mixed` — обе стороны;
* положительный верхний вердикт без прямого `supports` понижается до
  `insufficient_evidence`, кроме `proof_basis=logical` (`service.py:2781-2799`);
* validator понижает только через `verdict_from_payload`; `validator_suppressed` не
  поднимается агрегатором (`temporal_factcheck.py:856-941`);
* **фикс:** `CLAIM_OUTCOME_PARTIAL → "mixed"` (`planner.py:117`) создаёт ложный mixed:
  `_finalize_claim` ставит `PARTIAL` при `supports|qualifies` **без** `contradicts`
  (`planner.py:2545-2552`), а `_aggregate_factual_verdict` считает любую `mixed`-часть
  обеими сторонами (`temporal_factcheck.py:715-717`). Один односторонний partial →
  `both_sides=True` → верхний `mixed`. Правило: `PARTIAL` маппится в
  `insufficient_evidence` (частичный случай честно остаётся insufficient, как и требует
  FC-04.5), `CONFLICTING` — в `mixed` (там действительно обе стороны). Либо
  `_aggregate_factual_verdict` должен учитывать роли части, а не только её enum; первый
  вариант детерминированнее и не создаёт второй системы вердиктов.

### 2.3 `assertion_kind=unknown` и четыре типа

До решения D1 в фактчеке нет `assertion_kind`. Контракт S4:

* пока поле не введено, `assertion_kind` считается `unknown`; **положительный**
  вердикт при `unknown` разрешён только при `proof_basis=logical` или при прямом
  `supports` с claim-привязкой (текущее правило). `unknown` сам по себе не является
  «нет данных» и не даёт автоматический insufficient.
* если D1 решается «ввести factcheck-ось», значения ровно четыре:
  `public_statement_attribution | decision_status | normative_state_on_date |
  image_content` (+`unknown`), заполняются детерминированно в `build_claim_units`
  (S1 §6.2) и попадают в `parts`/payload Analyst'а. Это **не** `provenance.ASSERTION_KINDS`
  и не второй фактчек: поле живёт в `ClaimUnit`, не в `graph_facts`.
* «предложение ≠ принято»: `decision_status` и `normative_state_on_date` не могут дать
  `supported`, если evidence относится только к предложению; `proposed`/`adopted` —
  разные статусы, evidence обязано называть статус. При `unknown` — insufficient.
* `image_content`: OCR/описание — материал, не доказательство авторства; evidence по
  изображению не подтверждает, кто его опубликовал (`ClaimMediaMaterial.element_segments`).

### 2.4 `snippet_only` и отсутствие открытого документа

* `snippet_only=True` → `opened=False`, `strength != "direct"`
  (`planner.py:2601-2636`); такая запись может быть `qualifies/background`, но **не
  `supports`** и не может быть единственным основанием положительного вердикта.
* Нет открытого документа, но есть verifiable URL → evidence остаётся snippet-only с
  честной границей; `supported` возможен только если claim по смыслу — «источник
  сообщает X» (атрибуция), а не «X истинно»; иначе `insufficient_evidence`.
* Нет evidence вообще → `insufficient_evidence` при `execution_status=complete`
  (содержательная недостаточность) либо `technical_unverified`, если причина техническая.
  Отсутствие evidence никогда не даёт `refuted`.

### 2.5 Запреты

Никаких новых LLM-стадий, второго фактчека, отдельного агента-редактора, параллельного
`SearchAggregator`, новых сабагентов, новых гейтов/флагов. Validator остаётся единственным
вторым проходом и работает через `apply_validator`/`verdict_from_payload`. Все изменения —
аддитивные поля и детерминированные правила.

---

## 3. Контракт публикации

Пользователь видит только то, что проходит `FactcheckPresentation` + существующий
`render_factcheck`/`deliver_factcheck` (`renderer.py:530-651`); новых эндпоинтов и
поверхностей нет.

1. **Заголовок** — по `execution_status`, затем по `factual_verdict`:
   * `technical_unverified` → «Проверка не завершена: …» по `execution_cause`
     (`provider_error`/`rate_limit`/`deadline`/`resource_limit`/`source_*`/`cancelled`);
   * `partial` → содержательный заголовок + короткая оговорка «проверено частично»;
   * `complete` + `insufficient_evidence` → «Недостаточно данных для проверки» (содержательно),
     не технический заголовок;
   * `supported/refuted/mixed` → существующие заголовки (`renderer.py:62-67`).
2. **Тело** — Writer, как есть; `parts` не переписываются; подтверждённые части не стираются
   общим «недостаточно данных» (`service.py:2654-2764`). Техническое ограничение — один раз,
   без дубля «заголовок + концовка» (`renderer.py:296-306`).
3. **Ссылки** — только `EvidenceMap` текущего прогона и только процитированные URL, если
   `evidence_refs` непуст (`renderer.py:274-290`). Ссылки чата/RAG не выводятся как источники.
4. **Честная оговорка** — человеческие слова, без внутренних ID/`status_detail`/`reason_code`/
   имён провайдеров/`ev-N`: «поиск прерван лимитом», «сервис поиска не ответил»,
   «часть источников не открыта», «проверена только часть». `strip_service_tokens` +
   egress-guard сохраняются (`renderer.py:307-309`).
5. **`snippet_only`** — не выводится как ID; если все источники snippet-only и вердикт
   положительный невозможен, публикуется содержательный insufficient с оговоркой
   «полный текст источника не открыт» (только если это существенно).
6. **`unverified_media` (FCT-702)** — оговорка только про затронутую часть; если тезис
   проверен по тексту, ответ не обнуляется и оговорка не становится главным содержанием.
7. **Научные источники (FCT-023)** — подпись типа публикации по-русски: «научная статья»,
   «препринт», «пресс-релиз», «пересказ», «авторская интерпретация»; различие влияет на
   доказательность (см. 2.3/2.4), а не только на подпись.

---

## 4. Минимальный порядок реализации (1–3 юнита)

Файлы юнитов не пересекаются; U1 и U2 можно вести параллельно, U3 — после U2 (и после
U1 в части подписей источников).

### U1 — Evidence & dates (FCT-023, FCT-501, FCT-702 evidence-side)

* Файлы: `services/factcheck_planner.py` (аддитивные поля `ClaimUnit`/`ClaimEvidence`:
  `valid_from/valid_to`, `retrieved_at`, `original_posted_at`, `timezone`,
  `timestamp_source`, `timestamp_confidence`, `publication_kind`,
  `publication_kind_basis`, `unverified_media`), `services/search_aggregator.py`
  (детерминированный `classify_publication_kind`; `classify_source_kind` не ломается),
  `services/temporal_factcheck.py` (evidence-строки несут те же поля; `enrich_evidence_dates`
  не подставляет now()).
* Тесты: новый `tests/test_fc_trust_s4_evidence.py` (фикстуры, без сети):
  arXiv/medRxiv → `preprint`; EurekAlert/университетский newsroom → `press_release`;
  DOI/PubMed/Nature → `journal_article`; обычный пересказ → `secondary_report`;
  маркер «мнение автора» → `interpretation` (или `assertion_type=opinion`, без второго
  классификатора). Даты: `published_at` из страницы; `retrieved_at` — отдельно;
  `claim_valid_from/to` — из периода; неизвестное — `None`/`"unknown"`, никогда не
  now()/текущий год. Media: OCR упал, caption-тезис проверен → `unverified_media=True`
  только у затронутой части, текстовая часть не обнулена.
* Негативный контроль: мутация «заполнить неизвестную дату now()» → RED;
  «press_release → direct support» → RED.

### U2 — Verdict conformance (FCT-601, FCT-603, FCT-602, FCT-305, FCT-504, FCT-604,
FCT-315, FCT-114, FCT-193, FCT-1001/1002 — тесты)

* Файлы: `services/factcheck_orchestrator.py` (`CheckedVerdict.execution_status/
  execution_cause/proof_basis`; единая функция сборки `CheckedVerdict` для обеих веток;
  derivation `execution_status` из `RetrievalOutcome`/`TemporalVerdict`/parts;
  `_emit_claim_coverage` — добавить статусы в существующее событие),
  `services/factcheck_service.py` (`CLAIM_OUTCOME_PARTIAL` → insufficient при
  одностороннем partial; RAG в `<chat_context>` вместо сырого префикса; media-флаг в
  `parts`; техническая причина в payload Writer'а как человеческая оговорка, без ID),
  `handlers/factcheck.py` только если outcome/cooldown требует нового значения (сейчас
  refund уже есть, `:556-632`).
* Тесты: новый `tests/test_fc_trust_verdict.py`:
  * partial one-sided → `insufficient_evidence`, не `mixed`; conflicting → `mixed`;
  * `execution_status`: provider down + нет частей → `technical_unverified`;
    часть проверена, часть нет → `partial`; все части содержательные → `complete`;
  * positive without direct support → insufficient (существующее), с direct support →
    positive (FCT-604);
  * `execution_cause=resource_limit` не превращается в `deadline_exceeded`/«не найдено»;
  * RAG в payload Analyst'а только внутри `<chat_context>`; `<evidence>` не содержит RAG;
  * параллельные прогоны двух чатов не делят evidence/claims/roles (FCT-1002);
  * cooldown refund на раннем/техническом отказе (FCT-1001);
  * FCT-504: один и тот же fake-payload через envelope с датой и без даты даёт одинаковую
    evidence-логику (различаются только `temporal_status`/`evaluated_period`).
* Негативный контроль: мутация «PARTIAL→mixed» → RED; «technical→insufficient без
  execution_status» → RED; «RAG в `<evidence>`» → RED.

### U3 — Publication (FCT-602/603/702 render-side, FCT-023 labels, FCT-193 character)

* Файлы: `services/factcheck_renderer.py` (заголовок/уведомление по `execution_status`/
  `execution_cause`; `resource_limit`/`rate_limit` — отдельные человеческие подписи;
  подписи `publication_kind`; оговорка `unverified_media`; без ID/служебных полей),
  `services/factcheck_prompts.py` (только существующие блоки: правило «technical ≠ not
  found», «chat context — не доказательство», «proposal ≠ adopted»; без новой стадии).
* Тесты: новый `tests/test_fc_trust_render.py`: HTML/plain-голдены; технический заголовок
  не равен «Недостаточно данных»; `partial` сохраняет подтверждённые части; нет `ev-N`/
  `reason_code`/`status_detail`/URL вне cited; source labels; оговорка media только про
  затронутую часть.
* Негативный контроль: мутация «technical → %VERDICT_HEADLINE[insufficient]» → RED;
  «показать нецитированный URL» → RED.

Порядок: **U1 ∥ U2 → U3**. U3 не начинает рендер-изменения, пока U2 не зафиксировал поля
`execution_status`/`execution_cause` (иначе два писателя в одном контракте).

---

## 5. Что можно начинать сразу, что требует решения

**Сразу (дизайн достаточен):**

* U2: `execution_status`/`execution_cause`/`proof_basis`, PARTIAL→insufficient, RAG в
  `<chat_context>`, тесты FCT-601/603/602/305/504/604/315/114/1001/1002/193.
* U1 в части дат (FCT-501) и media-флага (FCT-702) — аддитивные поля, политика не меняется.
* U3 после U2 — технические заголовки/оговорки.

**Требует решения (D):**

* **D1.** `assertion_kind`: (a) ввести factcheck-ось в `ClaimUnit` (S1 §6.2) или
  (b) не вводить и оставить `unknown` с текущими правилами. Рекомендация: (a), потому что
  без неё FCT-113/112 остаются REVIEW, а `provenance.ASSERTION_KINDS` не отвечает на
  вопрос владельца. Это additive-поле, не второй фактчек.
* **D2.** `publication_kind`: новые значения в `classify_source_kind` или отдельная ось
  `ClaimEvidence.publication_kind`? Рекомендация: отдельная ось (не ломает 4 существующих
  `source_kind` и их потребителей), значения из §4/U1.
* **D3.** Где живёт `execution_status`: `TemporalVerdict` (истина в сервисе) или
  `CheckedVerdict` (истина в оркестраторе)? Рекомендация: вычислять в оркестраторе из
  `RetrievalOutcome` + `TemporalVerdict` + coverage, `TemporalVerdict` не менять; тогда
  U2 не трогает `temporal_factcheck.py` (который уже в U1).
* **D4.** Write scope S4 в `slice-graph.json` не совпадает с фактическими швами (нет
  orchestrator/planner/renderer). Нужно решение Orchestrator: расширить scope S4 или
  разбить S4 на под-юниты. Без этого Builder формально не имеет права трогать
  orchestrator/renderer.
* **D5.** FCT-504: считать «temporal/non-temporal» = envelope с датой/без даты (тогда
  legacy вне приёмки) или требовать паритета envelope↔legacy (тогда нужен структурный
  парсинг legacy-findings — больше работы). Рекомендация: первое; legacy — миграционный
  fallback, не второй контур.
* **D6.** Активация: заводской `FACTCHECK_PIPELINE_V2_ENABLED=False`
  (`config/settings.py:2907-2908`), effective прода не записан. S4-приёмка должна
  выполняться в effective-конфигурации прода и в противоположном состоянии флага; иначе
  «проверено» относится к неисполняемому контуру.
* **D7.** `snippet_only` и `supported`: разрешать ли положительный вердикт по
  snippet-only для атрибуционных claim'ов («источник сообщает X»). Рекомендация: да, но
  только при `assertion_kind=public_statement_attribution` и явной формулировке
  «сообщается», не «доказано»; без D1 — нет.
* **D8.** «Backoff» в FCT-1001: сохраняется существующий LLM retry/backoff
  (`llm_client.py:1089-1092`); в поисковом каскаде retry/backoff нет и не было — есть
  переход к следующему провайдеру. Рекомендация: не добавлять поисковый retry (это
  стоимость/латентность), зафиксировать scope «LLM backoff + search cascade». Если
  владелец имел в виду именно поисковый backoff — отдельная дельта.

---

## 6. Семантические строки: как принимать без выдуманной метрики

Строки FCT-503, FCT-604, FCT-193 (частично), FCT-114 (семантическая часть) и FCT-023
(«авторская интерпретация») требуют модельной оценки. Детерминированной метрики для них
нет и вводить её нельзя.

* **FCT-503** — live-наблюдение на обезличенном replay кейса Миронова: ожидаемые
  наблюдаемые факты: дата публикации ≠ период календаря ≠ текущий статус; «предложение» не
  выдано за «принято»; документ о 2027 не выдан за состоявшееся событие. Фиксируется
  verdict/parts/links и вывод «семантика соблюдена/нарушена», без score.
* **FCT-604** — live-прогон одной реальной истинной новости с достаточными
  первоисточниками: наблюдается хотя бы один `supported` (или `mixed` с подтверждённой
  частью) и отсутствие тотального insufficient. Один кейс — не статистика.
* **FCT-193** — live-replay инцидента + off-topic decoy + техническая деградация:
  проверяется отсутствие ложного mixed, технический статус вместо «не найдено»,
  отсутствие «убедительной лжи» с off-topic источником, отсутствие служебного мусора,
  сохранение голоса. Оценка — reviewer-наблюдение, не LLM-judge.
* **FCT-114** — детерминированная часть: нет списков фамилий; `claim_relevance` без
  anchor не даёт `supports` (существующие тесты). Семантическая часть — live-кейс
  «фамилия совпала, смысл нет» → не `supported`.
* **FCT-023** — детерминированная часть: классификатор типов. «Авторская интерпретация»
  — через существующий `assertion_type=opinion`/маркер, live-проверка одного кейса.

Никаких процентов, рейтингов, LLM-as-a-judge и обязательных периодов наблюдения.

---

## 7. Риски

1. **Ложный mixed (P0).** `PARTIAL→mixed` + агрегатор, считающий mixed обеими сторонами,
   даёт ложный mixed на одностороннем partial. Это ровно то, что запрещает FCT-193;
   исправляется в U2 до любых публикационных изменений.
2. **Потеря технической причины.** `rate_limit→provider_unavailable`,
   `resource_limit→deadline_exceeded` схлопывают причину; без `execution_cause` renderer
   скажет «истёк лимит времени» вместо «исчерпан лимит поиска». FCT-603/305.
3. **RAG как источник.** Legacy-путь кладёт RAG сырым префиксом в user-content; модель
   может принять данные чата за внешнее доказательство. FCT-315.
4. **Два писателя в контракте.** U2 и U3 не должны одновременно менять форму
   `execution_status`; порядок U2→U3 обязателен. U1 и U2 не пересекаются по файлам.
5. **Scope drift.** Фактические швы S4 шире графа; без D4 Builder либо нарушит scope,
   либо не сможет реализовать FCT-601/603/305.
6. **Активация.** Factory `pipeline_v2=False`; без записи effective-состояния S4-приёмка
   может пройти на неисполняемом контуре.
7. **Новый «второй» классификатор.** `publication_kind` должен остаться детерминированной
   осью в существующем классификаторе, не новым LLM/агентом.

---

## 8. Дельта по строкам карты (без VERIFIED)

Артефакт-основание для всех строк:
`plans/features/fc-trust-01/evidence/fct-s4-design-2026-11-28/s4-design.md`.

| req_id | source_id | было | предлагается | evidence.ref |
|---|---|---|---|---|
| FCT-023 | L00045 | PENDING | **REVIEW** | s4-design §1, §4/U1 |
| FCT-305 | L00134 | PENDING | **REVIEW** | s4-design §1, §2.1, §4/U2 |
| FCT-501 | L00148 | PENDING | **REVIEW** | s4-design §1, §4/U1 |
| FCT-503 | L00150 | PENDING | **READY_FOR_LIVE** | s4-design §1, §6 |
| FCT-504 | L00151 | PENDING | **READY_FOR_LIVE** (scope D5) | s4-design §1, §4/U2, §5/D5 |
| FCT-601 | L00155 | PENDING | **REVIEW** | s4-design §1, §2.1, §4/U2 |
| FCT-602 | L00159 | PENDING | **REVIEW** | s4-design §1, §3, §4/U3 |
| FCT-603 | L00160 | PENDING | **REVIEW** | s4-design §1, §2.1, §3 |
| FCT-604 | L00161 | PENDING | **READY_FOR_LIVE** | s4-design §1, §6 |
| FCT-702 | L00167 | PENDING | **REVIEW** | s4-design §1, §3.6, §4/U1 |
| FCT-1001 | L00191 | PENDING | **READY_FOR_LIVE** | s4-design §1, §4/U2 |
| FCT-1002 | L00194 | PENDING | **READY_FOR_LIVE** | s4-design §1, §4/U2 |
| FCT-315 | MAN-FCT-22 | PENDING | **REVIEW** | s4-design §1, §2.1, §4/U2 |
| FCT-114 | MAN-FCT-31 | PENDING | **READY_FOR_LIVE** | s4-design §1, §6 |
| FCT-193 | MAN-FCT-40 | PENDING | **READY_FOR_LIVE** | s4-design §1, §6 |

Duplicate-строки (`L00075`, `L00156`, `L00157`, `L00158`, `L00165`, `L00192`, `L00193`,
`L00195`, `MAN-FCT-20`) своего acceptance не имеют; статус следует за owner-строкой, в
дельту не включаются. `MAN-FCT-20` следует за FCT-603.

---

## 9. Машиночитаемый блок

```json
{
  "slice": "FCT-S4-EVIDENCE-VERDICT",
  "artifact": "plans/features/fc-trust-01/evidence/fct-s4-design-2026-11-28/s4-design.md",
  "base_commit": "4cdd72e17",
  "product_tip": "ed935443e",
  "product_version": "2.58.263",
  "verified_blobs": {
    "handlers/factcheck.py": "fbe1c7f3f6",
    "services/factcheck_orchestrator.py": "d1a4567f02",
    "services/factcheck_planner.py": "2ba5df49e4",
    "services/factcheck_service.py": "3e05646016",
    "services/factcheck_renderer.py": "ffb8eefb2f",
    "services/factcheck_prompts.py": "64bb06c05f",
    "services/search_aggregator.py": "9a708f2c4d",
    "services/temporal_factcheck.py": "4c94fa03ee"
  },
  "premise_correction": "2.58.263 does not ship factcheck assertion_kind or new ClaimUnit fields; assertion_kind exists only in provenance/claim_envelope (memory taxonomy)",
  "groups": {
    "evidence": ["FCT-023", "FCT-501", "FCT-702", "FCT-315"],
    "verdict": ["FCT-601", "FCT-603", "FCT-602", "FCT-305", "FCT-504", "FCT-604", "FCT-114", "FCT-193", "FCT-503", "FCT-1001"],
    "publication": ["FCT-602", "FCT-603", "FCT-702", "FCT-023", "FCT-305", "FCT-193"],
    "observability": ["FCT-601", "FCT-305", "FCT-1001", "FCT-1002", "FCT-193"]
  },
  "verdict_contract": {
    "factual_verdicts": ["supported", "refuted", "mixed", "insufficient_evidence"],
    "temporal_statuses": ["current", "outdated", "old_but_valid", "misleading_reuse", "unknown"],
    "execution_status": ["complete", "partial", "technical_unverified", "unknown"],
    "execution_cause": ["provider_error", "provider_timeout", "rate_limit", "deadline_exceeded", "resource_limit", "source_unreadable", "source_extract_failed", "cancelled", "claim_unidentified", ""],
    "proof_basis": ["evidence", "logical"],
    "basis_rule": "part evidence_refs subset of claim citation_ids; top refs subset of current-run allowlist; supported part requires supports role; positive top requires direct supports or proof_basis=logical",
    "partial_mapping_fix": "CLAIM_OUTCOME_PARTIAL -> insufficient_evidence (not mixed); CONFLICTING -> mixed",
    "assertion_kind_unknown": "positive only with direct claim-bound supports or proof_basis=logical; unknown is not insufficient by itself",
    "snippet_only": "never supports/direct; may qualify/background; no positive verdict on snippet-only alone except attribution claims (D7)",
    "no_new_llm_stages": true,
    "no_second_factcheck": true
  },
  "publication_contract": {
    "surface": "existing FactcheckPresentation + render_factcheck/deliver_factcheck",
    "technical_headline_by": "execution_status + execution_cause",
    "partial_notice": "short, confirmed parts preserved",
    "links": "only current-run cited EvidenceMap URLs",
    "no_internal_ids": true,
    "source_labels": ["journal_article", "preprint", "press_release", "secondary_report", "interpretation"]
  },
  "units": [
    {"id": "U1", "name": "evidence-and-dates", "files": ["services/factcheck_planner.py", "services/search_aggregator.py", "services/temporal_factcheck.py"], "tests": "tests/test_fc_trust_s4_evidence.py", "rows": ["FCT-023", "FCT-501", "FCT-702"]},
    {"id": "U2", "name": "verdict-conformance", "files": ["services/factcheck_orchestrator.py", "services/factcheck_service.py", "handlers/factcheck.py"], "tests": "tests/test_fc_trust_verdict.py", "rows": ["FCT-601", "FCT-603", "FCT-602", "FCT-305", "FCT-504", "FCT-604", "FCT-315", "FCT-114", "FCT-193", "FCT-1001", "FCT-1002"]},
    {"id": "U3", "name": "publication", "files": ["services/factcheck_renderer.py", "services/factcheck_prompts.py"], "tests": "tests/test_fc_trust_render.py", "rows": ["FCT-602", "FCT-603", "FCT-702", "FCT-023", "FCT-193"]}
  ],
  "order": "U1 parallel U2, then U3",
  "decisions": [
    "D1 assertion_kind: introduce factcheck axis in ClaimUnit or keep unknown",
    "D2 publication_kind: separate evidence axis vs extend source_kind",
    "D3 execution_status: orchestrator vs TemporalVerdict",
    "D4 slice-graph write scope mismatch",
    "D5 FCT-504 scope: envelope date/non-date vs envelope/legacy",
    "D6 activation: factory pipeline_v2 false; record effective production state",
    "D7 snippet_only attribution: allow supported for attributed claims or not",
    "D8 backoff scope: LLM retry/backoff vs search-provider retry"
  ],
  "rows": [
    {"req_id": "FCT-023", "status": "REVIEW", "unit": "U1+U3"},
    {"req_id": "FCT-305", "status": "REVIEW", "unit": "U2+U3"},
    {"req_id": "FCT-501", "status": "REVIEW", "unit": "U1"},
    {"req_id": "FCT-503", "status": "READY_FOR_LIVE", "unit": "U2+live"},
    {"req_id": "FCT-504", "status": "READY_FOR_LIVE", "unit": "U2", "scope_decision": "D5"},
    {"req_id": "FCT-601", "status": "REVIEW", "unit": "U2"},
    {"req_id": "FCT-602", "status": "REVIEW", "unit": "U2+U3"},
    {"req_id": "FCT-603", "status": "REVIEW", "unit": "U2+U3"},
    {"req_id": "FCT-604", "status": "READY_FOR_LIVE", "unit": "U2+live"},
    {"req_id": "FCT-702", "status": "REVIEW", "unit": "U1+U3"},
    {"req_id": "FCT-1001", "status": "READY_FOR_LIVE", "unit": "U2"},
    {"req_id": "FCT-1002", "status": "READY_FOR_LIVE", "unit": "U2"},
    {"req_id": "FCT-315", "status": "REVIEW", "unit": "U2"},
    {"req_id": "FCT-114", "status": "READY_FOR_LIVE", "unit": "U2+live"},
    {"req_id": "FCT-193", "status": "READY_FOR_LIVE", "unit": "U2+U3+live"}
  ],
  "owner_qa": "none; agents own deterministic + live checks"
}
```

---

## 10. Точные ссылки (blob `ed935443e`)

* `handlers/factcheck.py`: 556-632 (cooldown/refund), 1397-1404 (temporal shell).
* `services/factcheck_orchestrator.py`: 148-209 (EvidenceRef/EvidenceMap/CheckedVerdict),
  213-220 (Presentation), 478 (resolve_check_subject), 572 (build_presentation), 1259
  (run_factcheck), 2015 (envelope branch), 2068 (legacy branch), 2116-2154 (retrieval
  metrics), 2184-2213 (claim telemetry), 2215 (_emit_claim_coverage).
* `services/factcheck_planner.py`: 101-140 (outcomes/mapping/reasons), 276-351
  (Candidate/ClaimUnit), 374-499 (ClaimEvidence/ClaimCoverage), 1084-1101 (_claim_type),
  1104-1167 (build_claim_units), 1565 (evidence_refs_from_search), 2089 (RetrievalOutcome),
  2407-2425 (assertion_type), 2486-2511 (_technical_detail), 2515-2648 (_finalize_claim),
  2687 (run_retrieval), 2890-2947 (recall gate), 2932-2942 (off-topic), 3025-3157
  (open/fetch/EvidenceMap), 3192-3196 (search_text projection).
* `services/factcheck_service.py`: 278-317 (EvidenceDelivery), 492-546 (_evidence_delivery/
  refs_only), 549-571 (boundary note), 643-710 (ClaimMediaMaterial), 985-1093
  (ClaimPublication), 1094+ (notice parts), 2634-2650 (claim payload rows), 2654-2807
  (merge_claim_coverage), 3200-3370 (FactCheckService/check_claim/_check_claim_pipeline),
  3291-3302 (RAG prefix), 3372-3610 (two-call), 3611-3682 (_finalize/build_user_content),
  3683-4200 (check_claim_envelope), 4201-4284 (analyst user payload), 4286-4348 (validator
  payload), 4378-4647 (temporal verbalizer; `verbalize_validated` at 4562).
* `services/temporal_factcheck.py`: 64-71 (source/verdict enums), 149-227 (envelope),
  229-272 (ClaimPart/TemporalRunResult/TemporalVerdict), 684-743
  (_aggregate_factual_verdict), 765-848 (verdict_from_payload), 856-941
  (validator/reconcile), 944-955 (default period), 964 (decompose_claim), 1352-1411
  (enrich_evidence_dates), 1414-1486 (evidence rows), 675-679 (verdict cache removed).
* `services/search_aggregator.py`: 549 (ClaimRelevance), 736-788 (claim_relevance anchor),
  794-824 (classify_source_kind), 828+ (SearchAggregator), 855-1009 (cascade/fallback),
  1011+ (search_relevant).
* `services/factcheck_renderer.py`: 62-129 (verdict/technical/source labels), 236-254
  (headline_code), 257-310 (_content), 332-364 (technical from parts), 530-651
  (render/deliver).
* `services/factcheck_prompts.py`: analyst/verbalizer blocks (без новых стадий).
* `services/provenance.py`: 67-70 (ASSERTION_KINDS — память, не фактчек);
  `services/claim_envelope.py:147`; `services/database.py:456`.
* `services/llm_client.py`: 1089-1092 (backoff LLM).
* `services/evidence_policy.py`, `services/relation_evidence.py` — существуют, к вердикту
  фактчека не относятся; в S4 не переписываются.
* Тесты-ориентиры: `tests/test_fc_trust_retrieval.py` (S3, 201 passed в 2.58.263),
  `tests/test_fc_backend_corrective.py:638` (proof_basis logical),
  `tests/test_factcheck_orchestrator_cfg06.py` (схемы/дефолты).
