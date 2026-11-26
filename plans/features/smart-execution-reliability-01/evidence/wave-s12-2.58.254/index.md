# S12 wave — postdeploy evidence на 2.58.254 (`S12-WAVE-258254`)

- **Роль:** DevOps, evidence-only. Продукт, тесты, миграции, настройки, карты,
  `progress_scope.json` и `workflow_state.md` не менялись. Деплоя, бампа версии,
  рестарта и записей в production-данные не было.
- **Production:** `10f389d74674edb7b743384e0a0695e825189f43` = **2.58.254**,
  ветка/состояние `HEAD` (detached), `manifest.version=2.58.254`,
  `/healthz` local+public 200, unit active/running, `NRestarts=0`, 1 процесс
  (`MainPID 686533`), dirty tracked 0, SQLite 6 668 562 432 B, свободно
  49 574 031 360 B.
- **Окно:** server UTC `2026-11-26T22:10:25Z` … `2026-11-26T22:48:10Z`
  (локальная дата сдачи — 2026-11-27).
- **План:** `../next-increment-plan-2026-11-27.md`
  sha256 `2fa3fb9dc5385602ec9e95ebd89ee755d717302230850cb2dcc34ecfe216a698`
  (сверен до работы).
- **Принцип:** каждая проверка должна падать на прежней линии; `evidence_class`
  не повышается; «не наблюдалось» пишется как `not_observed`.
  **Вердикты ниже — кандидатские (`*_CANDIDATE`); VERIFIED ставит Reviewer/PM
  по картам, не эта волна.**

## 1. Machine-readable вердикты

```json
{
  "wave": "S12-WAVE-258254",
  "deployed_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "deployed_version": "2.58.254",
  "verified_at_utc": "2026-11-26T22:48:10Z",
  "provider": {
    "probe": "401 invalid_api_key",
    "primary": "nano-gpt.com: 401 {\"error\":{\"message\":\"Invalid session\",\"type\":\"invalid_api_key\"}}",
    "fallback": "api.deepseek.com: 401",
    "journal_7d": {"llm402_lines": 229, "insufficient_balance_lines": 115, "llm400_lines": 11, "llm401_lines": 0},
    "gate": "generative sub-checks parked; provider-free checks executed"
  },
  "rows": [
    {
      "row": "SXR-L1-01",
      "verdict": "UNVERIFIABLE",
      "discriminator": "real-model control loop (>4 раундов, >6 вызовов, >=3 в одном раунде, без chain_*) на 2.58.254",
      "proof_command": "smart_live_canary.py v1.5.0 --checks effective_config,control_loop_off,caps_on_and_override",
      "observed": {
        "effective_config": "observed/production: budgets OFF во всех реальных чатах, скрытого enforcement нет",
        "control_loop_off": "plumbing_pass (production tool_loop на scripted LLM)",
        "caps_on_and_override": "plumbing_pass"
      },
      "missing_precondition": "один provider-вызов с HTTP 200 (сейчас 401 invalid_api_key)",
      "evidence_class": "production (effective config) + plumbing (loop)",
      "artifact": "smart-2.58.254.json"
    },
    {
      "row": "SXR-L4-01",
      "verdict": "UNVERIFIABLE",
      "discriminator": "использование прочитанного фрагмента в доставленном ответе (Writer payload -> текст)",
      "proof_command": "smart_live_canary.py v1.5.0 --checks local_source_read,local_source_mismatch",
      "observed": {
        "local_source_read": "observed/production: repo/commit/path == deployed SHA, network_calls=0",
        "local_source_mismatch": "observed/production: чужой SHA -> local_snapshot/local_unverified, is_runtime_root=false, не verified_running"
      },
      "missing_precondition": "реальный Writer-ответ через провайдера (401)",
      "evidence_class": "production",
      "artifact": "smart-2.58.254.json"
    },
    {
      "row": "SXR-L8-01",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "у каждого I1-I6 свой production-факт: spool/курсор, lesson accept/reject, канонические reason codes, инциденты, KNN scope + отсутствие обрезки correction frame до 800",
      "proof_command": "smart_live_canary.py v1.5.0 --checks i1_spool,i2_stream,l8_rollup,l8_i3_i6 (+ run A: l8_i3_i6)",
      "observed": {
        "I1": "attempt rows 134 668, последняя попытка читается, spool-файла нет, маркеров недоступности журнала 0",
        "I2": "durable cursor/scope, backlog, измеренный lag, терминальные drain-циклы",
        "I3": "40 отклонённых (последнее 2026-11-14T00:06:39Z, в окне 0); 183 принятых урока, 162 social_preference/user_in_chat; контролируемо: допустимый принят, forbidden_effect отклонён",
        "I4": "канонические коды есть (fresh_stream_lag, detector_scan); по двум записанным событиям unmapped в окне 0; остаточные unmapped из других producer'ов вынесены отдельно",
        "I5": "asap8b01: 2 инцидента, оба resolved; qnd.event: 1 инцидент не resolved (не закрыт искусственно)",
        "I6": "KNN scope=rowid, filtered_other_chat=0 без роста k_last; correction frame 3150 -> 3700 симв. без обрезки до 800; в окне 2.58.254 нет ни partial, ни displacement"
      },
      "residual": "9 unmapped reason codes за 7 дней от MEDIA_JOB_FAILED/DREAM_DEEP_RUN (другие producer'ы) + открытый qnd.event инцидент от 2026-11-14",
      "evidence_class": "production",
      "artifact": "smart-2.58.254.json, journal-7d.md"
    },
    {
      "row": "EXP-E-DOD-B-01",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "read-only измерение после 2.58.246: успешность батчей, throughput, fresh rows при отстающем архиве, durable-курсор через реальные рестарты, truncation/recovery",
      "proof_command": "smart_live_canary.py v1.5.0 --checks exp_dod_b",
      "observed": {
        "jobs_3d": "60: 59 completed, 1 interrupted, 0 failed",
        "batches": 271,
        "throughput_rows": 20264,
        "fresh_rows": 2258,
        "fresh_batches": 58,
        "truncation": "26 truncated, 18 recovered, 22 retries",
        "durable_cursor": "4 чата, по 60 сэмплов; 2 продвинулись (2438461->2441287, 107222->126675), монотонно, включая рестарт 2.58.254",
        "archive_backlog": "1 963 856 pending rows (1 чат) — обычная эксплуатация, не критерий",
        "before_after_restart": "55 job до / 5 после, счётчики в обоих окнах"
      },
      "evidence_class": "production",
      "artifact": "exp-e/dod-b-2026-11-27.md, exp-e/dod-b-2026-11-27.json"
    },
    {
      "row": "SFC-5-10",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "реальные сохранённые limits.factcheck_* + effective OFF не продолжает enforcement; ON даёт новые заводские значения",
      "proof_command": "fc_live_canary.py v1.4.0 --checks budget_scenarios",
      "observed": {
        "real_effective": "budgets OFF (global/chat), все limits.factcheck_* sources=default (числовых сохранённых бюджетов в проде нет)",
        "saved_flags": "chat-1, chat-2: сохранён flags.budgets_enabled=false",
        "off_contract": "base/max_seconds, refine, total_queries, search_text_chars, primary_fetches, excerpt_chars = null",
        "off_run": "6/6 queries, budget_seconds=null, stop_reason=sufficient_evidence",
        "off_with_saved": "10/10 queries, budget_exhausted=false",
        "on_factory": "120/600/24/64/100000/20/32, primary_fetches=2, excerpt=600, скрытых старых caps нет"
      },
      "evidence_class": "plumbing (controlled run) + production (effective config)",
      "artifact": "fc-2.58.254.json"
    },
    {
      "row": "SFC-12-07",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "A-J по отдельности: A контролируемый ранний успех, B OFF за прежние пределы, C новые значения, D сохранённая настройка, E OFF не enforcement, F >8000, G >8 частей, H >4 результатов, I продолжение, J физический предел",
      "proof_command": "fc_live_canary.py v1.4.0 --checks budget_scenarios,metric_distinguishability",
      "observed": {
        "A": "controlled 2 queries -> sufficient_evidence, бюджет не израсходован; real run не наблюдался (провайдер)",
        "B": "OFF: 6/6 queries, budget_seconds=null",
        "C": "factory 120/600/24/64/100000/20/32; mismatched={}, hidden_old_caps={}",
        "D": "saved 300s/100 queries применены (source=chat)",
        "E": "OFF + saved -> 10/10 queries, not_enforced=true",
        "F": "16 000 симв. доставлено, no_8000_cap=true; реальная ёмкость маршрута 800 000 симв.",
        "G": "16/16 частей, без скрытого cap",
        "H": "defaults 20/10/10, явные 4 уважаются, not_truncated_to_4=true",
        "I": "ON 13 порций по 100k без потерь; OFF 1 порция (lossless)",
        "J": "малый маршрут: 1 строка + remainder 3 сохранён, block present"
      },
      "note": "A real-run и B real-run требуют провайдера; контролируемые прогоны на deployed-коде выполнены",
      "evidence_class": "plumbing (controlled) + production (effective config)",
      "artifact": "fc-2.58.254.json"
    },
    {
      "row": "SFC-13-03",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "различимость 7 состояний существующими метриками + частичный результат не помечен аварией + deadline_exceeded не универсален",
      "proof_command": "fc_live_canary.py v1.4.0 --checks metric_distinguishability + journalctl 7d",
      "observed": {
        "distinct_states": 7,
        "states": ["sufficient_evidence", "no_progress", "paths_exhausted", "providers_unavailable", "technical_limit", "budget_exhausted", "unexplained_stop"],
        "partial_not_technical": true,
        "deadline_not_universal": "unexplained_stop диагностируется как unexplained_stop, не deadline_exceeded",
        "journal_7d": "deadline_exceeded=2, budget_exhausted=0, provider_unavailable=28, factcheck-related lines=39",
        "not_observed": "отказ провайдера именно в фактчек-прогоне в журнале не наблюдался"
      },
      "evidence_class": "plumbing (controlled) + production (journal counts)",
      "artifact": "fc-2.58.254.json, journal-7d.md"
    },
    {
      "row": "SFC-14-03",
      "verdict": "UNVERIFIABLE",
      "discriminator": "сквозной фактчек: 1 subject, 2 независимые формулировки + обычная проверка без деградации, verdict/evidence/ledger/0 записей",
      "proof_command": "fc_live_canary.py v1.4.0 --checks production_smoke --allow-provider-calls (не выполнялся)",
      "observed": {},
      "missing_precondition": "рабочий LLM+search (probe 401; journal 402/insufficient_balance)",
      "evidence_class": "unavailable",
      "artifact": "provider-probe.md"
    }
  ],
  "parked": [
    "SXR-L1-01 provider control (real model)",
    "SXR-L4-01 answer-use",
    "SFC-14-03 production smoke на новых формулировках",
    "SFC-12-07 A real-run / B real-run (контролируемые части выполнены)"
  ],
  "blocker": "provider auth 401 invalid_api_key; журнал 7d: 402x229 / insufficient_balancex115"
}
```

## 2. Что именно исполнялось

| # | Команда (production host, `/var/www/admin_bot`) | Результат |
|---|---|---|
| A | `smart_live_canary.py` **v1.5.0** sha `19ac9d06…` `--checks effective_config,control_loop_off,caps_on_and_override,local_source_read,local_source_mismatch,i1_spool,i2_stream,l8_rollup,l8_i3_i6,exp_dod_b` | 10 проверок: **8 observed/production**, 2 not_observed (plumbing by design), 0 error, failed assertions **0**; provider used 0 |
| B | `fc_live_canary.py` **v1.4.0** sha `afcd6ee0…` `--checks budget_scenarios,metric_distinguishability` (без `--allow-provider-calls`) | **2/2 observed**, evidence_class=plumbing, provider calls 0 |
| C | `journalctl -u admin_bot --since "-7 days"` + read-only SELECT (`mca_events`, `mca_lessons`, `mca_incidents`, `task_jobs`, `smart_messages`, `bot_settings`) | см. `journal-7d.md` |
| D | provider probe (один bounded вызов через production `LLMClient` с отключёнными sink'ами) | **401 invalid_api_key**, см. `provider-probe.md` |

Все прогоны — read-only: SQLite открывался `initialize_readonly` (`mode=ro`),
PG — только `SELECT` в `transaction(readonly=True)`, Telegram-отправок нет,
provider-вызовов нет (кроме одного probe вне канареечных прогонов).

## 3. Один прогон, один sha harness

Основной прогон (A) выполнен на **финальном** harness v1.5.0
(`19ac9d06…`) — том же файле, который закоммичен в
`postdeploy/live/harness/smart_live_canary.py`. Промежуточные прогоны в
подготовке использовали более раннюю ревизию harness, где `i1_spool` требовал
`log_state=ok`; это утверждение приведено к deployed-смыслу состояний
(`ok | empty | info_only | unreadable`) и входит в v1.5.0, поэтому основной
прогон не имеет failed assertions и не требует второго артефакта.

## 4. Остаточные находки (не блокеры строк, кандидаты в backlog)

1. **Unmapped reason codes других producer'ов.** За 7 дней 9 строк
   `reason_code LIKE 'unmapped:%'` от `MEDIA_JOB_FAILED` (2026-11-26),
   `DREAM_DEEP_RUN` (2026-11-23/25). По двум записанным в строке I4 событиям
   (`experience.fresh_stream_lag`, `detector_scan`) новых unmapped нет
   (последние 2026-11-14T05:06Z, до окна). Это отдельная согласованность
   реестра для cover/dream/media, не расширение контракта I4.
2. **`qnd.event` инцидент не закрыт.** `inc_0bf85af4…`, `worker_lost`,
   first 2026-11-10T13:27Z, last 2026-11-14T08:49Z, repeat 20,
   `resolved_at NULL`. Не закрывался искусственно; для PM/backlog.
   `asap8b01` — 2 инцидента, оба resolved.
3. **Ёмкость модели чата неизвестна каталогу.** `deepseek/deepseek-v4.1-flash-1017-uncensored:thinking`
   → `window_source=unknown_fallback`, planning window 1 000 000 (оценка).
   Не влияет на бюджеты (OFF), но в SFC-12-07 J это честно помечено.
4. **Поведение финализации при недоступном LLM.** На 2.58.254 при наличии
   данных и упавшем финализаторе `finalize_mode=no_generative_path` с пустым
   текстом (на 2.58.236 наблюдался `structured_partial`). Harness принял
   фактический deployed-набор режимов; это наблюдение, не вердикт по L6
   (строка `SXR-L6-01` закрыта отдельно).

## 5. Гигиена и привязка

- Временные каталоги на сервере (`/tmp/s12w258254`, `/tmp/s12wi1`, `/tmp/s12wfc`,
  `/tmp/s12wfacts*`) удалены в тех же сеансах: `CLEANED=0`, `TMP_PRE` пуст в
  начале следующего сеанса. Копий БД, дампов и больших выгрузок не создавалось.
- Настройки не менялись: `bot_settings` 549 строк, `max(updated_at)=2026-11-25T12:19:45Z`,
  `updated_since_deploy=0` (окно с 2026-11-26T21:24:04Z); `chat_profiles` 3.
- Harness-файлы жили вне Git (`/tmp`), поэтому `harness_identity.tracked=null`;
  привязка — по зафиксированным sha256 и `repo.head=10f389d74`.
- Локально: правки только в `plans/.../harness/smart_live_canary.py` (v1.5.0) и
  `README-smart-live-canary.md`; продуктовый код, тесты, миграции, настройки,
  карты, `progress_scope.json`, `workflow_state.md` не трогались.

## 6. Артефакты

| Файл | Что |
|---|---|
| `smart-2.58.254.json` | run A, 10 проверок, sha256 `11eab93900935fb39fb24d679c086cd5cf1e315f6f5b97487113cfb435f5afec` |
| `fc-2.58.254.json` | run B, budget/metrics, sha256 `e846085b2a903f942287322201cbb9e458ad4b9ebed8ea4b946a30adc64d543d` |
| `provider-probe.md` | probe + 7-дневная статистика провайдера |
| `journal-7d.md` | journal-факты фактчека/LLM/KNN + настройки |
| `run-meta.md` | сеансы, sha, безопасность |
| `../exp-e/dod-b-2026-11-27.md` / `.json` | измерение DoD-B |
