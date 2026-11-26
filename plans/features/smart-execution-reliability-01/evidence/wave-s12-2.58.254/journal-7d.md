# Journal-факты на 2.58.254 (7 дней) + неизменность настроек

- **Окно журнала:** `journalctl -u admin_bot --since "-7 days"` (сервер UTC,
  снято 2026-11-26T22:41–22:48Z).
- **Только чтение;** фильтры — `awk`/`grep`/`sed` по потоку, без сохранения
  полного журнала.
- Все счётчики ниже — количество **строк**, не событий: журнал может писать
  несколько строк на событие.

## 1. Провайдер и таймауты

```
llm401=0 llm402=229 llm400=11 insufficient_balance=115 invalid_key=0 deadline_exceeded=2 knn_partial=1
```

- `402`/`insufficient_balance` — реальный отказ провайдера по балансу в окне
  (подтверждает внешний блокер волны, см. `provider-probe.md`).
- `deadline_exceeded` встречается **2 раза** за 7 дней, то есть не является
  универсальным объяснением неполных прогонов (SFC-13-03).

## 2. Фактчек

```
factcheck_related_lines=39
```

Строки — миграции конфигурации фактчека и инициализация SmartSearch при
стартах процесса; поля `stop_reason=`/`retrieval_class=` в журнале юнита
**не встречаются** (эти метрики живут в `mca_events`/телеметрии, а не в
текстовом журнале). Поэтому:

- различимость 7 состояний подтверждается контролируемым прогоном на
  deployed-коде (`fc-2.58.254.json` → `metric_distinguishability`), а не
  журналом;
- **`not_observed`**: отказ провайдера именно в фактчек-прогоне за 7 дней в
  журнале не наблюдался. Это не выдумка и не «зелёный» результат.

## 3. Chat-scope KNN (I6)

Историческая аномалия из строки (`own=3/16`, `own=5/30`, `k_last=512`,
`filtered_other_chat=509`):

```
--- post-2.58.254 window (since 2026-11-26 21:21:28): filtered_other_chat
0
--- post-2.58.254: KNN partial
0
--- last lines with filtered_other_chat (7d) — процесс PID 490808 (ДО рестарта)
2026-11-26T20:32:55 … graphrag RAG int8: chat-scope KNN overfetch | own=93/30 | attempts=2 | k_last=480 | filtered_other_chat=387 | scope=rowid
2026-11-26T20:34:01 … graphrag dedup: chat-scope KNN overfetch | own=7/3 | attempts=2 | k_last=12 | filtered_other_chat=5 | scope=rowid
--- единственная partial-строка за 7 дней
2026-11-25 11:37:36 … chat-scope KNN partial | own=8/800 | attempts=… 
```

Факты:

- В окне **2.58.254** (с 21:21:28Z) нет ни одной строки
  `filtered_other_chat=` и ни одной `chat-scope KNN partial`.
- Все ненулевые `filtered_other_chat` за 7 дней принадлежат **прежнему
  процессу** (PID 490808; последняя 20:34Z до рестарта 21:21Z).
- Единственная partial-строка — честный недобор своего чата (`own=8/800`),
  не вытеснение чужим чатом.
- Контракт кода подтверждён отдельно: `_chat_scope_rowid_clause("graph_facts")`
  = `AND rowid IN (SELECT id FROM graph_facts WHERE chat_id = ?)`,
  `MemoryManager._staged_knn_scope` не увеличивает `k` при достаточном
  покрытии, `filtered_other_chat=0` (`smart-2.58.254.json` → `l8_i3_i6`).

## 4. Неизменность настроек (read-only PG)

```
SETTINGS_JSON {"dsn_present": true, "bot_settings_rows": 549,
               "max_updated_at": "2026-11-25 12:19:45.967309+00:00",
               "updated_since_deploy": 0, "chat_profiles": 3}
```

`max(updated_at)` — до деплоя 2.58.254 (2026-11-26T21:21Z), за окно волны
обновлено **0** строк. Волна не меняла настройки.

## 5. Инциденты и unmapped (сводка для I4/I5)

- `mca_incidents`: `asap8b01` — 2, оба resolved; `qnd.event` — 1,
  **не resolved** (first 2026-11-10T13:27Z, last 2026-11-14T08:49Z,
  repeat 20, `resolved_at NULL`); всего unresolved 3.
- `reason_code='incident_opened'` событий: 287 (исторически), новых в окне
  волны не создавалось.
- `unmapped:%`: 1095 строк всего; по `experience.fresh_stream_lag`
  (391) и `detector_scan` (425) последние — 2026-11-14T05:06Z; в окне
  после 2026-11-20 их **0**. Остаточные 9 строк в окне — другие producer'ы
  (`MEDIA_JOB_FAILED`, `DREAM_DEEP_RUN`), см. `index.md` §4.

## 6. Актуальный срез (после review r1)

Числа §1–§5 сняты в 22:41–22:48Z и являются **историческими**. После r1
выполнен повторный read-only срез 23:38:12Z; его команда и сырой вывод —
`recheck-2026-11-27.md`. Именно оттуда берутся числа `index.md` для
`SFC-13-03`:

```
factcheck_lines=37 deadline_exceeded=2 budget_exhausted=0 provider_unavailable=28
llm401=0 llm402=229 llm400=11 insufficient_balance=115 invalid_key=0
truncated_reasoning=180 reasoning_only=0 knn_partial=1
```

Там же — полный список трёх unresolved инцидентов с причинами и точный
разрез unmapped по окну артефакта (0 по двум событиям I4, 9 у других
producer'ов). 7-дневное окно «плывёт»: сравнивать срезы между собой можно
только с их датами.
