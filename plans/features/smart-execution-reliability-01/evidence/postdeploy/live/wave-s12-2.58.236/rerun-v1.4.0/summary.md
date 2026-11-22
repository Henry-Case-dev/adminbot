# SMART live canary v1.4.0 — rerun на 2.58.236

- **Release:** `e0cc932469e92fb0c79aa3ef4f7045e85257e695` / 2.58.236, checkout `/var/www/admin_bot`.
- **Harness:** `smart_live_canary.py` **v1.4.0**, sha256
  `11c8a5dbdb7c5acef7060a0bbe0d3dc62cf334dc6b154917581023be1d6f77bf` (verified), planning commit
  `c03165921` (fix «state production code executed in plumbing summaries») поверх `bf4d32f84`.
- **Окно (UTC):** recon 15:13:16Z; self-test 15:14:03Z; live 15:14:03–15:14:37Z.
- **Итог:** 12 checks — **observed 7** (все production), **not_observed 5** (4 plumbing + k3),
  **error 0**, **failed_assertions 4** (все — k3, известный stale baseline). Provider **3/4**, denied 0.
- **Целевые улучшения достигнуты:** `evidence_payload` и `diagnostic_variants` → **plumbing_pass=true,
  0 failed assertions**; `effective_config` → production/observed с **`SXR-A1-04`**.
- **Не VERIFIED:** evidence для Reviewer/PM.

## 1. Checks

| Check | Status | Class | plumbing_pass | Failed | Req ids |
|---|---|---|---|---:|---|
| `effective_config` | **observed** | production | — | 0 | SXR-L1-01, SXR-K3-01, **SXR-A1-04** |
| `control_loop_off` | not_observed | plumbing | **true** | 0 | SXR-L1-01 |
| `caps_on_and_override` | not_observed | plumbing | **true** | 0 | SXR-L1-01 |
| `evidence_payload` | not_observed | plumbing | **true** | 0 | SXR-L2-01 |
| `local_source_read` | **observed** | production | — | 0 | SXR-L4-01 |
| `diagnostic_variants` | not_observed | plumbing | **true** | 0 | SXR-L6-01 |
| `checkup_real` | **observed** | production | — | 0 | SXR-H3-01, SXR-H4-01, SXR-L7-01 |
| `direct_continuation` | **observed** | production | — | 0 | SXR-L7-01 |
| `i1_spool` | **observed** | production | — | 0 | SXR-I1-01 |
| `i2_stream` | **observed** | production | — | 0 | SXR-I2-01 |
| `k3_settings` | not_observed | production | — | **4** | SXR-K3-01 |
| `l8_rollup` | **observed** | production | — | 0 | SXR-L8-01 |

Свод harness: `checks=12, observed=7, production_observed=7, not_observed=5, error=0,
failed_assertions=4, by_evidence_class={plumbing:4, production:8, unavailable:0}`.

## 2. L2 — `evidence_payload` (plumbing, 0 fails)

Production-цепочка исполнена, LLM-вызов **перехвачен** (captured), поэтому класс остаётся `plumbing`:

`services.direct_execution.run_simple_tools → build_evidence_pack → DirectChatService._l2_write_answer → llm.generate (captured)`

| Факт | Значение |
|---|---|
| `full_capacity.delivered_chars` | **[79, 81, 13499]** при `source_chars=[79, 81, 13499]` |
| `payload_chars` | 13 953 |
| `complete` / `tail_present` | **true / true** |
| `l2_writer` | `returned=true`, `calls=1`, `text_chars=41`, `final_user_chars=14 106`, **`every_call_has_evidence=true`** |
| `capacity_chars` | 3 130 432 (stage budget 782 608 input tokens) |
| `tight_capacity` | cap 900 → доставлено 900, явный truncation-маркер (`fetch_article: результат обрезан (900/13499)`) |
| assertions | 0 failed |

## 3. L6 — `diagnostic_variants` (plumbing, 0 fails)

Все **7 вариантов** прогнаны на scripted LLM; контракт подтверждён:

- `all_sources`, `one_failed`, `github_blocked_local_ok`, `local_down_remote_ok`,
  `investigation_impossible`, `final_llm_unavailable`, `technical_deadline`;
- каждый вариант: `envelopes.total == tool_calls`, `every_call_got_result=true`, `chain_denied=0`,
  `duplicates=0`, `all_dispatched_have_envelope=true`;
- `fallback_phrase=false`, `invented_fact_present=false`, `invented_fact_marker` не сработал;
- пример `all_sources`: 2 вызова (`execute_web_search`, `fact_check`), 2 ok-конверта, `source=scripted_llm`,
  `tool_context_chars=351`;
- `plumbing_pass=true`, 0 failed assertions.

Предыдущий прогон v1.3.0 давал здесь false (`v5_honest_status`, `v5_no_meaningless_stub`) из-за реального
`LLMError`; v1.4.0 переводит L6 на production tool-loop со scripted LLM — контракт закрыт.

## 4. A1-04 — effective values на production

`effective_config` (production/observed) теперь явно несёт `a1_04`:

| Поле | Значение |
|---|---|
| `source` | `read-only PG chat_profiles + services.budget_gate.resolve_budgets(chat_id)` |
| `factory_settings` | `BUDGETS_ENABLED=true`, `TOOL_CHAIN_LIMITS_ENABLED=true`, `MCA_TOOL_MAX_TOTAL_CALLS=0`, `MCA_TOOL_MAX_METERED_CALLS=0`, `MCA_TOOL_MAX_SAME_CALL=0`, `MCA_TOOL_CHAIN_TIMEOUT_SECONDS=0.0`, `CHAT_UNKNOWN_MODEL_WINDOW=1 000 000`, `MODEL_CAPACITY_RESOLVER_ENABLED=true`, `SOURCE_READ_ENABLED=true` |
| `master_global` | `budgets_enabled=false`, `source=global`, `known=true`, `stale=false` |
| `real_chats` | 3 (анонимизированы: `chat-39b94607`, `chat-bb8fd239`, `chat-316e52ba`) |
| `per_chat_effective` (пример) | `chat-c29f51e6`: `budgets_enabled=false`, **`source=chat`**, `known=true` |
| `budget_flag_contract` | `chat override → global → settings.BUDGETS_ENABLED` (resolver `services.budget_gate.resolve_budgets().as_meta()`) |
| assertions | 0 failed |

Это фактические effective-значения для реальных чатов из PG, а не только Python factory — требование
`SXR-A1-04` выполнено на production-срезе.

## 5. k3_settings — без изменений (stale baseline)

4 false assertion, ровно как в forensic `forensic-k3.md` этого же релиза:
`protected_not_rewritten:models.llm_model_name` (дата 18.11 vs baseline 11.11),
`override_counts_unchanged` (+1 от правки 14.11), `chat_profiles_unchanged_since_baseline`
(auto-touch `last_auto_at`), `prompts_not_overwritten` (промпт 17.11). Harness/настройки не правились.

## 6. Покрытие S12

| Req | Статус | Check |
|---|---|---|
| `SXR-L1-01` | **observed** (production, частично) | `effective_config`; `control_loop_off`/`caps_on_and_override` — plumbing_pass |
| `SXR-L2-01` | **plumbing подтверждён** | `evidence_payload` (production chain executed, LLM captured) |
| `SXR-L4-01` | **observed** (production) | `local_source_read` |
| `SXR-L6-01` | **plumbing подтверждён** | `diagnostic_variants` (7/7, scripted LLM) |
| `SXR-L7-01` | **observed** (production) | `checkup_real` + `direct_continuation` |
| `SXR-L8-01` | **observed** (production, частичный свод) | `l8_rollup` (I3/I5/I6 not_run) |
| `SXR-A1-04` | **observed** (production) | `effective_config.a1_04` |

## 7. Ограничения / RFL

1. L2 и L6 остаются `plumbing`: production-код исполнен, но LLM — captured/scripted, реальный
   provider-путь в этих двух проверках не наблюдался.
2. `k3_settings` — stale baseline 2.58.200; обновление baseline — за владельцем harness.
3. `l8_rollup` включает `not_run` (I3/I5/I6) — свод не полный по построению.
4. `local_source_read`/`checkup_real`/`direct_continuation`/`i1_spool`/`i2_stream` — как в v1.3.0,
   без изменений.
