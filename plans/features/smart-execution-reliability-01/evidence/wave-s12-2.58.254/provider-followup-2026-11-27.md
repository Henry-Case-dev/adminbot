# Provider follow-up S12 — четыре генеративные под-проверки на 2.58.254

- **Роль:** DevOps, evidence-only. Продукт, тесты, миграции, настройки, карты,
  `progress_scope.json` и `workflow_state.md` не менялись. Деплоя, бампа версии,
  рестарта и записей в production-данные не было.
- **Production:** `10f389d74674edb7b743384e0a0695e825189f43` = **2.58.254**,
  `HEAD` detached, manifest `deployed_sha` = тот же, unit `active/running`,
  `NRestarts=0`, `/healthz` local 200, HEAD до и после прогонов одинаковый.
- **Окно:** server UTC `2026-11-26T23:09:37Z` … `2026-11-26T23:2xZ`
  (локальная дата сдачи — 2026-11-27).
- **Задача:** закрыть четыре под-проверки, запаркованные в волне `S12-WAVE-258254`
  из-за провайдера: `SXR-L1-01` (real-model loop), `SXR-L4-01` (answer-use),
  `SFC-12-07` A/B, `SFC-14-03` (две формулировки + обычная проверка).
- **Вердикты ниже — кандидатские (`VERIFIED_CANDIDATE`).** Финальный VERIFIED
  ставит Reviewer/PM по картам, не эта волна.

## 1. Provider-гейт закрыт, и почему прежний probe был невалиден

Прежний волновой probe получил `401 invalid_api_key` на оба канала. Это был
**артефакт окружения probe**, а не состояние прода (полный разбор —
`provider-triage-2026-11-27.md`):

- probe-процесс не вызывал `cache.init()`/`ConfigCache._load_all()`, поэтому
  `hot_config` был пуст и `LLMClient._current_api_key()` падал на env-ключ из
  `.env` (51 символ), а работающий юнит использует
  `bot_settings.keys.llm_api_key` (44 символа);
- ключи различаются детерминированно, отсюда ровно та же ошибка, что и в
  прошлых случаях с `POSTGRES_DSN`.

Эта волна воспроизвела механизм **внутри самого harness'а** и зафиксировала его
машинно (поле `details.hot_config_key` обеих проверок):

```
config_cache_loaded=true, hot_key_present=true, hot_key_len=44,
hot_key_fp8=f1a3725f, env_key_present=true, env_key_len=51,
hot_key_differs_from_env=true, base_url_host=nano-gpt.com
model=deepseek/deepseek-v4.1-flash-1017-uncensored:thinking
```

Значения ключей не печатались и не сохранялись — только длина, host и короткий
хэш. Обе новые проверки **падают в `not_observed`**, если hot-config ключ не
прочитан, то есть повторить промах окружения они не могут.

Актуальное состояние прода в окне: журнал юнита за 2 ч — 29 успешных
`LLM request OK`, 0 любых отказов; последний 402 — `2026-11-26T07:03:27Z`
(эпизод закрыт). Прогоны этой волны сделали **71** provider HTTP-вызов и не
получили ни одного 401/402 (разбивка — §4.3).

## 2. Как исполнялось (и почему in-process, а не «голый» скрипт)

Обе проверки идут **через реальный production `LLMClient`** с ключом из
hot-config. Отдельный процесс без `ConfigCache` воспроизвёл бы прежний 401,
поэтому harness сам читает persisted-слой read-only
(`ConfigCache._load_all()` → `hot_config`) и только после этого строит клиент.
Это in-process путь, а не внешний HTTP-probe.

Безопасность прогонов:

- LLM-синки отключены подклассом (`_record_global_usage`, `_record_analytics`,
  `_record_embedding_analytics`, `_record_sent_call`, `_record_sent_attempts`
  — no-op), поэтому usage/analytics **не пишутся** в production-PG;
- `chat_id=None` для canary-вызовов;
- SQLite не открывался на запись; FC-прогон использует **временную** БД
  (`tempfile.mkdtemp`), StubBot, PG read-only;
- жёсткие капы провайдера на прогон + маркер
  `CANARY-HARNESS-PROVIDER-BUDGET-EXHAUSTED` (не ответ модели) при исчерпании;
- временные файлы на сервере удалены в тех же сеансах: `TMP=0`, `/tmp/s12*`
  отсутствуют; диск до и после — 47 G свободно.

## 3. Результаты по под-проверкам

### 3.1 `SXR-L1-01` — real-model control loop → **VERIFIED_CANDIDATE**

- **Дискриминатор:** production `tool_loop.chat_with_tools` + **реальная модель**
  + production `read_source_code`: `rounds_used>4`, вызовов `>6`, `>=3` вызова
  в одном раунде, 7 разных аргументов, `metered == total`, нет `chain_*`,
  `not degraded`, финальный текст модели. На legacy-линии (4 раунда / 6
  вызовов) проверка падает на `rounds>4`.
- **Команда:** `smart_live_canary.py` **v1.6.0** (sha256
  `b0ffbb6e34ca7604e84f6b5ff7262ed3a4577b14d4da429558cfef76c20fb38e`)
  `--checks control_loop_off_provider --allow-provider-calls --max-provider-calls 8`.
- **Фактический вывод (machine fields):**
  `rounds_used=5`, `total_calls=7`, `calls_per_round={1:3, 2:2, 3:1, 4:1}`,
  `max_calls_in_one_round=3`, `distinct_argument_fingerprints=7`,
  `requested=7 / tool_messages=7 / missing=[] / every_call_got_result=true`,
  `metered_envelopes=7/7`, `chain_denied=0`, `duplicates=0`,
  `failed_tool_results=0`, `research_status=complete`, `degraded=false`,
  `final_chars=701`, `http_posts=5`, `provider_calls.used=5`, `denied=0`.
  Effective-политика в том же прогоне: `budgets_enabled=false`,
  `limits_enforced=false`, все `MCA_TOOL_MAX_*=0`, `fuse_seconds=0.0`.
- **Провайдер-вызовы:** 5 HTTP (5 логических раундов), cap 8.
- **Повтор:** проверка выполнена дважды независимо (первый прогон вместе с
  L4-мисматчем, второй — изолированно для сохранения артефакта); оба раза
  `observed`, одинаковые числа.
- **ON/override:** контракт `caps_on_and_override` остаётся `plumbing`
  (scripted): ON-политика и `max_same_call` — это операторский контракт, а не
  поведение модели; отдельного provider-вызова он не требует.
- **Вердикт:** `VERIFIED_CANDIDATE`. Артефакт `provider-l1-2.58.254.json`.

### 3.2 `SXR-L4-01` — использование прочитанного фрагмента в ответе → **VERIFIED_CANDIDATE**

- **Дискриминатор:** production `read_source_code` (deployed-дерево, без сети) →
  production `DirectChatService._l2_write_answer` (реальная сборка system/user с
  `<Tool_Evidence>`) → **реального провайдера**. Проверяется: (а) фрагмент есть в
  Writer-payload; (б) в доставленном тексте появляются идентификаторы, которые
  есть ТОЛЬКО во фрагменте; (в) контрольный прогон с посторонним evidence **не**
  содержит этих идентификаторов (иначе ответ опирается на приор модели).
- **Команда:** тот же harness v1.6.0 `--checks local_source_answer_use
  --allow-provider-calls --max-provider-calls 4`.
- **Фактический вывод:**
  - чтение: `status=ok`, `verified=true`, `source_kind=file`,
    `network_calls=0`, `commit=10f389d74674…`, `path=services/tool_loop.py`,
    `snippet_chars=593`, все 6 полей `ChainLimits` во фрагменте;
  - Writer-payload: `payload_chars=746`, `payload_has_evidence_block=true`,
    `payload_has_snippet=true`, `fields_in_payload=6/6`;
  - доставленный текст: `delivered_chars=839`,
    `fields_in_answer=[kill_switch, max_total_calls, max_metered_calls,
    max_same_call, fuse_seconds]` (5/6 дословно; `budgets_enabled` модель
    пересказала);
  - **контроль:** `delivered_chars=106`, `fields_in_answer=[]` — посторонний
    evidence не дал ни одного идентификатора;
  - `http_posts=2`, `provider_calls.used=2`, провайдер-стоп не срабатывал.
- **Провайдер-вызовы:** 2 HTTP (1 Writer + 1 контроль).
- **Честная деталь (первая попытка):** в первом прогоне этой же проверки
  ассерт требовал перечислить `5/6` полей строго списком. Writer — личность, а
  не перечислитель: он ответил прозой, использовав фрагмент
  (`fields_in_answer=2/6`, payload содержал все 6, `payload_has_evidence_block`
  и `payload_has_snippet` — true, 1 HTTP). Это был **дефект дискриминатора**, а
  не продукта: проверка была переформулирована на «идентификатор есть в ответе
  **и** отсутствует в контроле без фрагмента», что сильнее исходного варианта.
  Оба результата зафиксированы здесь; артефакт ниже — от второй (сильной) формы.
- **Мисматч-сценарий:** `local_source_mismatch` (provider-free) выполнен в том
  же прогоне: чужой checkout `180a1cd4…` читается как
  `local_snapshot`/`local_unverified`, `is_runtime_root=false`,
  `version_verified=false`; deployed SHA не подменяется
  (`served_from_foreign_root=false`, `network_calls=0`).
- **Вердикт:** `VERIFIED_CANDIDATE`. Артефакт `provider-l4-2.58.254.json`
  (+ мисматч внутри `smart`-сеанса, `local_source_mismatch`).

### 3.3 `SFC-12-07` части A и B → **VERIFIED_CANDIDATE (A/B)**

- **Дискриминатор:** A — реальная обычная проверка завершается **до**
  исчерпания бюджета и без `budget_exhausted`; B — при effective OFF нет
  `budget_seconds`, нет enforcement, и прогон идёт за прежние пределы
  (контролируемый retrieval 6/6 запросов; в реальном прогоне — 37.9 c против
  legacy `base_seconds=10` при `stop_reason=sufficient_evidence`).
- **Команда:** `fc_live_canary.py` **v1.5.0** (sha256
  `bc35bbb548fc3303046ce23fc43f38f792e2d8515f54ec1fc8d4b812153960e4`)
  `--checks production_smoke,budget_scenarios,smoke_formulations
  --allow-provider-calls --max-provider-calls 40`.
- **A (реальный прогон, source=`production_smoke`):**
  `duration_s=37.864`, `budget_seconds=null`, `budget_exhausted=false`,
  `stop_reason=sufficient_evidence`, `queries_attempted=1`.
- **B (OFF, контролируемый retrieval):** `queries_planned=6`,
  `queries_attempted=6`, `budget_seconds=null`, `stop_reason=sufficient_evidence`,
  `no_cap=true`; лимиты `budgets_enabled=false`, `base_seconds/max_seconds/
  refine_calls/total_queries/search_text_chars/primary_fetches/excerpt_chars=null`,
  `deadline_none=true`, `caps_none=true`.
- **B (OFF, реальные прогоны):** baseline 37.9 c при legacy-дедлайне 10 c и
  `sufficient_evidence`; formulation_1 — 2 запроса; formulation_2 — 1 запрос;
  ни один не `budget_exhausted`.
- **D/E:** сохранённая настройка применяется при ON (`300 s / 100 queries`);
  при effective OFF сохранённые старые лимиты **не** продолжают enforcement —
  `10/10` запросов, `budget_exhausted=false`, `not_enforced=true`.
- **Провайдер-вызовы FC-полосы:** 37 из капа 40 (см. §3.4).
- **Не входит в этот вердикт:** части C–J остаются как ранее
  (`plumbing`, см. `fc-2.58.254.json`) — задача этой волны их не расширяла.
- **Вердикт:** `VERIFIED_CANDIDATE` по A/B. Артефакт
  `provider-fc-2.58.254.json`.

### 3.4 `SFC-14-03` — две независимые формулировки + обычная проверка → **VERIFIED_CANDIDATE**

- **Дискриминатор:** один проверяемый предмет (кипение воды при пониженном
  давлении на высоте) в **двух независимых формулировках** + обычная проверка
  того же продукта; у каждого прогона свой durable-scope и структурный
  результат: `verdict_route`, `evidence_rows>=1`, доставленный непустой ответ
  без шаблона деградации и без таймаута, durable run row; синтетическая история
  чата не пополнилась.
- **Реальные прогоны (все `observed`, `production`):**

| Прогон | route | доставлено | evidence rows | run row | fallback | запросов | stop_reason |
|---|---|---|---|---|---|---|---|
| baseline (обычная) | `envelope_temporal` | 1934 симв. | 4 (768 симв.) | да | нет | 1 | `sufficient_evidence` |
| formulation_1 | `envelope_temporal` | 895 симв. | 3 (807 симв.) | да | нет | 2 | `sufficient_evidence` |
| formulation_2 | `envelope_temporal` | 1190 симв. | 3 (778 симв.) | да | нет | 1 | `sufficient_evidence` |

- **Деградации нет:** `failed_runs=[]`, `degraded_vs_baseline=[]`,
  `answer_echo_failures=[]`, `synthetic_history.new_rows=0`.
- **Identity/safety в том же прогоне:** `manifest_sha_matches_head=true`,
  `deployed_sha_matches_head=true`, `app_version_matches_manifest=true`,
  `health_200=true`, `StubBot`, `outbound_delivered_to_telegram=0`,
  `config_persisted=false`, `in_memory_overrides_restored=true`,
  PG `SELECT only / readonly`.
- **Провайдер-вызовы:** 37 всего (baseline `llm 3 + search 2 + fetch 8 = 13`,
  formulation_1 `3+4+6=13`, formulation_2 `3+2+6=11`), cap 40, отказов капа нет.
- **Вердикт:** `VERIFIED_CANDIDATE`. Артефакт `provider-fc-2.58.254.json`.

## 4. Честные замечания по стоимости и по первой попытке FC

1. **Перерасход капа на первой попытке FC (26 вызовов).** Первая версия
   формулировок содержала 2–3 проверяемых утверждения; декомпозиция claims
   умножила retrieval/LLM-вызовы, и прогон `formulation_1` упёрся в кап 26
   (`provider_cap_reached`, 13 denied charges) — harness честно помечает это как
   **границу измерения**, а не вердикт продукта; `formulation_2` не стартовал
   (`provider_budget_insufficient`). Артефакт сохранён как
   `provider-fc-cap26-2.58.254.json` — именно чтобы этот факт не выглядел
   «подчищенным».
2. **Повтор с одной проверяемой величиной на формулировку** и капом 40 прошёл
   полностью: 37 вызовов, 0 отказов, все три прогона `observed`. Формулировки
   при этом остаются независимыми (другие слова/порядок), а предмет — тот же.
3. **Итоговый счёт провайдер-вызовов волны: 71** (6 + 2 + 26 + 37), из них 26 —
   неудачная первая FC-попытка по причине недооценённой стоимости формулировки
   с двумя-тремя утверждениями. Ни один вызов не дал 401/402; ни один не был
   повторён после жёсткой ошибки.
4. **Вердикты не повышены автоматически:** `observed` в артефакте ≠ VERIFIED в
   карте; строка закрывается Reviewer/PM.

## 5. Гигиена и состояние прода после прогонов

- HEAD `10f389d74…` до и после, `ActiveState=active`, `NRestarts=0`,
  `/healthz` 200, диск 47 G свободно (без изменений), `/tmp/s12*` отсутствуют.
- Копий БД, дампов и больших выгрузок не создавалось; FC работал на временной
  БД, которая удаляется самим harness'ом (`tmpdir` rmtree).
- Настройки не менялись: harness читает persisted-слой только SELECT'ами
  (`config_persisted=false`), прогоны не вызывают запись `bot_settings`.
- Запросы к `bot_settings`/`chat_profiles` в этом окне повторно не выполнялись:
  запись исключена конструкцией (read-only PG + temp SQLite), а не «проверена
  отсутствием изменений».

## 6. Что осталось запаркованным

Из четырёх под-проверок этой задачи — **ничего**. Остаточные строки волны
(`SFC-12-07` C–J как production-наблюдение, provider-failure именно в
фактчек-прогоне для `SFC-13-03`) не входили в задачу и остаются в прежнем
статусе (`plumbing` / `not_observed`) без изменений.

## 7. Артефакты

| Файл | Что | sha256 |
|---|---|---|
| `provider-l1-2.58.254.json` | real-model control loop (5 раундов / 7 вызовов / metered 7/7) | `9dc376444ae8e73fc366adce604dff445c8de1ac4977660f2f4cc0bd611cc06c` |
| `provider-l4-2.58.254.json` | answer-use: payload + delivered + контроль | `680ceee2255955f12a28c57374401a0eaba328e04dcc5eff30ec9c1f2e186659` |
| `provider-fc-2.58.254.json` | A/B бюджетов + две формулировки + baseline (37 вызовов) | `e4f9c7c955f9a53c1f7a76e1902bfe5f4241d39fd701ea44b5db6b0b69c48abc` |
| `provider-fc-cap26-2.58.254.json` | первая FC-попытка: честный `provider_cap_reached` | `ebc096a80ee128dabfe671cfff107890cb7154518712f390b6a8a4cc2ae60f20` |
