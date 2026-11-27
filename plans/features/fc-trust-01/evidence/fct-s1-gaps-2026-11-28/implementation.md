# FCT-S1-CONTRACT — аддитивные разрывы FCT-112 и FCT-113 (Builder, 28.11.2026)

Ветка: `fix/fct-s1-contract-gaps-2026-11-28`
База: **выложенный `4cdd72e17ef418c3901497dcce717d53bda1a62f`** (2.58.263,
продукт `ed935443e`). Продуктовый кандидат (до evidence-коммита):
`c55b0ddb4ac4ec17ecb1acb195557bb9919f5142` (с учётом review r1 fix, §5.1).
Вход: `plans/features/fc-trust-01/evidence/fct-s1-contract-2026-11-28/contract-freeze.md`
sha256 `699110c81a1e7396b4856c0b5ee110ae7528499f0c5a8351bd659e3c760c9f80` (§4, §6.1, §6.2).

Карта, `progress_scope.json`, `workflow_state.md` не редактировались; дельта по
строкам — §7.

---

## 1. Что изменено (3 продуктовых файла, только аддитивно)

```
git diff <base>..HEAD --stat -- services handlers web config
 services/factcheck_orchestrator.py |  10 +-
 services/factcheck_planner.py      | 269 +++++++++++++++++++++++++++++++++----
 services/factcheck_service.py      |  70 +++++++++-
```

DDL Δ=0, новых флагов/гейтов/агентов/LLM-вызовов/второго контура нет. Успешный
путь не изменён (см. §5 обратная совместимость и §6 регрессии).

### 1.1 FCT-112 — контракт `ClaimUnit` (`services/factcheck_planner.py:327+`)

Добавлены поля с безопасными дефолтами (старые конструкторы и позиционные
вызовы работают без изменений):

| поле | дефолт | заполнение (детерминированное) |
|---|---|---|
| `subject` | `""` | единственная однозначная именованная сущность (`_entities`); при 0/2+ кандидатах — `""` (не угадываем) |
| `predicate` | `""` | unknown: обобщённого смыслового парсера нет, списки слов запрещены (owner §2.2) |
| `object` | `""` | unknown (то же основание) |
| `negation` | `None` | `True` при явной грамматической частице «не/ни» (кроме «не только»); иначе unknown, не `False` |
| `author` | `""` | `ClaimItem.author` (провенанс анцедента) через второй проход `_units_with_anchor_fields`; display-name никогда |
| `anchor_tg_message_id` | `None` | `ClaimItem.anchor_tg_message_id` / request-анкор предмета |
| `anchor_chat_id` | `None` | `ClaimItem.anchor_chat_id` / `subject_anchor_chat_id` (чат прогона) |
| `provenance` | `()` | `(("source",…),("from_glued_request",…),("assertion_kind",…),("assertion_signal",…),("origin",…),("anchor",tg/none),("author_known",yes/no))` — только структурные факты, без имён/текстов |
| `assertion_kind` | `"unknown"` | см. 1.2 |

`as_dict()` расширен аддитивно (старые ключи сохранены).

**Анкоры из ClaimUnit, а не параллельно.** Порядок в `_build_plan_inner`:
`build_claim_units` → `_claim_anchor_map` (существующий матчер, добавлен
`anchor_chat_id`) → `_units_with_anchor_fields` (заполняет поля части) →
`plan.claim_anchors = _anchor_rows_from_units(units)`. Форма строки анкора
сохранена (claim_id/anchor_tg_message_id/author/source/origin) + аддитивный
`anchor_chat_id`; `_claim_anchor_map` остаётся доступным для прямых вызовов,
матчинг общий (`_matching_item`), второй матчер не создан.

### 1.2 FCT-113 — единая ось `assertion_kind`

```python
ASSERTION_KINDS = ("public_statement_attribution", "decision_status",
                   "normative_state_on_date", "image_content", "unknown")
```

Заполнение (`_assertion_kind_for`) — только структурные признаки, без списков
фамилий/слов (owner §2.2 запрещает решение о смысле по лексикону):

1. явная подсказка уже установленного типа (`assertion_kind_hint`, значение из
   закрытого набора) — для значения `decision_status`/`normative_state_on_date`;
2. `claim_source_type ∈ {caption, ocr}` конверта → `image_content`;
3. сработал существующий tool атрибуции (`factcheck_attribution.detect_attribution_claim`,
   передаётся как `attribution_detected`) → `public_statement_attribution`;
4. иначе `unknown`.

Смысловое различие `decision_status` vs `normative_state_on_date` **не
выводится лексиконом**: значения оси существуют и переносятся, но
автоматический классификатор их не выдумывает (см. §8 ограничение).

Прохождение дальше:
* `orchestrator._run_inner` передаёт `claim_source_type=envelope.source_type` и
  `attribution_detected=(attribution is not None)` в `build_retrieval_plan`;
* `factcheck_service._temporal_user_payload`: каждая запись `<claim_parts>`
  получает `assertion_kind` (матч часть→ClaimUnit по ТЕЗИСУ без служебных
  обёрток `search_thesis_text`: у медиа-части префикс «Текст с изображения …»
  есть, у ClaimUnit — нет; нет однозначного матча → `unknown`);
* `merge_claim_coverage`: `parts[]` вердикта получают `assertion_kind`,
  `anchor_tg_message_id`, `author` (метаданные части);
* понижение: если `factual_verdict ∈ {supported, refuted, mixed}` и есть часть,
  у которой тип **важен и не установлен** (`assertion_kind == unknown` +
  `assertion_signal == "yes"` в provenance — структурный маршрут «цитата без
  атрибуции»), вывод понижается до `insufficient_evidence` с оговоркой
  `assertion_kind_unknown`. Обычный факт (`source=literal`) не затрагивается:
  его держит evidence, а не тип (иначе проверка фактов перестала бы подтверждать
  что-либо — см. тест-антирегрессию).

## 2. RED на базе `4cdd72e17` / GREEN на кандидате

### 2.1 Поведенческая проба (дискриминирующая)

`raw/probe_fct112_113.py`, запуск на базе и на кандидате:

| Наблюдение | база `4cdd72e17` | кандидат |
|---|---|---|
| поля контракта в `ClaimUnit` | отсутствуют все 9 | присутствуют |
| `unit.subject` | `<missing>` | `S&P` |
| `unit.author` / anchors | `<missing>` | `Аня` / `7712` / `-100777` |
| `plan.claim_anchors == projection(units)` | `False` | **`True`** |
| `assertion_kind` в `<claim_parts>` | `None` (ключа нет) | `"unknown"` (ключ есть) |

Логи: `raw/probe-base.txt`, `raw/probe-candidate.txt`.

### 2.2 Тесты

`tests/test_fc_trust_s1_contract.py` — 27 тестов (1 класс FCT-112, 3 класса
FCT-113). На базе файл не собирается (`AttributeError: ASSERTION_IMAGE_CONTENT`
при импорте — контракта нет), это зафиксировано в `raw/red-base-4cdd72e17.txt`;
на кандидате **25 passed** (до review r1 fix) и **27 passed** после него
(`raw/green-s1-contract.txt`, `raw/green-s1-contract-r1fix.txt`).

Ключевые проверки:
* FCT-112: дефолты unknown; заполнение subject/negation/provenance; author и
  anchors из item-провенанса; `claim_anchors == _anchor_rows_from_units(claims)`;
  display-name не становится автором (мутация M-S1-1);
* FCT-113: закрытый набор из 5 значений; атрибуция → public_statement (и НЕ
  decision/normative); caption/ocr → image_content; text/free_text → unknown;
  hint сохраняется; цитата без атрибуции → sensitive unknown; обычный факт — не
  sensitive; `<claim_parts>` и `parts` вердикта несут тип; positive при
  unknown+sensitive понижается; обычный/известный тип — не понижается.

## 3. Прогоны (смежные наборы)

| набор | результат | raw |
|---|---|---|
| `tests/test_fc_trust_s1_contract.py` | 25 passed (27 после review r1 fix, §5.1) | `green-s1-contract.txt` |
| 4 обязательных файла + S1-контракт | 178 passed | `green-final-178.txt` |
| acceptance + orchestrator/handlers/attribution/gate/renderer/service | 281 passed | `green-adjacent-acceptance.txt` |
| все 32 `tests/*factcheck*.py` | 670 passed | `green-broad-factcheck-32.txt` |

Все падения/пропуски отсутствуют; предупреждение `closed N leaked aiosqlite
connection(s)` — предсуществующее (появляется и на базе), не связано с диффом.

## 4. Обратная совместимость

* `ClaimUnit(claim_id=..., text=...)` и позиционные вызовы работают (новые поля
  — после существующих, с дефолтами).
* `as_dict()` только расширен; старые ключи на месте.
* `RetrievalPlan.claim_anchors` — тот же список словарей с теми же ключами
  (+`anchor_chat_id`); `_claim_anchor_map` сохранён для прямых вызывающих.
* `build_claim_units`/`build_retrieval_plan` — новые keyword-only параметры с
  дефолтами; старые вызовы не меняются.
* `merge_claim_coverage` — прежние правила понижения/агрегации не тронуты;
  добавлена одна защита для unknown+sensitive и три метаданных части.
* Публичный текст: renderer читает только известные ключи части — новые
  метаданные в ответ пользователю не попадают.

## 5. Честные ограничения (важно для ревью)

1. **`decision_status` / `normative_state_on_date` автоматически не
   классифицируются.** Owner §2.2 (plans/current_task.md:10835) прямо запрещает
   решение по спискам фамилий/слов («предложил», «январь», «нарисуй»), а
   детерминированного структурного признака «решение vs действующая норма» в
   текущем коде нет. Поэтому ось введена полностью (значения, валидация,
   перенос в `<claim_parts>`/`parts`, понижение), а автоматические значения —
   только attribution/image; для двух остальных тип остаётся `unknown` до
   семантической стадии (S4), которой в этом лейне нет по условию.
2. **Глобальное понижение при любом `unknown` не реализовано намеренно:** так
   любой обычный факт («96 линий PCIe») навсегда перестал бы подтверждаться.
   Понижение ограничено структурным маркером «тип важен» (`assertion_signal`,
   цитата без атрибуции) — это сохраняет смысл FCT-113 и не ломает продукт.
   Если Orchestrator считает обязательным буквальный глобальный вариант —
   это отдельное продуктовое решение (регрессия обычных проверок).
3. `predicate`/`object` остаются unknown: без семантического парсера их
   заполнение было бы догадкой (запрещено acceptance строки).
4. `merge_claim_coverage`/`<claim_parts>` живут в `factcheck_service.py`
   (S4-файл), но изменены ТОЛЬКО аддитивно под FCT-113 (ось + метаданные +
   защита); семантика FCT-192 (EvidenceMap/verdict basis) не менялась.

## 5.1 Review r1 fix — RV-S1-01 / B-2 (28.11.2026)

Ревью r1 (`review-r1/review-r1.md`, sha256 `3fd3b9a35ed81185…`) вернуло
NEEDS_FIXES: `_units_with_anchor_fields()` переносил из `_claim_anchor_map`
`author`/`anchor_tg_message_id`/`anchor_chat_id`/`origin`, но **не `source`**.
Для request-origin части `_claim_anchor_map` ставит `source="user_request"`, а
проекция `_anchor_rows_from_units` читала `provenance["source"]`, оставшийся
пустым от `build_claim_units` → регрессия поля (база `4cdd72e17` отдавала
`"user_request"`) и противоречие `origin=user_request` при пустом `source`.

**Фикс (минимальный):** в `_units_with_anchor_fields` непустой
`row["source"]` переносится в `provenance["source"]`; пустой не затирает уже
известный source части. Других изменений поведения/вердикта нет.

**RED/GREEN (дискриминирующие):**

| прогон | результат | raw |
|---|---|---|
| новый литеральный тест на версии ДО фикса (`56e3d1240` planner) | **1 failed** — `assert '' == 'user_request'` | `raw/red-prefix-56e3d1240.txt` |
| база `4cdd72e17` (parity-проба) | `source='user_request'`, `origin='user_request'` (поле было корректным — доказывает, что это регрессия кандидата) | `raw/probe-request-source-base.txt` |
| кандидат после фикса (`c55b0ddb4`) | `source='user_request'` + `anchor_chat_id`, provenance `source/origin` согласованы | `raw/probe-request-source-candidate.txt` |
| S1-набор после фикса | **27 passed** | `raw/green-s1-contract-r1fix.txt` |

**Тесты:** добавлен `test_request_origin_anchor_keeps_source_user_request`
(литеральные значения: `claim_id`, `anchor_tg_message_id=55`, `author`,
`source=="user_request"`, `origin`, `provenance.source/origin/anchor`) и
`test_request_origin_anchor_records_chat` (аддитивный `anchor_chat_id`).
Тавтологичный `test_claim_anchors_are_projection_of_claim_units` (B-2) заменён
сравнением с **литерально заданными** ожидаемыми строками (оба material-ряда:
id/anchor/chat/author/source/origin).

**B-1 не исправлялся** (по указанию ревью): plan-level `assertion_kind`
помечает и части запроса в mixed-прогоне; вердикт не искажается (такие части
не `assertion_sensitive`), это S4-точность per-unit — зафиксировано как
backlog.

**Новый продуктовый кандидат:** `c55b0ddb4ac4ec17ecb1acb195557bb9919f5142`
(поверх `56e3d1240`).

**Повторные прогоны после фикса:** S1-контракт 27 passed; обязательные
5 файлов (`test_fc_trust_retrieval`, `test_fc_trust_target`,
`test_factcheck_p0_fc`, `test_factcheck_context_cfg06`,
`test_factcheck_post_release_w1`) — **191 passed**; acceptance + оркестратор/
handlers/attribution/gate/renderer/service — **281 passed**; все 32
`tests/*factcheck*.py` — **670 passed**.

## 6. Воспроизведение

```
# база (чистый worktree 4cdd72e17) + тестовый файл кандидата:
python -m pytest tests/test_fc_trust_s1_contract.py -q      # collection error (нет контракта)
python probe_fct112_113.py                                   # поля missing, anchors != projection

# кандидат:
python -m pytest tests/test_fc_trust_s1_contract.py -q       # 27 passed (после review r1 fix)
python -m pytest tests/test_fc_trust_retrieval.py tests/test_fc_trust_target.py \
                 tests/test_factcheck_p0_fc.py tests/test_factcheck_context_cfg06.py -q
python probe_fct112_113.py                                   # поля заполнены, anchors == projection
```

## 7. Дельта по строкам карты (предложение; карту не правил)

| req_id | source_id | было → стало | evidence.ref |
|---|---|---|---|
| FCT-112 | MAN-FCT-30 | REVIEW → **VERIFIED** (RV-S1-01 закрыт, §5.1) | этот файл §1.1/§2/§5.1, `raw/probe-*.txt`, `raw/probe-request-source-*.txt`, `raw/green-s1-contract-r1fix.txt` |
| FCT-113 | L00092 | REVIEW → **REVIEW (структурный разрыв закрыт)** | этот файл §1.2/§2, `raw/green-s1-contract-r1fix.txt` |
| FCT-113 | L00093 | REVIEW → **REVIEW (структурный разрыв закрыт)** | то же |
| FCT-113 | L00094 | REVIEW → **REVIEW (структурный разрыв закрыт)** | то же (+ ограничение §5: авто-классификация normative) |
| FCT-113 | L00095 | REVIEW → **REVIEW (структурный разрыв закрыт)** | то же (+ авто-классификация image_content) |

Почему FCT-113 остаётся REVIEW, а не VERIFIED: ось, валидация, перенос в
`<claim_parts>`/`parts` и понижение реализованы, но **автоматически**
присваиваются только `public_statement_attribution` (существующий tool) и
`image_content` (source_type). `decision_status`/`normative_state_on_date`
требуют семантического решения, а лексиконный классификатор прямо запрещён
owner §2.2 (plans/current_task.md:10835) — без S4-источника они честно
остаются `unknown`. Промоушен строки в VERIFIED — решение Orchestrator/
Reviewer; при требовании авто-классификации нужен семантический источник (S4),
а не список слов.

## 8. Артефакты `raw/`

`probe_fct112_113.py`, `probe-base.txt`, `probe-candidate.txt`,
`red-base-4cdd72e17.txt`, `green-s1-contract.txt`,
`green-mandated-four.txt`, `green-adjacent-acceptance.txt`,
`green-broad-factcheck-32.txt`, `green-final-177.txt`,
`diff-product-stat.txt`, а также review r1 fix:
`probe_request_source.py`, `probe-request-source-base.txt`,
`probe-request-source-candidate.txt`, `red-prefix-56e3d1240.txt`,
`green-s1-contract-r1fix.txt`, `green-mandated-five-r1fix.txt`,
`green-adjacent-r1fix.txt`, `green-broad-32-r1fix.txt`.
