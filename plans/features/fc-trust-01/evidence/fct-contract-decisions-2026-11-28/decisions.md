# FCT-CONTRACT-DECISIONS — FCT-113 и FCT-192 (Architect, 28.11.2026)

Роль: Architect, read-only по продукту. Изменён только этот каталог evidence;
`requirements-map.json`, `progress_scope.json`, `workflow_state.md`, `slice-graph.json`
и код не редактировались.

Повод: `plans/owner_inputs/2026-11-28-delivery-reconciliation-and-release-overhead.md` §3:
«два FC-TRUST-пункта, отчитанные как "без источника и владельца", сверить с фактическим
ТЗ FC-TRUST-01 и назначить существующим ролям; если строки ошибочны/дубликаты/устарели —
исправить источник состояния, а не выдумывать новые требования; не оставлять
неопределённые строки постоянным блокером». Это решение исполняет §3, а не создаёт новое
требование.

## 0. Проверка «уже есть ответ?» и границы

Проверено до решения:

| Источник | Что найдено |
|---|---|
| `plans/current_task.md:10828-10835` (§2.2) | владелец требует в `ClaimUnit` поле **«тип утверждения»** и перечисляет четыре типа; **прямо запрещает** решение по спискам фамилий/отдельным словам («предложил», «январь», «нарисуй»); обобщённые парсеры даты/числа/ID разрешены |
| `plans/current_task.md:10839-10841` (§2.3) | Evidence — «конкретный подтверждающий либо опровергающий passage, отношение к одному `claim_id`»; Verdict basis — причинная связь `claim_id ↔ evidence_id ↔ verdict` |
| `plans/owner_inputs/2026-11-11-fc-trust-01-current-task-excerpt.md` | тот же источник, на который ссылается карта (`FCT-113` L00092-95, `FCT-192` MAN-FCT-39) |
| `plans/owner_questions.md` | вопроса/ответа по FCT-113/FCT-192 нет |
| `plans/features/fc-trust-01/evidence/fct-s4-design-2026-11-28/{s4-design.md,decisions.md}` | D1 ось принята; D4 исключил `relation_evidence.py`; S4 §2.3 требует «смысловой источник»; S4 §2.5 запрещает новые LLM-стадии |
| `plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/acceptance.md` §10 | это Architect/PM-развилки, не Human Gate; молчаливое «оставим REVIEW» недопустимо |

Вывод: обе строки — **реальные owner-требования**, не ошибочные и не устаревшие;
их нельзя удалить или молча закрыть. Но и нового продукт-решения от владельца не требуется:
§2.2/§2.3 задают контракт, а §3 owner-input'а требует назначить владельца и закрыть.
**Human Gate не создаётся.**

База проверки кода: выложенный `3a78484b92a6f3ba1273360e4a34de396dcf52f1` (2.58.271) и
кандидат `f6cd011e0ef73fdce9633185f7b2889c2bf7e3fe`; в затронутых файлах между ними
различий нет (`git diff --stat` по `factcheck_planner.py`, `factcheck_service.py`,
`search_aggregator.py`, `factcheck_prompts.py` пуст). Планировочный master продукт эпика
не содержит; ссылки на код — по blob'ам этих коммитов.

---

## 1. ВОПРОС 1 — FCT-113, источник `assertion_kind`

### 1.1 Решение

**Вариант (c): смысловое значение даёт существующая стадия Analyst; детерминированная
структурная классификация остаётся и имеет приоритет; сервер валидирует закрытый набор
и переносит значение в `parts[]`.**

Конкретно:

* Ось уже введена и закрыта: `services/factcheck_planner.py:341-388`
  (`ASSERTION_KINDS`, `_assertion_kind_for`), пять значений.
* Детерминированно заполняются только **структурные** типы:
  `image_content` (claim пришёл из `caption`/`ocr`) и
  `public_statement_attribution` (сработал существующий tool
  `factcheck_attribution.detect_attribution_claim`).
* `decision_status` и `normative_state_on_date` заполняет **существующий Analyst**
  (тот же вызов `TEMPORAL_ANALYST_SYSTEM`, `services/temporal_factcheck.py:1155-1212`,
  который уже возвращает `parts[]` с `factual_verdict` и `evidence_refs`) — добавляется
  аддитивное поле части `assertion_kind`. Новой стадии, второго фактчека, отдельного
  агента и нового LLM-вызова нет.
* Analyst не имеет права ставить `image_content` и `public_statement_attribution`:
  эти два типа определяются провенансом/структурным tool'ом, иначе модель могла бы
  обойти существующую защиту «цитата без атрибуции → unknown → понижение».
* Сервер (`services/factcheck_service.py:2756-2790, 2881-2896`, merge-стадия) валидирует
  значение и применяет приоритет: структурный не-`unknown` тип побеждает; иначе
  принимается только `decision_status`/`normative_state_on_date`; всё остальное
  (вне набора, неразрешённое, не-строка) → `unknown`. Конфликт фиксируется в
  существующей телеметрии/логе, новых событий и reason-кодов нет.

### 1.2 Обоснование (2–4 предложения)

Владелец прямо запретил выводить смысл из слов/фамилий (`current_task.md:10835`), поэтому
вариант (a) «детерминированный лексикон» недопустим, а «предложение vs принято» и
«норма на дату» — именно смысловое различение. Единственная существующая смысловая
стадия в конвейере — Analyst вердиктной стадии; она уже получает `<claim_parts>` и
возвращает части, поэтому добавление поля не создаёт новую стадию и не требует квот/LLM-вызовов.
Детерминированная часть (b) без валидации позволяла бы модели переопределять провенанс,
поэтому нужен гибрид (c) с приоритетом структуры и закрытым набором. Это ровно то, что
S1-ревью назвало «семантика — S4», а S4 §2.3 — «смысловой источник».

### 1.3 Точный контракт

**Значения (не менять):**

```
public_statement_attribution | decision_status | normative_state_on_date | image_content | unknown
```

**Кто заполняет:**

| Тип | Производитель | Где |
|---|---|---|
| `image_content` | структура: `claim_source_type ∈ {caption, ocr}` | `factcheck_planner._assertion_kind_for` |
| `public_statement_attribution` | структура: tool атрибуции сработал | там же |
| `decision_status`, `normative_state_on_date` | существующий Analyst (смысл) | поле части в JSON Analyst'а |
| `unknown` | честный дефолт, если ни структура, ни Analyst не установили тип | planner/merge |

**Инварианты:**

1. `parts[i].assertion_kind` всегда из закрытого набора; иное → `unknown`, без исключения.
2. Структурный не-`unknown` тип неизменяем моделью (image/attribution).
3. Analyst-значение принимается только для `decision_status`/`normative_state_on_date`.
4. `unknown` не заменяется догадкой; существующее понижение положительного вывода для
   структурно «важного, но не установленного» типа (`assertion_signal`, цитата без
   атрибуции; `factcheck_service.py:2972-2984`) сохраняется без изменений.
5. Ось не смешивается с `claim_type` (форма тезиса) и `assertion_type` (свойство
   passage); `provenance.ASSERTION_KINDS` (память) не используется.
6. `ClaimUnit.assertion_kind` для двух смысловых типов остаётся `unknown` на этапе
   retrieval: маршрутизация от них не зависит, а смысловое значение появляется в
   `parts[]` вердикта (и в `<claim_parts>`-round-trip). Это не второй контракт, а
   честное разделение «retrieval-единица» / «часть вердикта».

**Где валидируется:** `merge_claim_coverage` (единственный писатель метаданных части,
`factcheck_service.py:2881-2896`) + нормализация при чтении payload'а Analyst'а.
`verdict_from_payload` (`temporal_factcheck.py:793-805`) уже сохраняет части как dict'ы,
поэтому дополнительные поля не теряются; менять его сигнатуру не нужно.

**Измеримое acceptance-поле строки FCT-113.** Формулировка карты («четыре типа
различаются и не смешиваются») раскладывается на три наблюдаемых утверждения:

1. на фиксированном наборе из четырёх тезисов `parts[].assertion_kind` принимает все
   четыре значения (attribution и image — детерминированно; decision и normative —
   из scripted-ответа Analyst'а);
2. значение всегда из закрытого набора (вне набора → `unknown`);
3. структурный тип нельзя переопределить (Analyst `decision_status` на image-тезисе
   отвергается; `public_statement_attribution` на цитате без tool'а не принимается).

Семантическая точность модели на реальных формулировках — отдельный **живой** прогон
двух owner-фраз («предложение перенести каникулы» → `decision_status`;
«закон действует с 01.01.2027` → `normative_state_on_date`) на кандидате, с записью
наблюдения. Это проверка конкретного исправления, не метрика качества и не балл.

### 1.4 Тесты: что уже доказывает и что нужно

**Уже есть** (`tests/test_fc_trust_s1_contract.py`, зелёные на `3a78484b9`/`f6cd011e0`):

* `TestFCT113AssertionKind`: закрытый набор из 5 значений; атрибуция → public_statement;
  caption/ocr → image_content; hint сохраняется; unknown не выдумывается; цитата без
  атрибуции → sensitive unknown; обычный факт не sensitive.
* `TestFCT113PropagationToAnalystAndVerdict`: `<claim_parts>` несёт тип; медиа-часть
  матчится по тезису без обёртки; `parts[]` несёт тип и anchor; positive при
  unknown+sensitive понижается; обычный/известный тип не понижается.
* `TestFCT113EndToEndPlanToParts`: план → payload Analyst'а.

**Нужно добавить** (новый `tests/test_fc_trust_assertion_kind.py` или расширение S1-файла):

* scripted Analyst payload: `decision_status` и `normative_state_on_date` принимаются и
  попадают в `parts[]`;
* значение вне набора / не-строка → `unknown`, без падения;
* Analyst пытается поставить `image_content` на текстовый тезис → отвергнуто;
* Analyst пытается поставить `public_statement_attribution` на цитату без tool'а →
  остаётся `unknown` и срабатывает существующее понижение;
* структурный image/attribution побеждает противоположное значение Analyst'а;
* RED на базе: на `3a78484b9` поля в payload'е Analyst'а нет/не читается.

### 1.5 Минимальные работы

| # | Работа | Файл | Роль |
|---|---|---|---|
| 1 | В существующую JSON-схему `TEMPORAL_ANALYST_SYSTEM` добавить `assertion_kind` в пример части и одно правило: ставить `decision_status`/`normative_state_on_date` только по смыслу, иначе `unknown`; image/attribution не ставить; без сокращения существующих инструкций | `services/temporal_factcheck.py:1155-1212` | Builder |
| 2 | В merge принимать/валидировать `assertion_kind` части, применять приоритет структуры, вне набора → `unknown`, конфликт — в существующий лог/телеметрию | `services/factcheck_service.py:2881-2896` | Builder |
| 3 | Тесты §1.4 + RED на базе | `tests/test_fc_trust_assertion_kind.py` | Builder |
| 4 | Независимая проверка: инвариант приоритета, отсутствие второго LLM-вызова, отсутствие сокращения инструкций; собственный контрпример (модель переопределяет image/attribution) | candidate | Reviewer |
| 5 | Живой прогон двух owner-фраз на кандидате, запись `parts[].assertion_kind` | candidate/preprod | Builder (Reviewer наблюдает) |

**Вне объёма:** лексикон/списки слов; новая LLM-стадия; второй фактчек; значения
`provenance.ASSERTION_KINDS`; перенос смыслового значения в `ClaimUnit` до retrieval;
renderer-подписи; изменение `claim_type`/`assertion_type`; квоты инструкций.

---

## 2. ВОПРОС 2 — FCT-192, доказательство отношения claim ↔ passage «по существу»

### 2.1 Решение

**Вариант (c): детерминированная привязка (нормализованные термы/единицы/год) +
обязательная дословная цитата из пассажа с проверкой вхождения + существующая
смысловая оценка Analyst. Новых LLM-стадий нет.**

Слои:

1. **Eligibility (детерминированно, `search_aggregator.claim_relevance`,
   `require_anchor=True`)** — уже есть: `supports`/`contradicts` только при
   специфическом якоре (`entity`, `number+unit`, дословная цитата тезиса, timeframe);
   совпадение общих слов → `background_only` (`services/search_aggregator.py:549-570,
   600-610, 644-748`; basis — `:706-731`). Добавляется один узкий конфликт:
   **year conflict** — если в `claim.timeframe` есть явный 4-значный год, а в пассаже
   есть явные годы, но года тезиса среди них нет, то `supports`/`contradicts`
   понижаются до `qualifies` (basis `time:year_conflict`, strength `indirect`).
   Это обобщённый парсер даты, разрешённый owner'ом; при отсутствии года в пассаже
   (кросс-язычный кейс «30 октября 2026» ↔ «October 30») конфликта нет.
2. **Binding (детерминированно, `factcheck_service.merge_claim_coverage`)** — Analyst
   для каждой части возвращает аддитивное `evidence_quotes: {evidence_id: "дословная
   фраза"}`. Сервер нормализует (NFKC, casefold, схлопывание пробелов, снятие
   обрамляющих кавычек) и проверяет, что цитата — подстрока `support` именно этой
   выдержки текущего прогона (`evidence`-rows, не сниппет). Для количественного тезиса
   эквивалентом цитаты служит уже существующий `number:<метрика>+<единица>` в `basis`.
   `supported`/`refuted` часть без валидной привязки понижается до
   `insufficient_evidence` (не `mixed`), с человеческой причиной в `gap_note`;
   `snippet_only` доказательством привязки быть не может (существующее правило).
3. **Смысловая оценка (существующий Analyst)** — тот же вызов уже решает, подтверждает
   ли пассаж тезис; добавляется только требование дословной цитаты-основания. Это и есть
   «по существу»: модель обязана предъявить фрагмент, на котором основан вывод, а сервер
   проверяет, что фрагмент реально из этого пассажа.

### 2.2 Обоснование (2–4 предложения)

Требование владельца (`current_task.md:10839-10841`) — «конкретный подтверждающий либо
опровергающий passage» и связь `claim_id ↔ evidence_id ↔ verdict`; одного лексического
совпадения для этого недостаточно. Вариант (a) без цитаты не доказывает, что модель
смотрела на пассаж, а не на текст тезиса; вариант (b) без детерминированной eligibility
пропускает лексических ложных друзей. Комбинация (c) делает отношение проверяемым
(цитата/число-единица) и сохраняет смысл за существующей моделью, не создавая LLM-judge.
Год-конфликт закрывает реальный класс «пассаж о другом годе» детерминированно, не
превращаясь в лексикон.

### 2.3 Точный контракт

**Поля:**

* `ClaimEvidence.basis` — существующий закрытый набор реально совпавших признаков
  (`entity:…`, `number:…+units`, `quoted:…`, `time:…`, `causal_link`,
  `opposite_direction`, `word_overlap_only`); добавляется `time:year_conflict`.
* Analyst part (аддитивно, необязательно): `evidence_quotes: {evidence_id: str}` —
  дословная фраза из доставленной выдержки. Схема `parts[]` не меняется иначе;
  `evidence_refs` остаются списком ID.
* `parts[i].relation_binding` (вычисляемое сервером, аддитивно): `metric` | `quote` | `""`
  — для наблюдаемости и `gap_note`; в публичный текст не выводится.

**Инварианты:**

1. `supported`/`refuted` часть обязана иметь ≥1 cited evidence с валидной привязкой:
   `number+unit` (количественный тезис) **или** дословная цитата, найденная в `support`
   этой выдержки.
2. Цитата из другой выдержки, отсутствующая в пассаже, пустая или из `snippet_only` —
   не привязка; часть понижается до `insufficient_evidence`.
3. `mixed` требует привязки для каждой положительной стороны; иначе — `insufficient`
   (не ложный mixed; согласовано с S4 §2.2).
4. `basis*=logical` (самостоятельный расчёт) остаётся исключением, как сейчас.
5. Понижение не апгрейдится обратно агрегатором; верхний enum пересчитывается
   существующим `_aggregate_factual_verdict` после merge (`factcheck_service.py:2956-2963`).
6. Никакого нового поля в `EvidenceMap`/`EvidenceRef`, никакого нового URL/ID в
   публикации; рендер не меняется.

**Где применяется:** `search_aggregator.claim_relevance` (год-конфликт, evidence-профиль
`require_anchor=True`) → `factcheck_service.merge_claim_coverage` (цитата/привязка и
понижение) → существующая агрегация. `relation_evidence.py` (рёбра памяти, MEMORY-03)
не трогается — он к вердикту фактчека не относится (D4).

**Отрицательные кейсы (обязаны ловить «пассаж не подтверждает claim»):**

* *детерминированный:* тезис «X снизил выбросы на 12% в 2025», пассаж «X снизил выбросы
  на 12% в 2024» → `time:year_conflict`, роль не `supports`/direct;
* *binding:* Analyst вернул `supported` и цитату, которой нет в cited-пассаже (или взял
  её из другой выдержки) → понижение до `insufficient`;
* *живой:* тезис «законопроект принят», пассаж «законопроект внесён/обсуждается» →
  Analyst не должен дать `supported` (смысловая часть; наблюдение reviewer'а, не балл).

### 2.4 Тесты: что уже доказывает и что нужно

**Уже есть** (`tests/test_fc_trust_retrieval.py`, зелёные на `3a78484b9`):

* `test_word_overlap_only_is_not_support_with_anchor_profile`;
* `test_timeframe_anchor_allows_support`;
* `test_ticker_abbreviation_is_an_anchor`;
* `test_displayable_relation_always_has_basis`;
* `test_assertion_type_from_passage_in_pipeline`;
* `test_background_and_unrelated_are_distinct`;
* `test_off_topic_candidates_do_not_reach_model_or_evidence`;
* `test_rejected_candidate_absent_when_others_accepted`.

Они доказывают structural/no-false-acceptance часть FCT-192 (отвергнутые chunks не в
proof basis, displayable-роль с basis, passage-тип), но **не** смысловую привязку —
это честно зафиксировано в S3-ревью (§6).

**Нужно добавить** (`tests/test_fc_trust_relation_binding.py`):

* year conflict: 2025 vs 2024 → не direct supports; пассаж без года → поведение не
  меняется (кросс-язычный контроль);
* scripted Analyst: `supported` + цитата из другого evidence → `insufficient`;
* `supported` + валидная цитата из cited-пассажа → остаётся `supported`;
* `supported` без цитаты для качественного тезиса → `insufficient`;
* `snippet_only` + цитата → не привязка (существующее + новое);
* `refuted` + валидная цитата → `refuted` разрешён;
* RED на базе (на `3a78484b9` проверки цитаты нет).

### 2.5 Минимальные работы

| # | Работа | Файл | Роль |
|---|---|---|---|
| 1 | В схему `TEMPORAL_ANALYST_SYSTEM` добавить `evidence_quotes` в пример части и правило «для каждой выдержки, на которую опираешься, — дословная фраза, не пересказ» | `services/temporal_factcheck.py:1155-1212` | Builder |
| 2 | `ClaimRelevance`: `time:year_conflict` в evidence-профиле (только при явном годе тезиса и явных других годах пассажа) | `services/search_aggregator.py:549-570, 644-748` | Builder |
| 3 | `merge_claim_coverage`: нормализация и проверка вхождения цитаты, `relation_binding`, понижение непривязанных positive-частей, `gap_note` без ID | `services/factcheck_service.py:2832-2963` | Builder |
| 4 | Тесты §2.4 + RED на базе | `tests/test_fc_trust_relation_binding.py` | Builder |
| 5 | Независимая проверка: цитата из чужой выдержки, цитата с другой нормализацией, ложное понижение количественного тезиса; один живой replay «предложение ≠ принято» | candidate | Reviewer |
| 6 | Живой прогон: реальный пассаж «внесён/обсуждается» против тезиса «принят»; запись verdict/parts/refs | candidate/preprod | Builder (Reviewer наблюдает) |

**Вне объёма:** `relation_evidence.py`; LLM-judge/автоматическая смысловая метрика;
новый LLM-вызов/стадия; новое поле в `EvidenceMap`; поддержка snippet-only; изменение
renderer; повторное доказательство уже закрытой structural-части FCT-192.

### 2.6 Соотношение с запретом на новые LLM-стадии

Смысловая оценка уже существует — это Analyst вердиктной стадии. Добавляются только
аддитивные поля его же JSON (`assertion_kind`, `evidence_quotes`) и детерминированные
серверные проверки. Validator остаётся единственным вторым проходом; новых вызовов,
агентов, флагов и гейтов нет. Если бы «по существу» требовалось доказать
**автоматической** смысловой метрикой, понадобился бы LLM-judge — это запрещено
(bounded acceptance, §11 глобальных правил), поэтому смысловая часть доказывается
конкретным живым replay, а не баллом.

---

## 3. Влияние на карту и очередь (предложение, не применено)

| req_id | Сейчас | После работ | Условие |
|---|---|---|---|
| FCT-113 (L00092-95, ×4) | REVIEW | **VERIFIED** | residual-юнит §1.5 + независимое ревью + живой replay двух фраз; все четыре строки получают один и тот же evidence-набор |
| FCT-192 (MAN-FCT-39) | REVIEW | **VERIFIED** | residual-юнит §2.5 + независимое ревью + один живой replay; duplicate-строки следуют за owner-строкой |

* Строки **не удаляются и не объединяются**: L00092-95 — четыре разных owner-пункта
  (атрибуция / статус решения / норма на дату / изображение), а не дубликаты.
  FCT-192 — один owner-пункт; duplicate PENDING-строки остаются следующими.
* `slice` строк не меняется. Работа ложится в существующий write scope S4 (U1:
  `temporal_factcheck.py`, `search_aggregator.py`; U2: `factcheck_service.py`), уже
  расширенный решением D4; новый слайс/эпик не создаётся. Orchestrator при
  необходимости даёт residual-юниту стабильный queue-ID в существующем реестре, без
  второго реестра.
* Порядок: U1-часть (prompt/schema + year-conflict) и U2-часть (merge/binding) не
  пересекаются по файлам и могут идти параллельно; end-to-end/live требуют обе.
  U3 (renderer/prompts.py) не затрагивается.
* Карту, `progress_scope.json`, `workflow_state.md` обновляет Orchestrator после
  фактического evidence; Architect их не менял.

---

## 4. Риски и границы

1. **Модель не заполняет поле/цитату.** Тогда значение/привязка честно `unknown`/нет →
   positive понижается. Это не дефект контракта; при систематическом промахе правится
   формулировка в существующем промпте, а не отключается проверка.
2. **Ложное понижение количественного тезиса.** Для количественных тезисов цитата не
   требуется — достаточно существующего `number+unit` basis; риск ограничен
   качественными тезисами.
3. **Кросс-язычный год.** Проверяется только явный 4-значный год; отсутствие года в
   пассаже не конфликт (тест-контроль обязателен).
4. **Два писателя.** U1 и U2 не делят файлы; `factcheck_prompts.py`/renderer не
   трогаются. Один писатель на файл сохраняется.
5. **Квоты инструкций.** Добавляются поля/правила, ничего не сокращается; запрет на
   искусственные квоты не нарушается.

---

## 5. Машиночитаемый блок

```json
{
  "artifact": "plans/features/fc-trust-01/evidence/fct-contract-decisions-2026-11-28/decisions.md",
  "role": "architect",
  "date": "2026-11-28",
  "base": {
    "deployed": "3a78484b92a6f3ba1273360e4a34de396dcf52f1",
    "candidate": "f6cd011e0ef73fdce9633185f7b2889c2bf7e3fe",
    "note": "relevant factcheck files identical between the two commits"
  },
  "human_gate": false,
  "q1_fct_113": {
    "variant": "c",
    "semantic_source": "existing temporal Analyst stage (no new LLM call)",
    "values": ["public_statement_attribution", "decision_status", "normative_state_on_date", "image_content", "unknown"],
    "structural_only": ["image_content", "public_statement_attribution"],
    "analyst_allowed": ["decision_status", "normative_state_on_date"],
    "validated_in": ["services/factcheck_service.py:2881-2896", "services/factcheck_service.py:2756-2790"],
    "measurable": "parts[].assertion_kind on four fixtures; closed set; structural precedence; unknown never guessed",
    "existing_tests": ["tests/test_fc_trust_s1_contract.py::TestFCT113AssertionKind", "tests/test_fc_trust_s1_contract.py::TestFCT113PropagationToAnalystAndVerdict", "tests/test_fc_trust_s1_contract.py::TestFCT113EndToEndPlanToParts"],
    "new_tests": ["tests/test_fc_trust_assertion_kind.py"]
  },
  "q2_fct_192": {
    "variant": "c",
    "deterministic": ["anchor/entity/number+unit basis (existing)", "year conflict (new, evidence profile only)", "verbatim quote containment against the cited passage (new)"],
    "semantic": "existing Analyst verdict (no new LLM stage)",
    "quote_field": "parts[].evidence_quotes {evidence_id: verbatim phrase}",
    "binding_field": "parts[].relation_binding = metric|quote|''",
    "invariant": "supported/refuted part requires a bound cited evidence; unbound -> insufficient_evidence; snippet_only cannot bind",
    "applied_in": ["services/search_aggregator.py:549-748", "services/factcheck_service.py:2832-2963"],
    "existing_tests": ["tests/test_fc_trust_retrieval.py::test_displayable_relation_always_has_basis", "tests/test_fc_trust_retrieval.py::test_assertion_type_from_passage_in_pipeline", "tests/test_fc_trust_retrieval.py::test_word_overlap_only_is_not_support_with_anchor_profile", "tests/test_fc_trust_retrieval.py::test_off_topic_candidates_do_not_reach_model_or_evidence"],
    "new_tests": ["tests/test_fc_trust_relation_binding.py"]
  },
  "rows": [
    {"req_id": "FCT-113", "sources": ["L00092", "L00093", "L00094", "L00095"], "now": "REVIEW", "target": "VERIFIED", "work": "residual S4 U1+U2"},
    {"req_id": "FCT-192", "sources": ["MAN-FCT-39"], "now": "REVIEW", "target": "VERIFIED", "work": "residual S4 U1+U2 + live replay"}
  ],
  "no_new_slice": true,
  "no_new_llm_stage": true,
  "no_instruction_quota": true,
  "map_progress_workflow_edited": false
}
```

---

## 6. Точные ссылки (blob `3a78484b9` / `f6cd011e0`, одинаковые)

* `services/factcheck_planner.py`: `341-388` (ASSERTION_KINDS, `_assertion_kind_for`),
  `390-452` (ClaimUnit), `498-561` (ClaimEvidence), `1429-1458` (anchor projection).
* `services/factcheck_service.py`: `2756-2790` (`_assertion_kind_for_part`),
  `2832-2963` (`merge_claim_coverage`, `_direct`, binding point),
  `2869-2873` (`_direct` snippet rule), `2881-2896` (part metadata),
  `2972-2984` (unknown+sensitive downgrade).
* `services/temporal_factcheck.py`: `684-743` (aggregate), `766-849`
  (`verdict_from_payload`, parts passthrough), `857-941` (validator parts),
  `1134-1212` (`TEMPORAL_ANALYST_SYSTEM`, schema).
* `services/search_aggregator.py`: `549-570` (ClaimRelevance), `600-610`
  (quoted fragment), `613-748` (`claim_relevance`, anchors, basis).
* `tests/test_fc_trust_s1_contract.py` (FCT-113), `tests/test_fc_trust_retrieval.py`
  (S3 relation).
* Owner: `plans/current_task.md:10828-10843`;
  `plans/owner_inputs/2026-11-28-delivery-reconciliation-and-release-overhead.md` §3.
