# P0 — deep-sleep memory selection blocked the event loop (fix, 28.11.2026)

Ветка: `fix/p0-dream-loop-block-2026-11-28`
База: выложенный **`6d97c02d8a4830c5824cc9c39db311373f953b6d`** (2.58.269).
Продуктовый кандидат (до evidence-коммита):
**`e30ae12bf0a6fff5f7eac7bfaea400175dd55c52`**.

Источник: `plans/features/p0-dream-loop-block-01/source-2026-11-28.md`
(инцидент: `loop_lag=728994 мс`, HTTP/Telegram не отвечали; stack —
`dream_worker → mca_dream_history.select_historical_candidates →
summary_memory.retrieve_fact_candidates → _search_graph_facts →
_knn_graph_facts → _mmr_select → score → _cosine`).

Карты/`progress_scope`/`workflow_state` не редактировались.

---

## 1. Причина и фикс

**Причина:** чистый CPU-цикл жадного MMR (`_mmr_select` + `_cosine` по
float-векторам) исполнялся прямо в asyncio-loop. Пока он считался, loop не
мог обработать HTTP/Telegram/тик планировщика — до минут на большом наборе.

**Фикс (`services/summary_memory.py`, только `_knn_graph_facts`-выбор):**

* `_mmr_select_offloop(sims, limit, lam, *, stats=None, timeout=None)` —
  тот же `_mmr_select` исполняется через `asyncio.to_thread` (executor);
  результат возвращается ровно тем же набором и порядком;
* оба фактических места выбора в `_knn_graph_facts` (historical и operative)
  переведены на него; данные/лимиты/порядок не менялись;
* **честный бюджет**: `_MMR_SELECT_TIMEOUT_SECONDS = 5.0`; при исчерпании —
  детерминированный частичный результат (top-by-rel, прежний non-MMR порядок),
  WARNING с числами (без текстов фактов) и явная пометка
  `stats["mmr_budget_exhausted"] = 1`. Поток доработки не имеет side effects
  (только вычисление), loop его не ждёт.

**Проверка прочих тяжёлых вызовов deep-пути (задача 3):** `mca_dream_history.
select_historical_candidates`/`_fetch_fact_candidates` — `await`
`retrieve_fact_candidates` (единственный доказанный блокирующий участок,
stack); остальные шаги — async DB/IO и ограниченные по размеру пула циклы
(`build_topic_packets`, возраст/дедуп). Других доказанных синхронных
много-минутных вызовов в этом пути нет; код не переписывался.

Публичное поведение, выбор данных, DDL, флаги и LLM-стадии не менялись.

## 2. Числа RED / GREEN (синтетика)

| Метрика | База `6d97c02d8` | Кандидат `e30ae12bf` |
|---|---|---|
| loop ticks за 400 мс при тяжёлом отборе (200 фактов × 64, limit 60) | **1** (loop занят целиком) | **14** |
| MMR большого набора (300 × 128, limit 120) | **10.62 c** синхронно на loop | 10.65 c в потоке, loop тикает |
| Идентичность выбора | — | `same=True` (полное совпадение) |
| Бюджет (timeout 0.05 c на медленном MMR) | — | частичный top-by-rel, `mmr_budget_exhausted=1`, <0.3 c |

Raw: `raw/timing-mmr-base.txt`, `raw/timing-mmr-candidate.txt`,
`raw/red-timing-base.txt`, `raw/green-timing-candidate.txt`.

## 3. Тесты

Новый `tests/p0_dream_loop/test_no_event_loop_block.py` — **4 теста**:
1. тяжёлый MMR через реальный `_knn_graph_facts`: loop тикает (RED на базе:
   `ticks=1`; GREEN: `ticks=14`), `mmr_budget_exhausted` отсутствует;
2. выбранный набор **идентичен** синхронному `_mmr_select`;
3. бюджет: медленный MMR → частичный top-by-rel + явная пометка, без зависания;
4. пустой/маленький набор — прежнее поведение.

| Прогон | Результат | raw |
|---|---|---|
| новый файл на базе | **4 failed** (`ticks=1`; wrapper отсутствует) | `raw/red-base-6d97c02d8.txt` |
| новый файл на кандидате | **4 passed** | `raw/green-timing-candidate.txt` |
| `test_summary_memory`, `test_dream_worker`, `test_asap8_v6_p1_d09_dream`, `test_asap8_v6_wa1_dream_hours`, `test_dream_belief_bot_provenance`, `test_dream_persona_traits`, `test_dream_prompts`, `test_graphrag_memory`, `test_graphrag_database`, `test_belief_decay`, `test_history_relevance` | **445 passed** | `raw/green-memory-dream-set.txt` |
| финальный набор (+ новый файл + `test_fc_trust_verdict`) | **473 passed** | `raw/green-final-set.txt` |

## 4. Ограничения

1. Python-поток делит GIL: loop отзывчив (тикает), но во время очень долгого
   MMR CPU остаётся занят; это устраняет много-минутную блокировку, а не
   делает расчёт бесплатным. Полный уход в process-pool не вводился.
2. При срабатывании бюджета выбирается детерминированный top-by-rel вместо
   MMR-диверсификации — это явно помечается (`stats`/WARNING) и является
   частичным результатом, а не тихой подменой.
3. Живой прод-прогон deep-sleep не выполнялся; проверка — синтетический
   детерминированный контур.

## 5. Воспроизведение

```
# база (чистый worktree 6d97c02d8) + новый тест:
python -m pytest tests/p0_dream_loop/test_no_event_loop_block.py -q   # 4 failed
# кандидат:
python -m pytest tests/p0_dream_loop/test_no_event_loop_block.py -q   # 4 passed
python -m pytest tests/p0_dream_loop/test_no_event_loop_block.py \
  tests/test_summary_memory.py tests/test_dream_worker.py \
  tests/test_graphrag_memory.py tests/test_belief_decay.py \
  tests/test_history_relevance.py tests/test_fc_trust_verdict.py -q    # 473 passed
```

## 6. Артефакты `raw/`

`red-base-6d97c02d8.txt`, `green-timing-candidate.txt`,
`red-timing-base.txt`, `timing-mmr-base.txt`, `timing-mmr-candidate.txt`,
`green-memory-dream-set.txt`, `green-final-set.txt`.
