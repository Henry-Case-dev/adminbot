# TIME-03 r5 probe - localization of missing `fact:1723`

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, +12:00 (UTC+12). Режим: read-only; единственный артефакт - этот файл.
Без SSH, production, деплоя, коммита, release. VERIFIED не присваивался.

```json
{
  "localization": "fact:1723 is not in the retrieved period pool; it is also a one-stem, source-less reference fact",
  "verdict": "HARNESS_REFERENCE_FIX",
  "product_change": "none recommended",
  "candidate": "da7908982d0b36ff677f57f17c631ebf2585a870",
  "evidence": "73c2526d1",
  "harness": "cef4ebce3c3d443eac14bc5b08a43438a051945d",
  "baseline": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "fact_1723": {
    "year": 2022, "status": "confirmed", "origin": "history_import",
    "weight": 0.3, "importance": 2, "tg_message_id": null,
    "source_ids": null, "derived_no_tg": true,
    "fact": "Слушай предлагает перевести деньги в биткоине в связи с волной продаж"
  },
  "primary_cause": "outside top-k FTS/period pool",
  "secondary_causes": ["2-stem threshold would reject it if present", "no source message for episode anchor"],
  "not_causes": ["R4-F0 current-only base gate", "8-slot anchor cap", "episode cap", "period-append rank reached"],
  "minimal_fix": "harness reference: use source-backed 2022 message anchor (kind=message) and assert retrieval reachability",
  "safe_without_full_rereview": true
}
```

## 1. Что именно проверено

| Объект | Значение |
|---|---|
| Evidence | `plans/features/vmq-onto-01/evidence/mem07/time03-scenarios/run-0fce97a14-r5-probe/`, commit `73c2526d1` |
| Candidate | `da7908982` (`vmq/time03-r5`) |
| Baseline | `0fce97a14` |
| Harness | `cef4ebce3`, schema 2 |
| S2/S3 result | fail: `required_fact_recall=0`, missing `fact:1723`; episodes 2025/2026 |
| S4 result | critical pass: `fact:18330` any-of 1/1, temporal 1/1, `stale_history.unlabeled=0` |
| S2/S3 period | `pool=16`, `kept=8`, `dropped_subject=8`, `breadth_used=2`, final `row_years={'2026':10}` |
| Baseline S2/S3 | `period.pool=0`, base 10x2026, same missing fact |

Проверка fact row выполнена на read-only локальной копии `adminbot-postmigration-2026-10-29/local_database.db` (тот же chat, тот же `fact:1723`; production snapshot reference metadata: `id=1723, year=2022, status=confirmed, origin=history_import, tg=null, derived_no_tg=true`).

## 2. Факт `fact:1723`

Строка `graph_facts`:

```text
id=1723
fact="Слушай предлагает перевести деньги в биткоине в связи с волной продаж"
message_timestamp=1670595487 (2022)
status=confirmed
origin=history_import
weight=0.3, importance=2
tg_message_id=NULL
source_ids=NULL
```

`mca_source_refs` для `fact:1723` содержит только `entity_type=graph_fact`, `source_ref_id=1483`, `resolution=resolved`; `tg_message_id=NULL`, `source_record_id=NULL`. То есть **resolvable message source отсутствует**: `_episode_anchor_of_fact_row` (`services/direct_chat_service.py:962`) получает raw fact row без `item_id`/`tg_message_id` (meta `item_id` был бы `fact:1723`) и возвращает `(None, None)`. Факт может быть только fact-row, не episode anchor.

## 3. Почему факт не доставлен

### 3.1 Он не входит в top-k period pool

- Продукт для period retrieval вызывает `_rag_retrieve` с `_RAG_PERIOD_POOL=32` (`services/direct_chat_service.py:15003`, `:15288-15298`).
- `MemoryManager._search_graph_facts` (`services/summary_memory.py:6147`) читает `search_graph_facts_fts(..., limit * 2)`; SQL `ORDER BY graph_facts_fts.rank LIMIT ?` (`services/database.py:11305`). Для `limit=32` это top-64 по FTS rank.
- На read-only копии для запроса с terms `["работ","зарплат","деньг"]`:
  - `fact:1723` matches только `деньг*`; `работ*`/`зарплат*` - false;
  - его FTS `rank=-4.685`; **201 фактов имеют лучший rank**; он далеко за пределами top-64.
- Поэтому в period pool (`pool=16`) его нет; `dropped_subject=8` - это другие строки, которые были в pool, но не прошли 2-stem. `fact:1723` не дошёл даже до `select_period_rows`.

Итог: **первичная причина - retrieval/top-k pool, а не 2-stem, cap или rank**.

### 3.2 2-stem threshold - вторичный блокер

Даже если бы факт вошёл в pool, `select_period_rows` (`services/mca_retrieval_context.py:763`, threshold `:928`) требует `period_subject_shared >= 2` (`PERIOD_MIN_SHARED_STEMS=2`, `:527`).

- query stems: `говори`, `деньг`, `зарплат`, `помниш`, `работ`, `темы`;
- fact stems: `биткоин`, `волн`, `деньг`, `перевест`, `предлагает`, `продаж`, `связ`, `слушай`;
- shared = **1** (`деньг`).
- Поэтому факт был бы в `dropped_subject`, а не в `kept`, если бы он попал в pool. Это соответствует owner-принципу «тот же предмет, не то же слово»; факт 1723 - money-only, не work/salary.

### 3.3 R4-F0, cap и episode cap не являются причиной

- S2/S3 - historical/research (`plan_act=research`, `intent=none`); R4-F0 gate (`:11380`) отбрасывает current base rows, но `fact:1723` не base row (base 10 - 2026), и period-fill path не режется этим gate.
- 8-slot anchor cap не применяется: факт не дошёл до anchors.
- Episode cap 2/3 не применяется: у факта нет source message, он не может стать episode anchor; кандидат в episode pool вообще не появляется.
- Period-append rank не применяется: факт не в `accepted`, потому что не в pool.

### 3.4 S3 `fact:14349` - аналогичный money-only факт

`fact:14349` (2026) имеет текст про мероприятие/деньги; query terms снова делят только `деньг` (1 stem), поэтому при попадании в pool он также отбрасывается 2-stem threshold. Это объясняет, почему S3 missing и 2026 fact 14349, хотя 2026 rows в pool есть.

## 4. Сравнение с S4 `fact:18330`

`fact:18330` (2026) - `chat_history`, weight 0.5, importance 5, text про сервер/скорость. S4 query `"что сейчас с вайпом и сервером?"`; факт делит `сервер` (1 stem), но **current leg** (`_rag_unified_rows:15120`) не применяет 2-stem threshold: он фильтрует `confirmed`/not-expired, архивированные исключает, делает evidence-rank и добавляет до 3 фактов. Поэтому 18330 доставлен: S4 `required_fact_recall=1/1 any-of`, temporal 1/1, stale 0. Это доказывает, что отсутствие 1723 - не общий fact-render дефект; это period path (top-k + 2-stem), а не current leg.

## 5. Baseline и reference

- Baseline `0fce97a14`: period pool 0, base 10x2026, fact 1723 отсутствует; S2/S3 fail.
- Candidate r5: period pool 16, но все финальные rows 2026; 1723 отсутствует; fail. Это не регрессия r5, а pre-existing retrieval/reference gap.
- `REFERENCE-VALID` проверяет direct row existence/status/year/FTS (`time03_scenarios.py:654`, `:673`, `:759`), но **не проверяет top-k reachability**. `query_terms_present` проверяет, что query содержит terms, а не что fact делит >=2 stems. Поэтому `fact:1723` может быть REFERENCE-VALID и одновременно недостижим для продукта.
- `_make_ref` (`time03_scenarios.py:168`) для S2/S3 (`:311`, `:321`) по умолчанию `kind="any"` и `_pick(facts) or _pick(messages)`: сначала берётся fact. `_select` (`mem07_lib.py:606`) сортирует facts по weight/importance/id; 2022 facts имеют низкий weight (0.3/2), и выбирается `id=1723`; reachability/2-stem/source не учитываются. В S2/S3 reference попадает source-less one-stem fact вместо доступного 2022 message anchor (в reference counts 2022 messages=16).

**Вывод:** причина - **harness/reference**, а не недостающий product threshold. Reference выбрал недостижимый, слабый по subject и source-less fact; product retrieval/2-stem работает по owner-принципам. Понижать `PERIOD_MIN_SHARED_STEMS` или расширять pool ради 1723 нельзя: это добавит money-only шум и не даст 2022 episode.

## 6. Минимальный fix и targeted test

### Рекомендуемый (harness-only, smallest)

В `time03_scenarios.py:311` и `:321` для S2/S3 передать `kind="message"`:

```python
ref = await _make_ref(builder, "s2_old_story", [old_year],
                      e1["topic"][1], mode="year", kind="message")
ref3 = await _make_ref(builder, "s3_change", sorted(set(years)),
                       e1["topic"][1], mode="year", kind="message")
```

`_make_ref(kind="message")` использует `_message_anchors` (`mem07_lib.py:543`), выбирает 2022 message с `row:`/`msg:`/`tg` provenance; `required_fact_recall` переходит на message-universe, а `episode_completeness` получает source-backed 2022 anchor. Fact 1723 больше не является required anchor; он остаётся диагностическим fact row. Дополнительно (одна функция `validate_reference`) добавить reachability: выбранный anchor должен присутствовать в фактическом product period/episode candidate pool; иначе `not_executed`, не fail продукта.

Если нужен product fix вместо reference: потребуется **bounded history_import retrieval** + отдельное правило threshold для source-less facts, то есть не one-line и риск шума; это не рекомендуется и требует отдельного review.

### Targeted test

В `tests/test_time03_scenarios_smoke.py` добавить кейс:

- snapshot содержит 2022 fact с 1 shared stem и `tg=null`, и 2022 message с тем же topic;
- S2/S3 reference builder выбирает **message** anchor (`row:`/`msg:`), `expected_years=[2022]`, `anchor_kind=message`;
- `fact:1723`-подобный one-stem/source-less fact не выбирается;
- `required_fact_recall` universe = message и reference `REFERENCE-VALID` (с reachability);
- no fabricated refs.

Тест harness-only; product tests не меняются.

## 7. Safe without full re-review?

**Да, если менять только harness/reference** (`time03_scenarios.py`/`mem07_lib.py` + smoke test): product surface не меняется; достаточно `test_time03_scenarios_smoke.py` + targeted S2/S3-only probe. **Нет, если менять product retrieval/threshold**: это новый behavior, требует отдельного targeted review и может нарушить owner-принцип anti-noise.

## 8. Final S2/S3-only probe

Same snapshot/chat/config; baseline `0fce97a14`, candidate `da7908982`, harness corrected (`kind=message` + reachability), schema 2. Expected:

- `REFERENCE-VALID` true for S2/S3, selected 2022 message anchor source-backed; `NO-FABRICATED-REFS`, unresolved 0.
- Candidate delivers the corrected 2022 anchor (payload refs or episode span) and a 2022 complete span; `temporal_correctness` includes 2022; no later-year-only substitution; `episode_completeness` 2022.
- S4 stays critical pass: fact 1/1 any-of, temporal 1/1, stale unlabeled 0, no archived-as-current.
- If the corrected message anchor is still not delivered, localize the product message/period path; do not lower the 2-stem guard and do not force fact 1723.
- No full 7/7; S1/S5/S6/S7 remain backlog.

## 9. Limitations

- Production snapshot is not local; fact fields/text were read from the read-only 2026-10-29 backup, same chat/fact id; production reference metadata matches id/year/status/origin.
- Schema-2 JSON does not emit period pool row ids; the top-k exclusion is established by the product's `limit*2=64` SQL and the fact's FTS rank/201 better rows, plus candidate pool 16 and zero 2022 final rows.
- No product/map/status edits; no commit; no VERIFIED or release claim.
