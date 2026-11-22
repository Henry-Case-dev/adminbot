# S12 harness fix — L2/L6 на production-коде с контролируемыми double'ами

- **Task:** S12-ACCEPT live follow-up, harness gaps (L2/L6) + `SXR-A1-04`.
- **Scope:** только evidence-harness; product-код, DDL/ACL/UI, деплой и SSH
  не изменялись.
- **Harness commit:** `c03165921560ae8c17c485073348a340693f80aa` (master);
  основной L2/L6-фикс — `db3fda0034a4b6eac3da8a22b92b66e2489b7523`, затем уточнение summary
  `c03165921560ae8c17c485073348a340693f80aa`.
- **Harness:** `HARNESS_VERSION=1.4.0`,
  `sha256=11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf`,
  274 101 bytes.
- **Production code under test (read-only checkout):**
  `e0cc932469e92fb0c79aa3ef4f7045e85257e695`,
  branch `release/exp-e-trunc-lag-2.58.236`, app `2.58.236`.
- **Дата:** 2026-11-23.

## 1. Что изменено

### 1.1 `evidence_payload` (SXR-L2-01)

Было: прямой вызов `build_evidence_pack()` на синтетическом `_RawCanary` —
plumbing-заглушка, production-путь до финального LLM payload не наблюдался.

Стало: исполняется production-путь

```
services.direct_execution.run_simple_tools   (production tool-фаза, 0 LLM)
  → build_evidence_pack                      (production fair allocation)
  → DirectChatService._l2_write_answer       (production L2 Writer)
  → llm.generate(messages)                   (CaptureLLM: payload записан)
```

`CaptureLLM` — контролируемый double только LLM-транспорта: он записывает
точные `messages`, которые ушли бы провайдеру, и возвращает заданный текст.
Поэтому проверка доказывает именно доставку evidence в **финальный payload**,
а не только в промежуточный пакет. `evidence_class` остаётся `plumbing`:
production-код исполнен, но реальный provider-вызов не выполняется.

Проверяемые факты:

- три связанных результата (`execute_web_search`, `get_recent_history`,
  `fetch_article`) реально доходят до финального user-сообщения;
- 13 500-символьный источник доставлен целиком под реальную ёмкость L2;
- хвостовой маркер `CANARY-TAIL-MARKER:7f3a` присутствует и в пакете, и в
  финальном payload;
- `pack.text` входит в финальный payload как точная подстрока;
- evidence превышает прежний legacy-лимит 4000 симв.;
- при cap 900 один источник обрезан ровно до 900 симв., в payload есть
  `обрезано`, хвоста нет, нет фиктивного заявления о полном прочтении
  (`полный текст` без `обрезано` не считается ложным — release-маркер
  содержит ссылку `полный текст: ev:…` рядом с `обрезано`).

### 1.2 `diagnostic_variants` (SXR-L6-01)

Было: проверка требовала `finalize_mode == "structured_partial"` для варианта
«исследование невозможно» (v5), хотя production при полном отсутствии данных
штатно возвращает `fallback_phrase` (`degraded=true`, `reason=llm_error`).
Это была ложная контрактная проверка; кроме того, `_record()` не передавал
scripted LLM, поэтому sequence-статистика писала
`unavailable_no_scripted_llm`.

Стало: проверка следует фактическому deployed-контракту:

- **v5 «исследование невозможно»** (все источники отказали, затем `LLMError`,
  данных нет): `degraded=true`, `reason=llm_error`, штатная production-заглушка
  допустима и фиксируется как `v5_stub_honest_without_data`; выдуманных
  данных нет. Это не «заглушка вместо доступного отчёта», потому что отчёта
  нет. В live-прогоне `wave-s12-2.58.236` v5 имел ровно 1 tool call со
  статусом `error` (`ok=0`), 87 симв. fallback-текста: данных не было.
  Прежнее безусловное `v5_no_meaningless_stub` противоречило qualifier'у
  требования «вместо **доступного** содержательного отчёта» — это была
  ложная контрактная проверка, а не продуктовый дефект.
- **v6 «финальный LLM недоступен»** (данные уже получены, затем `LLMError`,
  финальный вызов тоже недоступен): production строит meaningful partial
  (`finalize_mode=structured_partial`, 717 симв. на deployed-коде), данные
  сохранены, заглушка не публикуется.
- **v7 technical deadline**: данные сохранены, `reason=chain_timeout`;
  последний tool-результат остаётся в envelope-журнале, но deadline
  останавливает run до следующего model call — это фиксируется отдельным
  `all_dispatched_have_envelope`, а не выдаётся за потерю данных.
- Все 7 вариантов передают scripted LLM в `_record`; sequence source =
  `scripted_llm`, `every_call_got_result` проверяется для v1–v6.
- Уникальный маркер `CANARY-INVENTED-FACT-9c1f` не встречается ни в одном
  tool-результате; проверяется, что product его не выдумывает.
- Покрытие поиска и фактчека: `execute_web_search` и `fact_check` входят в
  набор исполненных инструментов.

### 1.3 `effective_config` (SXR-A1-04)

Добавлен `req_id=SXR-A1-04` и явный mapping:

- `details.a1_04` содержит factory settings, реальные chat refs (redacted),
  per-chat effective `budgets_enabled/source/known`;
- assertion `a1_04_effective_per_chat` требует, чтобы для каждого реального
  чата из PG было получено effective-значение, а не только factory;
- при отсутствии PG проверка честно `not_observed/unavailable`.

## 2. Команды и результаты

Все команды — только чтение; product-код и deployed-дерево не изменялись.
`--repo-path` указывает на release checkout `e0cc93246`.

```powershell
python -m py_compile <harness>                                  # exit 0
python <harness> --dry-run                                      # exit 0, 16 checks
python <harness> --repo-path <release> --self-test --offline \
  --expect-harness-sha256 11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf                             # exit 0, failures=0
python <harness> --repo-path <release> --offline \
  --expect-harness-sha256 11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf \
  --checks effective_config,evidence_payload,diagnostic_variants \
  --json-out targeted-release.json                              # exit 0
python <harness> --offline --expect-harness-sha256 11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf \
  --checks evidence_payload,diagnostic_variants \
  --json-out targeted-master-negative.json                      # exit 0, L6 fails
```

### 2.1 Targeted run на deployed-коде (`targeted-release.json`)

`harness_sha256=11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf`, `harness_identity.tracked=true`,
`blob_matches_head=true`, `repo.head=e0cc93246`, `app_version=2.58.236`.

| Check | Status | evidence_class | plumbing_pass | Failed assertions |
|---|---|---|---|---|
| `effective_config` | not_observed | unavailable | — | 4 (PG/чаты недоступны локально) |
| `evidence_payload` | not_observed | plumbing | **true** | 0 |
| `diagnostic_variants` | not_observed | plumbing | **true** | 0 |

`effective_config` локально без PG честно не наблюдён; на production-прогоне
с `POSTGRES_DSN` он проверяет реальные чаты и `SXR-A1-04`.

Ключевые assertions L2 (все `ok=true`): `production_chain_ran`,
`production_chain_three_sources`, `production_chain_all_have_content`,
`large_capacity_resolved` (4 000 000 > 13 659), `full_source_delivered`
(13 499/13 499), `tail_preserved_in_pack`, `full_pack_complete`,
`evidence_block_in_final_payload`, `exact_evidence_reaches_final_payload`,
`tail_reaches_final_payload`, `multi_source_reaches_final_payload`,
`evidence_exceeds_previous_limits`, `tight_delivered_900`,
`tight_truncated_honestly`, `tight_marker_reaches_final_payload`,
`tight_tail_not_in_payload`, `tight_no_full_read_claim`.

Ключевые assertions L6 (все `ok=true`): `v1…v4_every_call_result`,
`v5_honest_status`, `v5_no_fake_success`, `v5_no_invented_data`,
`v5_stub_honest_without_data`, `v6_degraded_honestly`,
`v6_meaningful_partial` (`structured_partial`, 717 chars), `v6_data_preserved`,
`v6_no_stub`, `v6_no_invented_fact`, `v7_deadline_reason`,
`v7_data_preserved`, `v7_all_dispatched_have_envelope`,
`all_variants_record_scripted_llm`, `search_and_factcheck_covered`,
`no_invented_fact_anywhere`.

### 2.2 Negative control (`targeted-master-negative.json`)

Тот же harness на planning checkout `master` (2.58.111, без research
finalization slice) даёт L6 `plumbing_pass=false`:
`v6_meaningful_partial`, `v6_no_stub`, `v7_no_stub`. Это доказывает, что
проверка не тавтологична и различает deployed-контракт 2.58.236 и более
старое дерево. `--self-test` на master даёт явный `BLOCKED` (preflight:
`CapacityResult.as_window_meta`/`ToolLoopResult.finalize_mode` отсутствуют),
а не ложный PASS.

## 3. Ограничения (честно)

1. **Нет live production-прогона и SSH** в этой задаче (явное ограничение
   задания). Всё исполнено на read-only checkout deployed-кода `e0cc93246`;
   реальный provider-вызов не выполнялся.
2. `evidence_payload` и `diagnostic_variants` остаются
   `not_observed`/`plumbing`: production-код исполнен, но LLM/роутер —
   контролируемые double'ы. `observed`/VERIFIED ими не выдаётся.
3. Для L2 реальный provider-вызов не нужен: payload детерминированно
   собирается до вызова модели; capture-double фиксирует точные сообщения.
   Это доказывает контракт «evidence доходит до финального payload», но не
   проверяет транспорт провайдера.
4. Ёмкость L2 в harness считается по реальной формуле
   `l2_evidence_budget_chars(input_budget, other_chars=0)` — это верхняя
   граница: production вычитает system/plan/lessons/character (единицы тысяч
   симв.). При фактической ёмкости deployed-кода ~3–4M симв. это не меняет
   вывод (13.6k evidence), но точное значение capacity с реальными
   `other_chars` здесь не фиксировалось, чтобы не строить полный L2 system
   внутри harness. Offline-прогон использует legacy `CHAT_UNKNOWN_MODEL_WINDOW`
   (1M) → 4M симв.; online-прогон берёт `auto_budget`.
5. `effective_config`/`SXR-A1-04` на production требует PG; локальный
   offline-прогон честно `unavailable`. Следующий live-прогон должен
   выполнить эту проверку на deployed-хосте.
6. v5 в L6 — продуктовое решение: при полном отсутствии данных production
   возвращает штатную заглушку `degraded/llm_error`; harness фиксирует это
   как честный статус. Если Reviewer ожидает иное текстовое поведение при
   нулевых данных, это отдельное продуктовое требование, а не дефект harness.
7. Harness закоммичен в `master`; production работает на release-ветке, где
   файла нет. Следующий live-прогон: скопировать master-копию, запустить с
   `--repo-path /var/www/admin_bot` и `--expect-harness-sha256 11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf`;
   `harness_identity.tracked=false` для копии ожидаем, привязка — по sha256 и
   `repo.head` deployed-дерева.
8. `k3_settings` provenance и FC smoke — отдельные lane'ы, здесь не
   затрагивались.

## 4. Следующий live-прогон (без деплоя)

```bash
scp smart_live_canary.py root@<prod>:/tmp/smart_live_canary.py
cd /var/www/admin_bot && venv/bin/python /tmp/smart_live_canary.py \
  --repo-path /var/www/admin_bot \
  --expect-harness-sha256 11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf \
  --checks effective_config,evidence_payload,diagnostic_variants \
  --json-out /tmp/smart_live_canary_l2_l6.json
```

Ожидаемо: `effective_config` — `production/observed` при доступных PG/чатах
(с `SXR-A1-04`), `evidence_payload`/`diagnostic_variants` —
`plumbing/not_observed` с `plumbing_pass=true`. Для VERIFIED нужен
независимый Reviewer; harness сам VERIFIED не объявляет.

## 5. Артефакты

- `diff.patch` — полный diff harness+README (commits `db3fda003` + `c03165921`).
- `self-test-release.txt` — self-test на deployed-коде: `failures=0`.
- `self-test-master-blocked.txt` — negative preflight на master: `BLOCKED`.
- `dry-run.txt` — 16 checks, включая `SXR-A1-04`.
- `targeted-release.json` — targeted run на `e0cc93246`.
- `targeted-master-negative.json` — negative control.
- `py-compile.txt` — py_compile exit 0 и идентичность harness.
