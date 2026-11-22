# S12-ACCEPT live evidence review R1 (2.58.236)

```json
{
  "verdict": "APPROVED_FOR_BINDING",
  "review_id": "S12-ACCEPT-R1",
  "reviewed_release": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
  "version": "2.58.236",
  "base": "f4ad6902f92a025f62f0054efb0e85c8c64b3844",
  "wave": "wave-s12-2.58.236",
  "evidence_commits": ["8a1c7da78", "261c50a1c", "c03165921", "bf4d32f84", "efa0c6549"],
  "harness": {
    "smart": {"version": "1.4.0", "sha256": "11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf", "self_test": "failures=0 on e0cc93246", "dry_run": "16 checks"},
    "fc": {"version": "1.4.0", "sha256": "afcd6ee00ffe332cf64503e7ec05e9845483f73e7745627fe910763a7776e3f1"},
    "negative_control": "master (2.58.111): L6 v6_meaningful_partial/v6_no_stub/v7_no_stub fail; self-test BLOCKED"
  },
  "rows": {
    "SXR-L1-01": {"recommendation": "REVIEW_RFL", "reason": "effective config production observed (master budgets OFF, no hidden caps); required >4 rounds/>6 calls/>2 tool-calls control scenario and ON/override are plumbing-only; production tool-loop path not observed"},
    "SXR-L2-01": {"recommendation": "VERIFIED", "reason": "strong controlled path: production run_simple_tools -> build_evidence_pack -> _l2_write_answer -> captured LLM; 13499/13499 delivered, tail, 3 sources, cap 900 honest truncation, no full-read claim; 22 assertions 0 failed"},
    "SXR-L4-01": {"recommendation": "REVIEW_RFL", "reason": "production local read verified (commit=deployed, network=0, 132124 chars); acceptance's 'used in answer' and mismatched-checkout scenario not covered"},
    "SXR-L6-01": {"recommendation": "VERIFIED", "reason": "strong controlled path: production chat_with_tools + 7 scripted variants; v5 honest no-data stub, v6 structured_partial, v7 deadline; data preserved, no invented facts; 39 assertions 0 failed; negative control distinguishes master"},
    "SXR-L7-01": {"recommendation": "VERIFIED", "reason": "production checkup (journal, service, identity, local source, honest partial report) + direct continuation (2 independent formulations, LLM decision, real read_source_code, continuation)"},
    "SXR-L8-01": {"recommendation": "REVIEW_RFL", "reason": "l8_rollup covers I1/I2 only; I3/I5/I6 not_run; acceptance requires each I1-I6"},
    "SXR-A1-04": {"recommendation": "VERIFIED", "reason": "production per-chat effective budgets from PG chat_profiles + resolve_budgets; factory True vs effective False; 3 real chats; 0 failed"},
    "SFC-5-10": {"recommendation": "REVIEW_RFL", "reason": "budget_scenarios plumbing (effective OFF/new values/saved settings) on real effective settings; production saved-budget-under-OFF path not exercised"},
    "SFC-12-07": {"recommendation": "REVIEW_RFL", "reason": "A-J scenarios plumbing; prior production only scenario A; current production_smoke does not cover B-J"},
    "SFC-13-03": {"recommendation": "REVIEW_RFL", "reason": "metric_distinguishability plumbing; provider-failure/ON-budget/hidden-enforcement production metrics not observed"},
    "SFC-14-03": {"recommendation": "REVIEW_RFL", "reason": "clean production smoke (11 calls, verdict supported/current, 1414 chars, 3 evidence rows, no writes) closes prior provider-degradation gap, but acceptance's original-defect/new-independent-formulations matrix is one synthetic subject; additional formulations remain RFL"}
  },
  "bind": ["SXR-L2-01", "SXR-L6-01", "SXR-L7-01", "SXR-A1-04"],
  "review_rfl": ["SXR-L1-01", "SXR-L4-01", "SXR-L8-01", "SFC-5-10", "SFC-12-07", "SFC-13-03", "SFC-14-03"],
  "needs_evidence": [],
  "blockers": [],
  "nonblocking": ["S12-R1-N01", "S12-R1-N02", "S12-R1-N03", "S12-R1-N04", "S12-R1-N05"],
  "k3": {"stale_baseline_2_58_200": true, "real_override_2026_11_14": true, "auto_touch_2026_11_22_13_14_05": true, "content_unchanged": true, "no_settings_content_writes": true, "no_deploy_link": true},
  "production_facts": {"head": "e0cc93246", "health": "ok/2.58.236", "nrestarts": 0, "bot_procs": 1, "sqlite_user_version": 48, "schema_tables": 130, "pg_ddl": 0, "telegram_writes": 0, "config_writes": 0},
  "progress_scope_or_workflow_state_changed": false
}
```

## 1. Evidence identity и scope

- Release `e0cc93246` / 2.58.236; evidence wave `wave-s12-2.58.236`; commits `8a1c7da78` (v1.3.0 canary), `261c50a1c` (k3 forensic + FC smoke), `c03165921`/`bf4d32f84` (harness v1.4.0), `efa0c6549` (v1.4.0 rerun).
- Harness sha256 совпал с заявленным: SMART `11c8a5db…` 274101 B, FC `afcd6ee0…` 238983 B; я независимо проверил sha256 файлов в planning checkout.
- Harness self-test на deployed checkout `e0cc93246`: `failures=0` (воспроизведено), dry-run 16 checks. Negative control на master 2.58.111: L6 `v6_meaningful_partial`, `v6_no_stub`, `v7_no_stub` fail; self-test BLOCKED. Проверки не тавтологичны.
- Product/код/настройки не менялись; evidence redaction: scan 15 файлов не нашёл сырых `-100…` chat-id и секретов; harness anonymizes chat ids. Owner QA не требуется: evidence собран DevOps, решения по binding - Reviewer/PM.

## 2. Production facts (read-only canary)

| Факт | Значение |
|---|---|
| Deployed HEAD | `e0cc93246`, branch `release/exp-e-trunc-lag-2.58.236`, manifest `deployed_sha=e0cc93246`, `version=2.58.236`, deployed_at `12:40:48Z` |
| Health/process | `/healthz` 200 `ok/2.58.236`; unit active/running, NRestarts=0, 1 процесс bot.py; SQLite user_version=48 |
| L4 local source | `services/tool_loop.py` lines 26-2769, 132124 chars, `source=local`, `verification=verified_running`, commit=deployed SHA, network_calls=0, manifest match; 12 assertions ok |
| L7 checkup | journal 1563 chars, unit active, process uid 999, deploy identity verified_deployed, report 2792 chars, `input_truncated=false`, `used_fallback=false`, honest partial (`bundle_status=degraded`, `coverage_ok=null`) |
| L7 direct continuation | 2 независимые формулировки -> L1 Planner, LLM decision parsed, real `read_source_code`, continuation `tool_router.py` 1-4116 -> remainder 4074, next 4117-4157 прочитан |
| I1 spool | `meme_initiative_attempt` 91822 строк, last attempt читается, spool отсутствует (0/0), маркеров `attempt_lost`/`journal_read_failed`/`operational_error` 0 |
| I2 stream | durable cursor/scope, lag 2045878, pending 8367; completed job counters: batches 5, throughput 327, truncated 5, recovered 3, llm_unavailable 0 |
| A1-04 | production PG chat_profiles + `resolve_budgets`; factory `BUDGETS_ENABLED=true`, real chats 3, effective `false` (source chat/global), 0 failed |
| FC smoke | HEAD/manifest/runtime 2.58.236, health 200, verdict `supported`/`current`, `sufficient_evidence`, answer 1414 chars, 3 evidence rows, StubBot, Telegram 0, config_persisted false, PG read-only |

## 3. L2 harness: production chain, captured final payload

- Путь: `services.direct_execution.run_simple_tools` (production tool-фаза, 0 LLM) -> `build_evidence_pack` (production fair allocation) -> `DirectChatService._l2_write_answer` (production L2 Writer) -> `llm.generate` (`CaptureLLM` записывает точные messages, сеть не вызывается).
- `CaptureLLM` deep-copies `messages` и пишет kwargs; `_l2_write_answer` принимает `evidence=` и собирает финальный user payload. Это не synthetic `_RawCanary` v1.3.0: production-функции реальные, double только LLM-транспорт.
- Факты: `delivered_chars=[79,81,13499]`, `payload_chars=13953`, `complete=true`, `tail_present=true`, `l2_writer.final_user_chars=14106`, `every_call_has_evidence=true`; cap 900 -> delivered 900, truncation marker, tail absent, `claims_full_read=false`; 22 assertions, 0 failed.
- Класс остаётся `plumbing` (LLM captured), но это strong controlled path: acceptance L2 (evidence > прежних лимитов доходит до финального payload, хвост, несколько источников, честная обрезка) покрыт production-кодом. Реальный provider-транспорт не упражнялся (RFL, не acceptance L2).

## 4. L6 harness: production tool-loop, 7 variants

- `_run_variant` вызывает production `services.tool_loop.chat_with_tools` с `ScriptedLLM` и `StubRouter`; `_record` фиксирует `finalize_mode`, `degraded`, `fallback_phrase`, envelopes, invented-fact marker.
- 7 вариантов: all_sources, one_failed, github_blocked_local_ok, local_down_remote_ok, investigation_impossible (v5: no data -> fallback_phrase, degraded, no invented), final_llm_unavailable (v6: `structured_partial`, data preserved, no stub), technical_deadline (v7: `llm`, degraded, data preserved, `all_dispatched_have_envelope`).
- 39 assertions, 0 failed; `every_call_got_result` v1-v6; `no_invented_fact_anywhere`; search+factcheck covered.
- Negative control: на master 2.58.111 v6/v7 дают `fallback_phrase` и fail `v6_meaningful_partial`/`v6_no_stub`/`v7_no_stub`; на deployed 2.58.236 v6 `structured_partial` 717 chars. Проверка различает контракт, не тавтология.
- v5 fallback при полном отсутствии данных - фактический production-контракт (`degraded/llm_error`); это не «заглушка вместо доступного отчёта», данные отсутствуют. Если owner ожидает иной текст при нулевых данных, это отдельное продуктовое требование.
## 5. k3 forensic

- 4 false assertion harness-а объяснены, реального изменения настроек после деплоя нет:
  - `override_counts_unchanged` `[5,8,31] -> [5,8,32]`: +1 override `prompts.checkup_system_prompt` от **2026-11-14T06:11:54Z** (`changed_by` админ), за 8 дней до деплоя 2.58.236; `removed/changed` пусто.
  - `chat_profiles_unchanged_since_baseline`: `updated_at == last_auto_at == 2026-11-22T13:14:05.288616Z`; content идентичен последней lore-записи 14.11 (`CUR_EQ_LAST_LORE=true`), триггеров нет; routine auto-lore touch, не изменение `chat_params`.
  - `protected_not_rewritten:models.llm_model_name`: модель изменена 2026-11-18, до деплоя; baseline 2.58.200 stale.
  - `prompts_not_overwritten`: `prompts.checkup_system_prompt` изменён 2026-11-17, до деплоя; baseline stale.
- `chat_lore_history` по `field='chat_params'` последняя 14.11, на 22.11 записей нет; `prompt_activations` после 12:00Z 0; `mca_events` 13:09-13:19Z config/prompt/override 0; journal 13:12-13:17Z override/profile/chat_params/manual_edit/api-config 0; PG triggers `chat_profiles` нет.
- Deploy 12:40:48Z, +33 мин, code-only, без config-write; связи с 2.58.236 нет. Harness labels the same profile as `chat-f42f8a1b`/`chat-bb8fd239` (evidence-side inconsistency); DB truth `chat-bb8fd239`; на вердикт k3 не влияет.
- k3 row is not one of the target rows; its `not_observed` is a stale-baseline issue for the harness owner, not a product blocker.

## 6. Per-row recommendations (strict)

| Row | Recommendation | Basis |
|---|---|---|
| `SXR-L1-01` | **REVIEW/RFL** | Effective config production observed (master OFF, no hidden caps); required >4 rounds/>6 calls/>2 tool-calls control scenario and ON/override are plumbing-only; production tool-loop path not observed. |
| `SXR-L2-01` | **VERIFIED** | Strong controlled path; 13499/13499, tail, 3 sources, cap 900 honest truncation, no full-read claim; 22/22 assertions. Provider transport RFL. |
| `SXR-L4-01` | **REVIEW/RFL** | Production read/identity/network verified; acceptance's "used in answer" and mismatched-checkout scenario not covered. |
| `SXR-L6-01` | **VERIFIED** | Strong controlled path; production chat_with_tools + 7 scripted variants; v5/v6/v7 contract, no invented facts; 39/39; negative control distinguishes master. Provider transport RFL. |
| `SXR-L7-01` | **VERIFIED** | Production checkup (journal, service, identity, local source, honest partial report) + direct continuation (2 independent formulations, LLM decision, real tool, continuation). |
| `SXR-L8-01` | **REVIEW/RFL** | `l8_rollup` covers I1/I2 only; I3/I5/I6 not_run; acceptance requires each I1-I6. |
| `SXR-A1-04` | **VERIFIED** | Production per-chat effective budgets (PG read-only + resolve_budgets); factory True vs effective False; 3 real chats; 0 failed. |
| `SFC-5-10` | **REVIEW/RFL** | `budget_scenarios` plumbing on real effective settings; production saved-budget-under-OFF path not exercised. |
| `SFC-12-07` | **REVIEW/RFL** | A-J plumbing; prior production only scenario A; current `production_smoke` does not cover B-J. |
| `SFC-13-03` | **REVIEW/RFL** | `metric_distinguishability` plumbing; provider-failure/ON-budget/hidden-enforcement production metrics not observed. |
| `SFC-14-03` | **REVIEW/RFL** | Clean production smoke (11 calls, verdict supported/current, 1414 chars, 3 evidence rows, no writes) closes prior provider-degradation gap; original-defect/new-independent-formulations matrix is one synthetic subject; additional formulations RFL. |

**Bind now:** `SXR-L2-01`, `SXR-L6-01`, `SXR-L7-01`, `SXR-A1-04`. **REVIEW/RFL:** remaining 7 rows; no `NEEDS_EVIDENCE` row (partial evidence is sufficient for the recommendation, not for binding).
## 7. Non-blocking

- **S12-R1-N01**: k3 harness подписывает один профиль как `chat-f42f8a1b` и `chat-bb8fd239` (один ts/count); DB truth `chat-bb8fd239`. Evidence-side inconsistency; baseline 2.58.200 stale (owner harness), не продукт.
- **S12-R1-N02**: L4 acceptance's "использование результата в ответе" и mismatched-checkout scenario не покрыты canary; read/identity/network покрыты.
- **S12-R1-N03**: SFC-14-03 clean smoke использует один synthetic subject (boiling water); original defect/new independent formulations matrix (plural) не полностью покрыта.
- **S12-R1-N04**: FC `production_smoke` `run_assertions` пуст: outcome (verdict/answer/DB) записан как observed, identity assertions отдельно; вывод опирается на observed fields, не на tautological assertions.
- **S12-R1-N05**: FC smoke stderr содержит нефатальный harness traceback `mca_experience.list_lessons` AttributeError (None.db); rc=0, observed, на assertions не повлиял; harness-side, не продукт.

## 8. RFL / ограничения

- `SXR-L1-01`: production tool-loop с >4 раундами/>6 вызовами/>2 tool calls в одном раунде, ON-контракт и override - не наблюдались на production; plumbing-only.
- `SXR-L4-01`: использование результата в реальном ответе и mismatched-checkout - не наблюдались.
- `SXR-L8-01`: I3/I5/I6 (lesson_rejected, reason codes, остальные пункты I) - not_run; свод не полный.
- FC `SFC-5-10`/`SFC-12-07`/`SFC-13-03`: B-J, provider-failure/ON-budget/hidden-enforcement production metrics - plumbing-only.
- `SFC-14-03`: clean production smoke есть; original-defect/new-formulations matrix - частично.
- k3 baseline 2.58.200 - обновить у владельца harness; product не менялся.
- Existing E-LAG/B03 RFL: production lag/throughput и модель 8192, archive re-anchor - не измерены в этом canary.
- Я не выполнял deploy/SSH/LLM/прод; production facts взяты из read-only canary evidence и согласованы с release worktree. `progress_scope.json`/`workflow_state.md` не изменялись.

## 9. Итог

`APPROVED_FOR_BINDING` для `SXR-L2-01`, `SXR-L6-01`, `SXR-L7-01`, `SXR-A1-04`: L2/L6 - strong controlled production path с captured/scripted LLM и non-tautological negative control; L7/A1-04 - production observations. Остальные 7 строк - `REVIEW/RFL`: L1/L4/L8 и FC B-J/metrics/original-formulations частично plumbing-only или частично покрыты. Blockers нет; k3 false объяснён stale baseline/auto-touch/пред-деплойными правками, не продукт. VERIFIED не заявляется сверх указанных четырёх строк.