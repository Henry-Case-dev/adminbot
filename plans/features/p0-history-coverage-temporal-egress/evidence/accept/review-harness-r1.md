# HC-ACCEPT harness review r1 (actual tip `b71b5646`)

```json
{
 "verdict": "NEEDS_FIXES",
 "review_id": "HC-ACC-R1",
 "reviewed_tip": "b71b56467a7049b35a53fadbbccbb6bf94e32fee", "code_verified_at": "53a7b10d593ca95625bb4d3cc9cbd417ba3df56f",
 "product_base": "9b68c01e2c9d4db68861e9ecb4d64f2bdd2f5e08",
 "baseline": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
 "harness_commits": ["e122b9500", "76efbf4b4", "82624fb4f", "53a7b10d5"],
 "product_diff_vs_base": "empty (services/config/handlers/web)",
 "paired_run": "harness-round4",
 "paired_summary": {"pass": 36, "fail": 3, "not_executed": 1, "not_applicable": 2},
 "smoke": "15 passed, 2 warnings in 34.58 s (code 53a7b10d5; tip b71b5646 is evidence-only)",
 "inputs": {"snapshot_sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7", "schema": 48, "config_sha256": "150627befe24299e005fe2b53fc194ff6c54f7f67f9c57f543e1e0e9151b9f95", "as_of": 1795187666, "chat_id": -1002661910336, "timezone": "Asia/Yekaterinburg"},
 "blockers": ["HC-ACC-R1-F1 (product)", "HC-ACC-R1-F2 (product)", "HC-ACC-R1-F5 (harness)", "HC-ACC-R1-F6 (harness)"],
 "external_open_rows": ["HC-ACC-FREE-SPEECH", "HC-ACC-NO-OBJECTIVITY"],
 "resolved_since_892": ["endpoint (76efbf4b4)", "smoke/variant ancestry (82624fb4f)", "r6 invalid-JSON explanation superseded by r9/r10 402"],
 "non_blocking": ["HC-ACC-R1-N1", "HC-ACC-R1-N2", "HC-ACC-R1-N3", "HC-ACC-R1-N4", "HC-ACC-R1-N5", "HC-ACC-R1-N6", "HC-ACC-R1-N7", "HC-ACC-R1-N8"],
 "evidence_sufficient_for_accept_after_fixes": false
}
```

## 1. Actual candidate and scope

- Reviewed the current tip `b71b5646`; its code is identical to the verified `53a7b10d5` (git diff 53a7b10d5..b71b5646: evidence file only, +15/-4; no tools/tests change). Product base `9b68c01e2`; `git merge-base --is-ancestor 9b68c01e2 82624fb4f` and `82624fb4f 53a7b10d5` both return 0; `git diff --name-only 9b68c01e2 82624fb4f -- services config handlers web` returns **0 files**. The harness commits add no product change.
- The paired run `harness-round4` records `candidate.product_sha=82624fb4f` with the same zero product diff; `baseline.product_sha=1b7d43333`; `acceptance_eligible=true`; no blockers.
- No product/test/map/state edit, no deploy, no live Telegram message, no snapshot write by this review.

## 2. Inspected paths

- `tools/p0_hc_acceptance.py` at tip (`detect_variant`, `_chat_endpoint_base`, `real_text_scenarios`, `history_scenario`, `time_scenario`, `telegram_scenario`, `channels_scenario`, `scope_meta_scenarios`, `requirements_summary`, `compose_pair`).
- `tests/test_p0_hc_acceptance.py` (15 tests, incl. new `test_chat_endpoint_base_normalizes`), `tests/test_p0_hc_egress_c2.py`, `tests/test_p0_hc_telegram_egress.py`.
- Product at `9b68c01e2`: `services/tool_router.py`, `services/direct_chat_service.py`, `services/telegram_markup.py`, `services/llm_client.py`, `services/database.py`, `services/prompt_style_blocks.py`.
- Artifacts: `harness-round4/{paired,baseline,candidate}`, `harness-realtext-r9`, `r10-150/120/96`, `harness-realtext-nokey`, snapshot, effective config.
- Contract: owner input section 5 lines 84-94; map rows `HC-ACC-*`; plan Acceptance binding.

## 3. Commands and observed results

| Check | Command / evidence | Result |
|---|---|---|
| Tip identity | `git rev-parse HEAD`; `git diff --stat 53a7b10d5 b71b5646` | tip `b71b5646`; diff = evidence file only (+15/-4); `git diff --stat 53a7b10d5 b71b5646 -- tools tests` empty |
| Product identity | `git merge-base --is-ancestor 9b68c01e2 82624fb4f`; `git diff --name-only 9b68c01e2 82624fb4f -- services config handlers web` | exit 0; 0 product files changed |
| Snapshot | independent SHA-256 / sqlite open `mode=ro&immutable=1` | `b907d4c1...e06e7`, 4,721,844,224 B, schema 48, `quick_check=ok`, no `-wal`, no `-shm` created |
| Config | SHA-256 + JSON read | `150627be...`, `read_only=true`, production 2.58.225 at `1b7d43333`, host `nano-gpt.com`, tz empty -> factory `Asia/Yekaterinburg` |
| Paired round4 | `harness-round4` | 36 pass / 3 fail / 1 not_executed / 2 n/a; baseline `1b7d43333`, candidate `82624fb4f`; hashes match evidence table |
| Smoke at tip | `py -m pytest tests/test_p0_hc_acceptance.py -q` | **15 passed, 2 warnings in 34.58 s** |
| Raw endpoint | local `.env` key, `httpx.post('https://nano-gpt.com/api/v1/chat/completions', model='deepseek-v4-flash', max_tokens=16)` | HTTP 200, application/json, choices present |
| Product client | `LLMClient('https://nano-gpt.com/api/v1', ...).generate_with_metadata(...)` | HTTP 200 JSON, text `ok` |
| Real text r10 | `harness-realtext-r10-150/120/96` | all `not_executed: llm_provider_balance_402`; endpoint correct; body: available 0.000542 USD, required 0.000852 / 0.000839 / 0.000828 |
| Time oracle | candidate `extract_history_window` | `час назад` -> `unresolved`; `resolve` -> `window_unresolved`; `за последние 10 часов` -> exact 10h window; `вчера` -> exact local midnight |
| Telegram oracle | candidate `_send_direct_answer` vs `telegram_markup.send_structured` | direct plain payload keeps `\*` (36 chars); structured plain unescapes to `*` (34 chars) |

## 4. Blocking findings

### HC-ACC-R1-F1 (product, IN_SCOPE, blocking) - `TIME-HOUR-AGO` / `TIME-MINUTE-AGO`

- Contract: owner section 5 "час назад" / "минуту назад" with exact interval; map `HC-ACC-TIME`.
- Repro: candidate `9b68c01e2`: `extract_history_window("час назад")` -> `HistoryWindowSpec(kind="unresolved")`; `resolve_history_window_at(...)` -> `{from:0,to:0,reason:"window_unresolved"}`. Same for `"минуту назад"`.
- Actual: both scenarios `fail`, `relative_phrase_unresolved`, `phrase_resolved=false`, `ends_at_as_of=false`, `exact_interval=false` (round4 candidate).
- Expected: amount=1, unit=hours/minutes, `to==as_of`, `to-from==3600/60`.
- Why real: `_HISTORY_AGO_RE` requires a digit; `_HISTORY_UNRESOLVED_RES` deliberately catches the bare phrase. Production `_capture_turn_history_sample` (Direct) and `get_recent_history` both call this parser; the fallback returns a `window_unresolved` marker instead of the exact period. The candidate is more honest than baseline but still fails the owner's named phrase.
- Fix: allow a bare unit (=1) in the grammar, keep `"10 часов"` without a marker as None; add helper-level and Direct-level tests; re-run.

### HC-ACC-R1-F2 (product, IN_SCOPE, blocking) - `TG-LITERAL`

- Contract: owner section 5 "буквализм со звёздочками/кодом"; section 4 "no raw format garbage"; map `HC-ACC-TELEGRAM`.
- Repro: `_send_direct_answer(bot, 7, r"2 * 2 = 4; \*не жирный\*; snake_case", None)` delivers 36 chars with `raw_backslash_star=2`; `telegram_markup.send_structured` with the same input delivers 34 chars, no `\*`.
- Actual: `TG-LITERAL` fail: `no_raw_markers=false`, `literal_clean=false`, `parse_mode=None`, `text_sha256=fcd3bd91...`; baseline is identical (no regression, but no C-slice fix).
- Expected: `2 * 2 = 4; *не жирный*; snake_case`, no `parse_mode`, no `\*`, no content loss.
- Why real: the ordinary plain branch in `_send_direct_answer` sends `text` through `_send_traced` and never calls `_tm.render_plain`; C1 already implements the correct literal render and `tests/test_p0_hc_telegram_egress.py::test_literal_stars_stay_plain` asserts it. C2's own `test_escaped_stars_are_not_forced_into_html` asserts the opposite ("backslash not lost") and must be updated as part of the fix; do not weaken the unescaped-star case.
- Fix: apply `render_plain`/`send_structured` on the ordinary plain branch, preserve byte parity for text without escapes, update the C2 test deliberately, add the call-site test, re-run the battery.

### HC-ACC-R1-F5 (harness, blocking for acceptance integrity) - n/a counted as coverage; partial segment absent

- Contract: owner history battery includes "full available vs incomplete segment vs tool error vs no messages vs unknown ingestion gap"; map `HC-ACC-HISTORY`.
- Actual: `requirements_summary` (tip lines 2442-2461) returns `pass` when there is at least one pass and no fail/not_executed; `not_applicable` does not block. The artifact reports `HC-ACC-HISTORY: pass` although `HIST-INGESTION-GAP` is n/a and there is no "partial segment" scenario at all.
- Expected: a mandatory sub-case that is n/a or absent must make the requirement `partial`/`not_verified`, not `pass`; add `HIST-PARTIAL` (forced page failure/timeout with `incomplete=1` and a named reason, then a resume that loses nothing) and a gap-honesty case (assert the Writer block says available rows are not proof of continuity).
- This is the same class of error the harness correctly avoids for `not_executed`; `not_applicable` must not become a silent pass.

### HC-ACC-R1-F6 (harness, blocking for `HC-ACC-TIME`) - missing mandatory TIME sub-cases

- Contract: owner section 5 "local midnight boundary (today/yesterday)" and "forwarded old quote in a fresh message".
- Actual: `TIME-LOCAL-MIDNIGHT` tests only `"вчера"`; no `"сегодня"` boundary. `TIME-FORWARD` only checks the `"Переслано"` marker; it does not verify that old forwarded/quoted content is not presented with the fresh message's date (or that the old date is preserved).
- Expected: add a `"сегодня"` midnight-to-as-of case and a forwarded/quoted-old-content case with exact timestamp assertions; then re-run.

### HC-ACC-R1-F8 (external, open rows, NOT a product defect) - real text blocked by provider balance

- After the endpoint fix, r10-150/120/96 all return HTTP 402 `insufficient_balance`: available 0.000542 USD, required 0.000852/0.000839/0.000828; the input share dominates, so lowering output does not fit. r9 (200 tokens) was 0.000555 required; all are the same local-key limitation.
- `HC-ACC-FREE-SPEECH` / `HC-ACC-NO-OBJECTIVITY` remain `not_executed`; static proof passes (2426 added lines scanned, 0 hits) and the product diff has no prompt/Core change, so "no new filter" is well supported. The owner's "preserved in actual answers" part is not proven; either top up the key and run one bounded call, or record an explicit owner-accepted "not covered" limitation. Do not mark these rows pass on static evidence alone.

## 5. Resolved since 892374420

- Endpoint: `real_text_scenarios` now prefers `LLM_BASE_URL` from the loaded `.env`, strips a duplicate `/chat/completions`, appends only once, and records the endpoint; r9/r10 show `https://nano-gpt.com/api/v1/chat/completions`. The old r6 `LLMBadResponseError` was a harness URL bug, not an environment limitation. Resolved in `76efbf4b4`.
- Smoke/variant ancestry: `detect_variant(head, code_root)` accepts a descendant with zero product diff; `82624fb4f`; smoke is 15 passed at tip. Resolved.
- `r6` must not be cited as evidence of unavailable real text; use r9/r10 and state 402.

## 6. Non-blocking

- `HC-ACC-R1-N1`: `CH-STORAGE-WRITER` asserts only `"UTC"` / `"ответ на"` presence, not exact `sent_at`/edited/forward values; the real snapshot row carried reply only (edit/forward only in the fixture smoke). Add exact-value oracles.
- `HC-ACC-R1-N2`: `HIST-10H`/`24H` compute the window in the harness and inject it via `capture_history_range` (this mirrors production). I verified `"за последние 10 часов"` resolves to exactly the artifact's `from/to`; add that assertion to make the end-to-end binding explicit.
- `HC-ACC-R1-N3`: the smoke does not assert that `TG-LITERAL`/`TIME-HOUR-AGO` are reported `fail`; add a discriminatory test so an "all pass" regression is caught.
- `HC-ACC-R1-N4`: `provider_error_body` is not scanned by `validate_no_text`; a provider could echo prompt text. Extend the guard before using such artifacts as public evidence.
- `HC-ACC-R1-N5`: the 892 exception path omitted `endpoint` (r6 `endpoint=null`); fixed in `76efbf4b4`; keep it.
- `HC-ACC-R1-N6`: round4 labels the candidate `product_sha=82624fb4f` (harness tip). The zero product diff is proven, but for strict identity record `product_base_sha=9b68c01e2` + the empty diff in the artifact, or use a clean `9b68c01e2` worktree.
- `HC-ACC-R1-N7`: `HC-COMPAT-REUSE` / `HC-SEQ-ADMISSION` are reported `pass` on file existence and ancestry alone. I independently checked the substantive COMPAT part (no prompt file changed, no second engine, no DDL, one planned C1 module); the harness should relabel these as process/reviewer-owned or add real checks. `HC-PROC-SCOPED` is correctly `not_applicable`, not a pass.
- `HC-ACC-R1-N8`: evidence header says branch tip `82624fb4f` and the smoke snippet says `# 14 passed`, while the body says 15 and the actual tip is `b71b5646`; update the prose after the final evidence commit.

## 7. Coverage and sufficiency

- Verified as harness mechanics: paired exact SHAs, same snapshot/config/as-of, denominators, no message text, `not_executed` not turned into pass, snapshot hash stable, no `-shm`.
- `HC-ACC-HISTORY`: 9/10 scenarios executed; `HC-ACC-HISTORY=pass` is not valid until F5 is fixed (partial segment + n/a aggregation).
- `HC-ACC-TIME`: 11/13 pass; F1 is a product blocker; F6 sub-cases must be added before a pass claim.
- `HC-ACC-CHANNELS`: 8/8 pass incl. storage->Writer on the real snapshot; exact-timestamp oracle is weak (N1), not blocking.
- `HC-ACC-TELEGRAM`: 5/6 pass; F2 is a product blocker.
- `HC-ACC-PAIRED`: mechanics sound; re-run required after F1/F2/F5/F6.
- `HC-ACC-COMPAT-REUSE`: substantively supported by this static diff review; harness label weak (N7).
- `HC-ACC-SCOPE-BOUNDS`: pass; my diff check agrees (only allowed product files, no DDL, one planned new module).
- `HC-ACC-FREE-SPEECH` / `HC-ACC-NO-OBJECTIVITY`: static-only; real text blocked by 402 (F8). Not sufficient to mark pass; need one bounded real call or an explicit limitation.
- `HC-ACC-SEQ-ADMISSION`: ancestry only; process evidence is outside the harness (N7).
- `HC-PROC-SCOPED`: not_applicable; never a pass.

**Answer:** not sufficient for ACCEPT now. After F1/F2 (product) and F5/F6 (harness) plus a clean paired re-run, HISTORY/CHANNELS/TIME/TELEGRAM/PAIRED can be accepted. COMPAT/SCOPE are supported by this review; SEQ/PROC remain process-owned. FREE-SPEECH/NO-OBJECTIVITY need a funded bounded real call or an explicit owner-accepted "not covered" limitation. 402 is not a product defect.

## 8. Proof limitations

- Telegram is proven by fake Bot API payloads (owner allows this), not a live chat; no live Telegram test was performed.
- History/channels use the read-only production copy with real product code; no live process and no generated Writer prose.
- The snapshot does not expose unknown ingestion gaps; n/a is honest at scenario level but cannot support a requirement-level pass.
- Reviewer did not approve any post-review code change; the code was verified at `53a7b10d5`, and `b71b5646` is evidence-only (verified by `git diff`).
