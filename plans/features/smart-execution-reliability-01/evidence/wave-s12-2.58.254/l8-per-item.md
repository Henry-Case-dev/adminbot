# SXR-L8-01 — I1–I6 по отдельности (источник: артефакт прогона A)

- **Артефакт:** `smart-2.58.254.json` (harness `smart_live_canary.py` **v1.5.0**,
  sha256 `19ac9d06…`, прогон 2026-11-26T22:51:04–22:51:13Z, `repo.head=10f389d74`).
- **Команда (точно):**
  ```bash
  cd /var/www/admin_bot && venv/bin/python /tmp/s12wmain/h.py \
    --repo-path /var/www/admin_bot --db-path /var/www/admin_bot/local_database.db \
    --checkup-unit admin_bot \
    --checks effective_config,control_loop_off,caps_on_and_override,local_source_read,\
  local_source_mismatch,i1_spool,i2_stream,l8_rollup,l8_i3_i6,exp_dod_b \
    --check-timeout 300 --json-out /tmp/s12wmain/smart.json
  ```
  (`h.py` — побайтовая копия закоммиченного harness; sha256 сверялся до запуска.)
- **Дополнительный read-only срез:** `recheck-2026-11-27.md` (23:38–23:39Z).

## 0. Почему `l8_rollup` больше не источник для I3/I5/I6

`l8_rollup` (check 13, авторства v1.4.0) знает только `i1_spool` и `i2_stream`:
его поля I3/I5/I6 — **жёстко `not_run` by construction**, а `I6_events` — это
событийный путь мемов/инициативы, а не KNN из строки I6. Доказательство — сам
артефакт:

```json
"l8_rollup": {"items": {
  "I1_journal_and_spool": "observed", "I2_fresh_stream": "observed",
  "I3_lesson_rejected": "not_run", "I4_reason_codes": "observed",
  "I5_incidents": "not_run", "I6_events": "not_run"},
  "rollup": {"observed": 3, "not_observed": 0, "not_run": 3,
             "related_checks": {"i1": "observed", "i2": "observed",
                                "k3": "not_run", "diagnostic_variants": "not_run"}}}
```

`l8_i3_i6` (check 13b) — отдельная проверка, которая читает те же источники и
наблюдает I3/I5/I6. Поэтому:

- **Авторитет по I1/I2** — `i1_spool` / `i2_stream` (и совпадающие с ними поля
  rollup);
- **авторитет по I3/I4/I5/I6** — `l8_i3_i6`;
- поля `l8_rollup.items.I3_lesson_rejected / I5_incidents / I6_events` —
  **obsolete**, `not_run` там не означает «не наблюдалось».

Это дефект evidence-инструмента (rollup не расширен при добавлении 13b), а не
продукта и не расхождение фактов. Число «3 observed / 3 not_run» относится
только к устаревшему rollup.

## 1. Пер-пунктовые факты

| Пункт | Статус | Метка | Источник (ключ JSON) |
|---|---|---|---|
| I1 журнал/спул мемов | observed | production | `i1_spool.details` |
| I2 fresh stream (курсор/lag) | observed | production | `i2_stream.details` |
| I3 lesson_rejected / forbidden_effect | observed | production + controlled (валидатор) | `l8_i3_i6.details.I3_lesson_rejected` |
| I4 reason codes | observed (2 события I4) + отдельно 9 чужих | production | `l8_i3_i6.details.I4_reason_codes` + `recheck` §2 |
| I5 инциденты | observed (3 unresolved названы) | production | `recheck` §1 + `I5_counts_named` |
| I6 KNN scope + correction frame | observed | controlled (код) + production (журнал) | `l8_i3_i6.details.I6_memory_related` |

### I1 — журнал попыток мемов и спул (production)

```json
"attempts": {"table": "meme_initiative_attempt", "total": 134672,
             "last_ts": 1795733193},
"spool": {"exists": false, "rows": 0, "bad_rows": 0,
          "file": "local_database.db.attempts.pending.jsonl"},
"journal_markers_in_window": {"journal_spooled": 0, "attempt_lost": 0,
                              "journal_read_failed": 0, "operational_error": 0},
"journal_window_readable": {"log_state": "ok", "journal_state": "ok", "chars": 1392}
```

- Число **134672** — из артефакта (`attempts.total`). В r1 `index.md` стояло
  134668 — ошибка переноса, исправлена.
- Live-дрейф: на 23:38Z `COUNT(*)` = **134784** (последняя попытка
  23:36:33Z) — таблица живая, поэтому число привязано к моменту прогона.

### I2 — durable cursor / backlog / lag (production)

```json
"cursors": 4 записи; "rows_after_cursor": [1976408, 1, 0, 0];
"recomputed_lag_rows": 1976409; "watermark": 2441322;
"semantic_backlog": {"pending_rows": 1963856, "lag_rows": 1963856, "chats": 1},
"measured_lag_payload": {"available": true, "rows": 1963856, "partial": false},
"recent_jobs": 5 × completed (attempt 1)
```

Курсор/скоуп читаются, lag пересчитан, терминальные drain-циклы есть.

### I3 — lesson_rejected / forbidden_effect (production + controlled)

Production-факты:

- `mca_lessons` по статусам (артефакт): suspended 3422, superseded 608,
  **active 183**, candidate 1; из active — **162** `social_preference` /
  `user_in_chat`.
- `experience.lesson_rejected`: **408 строк всего** (пересчёт 23:39Z), новейшая —
  `2026-11-14T00:06:39Z`; **в окне артефакта 0** (`I3_rejected_in_window=0`).
  ⚠️ В артефакте поле `I3_lesson_rejected.rejected_total = 40` — это **размер
  выборки** (`ORDER BY ts DESC LIMIT 40`), а не общее число; в r1 оно было
  прочитано как «40 отклонённых». Исправлено: 40 — последние 40 строк.
- Контролируемый вызов deployed-валидатора:
  `LessonService._validation_failures` → `lawful_failures=[]`,
  `forbidden_failures=["forbidden_effect"]`.

Итог: допустимый урок проходит (183 active, в т.ч. 162 нужного типа), запрещённый
effect отклоняется; отклонения в окне не наблюдались (0).

### I4 — reason codes (production; скоуп — два события строки)

- `REASON_CODES` содержит `fresh_stream_lag`, `detector_scan`, `incident_opened`,
  `worker_lost` (357 кодов); `truncated_reasoning` — нет (это response kind, не
  reason code).
- Канонические коды реально эмитятся: `detector_scan` 651 (всего) / 423 после
  2026-11-20, `experience.fresh_stream_lag` 621 / 395.
- `skip ≠ failure`: оба события имеют `outcome=skipped`/`success`, не `failed`.
- **По двум событиям I4**: 816 unmapped-строк за всю историю (425 detector_scan
  + 391 fresh_stream_lag), последняя `2026-11-14T05:06:31Z`; **в окне 0**.
- **Другие producer'ы в том же окне (9 строк, названы):**
  `DREAM_DEEP_RUN`/`unmapped:ccc0e8da` ×5 (2026-11-20T20:44Z … 2026-11-25T11:53Z),
  `MEDIA_JOB_FAILED`/`unmapped:6f33eda6` ×3 (… 2026-11-26T07:04Z),
  `DREAM_DEEP_RUN`/`unmapped:0af96a8e` ×1 (2026-11-23T18:26Z).
  Это отдельная согласованность реестра для cover/dream/media, не контракт I4.

### I5 — инциденты (production; названы все unresolved)

Всего инцидентов 47, unresolved — **3** (не «3 вообще», а именно эти):

| incident_id | pipeline | stage | severity | repeat | first … last | причина (job) | владелец |
|---|---|---|---|---|---|---|---|
| `inc_0bf85af44dbb48308eae5d672fd9db95` | `qnd.event` | takeover | ERROR | 20 | 2026-11-10T13:27Z … 2026-11-14T08:49Z | job `1becfb6d…`: kind `initiative.event`, status `interrupted`, `reason_code=worker_lost`, attempt 1/1, finished_at NULL | initiative/QND event pipeline |
| `inc_c16332769f7648179ffeb44f57bf3ab3` | `vision.media` | takeover | ERROR | 12 | 2026-10-19T09:14Z … 2026-11-13T19:38Z | job `e75c45b7…`: kind `vision.media`, `interrupted`, `worker_lost`, attempt 1/4, finished_at NULL | vision/media pipeline |
| `inc_9b7b2d37fac24d45871f856708b1035a` | `summary` | takeover | ERROR | 3 | 2026-10-19T13:09Z … 2026-11-12T07:26Z | job `cov_28696235…` (cover), `worker_lost`; `job_ids` в 32-hex не найдены (cover id) | summary/cover pipeline |

- `asap8b01`: 2 инцидента, оба **resolved** (`open=0`).
- `reason_code='incident_opened'` событий: 287 (исторические).
- Связь с существующей задачей: класс `worker_lost` уже заведён в
  `plans/backlog.md` как `M5A-PROD-R03` (RFL, non-blocking) и в разделе
  QND-NONDET (lease/heartbeat). **Пер-инцидентная привязка к конкретной задаче
  в картах/backlog не записана** — это bookkeeping PM, не пропущенное
  наблюдение; инциденты не закрывались искусственно.

### I6 — KNN scope и correction frame (controlled + production journal)

Controlled (deployed-код, in-process):

```json
"knn_scope_clause": {"has_rowid": true, "mentions_chat_filter": true,
                     "overfetch_mult": 4, "k_cap": 512},
"staged_knn_scope": {"k_calls": [8], "own": 8, "k_last": 8,
                     "filtered_other_chat": 0, "no_growth_when_enough": true},
"correction_frame": {"claim_chars_in": 3150, "block_chars_out": 3700,
                     "claim_preserved": true, "claim_kept_gt_2900_chars": true,
                     "equals_800_cut": false}
```

Клауза: `AND rowid IN (SELECT id FROM graph_facts WHERE chat_id = ?)`.

Production journal:

- В окне 2.58.254 (с 2026-11-26T21:21:28Z): `filtered_other_chat=` строк **0**,
  `chat-scope KNN partial` **0** (`recheck` §3).
- За 7 дней `chat-scope KNN partial` — 1 строка (2026-11-25T11:37Z,
  `own=8/800`), и все ненулевые `filtered_other_chat` принадлежат **прежнему
  процессу** (PID 490808, последняя 20:34Z до рестарта), не 2.58.254.

## 2. Как это соотносится с r1

- F01 (rollup противоречит 13b) — снято §0: rollup-obsolete, авторитет у 13b.
- F02 (I5 cause/epic и счёт) — снято: 3 инцидента названы, причина из
  `task_jobs`, владелец назван; пер-инцидентная привязка — PM-bookkeeping.
- F03 (I4 скоуп, I1 счёт) — снято: I4 разбит на «2 события / другие producer'ы»,
  I1 = 134672.
- F09 (класс I6) — снято: I6 помечен controlled+production по частям.
