# FCT-S6 U2 — сводные показатели прогонов (Builder, 28.11.2026)

Ветка: `feat/fct-s6-u2-aggregates-2026-11-28`
База: выложенный **`438ad790eb998d1af6d6731be4392ea1d6179b4e`** (2.58.270, схема v50).
Продуктовый кандидат (до evidence-коммита):
**`936bc31a76971e47e7f101bcddc1e7656d7c7270`**.

Вход: `plans/features/fc-trust-01/evidence/fct-s5-s6-scoping-2026-11-28/
scoping.md` §S6 + `decisions.md` **D-S6-2** (счётчики — из существующих
сигналов).

Карты/`progress_scope`/`workflow_state` не редактировались.

---

## 1. Что добавлено (только вычисление)

`services/temporal_factcheck.py` (+236 строк, без DDL/флагов/LLM):

1. **`aggregate_factcheck_snapshots(runs, evidence_rows, event_rows, *,
   limit=None, truncated=False)`** — чистая детерминированная функция: без
   I/O и побочных эффектов, принимает уже прочитанные строки, применяет
   `limit` к переданному (newest-first) порядку.
2. **`summarize_factcheck_aggregates(db, *, since_ts=None, until_ts=None,
   limit=500)`** — read-only сводка: только `SELECT` по существующим
   `mca_factcheck_runs` (период по `created_at`, `LIMIT limit+1` → `truncated`),
   `mca_factcheck_evidence` (по run_id) и `mca_events` (`factcheck_claims`,
   по `pipeline_run_id = correlation_id`). Ошибка чтения событий не рвёт
   агрегат — сигнал честно отсутствует.

**Схема источника и сигналы:**

| Показатель | Источник | Семантика |
|---|---|---|
| `runs` | `mca_factcheck_runs` | число прогонов в периоде/лимите |
| `execution_status` | `mca_events.entity_ids` события `factcheck_claims` | распределение `complete/partial/technical_unverified`; прогон без события при известных статусах → `unknown`; нет ни одного сигнала → **`None`** |
| `execution_cause` | там же | распределение реальных причин (пустая причина complete не считается); нет причин → **`None`** |
| `snippet_only_share` | `mca_factcheck_evidence.opened` | доля `opened=0` среди строк с известным `opened` (NULL старой схемы не в знаменателе); нет строк → **`None`** |
| `date_unknown_share` | `mca_factcheck_evidence.published_at` | доля строк без даты; нет evidence → **`None`** |
| `entity_collision_share` | — | **`None`**: в durable run/evidence такого поля нет (attribution хранит только автора, коллизия сущностей не сохраняется) — догадка запрещена |
| `media_partial_share` | — | **`None`**: per-part media-флаг живёт в вердикте, не в run/evidence |
| `verdict_mismatch_share` | `mca_factcheck_runs.stage_trace` | доля прогонов с `verdict/corrected` среди прогонов, где стадия verdict записана; нет таких → **`None`** |
| `period` | параметры | `{since, until}` эхом |
| `truncated`/`limit` | параметры | честная граница выборки |

К API/UI **не подключено** (отдельный шаг): `web/api/routes.py`, `web/**`,
`app.js` не менялись.

## 2. RED / GREEN

Новый `tests/test_fc_trust_s6_aggregates.py` — **9 тестов**:
* чистый агрегатор: известные распределения/доли (3 прогона, 3 события,
  4 evidence), `unknown` для прогона без события, все `None` при отсутствии
  сигналов, `limit`/`truncated`, знаменатель `snippet_only` без NULL;
* read-only сводка на засеянной БД (реальная схема v50): период 150–300,
  `complete/partial`, `provider_error`, доли 2/3 и 1/3, `truncated`;
* limit=1 → newest-first + `truncated=True`;
* битый `entity_ids` не рвёт агрегат; `db=None` → честные `None`.

| Прогон | Результат | raw |
|---|---|---|
| новый файл на базе `438ad790e` | **9 failed** (функции отсутствуют) | `raw/red-base-438ad790e.txt` |
| новый файл на кандидате | **9 passed** | `raw/green-aggregates.txt` |
| новый + `test_fc_trust_s6_run_link` + `test_fc_trust_verdict` + `test_factcheck_p0_fc` + routes-pin | **78 passed** | `raw/green-mandated.txt` |
| все `test_fc_trust_*` + T-5150 + mca20-integration + routes pin | **297 passed** | `raw/green-broad.txt` |

## 3. Границы соблюдены

* `web/api/routes.py` sha256 = **`b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a`**
  = пин `ROUTES_SHA256_F11` (тест `test_routes_sha256_f11_intact` прошёл);
* `web/app.js`, `services/factcheck_prompts.py` в diff отсутствуют
  (`app_js_sha256=3631e82d…`, `prompts_sha256=4cd1e893…`);
* DDL нет: `PRAGMA user_version` остаётся 50, новых таблиц/флагов/стадий нет;
* изменены только `services/temporal_factcheck.py` и новый тест.

## 4. Дельта строки FCT-903 и что осталось для UI

**FCT-903: PENDING → REVIEW.** Добавлены детерминированные счётчики
`execution_status/cause`, `snippet_only`, `date_unknown`,
`verdict_mismatch` из существующих сигналов; `entity_collision` и
`media_partial` честно `None` (durable-сигнала нет).

Осталось (вне этого юнита):
1. HTTP `GET /api/factcheck/temporal/aggregate` (routes) с тем же
   global-admin RBAC — отдельный шаг;
2. блок сводки на существующей вкладке «Проверки во времени» (`app.js`) —
   без нового раздела;
3. для `entity_collision`/`media_partial` — сначала сохранить сигнал в
   run/evidence (сейчас его физически нет; выдумывать нельзя).

## 5. Артефакты `raw/`

`red-base-438ad790e.txt`, `green-aggregates.txt`, `green-mandated.txt`,
`green-broad.txt`.
