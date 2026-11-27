# FCT-S1-CONTRACT — независимая фиксация контракта (Architect, 28.11.2026)

Роль: Architect, read-only по продукту. Изменён только этот каталог evidence.
Карта `requirements-map.json`, `progress_scope.json`, `workflow_state.md` и продуктовый код
не редактировались; дельта по строкам карты возвращена Orchestrator'у отдельно.

Собственный sha256 артефакта — в файле `contract-freeze.md.sha256` рядом (хеш этого файла
после записи; встраивать самохеш в тело нельзя без изменения байтов).

---

## 0. База проверки и обязательная поправка

| Что | Факт |
|---|---|
| Планировочный checkout | `master`, HEAD `1d6a16eab` (на момент проверки; рабочая линия документации) |
| Прод | `c0db22aa9`, `APP_VERSION = "2.58.262"` (`config/settings.py` в этом blob) |
| Рабочее дерево | `config/settings.py` на `master` = `2.58.111`; **все** файлы фактчека в рабочем дереве отличаются от прода |
| Метаданные карты | `requirements-map.json` до сих пор несёт `candidate_commit`/`deployed_commit` = `1defb4e05` (2.58.259), тогда как фактический прод — `c0db22aa9` (2.58.262). Это drift метаданных; правит Orchestrator, не Architect |

Проверка blob'ов `master` vs `c0db22aa9` для файлов среза:

| Файл | master (рабочее дерево) | прод `c0db22aa9` |
|---|---|---|
| `handlers/factcheck.py` | `4d757dc150…` | `fbe1c7f3f6…` |
| `services/factcheck_orchestrator.py` | `f4525d6ec8…` | `d1a4567f02…` |
| `services/factcheck_planner.py` | `96a6aebed5…` | `3099bd9c30…` |
| `services/factcheck_service.py` | `aa879ccbc1…` | `7058327d91…` |
| `services/search_aggregator.py` | `2cf3a98da7…` | `9a708f2c4d…` |
| `services/factcheck_prompts.py` | `6f610e229a…` | `64bb06c05f…` |
| `services/factcheck_suitability.py` | `261dad320a…` | `b4d54b9ac7…` |
| `services/factcheck_renderer.py` | `a26fc81299…` | `ffb8eefb2f…` |
| `services/factcheck_attribution.py` | — | `bbcedf1b1d…` |
| `services/temporal_factcheck.py` | — | `4c94fa03ee…` |
| `services/safe_fetch.py` | — | `7e7cf0a505…` |
| `services/system2_handoff.py` | — | `39df895a30…` |

`services/factcheck_planner.py` (`3099bd9c…`) и `services/search_aggregator.py` (`9a708f2c…`)
совпадают с уже принятым S3-кандидатом `2c811d98` (см. `fct-s3-implementation-2026-11-27/index.md`),
то есть прод 2.58.262 содержит S3-контракт. **Все file:line ниже — по blob'у `c0db22aa9`**,
не по `master` и не по `plans/current_task.md`. Строки master-линии как якоря использовать нельзя.

Пустые строки среза: единственная строка `FCT-S1-CONTRACT` с пустым `req_id` и пустым
`acceptance` — `MAN-FCT-02` (`duplicate_of: FCT-213`); оценивать нечего, статус остаётся как есть.
Строки `L00070`, `L00099` — заголовки разделов (`disposition: context`, slice пустой).

---

## 1. Effective-контракт активации (обязателен для приёмки)

| Параметр | Фактическое значение (blob `c0db22aa9`) |
|---|---|
| заводской `FACTCHECK_PIPELINE_V2_ENABLED` | **False** (`config/settings.py:2907-2908`) |
| заводской `FACTCHECK_SUITABILITY_GATE_ENABLED` | False (`config/settings.py:2900-2901`) |
| заводской `FACTCHECK_WIDE_CONTEXT_ENABLED` | True (`config/settings.py:2879-2880`) |
| приоритет hot-флага | `flags.factcheck_pipeline_v2` → env `FACTCHECK_PIPELINE_V2_ENABLED` → заводское False (`factcheck_orchestrator.py:634`) |
| effective-значение на проде | **не опрашивалось** в этой read-only работе; фиксирует S0/релиз (PG/hot) |

Следствие, которое нельзя скрывать: при заводском/эффективном OFF `factcheck_handler` идёт
не в `run_factcheck`, а в совместимый прямой `_factcheck_temporal`
(`handlers/factcheck.py:1397-1404`). Этот путь использует тот же `FactCheckService` и тот же
Writer, но **не использует Planner/SearchAggregator/SafeFetcher и не строит ClaimUnit/
ClaimCoverage**. Поэтому:

* контракт §2-§5 настоящего артефакта — это контракт **нормативного v2-контура**;
* приёмка строк должна быть выполнена в двух конфигурациях: (a) записанная S0/релизом
  effective-конфигурация прода; (b) противоположное состояние `flags.factcheck_pipeline_v2`
  (паритет цель/происхождение/вердикт-границы);
* если effective-конфигурация прода окажется OFF, строки нельзя закрывать как «проведено на
  проде» без явной фиксации этого факта и решения Orchestrator: включить готовый контур
  штатным релизом (стоячее правило PET_PROJECT) либо ограничить приёмку контуром-оболочкой.
  Это конфигурационный разрыв, а не «второй FactCheck».

---

## 2. Фактический порядок вызовов (проверено по коду)

Нормативный маршрут (`pipeline_v2` ON):

```
handlers/factcheck.py:1171 factcheck_handler
  → :1391 _factcheck_pipeline_v2
     → :119 FactcheckRequest; :130 orchestrator.run_factcheck
services/factcheck_orchestrator.py:1259 run_factcheck
  → :1300 _run_inner (:1348)
     → :1364-1377 factcheck_service.resolve_claim_publication (:1260)   [target/publication/media]
     → :1410 resolve_check_subject (:478)                               [существующая LLM/data-стадия предмета]
     → :1425 factcheck_suitability.evaluate_with_expansion (:1232)      [допуск/claim_items]
     → :1507-1528 temporal_factcheck.build_envelope                     [provenance/даты]
     → :1744-1788 factcheck_attribution (detect/resolve/thesis)         [атрибуция «X сказал Y»]
     → :1809 factcheck_planner.build_retrieval_plan (:744)              [ClaimUnit + запросы]
     → :1858 factcheck_planner.run_retrieval (:2686)
           → :2760-2812 aggregator.search_relevant/search (services/search_aggregator.py:828 SearchAggregator)
           → :3079 fetch_primary_evidence (:1678)
                 → :1711-1712 services/safe_fetch.SafeFetcher.fetch_text
           → :3139-3157 EvidenceMap; :3173 ClaimCoverage; :3175-3195 typed candidates section
     → :1873 _run_envelope_branch (:2015)   [или :1881 _run_legacy_branch (:2068)]
           → :2031/:2035 service.check_claim_envelope (factcheck_service.py:3564)
                 → :3604 temporal_factcheck.decompose_claim
                 → :3684-3703 _evidence_delivery(refs_only=True) (service :492)
                 → Analyst (factcheck_prompts FACTCHECK_ANALYST_SYSTEM_PROMPT; verdict JSON)
                 → Writer/verbalizer: verbalize_validated (service :4443 / :3386)
                 → :4322 payload["parts"]; :4342 payload["claims"]
     → :1931 build_presentation → :1951 factcheck_renderer.render_factcheck (:530)
     → :1952 deliver_factcheck (:623) → существующий send_chunked_reply
     → :1984 _emit_claim_coverage
```

Один Analyst-вердикт на прогон: исполняется ровно одна ветка `_run_envelope_branch` **или**
`_run_legacy_branch` (взаимоисключающие `if/else`, `factcheck_orchestrator.py:1867-1885`).
Renderer/доставка — один раз на прогон (`:1945-1954`), повторная доставка того же Telegram
update блокируется `already_delivered`.

Совместимая оболочка при `pipeline_v2=False`: `_factcheck_temporal`
(`handlers/factcheck.py:135`) → тот же `FactCheckService.check_claim_envelope`, но без planner/
retrieval. Legacy-ветка (`handlers/factcheck.py:1405+`) исполняется только при выключенном
мастере `MCA_TEMPORAL_FACTCHECK_ENABLED` (`_temporal_on`, `:70-76`) и не является отдельным
путём приёмки.

Tool/UI-вход: `services/tool_router.py:5993 _fact_check` — отдельный адаптер к тому же
`FactCheckService.check_claim_envelope` (`:6092-6093`, `:6158-6171`), с тем же gate/attribution,
но без planner/retrieval и без renderer/Telegram (возвращает JSON агенту). Это **не второй
FactCheck и не второй SearchAggregator** (класс один — `search_aggregator.py:828`); это
существующий tool- ingress, который в S1 не меняется и не считается message-путём
(зафиксировано ещё контрактом 27.11.2026, §2/§9).

---

## 3. Фактическая инвентаризация контрактов данных

| Символ | Где | Фактические поля/смысл |
|---|---|---|
| `FactcheckRequest` | `factcheck_orchestrator.py:118` | chat_id, trigger/target tg id, target_text, user_hint, forward_source, kind, source_type, default_mode, requester_user_id, requester_name |
| `FactcheckPlan` | `:136` | route, context_mode, scope, temporal_hint, cache_slug, fallback_allowed, plan_version |
| `EvidenceRef` | `:148` | evidence_id, url, support, source_kind, published_at, **claims**, event_at |
| `EvidenceMap` | `:166` | refs, allowlist; `links()` только из refs |
| `CheckedVerdict` | `:180` | verdict_text, route, factual_verdict, temporal_status, evaluated_period, uncertainty, evidence, reason_code/as_of/gate_version (internal), fallback_used, cache_hit, already_delivered, **evidence_refs**, **parts**, **claims** |
| `FactcheckPresentation` | `:213` | text, links, reply_to_message_id, parse_mode, notice (egress-only) |
| `SearchQuery` | `factcheck_planner.py:264` | text, intent, max_symbols, claim_id, purpose |
| `Candidate` | `:276` | url/title/snippet/intent/claim_id/provider, published_at(+source/date_status), recall_role/anchors, snippet_only; нулевая доказательная власть |
| `ClaimUnit` | `:327` | claim_id, text, source_link, entities, metrics, units, timeframe, timezone, claim_type, foreign_terms, event_at, from_glued_request |
| `ClaimEvidence` | `:374` | claim_id, evidence_id, url, role, published_at, event_at, note, strength, title, opened, basis, assertion_type, snippet_only, full_text_available, evidence_version, material_role, role_basis, independence_group, independent, published_at_source, date_status |
| `ClaimCoverage` | `:453` | claim, search_status, status_detail, outcome, reason_code, gap_note, queries_count, candidates, opened, provider_status, evidence, citation_ids, budget_exhausted, queries |
| `RetrievalPlan` | `:503` | queries, needs_*, claim_text, claims, source_link, claim_anchors, subject_origin/fingerprint, chat_id |
| `RetrievalOutcome` | `:2088` | evidence_map, search_text(+portions/truncated), counters, claims, stop_reason, budget-поля |
| `ClaimRelevance` | `search_aggregator.py:549` | role, basis, strength, number_* |
| `ClaimItem` (suitability) | `factcheck_suitability.py:174` | text, claim_type, verifiable, source, author, anchor |
| `SuitabilityDecision` | `:187` | decision, claim_type, claim_items, scope, reason_code, confidence, target_ref, temporal_hint |
| `ClaimEnvelope` | `claim_envelope.py:93` | temporal envelope с attribution/verification/subject_resolution |
| `ClaimPart` | `temporal_factcheck.py:203` | part_id/text/period + **evidence_refs** |
| prompts | `factcheck_prompts.py` | модульные константы (`FACTCHECK_ANALYST_SYSTEM_PROMPT`, `FACTCHECK_VERBALIZER_SYSTEM_PROMPT`, …) + `resolve_prompt` |

Расхождения с формулировкой строки FCT-116:
1. `FactcheckPrompt` как тип/датакласс **не существует**; контракт промптов — строковые
   константы и `resolve_prompt`, второй схемы у них нет.
2. `ClaimUnit`/`ClaimCoverage` живут в `factcheck_planner.py`, а не в «фриз-блоке» оркестратора
   (`factcheck_orchestrator.py:70-221`). Это существующая слоистость, не вторая схема.
3. Кроме перечисленных, существуют три ортогональных представления тезиса:
   `ClaimItem` (допуск) → `ClaimUnit` (план/поиск) → `ClaimPart` (temporal-вердикт).
   Совместимое расширение обязано идти по этой цепочке, не создавая четвёртую.

---

## 4. Таблица строк: статус по фактическому коду

Легенда: PASS — контракт фактически выполнен в blob'е `c0db22aa9` (с оговорками в §5);
REVIEW — фактический разрыв, Builder должен реализовать минимальный вариант §6;
UNKNOWN — нельзя установить по коду/данным.

| req_id | Статус | Наблюдаемое доказательство (file:line) | Оговорка/разрыв |
|---|---|---|---|
| FCT-110 | PASS | один поток: `factcheck_orchestrator.py:1348-1995`; одна ветка вердикта `:1867-1885`; один renderer/delivery `:1951-1954` | «смысловая декомпозиция» фактически детерминированная (`factcheck_planner.py:1104 build_claim_units`); LLM-стадии — `resolve_check_subject` (`:478`) и Analyst. Нового агента/стадии нет — это и есть выбранный вариант (см. FCT-111). Если владелец требует именно LLM-декомпозицию, это была бы новая стадия → конфликт с FCT-213, поэтому детерминированный вариант — единственное совместимое прочтение |
| FCT-111 | PASS | решение зафиксировано здесь: планирование = детерминированный `build_retrieval_plan`/`run_retrieval` **до** Analyst внутри `run_factcheck` (`factcheck_orchestrator.py:1809,1858,1873`); второй LLM-стадии/параллельного контура нет | «upstream L1» = уже существующий `resolve_check_subject`, не новый этап |
| FCT-112 | REVIEW | `ClaimUnit` (`factcheck_planner.py:327-351`) содержит claim_id/text/source_link/entities/metrics/units/timeframe/timezone/claim_type/foreign_terms/event_at | Нет полей: субъект, действие/отношение, объект, отрицание, предполагаемый автор, anchor источника, provenance. `claim_anchors` — отдельный словарь в `RetrievalPlan` (`:518`), не часть ClaimUnit. Минимальный вариант — §6.1 |
| FCT-113 (×4) | REVIEW | есть только ортогональные таксономии: `claim_type` fact/number/change/cause/quote/forecast (`factcheck_planner.py:143-150,1084-1101`), `assertion_type` passage-уровня report_fact/attributed_quote/opinion/causal/statistic/legal_status/unknown (`:182-191,2407-2425`), `ClaimItem.claim_type` допуска (`factcheck_suitability.py:65-68`); атрибуция — отдельный tool (`factcheck_attribution.py:55,141`); картинка — `ClaimMediaMaterial` (`factcheck_service.py:643`) | Четыре типа владельца (атрибуция публичного заявления / статус решения / нормативное состояние на дату / содержимое изображения) как единый различаемый контракт **не заданы** и не смешиваются только частично. Минимальный вариант — §6.2 |
| FCT-115 | PASS | единственный message-вход `handlers/factcheck.py:1171`; v2 → `:1391` → `run_factcheck` `:130`; совместимая оболочка `:1397`; tool-адаптер `tool_router.py:5993` использует тот же сервис; один класс `SearchAggregator` | Оговорка активации §1: при factory/effective OFF исполняется оболочка без planner. Tool-адаптер — не message-путь, в S1 не меняется |
| FCT-116 | PASS | типы из §3 существуют; `FactcheckPresentation` `:213`; `ClaimUnit` `:327`; `ClaimCoverage` `:453`; расширения аддитивные (`EvidenceRef.claims`, `event_at`; `CheckedVerdict.evidence_refs/parts/claims`) | `FactcheckPrompt` — не тип (см. §3); при реализации S4 запрещено вводить вторую схему тезиса/доказательства |
| FCT-120 | PASS | `Candidate` — «нулевая доказательная власть» (`factcheck_planner.py:276-297`); сырой хит не попадает в `EvidenceMap`/`citation_ids` до структурного преобразования; после recall-гейта — только `EvidenceRef` с `claims` и `opened=no` → `ClaimEvidence.snippet_only=True`, `strength != direct` (`:2601-2636`; тест `tests/test_fc_trust_retrieval.py:788-808`); отсеянные — только счётчик (`:2931-2941`) | Уточнение контракта: неоткрытый сниппет остаётся допустимым Evidence **только** как `snippet_only=True` с непрямой силой и не может дать `supports`/положительный вердикт. Это соответствует FCT-121 (snippet_only), а не превращает кандидата в доказательство |
| FCT-121 | PASS | `ClaimEvidence` с claim_id, role, strength, `opened`, `snippet_only`, `full_text_available`, `evidence_version`, `material_role`/`role_basis`, `independence_group`/`independent`, `published_at_source`/`date_status` (`factcheck_planner.py:374-424`); claim-specific passage `_claim_passage_from_html` (`:1621-1658`) через `fetch_primary_evidence` (`:1678-1739`, SafeFetcher `:1711`); успешный fetch не повышает роль (`:1689-1693`, `_material_role` `:2428-2446`) | Граница достоверности хранится структурно; в модельный payload идёт `opened=no;strength=…` (`factcheck_service.py:4140-4153`). `snippet_only` как отдельная строка в публичный текст/Writer не выводится — приемлемо, т.к. Writer получает вердикт/части, а не сырой evidence; см. §5 п.4 |
| FCT-122 | PASS | basis = `parts[]` с `evidence_refs`; привязка к claim через `citation_ids`/`claim_id`; часть не может цитировать чужой claim (`factcheck_service.py:2560-2646`); positive без прямого `supports` понижается (`:2659-2682`); Writer получает `payload["parts"]`/`payload["claims"]`, не полный список evidence (`:4322,4342`); renderer показывает только процитированные URL (`factcheck_renderer.py:281-290`); links — только из EvidenceMap прогона (`:274-280`) | Legacy-ветка (`pipeline_v2` OFF + temporal OFF) отдаёт Writer'у свободные строки `findings[].evidence` (`system2_handoff.py:150-196`) — это существующий fallback, не нормативный путь; в приёмку входит только как паритет/деградация |
| FCT-123 | PASS | `search_text` — типизированный раздел «Непроверенные поисковые кандидаты — НЕ доказательства» (`factcheck_planner.py:165-178,3175-3195`), а не сырой пак; при наличии retrieval evidence строится **только** из структурных refs: `refs_only=True` (`factcheck_service.py:507-518,3678-3703`); пустой refs → пустой evidence, повторный разбор `search_text` не возвращается (`:515-518`, комментарий `:516-517`); строки без URL отбрасываются, если ветка ищет сама (`:3704-3710`) | При temporal-direct (без planner) сервис разбирает собственную выдачу ветки, оставляя только строки с URL; это не planner-`search_text` и не создаёт claim-привязку. См. §1/§5 п.5 |
| FCT-213 | PASS | один `async def run_factcheck` (`factcheck_orchestrator.py:1259`); один `class SearchAggregator` (`search_aggregator.py:828`); один `class FactCheckService` (`factcheck_service.py:3081`); нет `editor_agent`/`subagent`/`second_factcheck` в `services/*.py`/`handlers/*.py` (grep пуст) | Список слоёв (`factcheck_attribution/context/orchestrator/planner/prompts/renderer/service/suitability/temporal_factcheck`) — существующая декомпозиция, не второй конвейер. Новых флагов/гейтов S1 не вводит |

Итог: 9 PASS, 5 REVIEW-вхождений (FCT-112 + четыре FCT-113), 0 UNKNOWN по коду.
`FCT-113` — одна и та же строка в четырёх вхождениях; статус у всех четырёх одинаковый.

---

## 5. Разрывы и уточнения (что именно не сходится)

1. **ClaimUnit неполон (FCT-112).** Нет субъекта/действия/объекта, отрицания, автора, анкера
   источника и provenance внутри единицы. `ClaimUnit.source_link` — только строка ссылки,
   а `claim_anchors` — отдельный словарь уровня плана (`factcheck_planner.py:518`), который
   не гарантирует наличие анкора у каждой единицы (часть без принадлежности остаётся с пустым
   анкором — это правильно, но поле в ClaimUnit отсутствует).
2. **Четыре типа утверждения не различаются контрактно (FCT-113).** `claim_type` описывает
   форму тезиса (факт/число/изменение/причина/цитата/прогноз) и не различает
   «предложение vs принятое решение vs действующая норма на дату vs содержимое картинки».
   `assertion_type` — свойство passage, а не тезиса. `decision_status`/
   `normative_state_on_date` не имеют отдельного представления; temporal-ветка различает
   даты/периоды, но не тип утверждения. Это прямой разрыв acceptance.
3. **`FactcheckPrompt` не существует** как тип; строка FCT-116 в этой части описывает
   намерение, а не фактический символ. Контракт промптов — константы + `resolve_prompt`.
4. **Граница snippet_only не доходит до Writer.** Analyst видит `opened=no;strength=…`,
   `ClaimEvidence.snippet_only` хранится, но в `payload` Writer'а (`parts`/`claims`) и в
   публичный текст не выводится отдельной пометкой. Для FCT-121 это приемлемо (граница
   известна и учтена Analyst'ом), но если владелец требует явную пользовательскую пометку
   «источник не открыт» — это отдельная дельта S5, не S1.
5. **Активация.** См. §1: заводской `pipeline_v2=False`; без записи effective-состояния
   нельзя утверждать, что нормативный контур реально исполняется на проде. Это не дефект
   кода, а обязательное условие приёмки/релиза.
6. **Tool/UI-адаптер** (`tool_router.py:5993`) вызывает тот же сервис, но мимо
   `run_factcheck` и мимо planner. Он не является вторым FactCheck; в S1 не меняется.
   Если строка FCT-115 будет читаться как «любой программный вызов идёт через
   run_factcheck», это потребует отдельного решения — сейчас контракт заморожен для
   message-пути, как и в контракте 27.11.2026.

---

## 6. Минимальный корректный вариант для Builder (только разрывы)

### 6.1 FCT-112 — аддитивно расширить `ClaimUnit`

В `services/factcheck_planner.py` (единственный владелец типа), с дефолтами для обратной
совместимости:

```python
subject: str = ""              # субъект тезиса; "" = unknown
predicate: str = ""            # действие/отношение
object: str = ""               # объект
negation: bool | None = None   # None = unknown; детерминированный детектор, не догадка
author: str = ""               # предполагаемый автор; "" = unknown
anchor_tg_message_id: int | None = None
anchor_chat_id: int | None = None
provenance: tuple[tuple[str, str], ...] = ()  # напр. (("origin","material"),("basis","reply_to"))
```

Правила: заполнять в `build_claim_units` (`:1104`) из уже существующих детерминированных
данных (`_entities`, `_claim_metrics`, `_claim_timeframe`, `_claim_anchor_map`), не добавляя
LLM-вызов; `claim_anchors` строить **из** `ClaimUnit`, а не параллельно; неизвестное остаётся
unknown. Тесты: (a) часть без автора → `author==""`; (b) отрицание «не приняли» → `negation=True`;
(c) анкор каждой части из альбома совпадает с `claim_anchors`; (d) старые конструкторы без
новых полей работают.

### 6.2 FCT-113 — одна ось `assertion_kind` с четырьмя значениями

Добавить в `ClaimUnit` (или в существующий `claim_type`, но лучше отдельной осью, чтобы не
ломать форму):

```python
ASSERTION_KINDS = ("public_statement_attribution", "decision_status",
                   "normative_state_on_date", "image_content", "unknown")
assertion_kind: str = "unknown"
```

Заполнение — детерминированно в `build_claim_units` по структурным признакам уже имеющегося
материала, без нового агента/фан-аута:
* `public_statement_attribution` — есть спикер-глагол/кавычки/`detect_attribution_claim`;
  маршрут: существующий `factcheck_attribution` (локальная атрибуция) + внешняя проверка
  тезиса; атрибуция сама по себе не доказывает содержание.
* `decision_status` — маркеры принятия/одобрения/вступления в силу; маршрут: envelope +
  `temporal_status`; «предложение» ≠ «принято».
* `normative_state_on_date` — маркеры действующего правила + дата/период; маршрут: envelope,
  `as_of`/`evaluated_period`; без даты — честный unknown.
* `image_content` — тезис пришёл из OCR/caption изображения; маршрут: `ClaimMediaMaterial`
  (уже есть), содержимое картинки — материал, не доказательство; при непрочитанном
  изображении — `image_not_analyzed`/`image_unchecked`.
Передавать `assertion_kind` в `<claim_parts>` Analyst'а и в `parts` вердикта; не смешивать
типы в одном выводе (понижение до `insufficient_evidence`, если тип не установлен, а вывод
положительный). Тесты: по одному кейсу на каждый тип + анти-смешение (атрибуция не даёт
«принято», картинка не доказывает авторство).

### 6.3 Что Builder **не** делает в S1

Не вводит второй FactCheck, отдельного агента-редактора, параллельный SearchAggregator,
новые сабагенты, новый общий LLM-пайплайн, новые флаги/гейты, второй тип тезиса/доказательства.
Не меняет `FactcheckRequest`/`EvidenceRef`/`EvidenceMap`/`CheckedVerdict`/
`FactcheckPresentation` несовместимо. Не переносит `ClaimUnit` в оркестратор и не дублирует
`ClaimCoverage`.

---

## 7. Наблюдаемая приёмка и контрпримеры (конечные)

| Проверка | Ожидаемое наблюдение |
|---|---|
| FCT-112 unit | для составной новости каждая часть имеет непустые subject/predicate/object **или** честный `""`/`None`; `negation` различает «приняли»/«не приняли»; анкор части = элемент-носитель |
| FCT-113 unit ×4 | attribution-кейс → `assertion_kind=public_statement_attribution`, вывод «сказал» не становится «принято»; decision-кейс → `decision_status`, «одобрено» ≠ «действует»; normative-кейс → `normative_state_on_date` + дата; image-кейс → `image_content`, OCR не доказательство авторства |
| FCT-115/110 structural | один `run_factcheck` на message-прогон; ровно одна ветка вердикта; ровно один renderer/delivery; второго класса SearchAggregator/FactCheckService нет |
| FCT-120/121 unit | неоткрытый сниппет → `opened=False`, `snippet_only=True`, `strength != "direct"`, роль не `supports`; открытый документ → claim-specific passage, `claim_id` один |
| FCT-122 unit | часть с `supports` без `evidence_refs` своего claim → понижается до `insufficient_evidence`; renderer не показывает нецитированные URL, если цитаты есть |
| FCT-123 unit | при наличии retrieval evidence строится только из refs; пустой refs → пустой evidence; `search_text` содержит заголовок «НЕ доказательства» и не попадает в `<evidence>` как доказательство |
| Конфигурация | те же проверки при effective-конфигурации прода и при противоположном `flags.factcheck_pipeline_v2`; effective-значение записано S0/релизом |

Мутации (Reviewer), которые обязаны убить тесты: M-S1-1 заполнить `author` из display-name;
M-S1-2 сделать `negation` догадкой по слову «предложил»; M-S1-3 слить decision/normative в
один тип; M-S1-4 считать OCR-описание доказательством содержимого; M-S1-5 снова передать
сырой `search_text` в `<evidence>`; M-S1-6 снять per-claim фильтр `evidence_refs`; M-S1-7
разрешить snippet как `strength="direct"`.

---

## 8. Дельта по строкам карты (для Orchestrator)

Формат: `req_id | было → стало | evidence.ref`. Один артефакт используется для всех строк
(без дублирования отчётов). `artifact_path` =
`plans/features/fc-trust-01/evidence/fct-s1-contract-2026-11-28/contract-freeze.md`.

| req_id | source_id | было | стало | evidence.ref |
|---|---|---|---|---|
| FCT-110 | MAN-FCT-28 | PENDING | VERIFIED | contract-freeze §2, §4 (FCT-110) |
| FCT-111 | MAN-FCT-29 | PENDING | VERIFIED | contract-freeze §4 (FCT-111), §2 |
| FCT-112 | MAN-FCT-30 | PENDING | REVIEW | contract-freeze §4, §6.1 |
| FCT-113 | L00092 | PENDING | REVIEW | contract-freeze §4, §6.2 |
| FCT-113 | L00093 | PENDING | REVIEW | contract-freeze §4, §6.2 |
| FCT-113 | L00094 | PENDING | REVIEW | contract-freeze §4, §6.2 |
| FCT-113 | L00095 | PENDING | REVIEW | contract-freeze §4, §6.2 |
| FCT-115 | L00072 | PENDING | VERIFIED | contract-freeze §2, §4, §5 п.6 |
| FCT-116 | L00073 | PENDING | VERIFIED | contract-freeze §3, §5 п.3 |
| FCT-120 | L00101 | PENDING | VERIFIED | contract-freeze §4, §5 п.4 |
| FCT-121 | L00102 | PENDING | VERIFIED | contract-freeze §4, §5 п.4 |
| FCT-122 | L00103 | PENDING | VERIFIED | contract-freeze §4 (нормативный путь; legacy — §1) |
| FCT-123 | MAN-FCT-32 | PENDING | VERIFIED | contract-freeze §4, §5 п.5 |
| FCT-213 | MAN-FCT-08 | PENDING | VERIFIED | contract-freeze §4, §5 п.6 |

Условие переноса VERIFIED в «закрыто на проде»: записанное effective-состояние
`flags.factcheck_pipeline_v2` + паритет в противоположном состоянии (§1). Без этого статус
остаётся «контракт заморожен», а не «поведение проверено на проде».

---

## 9. Честные парки

* **P-S1-1.** Effective-значения флагов на проде в этой работе не опрашивались (read-only).
  Их фиксирует S0/релиз; приёмка должна пройти в обеих конфигурациях.
* **P-S1-2.** Живой Telegram-update/реальный провайдер в этой работе не вызывались
  (инъекция сообщений в чат владельца запрещена); проверка — по коду, blob'ам и существующим
  тестам S3/регрессий.
* **P-S1-3.** Tool/UI-ingress — вне S1; его поведение не меняется.
* **P-S1-4.** РучнаяQA владельца не назначается; все проверки выше исполняют Builder/Reviewer.

---

## 10. Машиночитаемый блок

```json
{
  "slice": "FCT-S1-CONTRACT",
  "artifact": "plans/features/fc-trust-01/evidence/fct-s1-contract-2026-11-28/contract-freeze.md",
  "planning_head": "1d6a16eab",
  "product_base": "c0db22aa9",
  "product_version": "2.58.262",
  "verification_basis": "git show c0db22aa9:<path> (prod blob); master factcheck files differ",
  "activation": {
    "factory_pipeline_v2": false,
    "factory_suitability_gate": false,
    "factory_wide_context": true,
    "precedence": "hot flags.factcheck_pipeline_v2 -> env FACTCHECK_PIPELINE_V2_ENABLED -> false",
    "production_effective": "unknown_in_readonly_work; recorded by S0/release",
    "normative_entry": "handlers/factcheck.py:factcheck_handler -> :_factcheck_pipeline_v2 -> services/factcheck_orchestrator.py:run_factcheck",
    "compatibility_shell": "handlers/factcheck.py:_factcheck_temporal when pipeline_v2 resolves false; same FactCheckService, no planner/retrieval",
    "legacy": "handlers/factcheck.py:1405+ only when MCA_TEMPORAL_FACTCHECK_ENABLED is off"
  },
  "single_pipeline": {
    "run_factcheck_definitions": 1,
    "search_aggregator_classes": 1,
    "factcheck_service_classes": 1,
    "second_factcheck": false,
    "editor_agent": false,
    "parallel_aggregator": false,
    "new_subagents": false,
    "tool_ui_ingress": "services/tool_router.py:5993 uses the same FactCheckService; out of S1; not a message path"
  },
  "contract_types": {
    "FactcheckRequest": "factcheck_orchestrator.py:118",
    "FactcheckPlan": ":136",
    "EvidenceRef": ":148 (claims, event_at)",
    "EvidenceMap": ":166",
    "CheckedVerdict": ":180 (evidence_refs, parts, claims)",
    "FactcheckPresentation": ":213",
    "ClaimUnit": "factcheck_planner.py:327",
    "ClaimEvidence": ":374",
    "ClaimCoverage": ":453",
    "Candidate": ":276",
    "ClaimItem": "factcheck_suitability.py:174",
    "ClaimEnvelope": "claim_envelope.py:93",
    "ClaimPart": "temporal_factcheck.py:203",
    "FactcheckPrompt": "not a type; module prompt constants + resolve_prompt"
  },
  "rows": [
    {"req_id": "FCT-110", "source_id": "MAN-FCT-28", "status": "VERIFIED", "note": "single flow; deterministic decomposition + existing LLM subject/analyst; no new agent"},
    {"req_id": "FCT-111", "source_id": "MAN-FCT-29", "status": "VERIFIED", "note": "deterministic build_retrieval_plan/run_retrieval inside run_factcheck before Analyst frozen as the chosen variant"},
    {"req_id": "FCT-112", "source_id": "MAN-FCT-30", "status": "REVIEW", "gap": "ClaimUnit lacks subject/predicate/object/negation/author/anchor/provenance", "fix": "§6.1 additive fields in factcheck_planner.ClaimUnit"},
    {"req_id": "FCT-113", "source_id": "L00092", "status": "REVIEW", "gap": "four owner assertion types not represented as one contract", "fix": "§6.2 assertion_kind axis"},
    {"req_id": "FCT-113", "source_id": "L00093", "status": "REVIEW"},
    {"req_id": "FCT-113", "source_id": "L00094", "status": "REVIEW"},
    {"req_id": "FCT-113", "source_id": "L00095", "status": "REVIEW"},
    {"req_id": "FCT-115", "source_id": "L00072", "status": "VERIFIED", "note": "single message ingress; activation caveat §1"},
    {"req_id": "FCT-116", "source_id": "L00073", "status": "VERIFIED", "note": "all named types exist except FactcheckPrompt (prompt constants); no second schema"},
    {"req_id": "FCT-120", "source_id": "L00101", "status": "VERIFIED", "note": "Candidate zero power; snippet-only evidence cannot be direct/support"},
    {"req_id": "FCT-121", "source_id": "L00102", "status": "VERIFIED", "note": "claim-specific passage + claim_id + opened/snippet/material_role boundary"},
    {"req_id": "FCT-122", "source_id": "L00103", "status": "VERIFIED", "note": "parts/citation_ids per-claim; positive without direct support downgraded; renderer cited-only links"},
    {"req_id": "FCT-123", "source_id": "MAN-FCT-32", "status": "VERIFIED", "note": "typed unverified-candidates section; refs_only evidence when retrieval present"},
    {"req_id": "FCT-213", "source_id": "MAN-FCT-08", "status": "VERIFIED", "note": "no forbidden entities found"}
  ],
  "review_rows": ["FCT-112", "FCT-113"],
  "open_caveats": [
    "production effective flags not queried (S0/release must record)",
    "snippet_only boundary is internal (analyst sees opened=no), not a public notice",
    "tool/UI ingress bypasses run_factcheck but uses the same service"
  ],
  "owner_qa": "none; agents own checks"
}
```

---

## 11. Ссылки на источники (file:line, blob `c0db22aa9`)

* `handlers/factcheck.py`: 70-86 (гейты), 88-132 (v2 → run_factcheck), 135+ (temporal shell),
  1171 (handler), 1338-1404 (диспетчеризация).
* `services/factcheck_orchestrator.py`: 118-221 (фриз-схемы), 478 (resolve_check_subject),
  1259 (run_factcheck), 1348 (_run_inner), 1364-1377 (publication), 1425 (suitability),
  1507-1528 (envelope), 1809/1858 (planner/retrieval), 1867-1885 (одна ветка),
  2015-2065 (envelope branch), 2068-2097 (legacy branch), 1931-1954 (presentation/renderer/delivery).
* `services/factcheck_planner.py`: 143-150 (claim types), 165-178 (typed candidates header),
  276-351 (Candidate/ClaimUnit), 374-499 (ClaimEvidence/ClaimCoverage), 744 (build_retrieval_plan),
  1084-1101 (_claim_type), 1104-1167 (build_claim_units), 1621-1658 (claim passage),
  1678-1739 (fetch_primary_evidence/SafeFetcher), 2407-2425 (assertion_type),
  2514-2648 (_finalize_claim), 2686 (run_retrieval), 2890-2947 (recall gate), 3025-3157
  (open/fetch/EvidenceMap), 3175-3195 (search_text projection).
* `services/factcheck_service.py`: 492-546 (_evidence_delivery/refs_only), 643-673
  (ClaimMediaMaterial), 985 (ClaimPublication), 1260 (resolve_claim_publication), 2560-2689
  (claim parts/basis), 3081/3093/3140/3564 (FactCheckService/check_claim/_check_claim_pipeline/
  check_claim_envelope), 3604-3703 (decompose/evidence), 4130-4165 (analyst payload),
  4300-4366 (Writer payload), 4443 (temporal verbalizer).
* `services/search_aggregator.py`: 549 (ClaimRelevance), 828 (SearchAggregator).
* `services/factcheck_renderer.py`: 274-290 (links/cited), 530-551 (render), 623-651 (deliver).
* `services/factcheck_suitability.py`: 65-68 (claim types), 174-193 (ClaimItem/Decision),
  1232 (evaluate_with_expansion).
* `services/factcheck_attribution.py`: 55/64/141/289/310.
* `services/temporal_factcheck.py`: 203 (ClaimPart), 932 (evidence_refs), 1163-1218 (analyst JSON).
* `services/system2_handoff.py`: 56-65 (stage2_payload), 150-215 (legacy analyst parse).
* `services/tool_router.py`: 5993-6171 (tool adapter).
* `config/settings.py`: 2879-2908 (factory flags).
* `tests/test_fc_trust_retrieval.py`: 303-320 (claim-specific passage), 351-360 (evidence_version),
  407-420 (independence), 653-693 (snippet-only/qualifies seam), 788-808 (unreadable → snippet_only,
  no direct), 972-1020 (assertion_type).
* `tests/test_fc_trust_target.py` — S2 target-контракт (существующий, не переоткрывается).
