# Reviewer R1 — P0 DREAM-LOOP-BLOCK (production-инцидент 2026-11-28)

- Дата: 2026-11-28. Reviewer правок не вносил.
- Кандидат: product `e30ae12bf0a6fff5f7eac7bfaea400175dd55c52`; ветка `fix/p0-dream-loop-block-2026-11-28`;
  tip `028dcf637f7927231352e9b876dc1aa1ebde3852` (после product — только evidence).
- База: `6d97c02d8` (2.58.269); ancestor true. Worktree чистый до/после.
- Дельта: ровно 2 файла — `services/summary_memory.py` (+43/−3) и
  `tests/p0_dream_loop/test_no_event_loop_block.py` (+156). DDL/флагов/LLM/публичного кода нет.
- Инцидент: `plans/features/p0-dream-loop-block-01/source-2026-11-28.md` (lag_ms=728 994, стек
  `dream_worker → … → _knn_graph_facts → _mmr_select → _cosine`).
- Evidence: `.../evidence/fix-2026-11-28/implementation.md`
  sha256 `64f8591f8ab69838fd721b21c439926072716ecfd4d495b3eb47bf5370ef7fc9` (подтверждён).

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

Причина P0 устранена: CPU-bound MMR больше не исполняется на event loop; идентичность выбора
сохранена; при исчерпании бюджета — детерминированный частичный результат с явной пометкой.
Остаточное ограничение (поток продолжает считать после таймаута) зафиксировано как backlog.

## Независимая проверка механизма (свой probe, не тесты Builder'а)

Синтетика: 1200 кандидатов, limit=60, dim=48.

```
SYNC    | dur=5.67s | n=60 | first=[0, 8, 13, 4, 11]
OFFLOOP | dur=5.77s | ticks=185 | identical=True
BUDGET  | dur=0.000s | ticks=2 | n=60 | partial_by_rel=True | stats={'mmr_budget_exhausted': 1}
INLINE  | ticks=1 (loop blocked by sync MMR)
```

- **Loop свободен:** за 5.8 c off-loop отбора loop прокрутил 185 тиков (шаг 5 мс); тот же отбор,
  вызванный синхронно, даёт 1 тик — воспроизводит механизм инцидента.
- **Идентичность:** off-loop результат побайтово равен синхронному `_mmr_select` (тот же код в
  потоке), сам `_mmr_select` не изменён (диф — только обёртка/вызовы).
- **Бюджет:** при `timeout=0.01` возврат мгновенный, 60 элементов = точный top-by-rel (как non-MMR
  ветка), `stats["mmr_budget_exhausted"]=1`, WARNING без текстов фактов; loop тикал. Данные/векторы
  не мутируются (`_mmr_select` работает с `list(sims)`).

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `pytest tests/p0_dream_loop -q` | **4 passed** (17.78 s) |
| 2 | `test_summary_memory` + `test_dream_worker` + `test_graphrag_memory` + `test_asap44_graphrag_batch_breaker` | **296 passed** (26.39 s) |
| 3 | RED: база `6d97c02d8` + новый тест | **4 failed** — совпадает с Builder |
| 4 | Негативный контроль: `_mmr_select_offloop` вызывает sync `_mmr_select` до `to_thread` | **2 failed** (`test_heavy_mmr_does_not_block_event_loop`, `test_budget_returns_partial_with_explicit_marker`), 2 passed; файл восстановлен |

Других вызовов `_mmr_select` в сервисах нет (grep) — оба места `_knn_graph_facts` переведены на
off-loop; deep-путь (`retrieve_fact_candidates`) использует их же.

## Честность ограничения (ответ на п.6)

Бюджет ограничивает **ожидание**, а не саму работу: `asyncio.wait_for(asyncio.to_thread(...))` при
таймауте отменяет ожидание, но поток продолжает считать до конца (в инциденте это были бы минуты,
потребляя одно ядро и GIL-срезы). Для P0-симптома («HTTP и Telegram не отвечают») это приемлемый
минимальный фикс: loop тикает, I/O обслуживается, процесс не зависает целиком. Но причина
(патологическая сложность `_mmr_select` на больших `fetch_k`/`limit`) остаётся — нужен отдельный
follow-up (см. B-1/B-2).

## Findings

### B-1 — BACKLOG_ONLY: поток MMR не отменяется и удерживает default executor
После таймаута поток продолжает работу. Дополнительно `bot.py` использует `asyncio.run(main())`, а
`asyncio.run` при завершении ждёт `shutdown_default_executor()` — рестарт/деплой во время долгого
MMR может задержаться до завершения потока (systemd добьёт по `TimeoutStopSec`). До фикса процесс в
этот момент вообще не отвечал, так что это не регрессия, но стоит учесть в деплое и follow-up.

### B-2 — BACKLOG_ONLY: ограничить саму работу, а не только ожидание
Рекомендация: cap `fetch_k`/`limit` для deep-sleep (или early-exit/инкрементальный MMR), чтобы сам
отбор не мог длиться минуты; тогда бюджет станет страховкой, а не единственной границей.

## Ограничения доказательств

- Проверено на синтетике (1200×48) и на тестах; прод-трейс dream-воркера не воспроизводился.
- Замеры loop-тиков зависят от машины; важен контраст 185 vs 1 тик, а не абсолютные числа.
- Временный base-worktree создан штатно и удалён без `--force`; worktree кандидата чистый.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`. Фикс минимален, идентичность выбора сохранена, бюджет и пометка
честные; B-1/B-2 — backlog для устранения корневой стоимости отбора.