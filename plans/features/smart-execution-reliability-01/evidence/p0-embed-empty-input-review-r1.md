# P0-EMBED-EMPTY — независимое ревью r1 (R247-DEP-N1)

Предмет: ограниченный постдеплойный фикс «пустой ввод не является embed-запросом».
Прод не трогался: ни деплоя, ни мерджа, ни пуша, ни правок продукта/тестов. Единственная запись ревьюера — этот файл.

| | |
|---|---|
| Reviewer session | `ses_ded290e54ffeDajpYnv8dXRfcN` |
| Code candidate | `7686d6fcd1cfb25841681339ffb98856cdf6d25c` (tree `94b25fb2ff5d82ff0adccb7c2f45c907f0d8d13e`), parent `f2cb38c84` |
| Branch tip (evidence) | `8298c79ba1fdd037d915b7a6b801b0976e902d47` (tree `bd630e8d5bde557c382fc1c17972d1d3db9f4089`) |
| Base | `f2cb38c8412506261504b4000f7a7a53be143851` (tree `ecea51d7ee698f91e380ea08177e27e2df1243fe`), 2.58.247 |
| Delta | 3 файла, +279/−2: `services/summary_memory.py`, `services/mca_retrieval_context.py`, `tests/test_p0_embed_empty_input.py` |
| Прод-сигнал | `plans/features/unified-reply/evidence/release-2.58.247/deploy-2.58.247.md` §7, `open_signal.R247-DEP-N1` (11 × `LLM HTTP 400 ... embeddings`, 1 раз за 7 дней до релиза) |
| Границы приёмки | `plans/owner_inputs/2026-11-25-p0-acceptance-boundaries-amendment.md`, `AGENTS.md` «BOUNDED ACCEPTANCE AND LONG-TERM PRODUCT QUALITY» |

## Verdict (machine block)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "task": "P0-EMBED-EMPTY / R247-DEP-N1",
  "candidate": "7686d6fcd1cfb25841681339ffb98856cdf6d25c",
  "candidate_tree": "94b25fb2ff5d82ff0adccb7c2f45c907f0d8d13e",
  "branch_tip": "8298c79ba1fdd037d915b7a6b801b0976e902d47",
  "branch_tip_tree": "bd630e8d5bde557c382fc1c17972d1d3db9f4089",
  "base": "f2cb38c8412506261504b4000f7a7a53be143851",
  "base_tree": "ecea51d7ee698f91e380ea08177e27e2df1243fe",
  "base_version": "2.58.247",
  "changed_files": 3,
  "insertions": 279,
  "deletions": 2,
  "cause_verified": true,
  "classification": "pre_existing_path_more_traffic",
  "classification_verified": true,
  "classification_proof": "git diff 78abc866c..f2cb38c84 -- services/summary_memory.py services/embedding_control_plane.py services/llm_client.py = empty; summary_memory.py byte-identical 2.58.246 vs 2.58.247",
  "contract": {
    "no_empty_input_embedding_request_for_reported_path": "PASS",
    "honest_degradation_without_spurious_60s_cooldown": "PASS",
    "unchanged_behaviour_for_real_input": "PASS",
    "no_new_breaker_flag_retry_store_model_change": "PASS",
    "lanes_A_B_C_approvals_untouched": "PASS"
  },
  "tests": {
    "new_test_base_f2cb38c84": "6 failed, 2 passed (RED reproduced, exact blank payloads)",
    "new_test_candidate": "8 passed",
    "memory_related_26_files_candidate": "749 passed, 1 failed (pre-existing, identical on base)",
    "test_summary_memory_standalone": "79 passed on candidate and on base",
    "pre_existing_4_files": "candidate 41 passed / 5 failed == base 41 passed / 5 failed (same IDs)",
    "identical_failure_ids": [
      "tests/test_speech_p0_a2_memory.py::TestSelfEchoNotFactual::test_style_anchors_not_broken",
      "tests/test_memory_quality_contract_07.py::test_cron_path_creates_fact_and_links_edge",
      "tests/test_memory_quality_contract_07.py::test_subject_ref_resolves_for_world_knowledge",
      "tests/test_graphrag_rebuild_asap32.py::test_not_serviceable_warning_coalesced",
      "tests/test_asap5_graphrag_recovery.py::test_warning_coalesced_not_repeated",
      "tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year"
    ],
    "new_failures_on_candidate": 0
  },
  "base_red": {
    "payloads_seen_on_base": [[""], ["   \n\t "], [""], [""], [" \t "]],
    "blank_fact_vector_written_on_base": true,
    "result": "6 failed, 2 passed"
  },
  "mutations": [
    {"id": "M1", "change": "removed blank guard in MemoryManager._embed", "new_test": "8 passed (not discriminating)", "independent_probe": "adapter received [''], 1 vector returned", "killed_by": "choke-point probe", "restored": true},
    {"id": "M2", "change": "removed empty-query guard in period_fill_candidates", "new_test": "8 passed (not discriminating)", "independent_probe": "vector_leg='embed_unavailable', unavailable_reason='embed_unavailable' (dishonest outage)", "killed_by": "honesty probe", "restored": true},
    {"id": "M3", "change": "removed blank-row filter in both backfill loops", "new_test": "8 passed (not discriminating)", "independent_probe": "payload ['', '  \t ', 'вася любит чай'], processed=3, vec rows for blank ids 1,2", "killed_by": "mixed-backfill probe", "restored": true}
  ],
  "probes": {
    "candidate_empty_query_3leg_pool": "0 provider calls, rows [], no error",
    "candidate_blank_fact": "0 provider calls, written=false, text_only=1",
    "candidate_nonempty_query": "exactly 1 call ['кофе'], FTS fact returned",
    "candidate_period_fill_empty": "vector_leg='empty_query', vector_unavailable=null, unavailable_reason=null, 0 calls",
    "candidate_retrieve_empty": "status='empty', reason_code='retrieval_empty', 0 calls",
    "candidate_mixed_backfill": "payload ['вася любит чай'], processed=1, vec row only for non-blank id",
    "candidate_embed_choke_point": "[''] -> 0 calls/0 vectors; ['   \n\t '] -> 0/0; ['кофе',''] -> forwards ['кофе',''] (see F1)",
    "base_empty_embed": "adapter received [''] (blank reached provider)",
    "base_400_chain": "3 legs parked cooldown_s=60.0 -> EmbeddingRetriesExhausted -> next embed EmbeddingNoUsableCredential"
  },
  "blocking_findings": [],
  "nonblocking_findings": ["F1", "F2", "F3", "F4"],
  "backlog": ["B1"],
  "write_scope_violations": [],
  "reviewer_session": "ses_ded290e54ffeDajpYnv8dXRfcN"
}
```

## 1. Причина подтверждена по фактическому коду

Цепочка прочитана на `f2cb38c84`; номера строк ниже — проверенные:

1. `services/direct_chat_service.py:18188` — `query = getattr(message, "text", None) or ""`; далее `_rag_unified_rows(chat_id, query, ...)` (`:18219`, fallback `:18231`) → `_rag_unified_rows` определён на `:17269` → `_rag_retrieve` (`:17346/:17352/:17402/:17587`) → `_rag_retrieve` на `:17749` строит `RetrievalRequest(query=str(query or ""))` и вызывает `mca_retrieval_context.retrieve` (`:17787`).
2. `services/mca_retrieval_context.py:2760` `retrieve` проверяет только `request_reason_code` (`:1469`) — там валидация `purpose`/`limit`, пустой `query` допускается.
3. Векторный канал: `:3192` → `memory.retrieve_fact_candidates(chat_id, request.query, ...)` (`:3263`) → `summary_memory.py:6146/6152` (без проверки query) → `_search_graph_facts` (`:6355`) → без гарда `_embed([query], priority=_PRIO_QUERY)` (на base `:6380`); FTS-ветка рядом гардирует `match_query` (`:6410`), `fetch_golden_facts` гардирует query (`:6335`).
4. `_embed` (определён `:3392`) на base имеет только `if not texts: return []` (`:3401-3402`) → `[""]` проходит в `_embed_api` → `execute_embed` (`embedding_control_plane.py:2114`) → при непустом пуле `EmbeddingProviderAdapter.embed_batch` → `llm.embed_once` (`llm_client.py:3059`) → `POST /embeddings` с `input: [""]`.
5. HTTP 400 → `LLMError("LLM HTTP 400: <url>")` (`llm_client.py:1957`) → `EmbeddingExecutor._on_error` (`:1963`): ветки `code_defect`/`Auth`/`429` есть, для 4xx — нет → общая transport-ветка (`:2059-2063`) → `_park_transport_credential` (`:1891`) с `_PROVIDER_UNAVAILABLE_COOLDOWN_S = 60.0` (`:1435`).

Проба на base (пул из 3 фейковых credential'ов, адаптер бросает 400): адаптер получил `['']`; логи `embed transport error` + `embed leg unavailable ... cooldown_s=60.0` для primary/fallback_1/fallback_2 → `EmbeddingRetriesExhausted` → следующий реальный embed → `EmbeddingNoUsableCredential`. Это ровно та последовательность, что в проде (факты пишутся text-only).

Замечание к документу Builder: номера строк в его summary (`18056`, `17137`, `6380`, `3192/3263`) частью смещены на 10–130 строк относительно фактического base-файла (F4). Сама цепочка верна.

## 2. Классификация «pre-existing» подтверждена

```
git diff --stat 78abc866c..f2cb38c84 -- services/summary_memory.py services/embedding_control_plane.py services/llm_client.py
-> пусто (0 файлов)
git show 78abc866c:services/summary_memory.py  vs  f2cb38c84:services/summary_memory.py
-> байт-идентичны
```

Значит `_embed([query])`, `query = ... or ""` и гарды «только пустой список» не изменены релизом 2.58.247; релиз добавил медиа-трафик (лейн C) и тем повысил частоту редкого пути. Регрессией релиза не является.

## 3. Фикс минимален и не меняет реальный ввод

Прочитан весь дифф и все места вызова `_embed`:

* `_embed`: добавлены только `if not any(str(t or "").strip() for t in texts): return []` (лог с числом, R17) и `texts = list(texts)`. In-place мутаций `texts` в коде нет (grep по `texts.(append|pop|remove|clear|extend|insert)|texts.sort` — пусто), поэтому копия нейтральна; `_embed_api`, кэш и контрол-плейн для непустого текста не тронуты.
* `_search_graph_facts`: ранний `return []` для пустого query эквивалентен существующему FTS-фолбеку (`match_query` там тоже пуст). Побочно: пустой query больше не триггерит `_ensure_vec_retry()`; на восстановление vec это не влияет (у подсистемы свои тики/пути).
* `period_fill_candidates`: пустой query → `vector_leg="empty_query"` и `return []` до `_embed`; `_vector_unavailable_reason` (`mca_retrieval_context.py:3924`) относит код к бенигнным. Другие потребители `vector_leg` (`direct_chat_service`, `turn_trace`) — транзит строки, закрытого enum нет, так что новый код ломать нечего.
* `_save_graph_fact_embedding` / `_save_archive_embedding`: пустой факт → text-only через существующий `batch.text_only` / существующее молчаливое хранение в FTS/source.
* Backfill (оба цикла): пустые строки исключаются из batch до `zip(batch, vectors)` — выравнивание сохранено, `processed` считает только реально обработанные.
* Нет новых флагов, breaker'ов, retry-циклов, хранилищ, моделей, DDL, reason-code enum. Лейны A/B/C: изменений промптов, отбора кандидатов, факторных значений, identity/fingerprint нет.

## 4. Тесты: RED/GREEN и затронутые наборы

RED на `f2cb38c84` (подмена только двух сервисных файлов на base, тест остаётся кандидатским): **6 failed, 2 passed**; фактические payload'ы провайдеру: `['']`, `['   \n\t ']`, `['']`, `['']`, `[' \t ']`; blank-факт получил вектор (`written True`). GREEN на кандидате: **8 passed**. Совпадает с заявлением Builder.

Затронутые наборы (свой прогон, пофайлово, `-p no:cacheprovider`): 26 файлов, где упомянуты изменённые символы — **749 passed, 1 failed**; единственное падение `test_speech_p0_a2_memory.py::TestSelfEchoNotFactual::test_style_anchors_not_broken` **идентично падает на base**. `tests/test_summary_memory.py` — **79 passed** и на кандидате, и на base (standalone 11 с; в пофайловом драйвере один раз упёрся в 90-секундный лимит из-за конкуренции за ресурсы — артефакт измерения, не падение).

Четыре файла с уже известными pre-existing падениями (`test_memory_quality_contract_07`, `test_graphrag_rebuild_asap32`, `test_asap5_graphrag_recovery`, `test_vmq_mem_slice_b`): кандидат **41 passed / 5 failed** == base **41 passed / 5 failed**, одни и те же ID. Новых падений на кандидате: **0**.

## 5. Независимые контрпримеры (свои пробы, не тесты Builder)

Пул из трёх credential'ов (прод-конфигурация лег), граница замера — `EmbeddingProviderAdapter.embed_batch` (единственное место HTTP-POST):

| Проба | Кандидат | Base |
|---|---|---|
| пустой query → `_search_graph_facts` | 0 вызовов, `[]`, без ошибки | адаптер получил `['']` |
| blank факт → `_save_graph_fact_embedding` | 0 вызовов, `written=False`, `text_only=1` | вектор записан (`written=True`; в одном порядке вектор пришёл из кэша по нормализованному ключу, в RED-тесте — напрямую `[' \t ']`) |
| непустой query `кофе` | ровно 1 вызов `['кофе']`, FTS-факт найден | то же |
| `period_fill_candidates('')` | `vector_leg='empty_query'`, `vector_unavailable` не выставлен, `_vector_unavailable_reason=None` | вызов `['']` |
| `retrieve(query='')` | `status='empty'`, `reason_code='retrieval_empty'`, 0 вызовов | вызов `['']` |
| mixed backfill (`''`, `'  \t '`, `'вася любит чай'`) | payload только `['вася любит чай']`, `processed=1`, vec-строка только для непустого id | (M3) |
| точка перехвата `_embed` | `['']`→`[]`/0; `['   \n\t ']`→`[]`/0; `['кофе','']`→передаёт `['кофе','']` (F1) | `['']` → адаптер `['']` |
| 400 на непустом тексте (только base) | — | 3 леги `cooldown_s=60.0` → `EmbeddingRetriesExhausted` → следующий embed `EmbeddingNoUsableCredential` |

На кандидате после blank-сценариев реальный embed работает (1 вектор, без ошибки) — парковки нет.

## 6. Мутации (каждая откатывалась точно)

| ID | Изменение | Новый тест | Независимая проба | Убита |
|---|---|---|---|---|
| M1 | удалён blank-гард в `_embed` | 8 passed (не дискриминирует) | `_embed([''])` → адаптер получил `['']`, 1 вектор | пробой точки перехвата |
| M2 | удалён гард пустого query в `period_fill_candidates` | 8 passed | `vector_leg='embed_unavailable'`, `unavailable_reason='embed_unavailable'` — ложная недоступность провайдера | пробой честности |
| M3 | удалён фильтр пустых строк в обоих backfill-циклах | 8 passed | payload `['', '  \t ', 'вася любит чай']`, `processed=3`, vec-строки для пустых id | пробой mixed-backfill |

Вывод: новый тест дискриминирует четыре места вызова (query/period_fill/факт/архив), но не центральный гард, не код честности и не backfill-фильтр (F3). Поведение всех трёх написано верно — это долг покрытия, не дефект.

После каждой мутации — `git checkout HEAD -- <file>`; финально `git status --porcelain` пуст, `HEAD = 8298c79ba` (= ревьюнутый tip).

## 7. Находки

Блокирующих нет: контракт для заявленного пути выполнен, регрессий не найдено.

**F1 (BACKLOG_ONLY) — mixed batch всё ещё передаёт пустой элемент провайдеру.**
Гард в `_embed` срабатывает только если все элементы пусты. `_embed(['кофе',''])` передаёт `['кофе','']` (проба), т.е. в проде такой батч получит 400 и паркует ноги на 60 с. Источники смешанных батчей вне бэкфилла: `services/memory_maintenance.py:1139` (`_cluster_facts`) и `:1375` (`_glue_vec_dups`) — без фильтра пустых строк. Утверждение в evidence «только backfill может нести пустой элемент» неточно.
Доступность не доказана: нужна пустая строка `graph_facts.fact`; `save_typed_fact` пустые отклоняет (`database.py:5390-5392`), `_validate_fact` отклоняет пустые subject/predicate/object (`summary_memory.py:2025`), в проде таких строк не наблюдалось. Путь существовал до фикса и не ухудшён им.

**F2 (BACKLOG_ONLY) — `_embed` → `[]` для all-blank может дать IndexError в maintenance.**
`memory_maintenance.py:1146-1147` и `:1381-1382` индексируют `vectors[i]` вне `try` вокруг `_embed`. Если батч состоит целиком из пустых строк, теперь это `IndexError` вместо прежнего фолбека. Тики ловят `Exception` (`_tick_merge:560-566`, `_tick_review:568-572`) → пропуск прогона с WARNING, без потери данных. Требует состояния БД, которое ни один валидируемый писатель не создаёт.

**F3 (BACKLOG_ONLY) — тест не дискриминирует три из шести защит.**
M1/M2/M3 выживают при 8 passed. Добавить 3 кейса: `_embed([''])` → 0 вызовов; `period_fill('')['vector_leg'] == 'empty_query'` и `_vector_unavailable_reason is None`; mixed backfill → payload без пустых.

**F4 (BACKLOG_ONLY, документ) — номера строк в evidence смещены.**
`direct_chat_service.py:18056` вместо `18188`; `_rag_unified_rows:17137` вместо `17269`; `summary_memory` `_embed([query])` `:6380` вместо `6423`. На корректность фикса не влияет.

**B1 (за границами задачи, backlog) — 400 классифицируется как transport и паркует ногу на 60 с.**
Подтверждено кодом (`embedding_control_plane.py:1963-2063`) и пробой. Отдельное решение по 4xx-политике, в этот фикс не входит (так и заявлено Builder'ом).

## 8. Ограничения доказательств

* Живой провайдер не вызывался: 400-тело взято из деплой-журнала, механизм воспроизведён фейковым адаптером с тем же типом исключения.
* Продетекция фикса (медиа-сообщение без текста → нет `LLM HTTP 400`, нет cooldown) требует деплоя кандидата и в этом ревью не выполнялась.
* Пакетный прогон 26 файлов одной командой был прерван из-за остановки на конкуренции за ресурсы; заменён пофайловым прогоном с лимитом на файл + отдельными прогонами для base.

## 9. Команды

```
# классификация
git diff --stat 78abc866c..f2cb38c84 -- services/summary_memory.py services/embedding_control_plane.py services/llm_client.py   # пусто

# RED/GREEN
git checkout f2cb38c84 -- services/summary_memory.py services/mca_retrieval_context.py
py -3 -m pytest tests/test_p0_embed_empty_input.py -q -p no:cacheprovider   # 6 failed, 2 passed
git checkout HEAD -- services/summary_memory.py services/mca_retrieval_context.py
py -3 -m pytest tests/test_p0_embed_empty_input.py -q -p no:cacheprovider   # 8 passed

# затронутые наборы
py -3 -m pytest <26 файлов с упоминанием изменённых символов> -q -p no:cacheprovider   # 749 passed / 1 pre-existing
py -3 -m pytest tests/test_summary_memory.py -q -p no:cacheprovider                    # 79 passed (candidate == base)
py -3 -m pytest tests/test_memory_quality_contract_07.py tests/test_graphrag_rebuild_asap32.py tests/test_asap5_graphrag_recovery.py tests/test_vmq_mem_slice_b.py -q -p no:cacheprovider   # 41/5 == 41/5

# мутации и пробы: см. §5, §6 (после каждой — git checkout HEAD -- <file>)
git status --porcelain   # пусто
git rev-parse HEAD       # 8298c79ba1fdd037d915b7a6b801b0976e902d47
```
