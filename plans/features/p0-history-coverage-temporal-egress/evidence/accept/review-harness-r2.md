# HC-ACCEPT harness review r2 (F1/F2/F5/F6 corrective)

```json
{
  "verdict": "NEEDS_FIXES",
  "review_id": "HC-ACC-R2",
  "candidate": "4bb7e593c5d4b085290ff7f034f0f1b28b0233bb",
  "candidate_parent": "9b68c01e2c9d4db68861e9ecb4d64f2bdd2f5e08",
  "harness": "f0406347a9f8d387c4250a31d943f6d6a261b67d",
  "baseline": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "product_diff_vs_parent": ["services/direct_chat_service.py", "services/tool_router.py"],
  "product_diff_lines": "+30/-7",
  "test_diff_vs_parent": ["tests/test_p0_hc_coverage.py", "tests/test_p0_hc_egress_c2.py"],
  "paired_run": "harness-round5",
  "paired_sha256": "dc6bf8c87e5f2a701af5dbd64ad41f0a262e7fb96ad1ea8bbb363f3940c220cb",
  "candidate_json_sha256": "537d42b0b4716eca0dde423b4b6f6bafa37ba83684fb4991d44c8c90f06e3f10",
  "baseline_json_sha256": "aa399aa3c5c503fa88c0e1a494f49fdcd2e314d1d9d754a3e13491bdba3775a4",
  "paired_summary": {"scenarios": 45, "pass": 40, "partial": 1, "fail": 0, "not_executed": 1, "not_applicable": 3},
  "inputs": {"snapshot_sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7", "snapshot_bytes": 4721844224, "schema": 48, "config_sha256": "150627befe24299e005fe2b53fc194ff6c54f7f67f9c57f543e1e0e9151b9f95", "as_of": 1795187666, "chat_id": -1002661910336, "timezone": "Asia/Yekaterinburg", "mode": "production-copy", "acceptance_eligible": true, "blockers": []},
  "requirements_observed": {"HC-ACC-TIME": "pass", "HC-ACC-TELEGRAM": "pass", "HC-ACC-CHANNELS": "pass", "HC-ACC-HISTORY": "partial", "HC-ACC-PAIRED": "partial", "HC-SCOPE-BOUNDS": "pass", "HC-COMPAT-REUSE": "not_applicable", "HC-SEQ-ADMISSION": "not_applicable", "HC-PROC-SCOPED": "not_applicable", "HC-ACC-FREE-SPEECH": "not_executed", "HC-ACC-NO-OBJECTIVITY": "not_executed"},
  "closed_this_round": ["HC-ACC-R1-F1", "HC-ACC-R1-F2", "HC-ACC-R1-F5", "HC-ACC-R1-F6", "HC-ACC-R1-N3", "HC-ACC-R1-N4", "HC-ACC-R1-N5", "HC-ACC-R1-N6", "HC-ACC-R1-N7", "HC-ACC-R1-N8"],
  "blocking": ["HC-ACC-R2-F1"],
  "non_blocking": ["HC-ACC-R2-N1", "HC-ACC-R2-N2", "HC-ACC-R2-N3", "HC-ACC-R2-N4", "HC-ACC-R1-N1 (carried)", "HC-ACC-R1-N2 (carried)"],
  "external_open_rows": ["HC-ACC-FREE-SPEECH", "HC-ACC-NO-OBJECTIVITY"],
  "evidence_sufficient_for_accept_after_fixes": false,
  "verified_product_code": true,
  "post_review_code_edits_by_reviewer": false
}
```

## 1. Scope actually reviewed

- Product candidate `4bb7e593c` (branch `fix/p0-hc-accept`, parent `9b68c01e2`), harness `f0406347a` (branch `p0/hc-accept`), baseline `1b7d43333`.
- `git diff --name-only 9b68c01e2 4bb7e593c` = exactly the 2 product files plus the 2 product test files; product diff `+30/-7`, no DDL/migration/prompt/flag/dependency/second retrieval or store (`git diff ... -- services config handlers web main.py requirements.txt`).
- Only the four corrective items were deep-checked; unchanged accepted areas were re-checked only where the fix could reach them (plain egress delivery, history window parsing, harness aggregation).

## 2. Independently inspected

- `services/tool_router.py`: `_HISTORY_BARE_AGO_RE`, order inside `extract_history_window`, `is_history_period_request`, `resolve_history_window_at`, `get_recent_history` step 5a (range capture, FTS forbidden), `_history_range_bound_page`, `_format_history_page` (incomplete/anchor_missing), `capture_history_range`.
- `services/direct_chat_service.py`: `_send_direct_answer` plain branch (`render_plain(_markup_source)`), HTML branch, lore/deep_research fallbacks, `_capture_turn_history_sample`, `_history_range_note`.
- `services/telegram_markup.py` (`decide_markup`, `_parse_blocks`, `_render_blocks`, `_parse_inline`, `render_plain`), `services/outgoing_guard.py`, `services/send_text` path (`smartmodule_utils._send_once` -> `telegram_send.send_text` -> `sanitize_outgoing`).
- Harness: `history_scenario` (partial/gap), `_TruncatingPageDb`, `time_scenario` (`TIME-TODAY`, `TIME-FORWARD-OLD-QUOTE`), `requirements_summary`, `compose_pair`, `overall_status`, `_status_counts`, `validate_no_text`, `run_single` (`product_base_sha`/`product_diff_*`), `open_readonly_service`; `tests/test_p0_hc_acceptance.py`.
- Contract: owner input `plans/owner_inputs/2026-11-21-p0-history-coverage-temporal-egress.md` lines 84-94 (History "неполный сегмент"/"неизвестный ingestion gap", Time "час/минуту назад" + "пересланная старая цитата", Telegram "буквализм"), approved B review `evidence/time/review-b-r2.md`, `HC-TIME-PAYLOAD-PROOF`.
- Artifacts: `WorkspaceData/accept/p0-hc/harness-round5/{paired,candidate,baseline}`, snapshot, effective config.

## 3. F1 - closed (product)

`_HISTORY_BARE_AGO_RE = \b(час|минуту|день|неделю|сутки)\s+назад\b` is checked after the half-hour and "сутки" rules and before the numeric loop, so it adds a parse and removes none.

Independent grammar probe (`extract_history_window` + `resolve_history_window_at`, as_of 1795187666):

| input | kind / amount / unit | from..to |
|---|---|---|
| что было час назад | duration 1 hours | 1795184066..1795187666 (3600) |
| минуту назад | duration 1 minutes | 1795187606..1795187666 (60) |
| день назад / сутки назад | duration 1 days | 1795187666-86400..as_of |
| неделю назад | duration 1 weeks | 604800 s |
| полчаса назад | duration 30 minutes | 1800 s (existing half-hour rule, not 1 hour) |
| пару часов / несколько дней / пара дней / два часа назад | unresolved | window_unresolved |
| 30 минут назад / 2 часа назад / за 3 дня / последние 10 часов / за последний час | 30m / 2h / 3d / 10h / 1h | numeric forms unchanged |
| 10 часов (без маркера) | None | parity |
| через час | None | no false period |
| последние 400 сообщений | None | count, not period |
| Час Назад (регистр) | duration 1 hours | normalization works |

`to == as_of`, `from == as_of - seconds`, `clamped=0`, `reason=""` for all bare forms.

Integration (not regex-only), independent probe on a real in-memory SQLite through the product router:

- `get_recent_history` with "что было минуту назад / час назад / неделю назад" returns `window_kind=time_range`, `window_from=as_of-60/3600/604800`, `window_to=as_of`, `status=ok`, 1/2/4 matching rows; `memory.search_long_term.await_count == 0` (no FTS substitution).
- "что было пару часов назад" returns `ОШИБКА get_recent_history: window_unresolved` (fail-closed, no silent FTS).
- `DirectChatService._capture_turn_history_sample("что было час назад")` -> that exact range; `("час назад")` without history intent -> `None` (approved F3 gate, parity); plural -> `unresolved` marker.
- Natural phrasings with intent ("что случилось/происходило/обсуждали/покажи ... час назад") all pass `is_history_period_request`.

Deliberate behavior worth naming: the bare phrase alone is not a period request (F3); only a history intent opens the window. This is the accepted A contract, not a regression.

## 4. F2 - closed (product)

Cross-tree A/B/C probe: the same 17 texts through `DirectChatService._send_direct_answer` with a payload-recording fake Bot on baseline `1b7d43333`, C2 `9b68c01e2` and candidate `4bb7e593c`, then byte comparison of the delivered payloads.

- Candidate vs C2 differs only in: `\*...\*` -> `*...*` (intended), `C:\\new` -> `C:\new` (Markdown escape for `\\`), CRLF -> LF. Everything else is identical.
- C2 vs baseline differs in `**literal**` -> `<b>literal</b>` (that is the already-approved C2 channel choice; untouched by this fix).
- Exact literal render verified end-to-end, one send call each, `parse_mode` absent: `2 * 2 = 4; \*не жирный\*; snake_case` -> `2 * 2 = 4; *не жирный*; snake_case` (35 -> 33 chars); `\*\*буквально\*\*` -> `**буквально**` (text, not HTML); `\`code\`` -> `` `code` ``; single `*`, `snake_case`, Windows path with single backslashes, tabs/leading spaces/blank lines, 5000-char line, emoji, `#tag`, trailing spaces, URLs are byte-identical.
- 35 adversarial plain texts: parity holds in `plain` mode for every case except a whitespace-only message (baseline `send_chunked_reply` also sends nothing) and CR/CRLF normalization.
- Non-plain text never reaches this line: `decide_markup` returns `telegram_html` for headings/quotes/lists/fences/bold/code/links/strike, and those paths are not in the diff. HTML branch, rich, lore/deep_research and `/summary` untouched (diff inspection + `tests/test_p0_hc_egress_c2.py` 31 passed).
- Double sanitize is not a behavior change: `send_text` already applies `sanitize_outgoing` at the transport, so `<thought>`/`fact:\d` were stripped in baseline delivery too (verified: `thought` and `ids` samples are byte-identical baseline vs candidate).

## 5. F5 - closed (harness), with mutation evidence

Shipped behavior on the fixture (`history_scenario`, kind=partial, 90 rows):

- `HIST-PARTIAL` = `pass` with `honest_incomplete`, `no_silent_completion`, `not_claimed_complete`, `range_contract`, `source_proof`, `ids_within_window`, `resume_executed`, `resume_keeps_delivered`, `resume_covers_range` all true; `incomplete_reason=anchor_missing`; resume read 3 pages and covered the range.
- Reviewer mutations (probe, no repository edits):
  - M2 - truncation removed (`_TruncatingPageDb` replaced by a pass-through proxy): **fail**, `truncated_page_not_reported`, `honest_incomplete=false`, `not_claimed_complete=false`.
  - M3 - product response mutated to hide incompleteness (`incomplete=1`->`0`, `reason=anchor_missing`->`"` in the header): **fail**, `truncated_page_not_reported`, `honest_incomplete=false`.
  - The scenario is therefore discriminating, not tautological.
- Aggregation mutation: `[pass, not_applicable]` and `[pass, not_executed]` -> requirement `partial`; `[partial]` -> `partial`; only all-`pass` -> `pass`. `HISTORY_CASES` contains `HIST-PARTIAL`; `not_applicable` can no longer produce a requirement-level pass.
- Gap honesty: `HIST-INGESTION-GAP` = `partial` with a named reason; `writer_coverage_guard_present`/`writer_guard_forbids_coverage_claim` check the real `direct_chat_service._history_range_note` -> `_l1.HISTORY_RANGE_NOTE` ("...не утверждай охват до результата"). Existence-only check, but it never upgrades the row to pass.
- `_TruncatingPageDb` is a read-only proxy: it only intercepts `get_recent_messages` (first page real, later pages empty) and delegates `execute`; it lives on a `mode=ro` connection with `PRAGMA query_only=ON`, wraps `db` only for the one partial dispatch, and the resume probe deliberately uses the untouched `db`. No write capability, no cross-scenario contamination.

## 6. F6 - closed (harness), DST-checked outside the pinned zone

`TIME-TODAY` was re-derived with an independent zoneinfo reference for `Asia/Yekaterinburg` (pinned), `Europe/Berlin`, `America/New_York`, `UTC`: normal day, spring-forward day, fall-back day, and exact local midnight.

- `today.from == local midnight`, `today.to == min(as_of, next_midnight-1)`, `clamped=1` exactly when the day end was clamped, `yesterday.to == today.from-1`, `yesterday.from == previous midnight`, ordering holds.
- Transition days are not treated as 24h: Berlin 2026-03-29 at 12:00 -> 11h elapsed, 2026-10-25 at 12:00 -> 13h; New York 2026-03-08 -> 11h, 2026-11-01 -> 13h. All assertions true.

`TIME-FORWARD-OLD-QUOTE` (candidate raw row): 6/6 checks true - old timestamp preserved on the old line, fresh line carries the current `as_of` timestamp, fresh line not backdated with the old stamp, `Переслано` marker, `ответ на tg:1901` identity, and `_message_candidate` source/recorded split. The row is honest `fixture=true` with a reason; the baseline fails the same synthetic case (`forward_old_quote_time_mixed`), so the case discriminates. A live archive row of that exact shape does not exist, so this is the strongest available proof of the line builders; it must be read as a deterministic fixture, not as archive evidence (see N1).

## 7. Paired round5 - facts match the claim

- All three SHA-256 values recomputed and equal to the recorded ones (paired/candidate/baseline); snapshot `b907d4c1…e06e7` recomputed over 4 721 844 224 B; config `150627be…1b9f95` recomputed; `as_of`, chat, timezone pinned and identical in both variants; `mode=production-copy`, `acceptance_eligible=true`, `blockers=[]`, `product_diff_clean=true`, `network_guard=true`.
- `NO-TEXT` pass; independent scan of both raw and paired JSON finds no prose string longer than 60 chars outside named reason/limitation fields; payload summaries contain only lengths/hashes.
- Snapshot spot checks: the `HIST-PARTIAL` window 1795184875..1795187666 contains exactly 90 rows (matches `expected_rows`) and the 40 delivered ids 2422729..2422768 all fall inside it; the `HIST-10H` window contains exactly 2283 rows (matches `recall.den`).
- Statuses: 40 pass / 1 partial / 0 fail / 1 not_executed / 3 n/a. Requirements `TIME`, `TELEGRAM`, `CHANNELS` = pass; `HISTORY`, `PAIRED` = partial; `COMPAT/SCOPE/SEQ/PROC` = not_applicable or process-owned; `FREE-SPEECH`/`NO-OBJECTIVITY` = not_executed. Nothing is inflated: `HC-ACC-HISTORY=pass` is gone, and `TIME=pass` is not claimed on a live Writer run.

## 8. Five failures in `tests/test_direct_chat.py` - stale pre-B oracles (test-only)

Reproduction on the candidate worktree: `python -m pytest tests/test_direct_chat.py -q` -> **156 passed, 5 failed**. Same 5 fail on `9b68c01e2` and on the B evidence tip `d8c8db4b5`; **5 passed** on baseline `1b7d43333`. The failure starts exactly at the approved B change (`1fe684d36`, HC-B-F1), not at C2 or at this corrective.

Cause: the approved B contract adds the confirmed reply edge to the raw Thread/Branch line. Actual lines now read, for example:

- `[test_bot [bot] | tg:40 | ответ на tg:30]: я твой кошмар`
- `[01.01.1970 00:01 UTC | петя [20] | tg:50 | ответ на tg:40]: а почему так?`

The old assertions stop at `| tg:NN]:`, so `str.index` raises. The UTC stamp is not the breaker (the substring starts at the author); the reply segment is. No edited_at appears in these fixtures. This is the same class as `HC-B-NB1` (`test_evol015`), which C2 later fixed exactly this way (add the real reply edge to the oracle, keep byte-parity): committed precedent.

Required minimal test-only update (no product change, no weakened checks; order/TTL/hop-cap/count assertions stay):

1. `TestContextPartitioning::test_thread_renders_top_down_with_bot_reply`
   `вася [10] | tg:100]` -> `вася [10] | tg:100 | ответ на tg:50]`; bot line `tg:50` unchanged.
2. `TestRound8CurrentQuestionAndBranch::test_branch_block_rendered_for_reply_chain`
   `test_bot [bot] | tg:50]` -> `test_bot [bot] | tg:50 | ответ на tg:40]`; `петя [20] | tg:100]` -> `петя [20] | tg:100 | ответ на tg:50]`; `вася [10] | tg:40]` unchanged.
3. `TestRound8CurrentQuestionAndBranch::test_branch_capped_by_hops`
   `петя [20] | tg:100]` -> `петя [20] | tg:100 | ответ на tg:50]`; `вася`/`test_bot` absence assertions unchanged.
4. `TestRound8ThreadThroughBot::test_thread_full_chain_through_bot_replies`
   bot40 -> `| tg:40 | ответ на tg:30]`; row50 -> `| tg:50 | ответ на tg:40]`; bot60 -> `| tg:60 | ответ на tg:50]`; row70 -> `| tg:70 | ответ на tg:60]`; row30 unchanged; `thread.count("[bot] |") == 2` still holds.
5. `TestRound8ThreadThroughBot::test_thread_break_after_ttl_expiry`
   `вася [10] | tg:70]` -> `вася [10] | tg:70 | ответ на tg:60]`; TTL and "ты кто?/я твой кошмар not in thread" assertions unchanged.

Re-review after this change is limited to the five assertions (green file, no other behavior touched).

## 9. Findings

### HC-ACC-R2-F1 - blocking, test-only (stale pre-B oracle, 5 tests)

- Contract refs: B `HC-B-F1` / `HC-TIME-PAYLOAD-PROOF` (approved in `review-b-r2.md`); project rule "do not ship with skipped/failing mandatory tests".
- Repro: `pytest tests/test_direct_chat.py -q` on `4bb7e593c` -> 5 failed; same 5 pass on `1b7d43333`.
- Expected: the canonical Thread/Branch oracle contains the approved reply segment; suite green.
- Actual: 5 assertions expect the pre-B line without `| ответ на tg:…`; the product output is the approved post-B format.
- Disposition: narrow test-only corrective per section 8; product code must not change; then a delta re-review of exactly these five assertions.

### HC-ACC-R2-N1 - non-blocking (evidence transparency)

`TIME-FORWARD-OLD-QUOTE` is `fixture=true` in the candidate raw JSON (correct), but `compose_pair`/the paired markdown do not carry `fixture`/`fixture_reason`, so the composed pass looks archive-backed. Fix: copy both fields into the composed row and mark the table row. Not blocking: the primary artifact is honest and the case is a deterministic rendering proof.

### HC-ACC-R2-N2 - non-blocking (acceptance row strength)

`TG-LITERAL` asserts no `\*`, no `**`, no HTML and `parse_mode=None`, but not the exact delivered text. A regression that drops content while also dropping the escape would still pass the row. Content preservation is covered by `test_escaped_literal_markers_plain_without_backslashes` and by this review's probe; adding `joined == "2 * 2 = 4; *не жирный*; snake_case"` would close it at the acceptance level.

### HC-ACC-R2-N3 - non-blocking (coverage shape)

`TIME-HOUR-AGO`/`TIME-MINUTE-AGO` exercise only the pure parser/resolver; the Direct/tool integration is proven by product tests and by this review's router probe (exact window, zero FTS calls). Consider calling `is_history_period_request`/`_capture_turn_history_sample` in the row so the integration is inside the acceptance artifact.

### HC-ACC-R2-N4 - non-blocking (documented plain-path normalization)

On the plain path `render_plain` normalizes CRLF/CR to LF and interprets Markdown escapes for punctuation (`\\` -> `\`, `\(`/`\#`/`\_` etc.). Visually inert in Telegram, `\*` removal is the requested behavior, and single backslashes (Windows paths) are untouched; keep it documented if byte-exactness is ever required.

### Carried non-blocking (unchanged, not re-blocking)

- `HC-ACC-R1-N1`: `CH-STORAGE-WRITER` still asserts presence (`UTC`, `ответ на`, `ред.`, `Переслано`), not exact values.
- `HC-ACC-R1-N2`: `HIST-10H`/`24H` still inject the harness-computed window instead of asserting that the phrase resolves to it.

## 10. Closed since r1

- `HC-ACC-R1-F1`: bare single-unit forms resolve to exactly 1 unit, exact interval, integrated in tool and Direct paths.
- `HC-ACC-R1-F2`: plain branch delivers the literal render, `\*` disappears, `**…**` escaped stays text, no content loss, one send, no HTML conversion.
- `HC-ACC-R1-F5`: `HIST-PARTIAL` exists and is mutation-discriminating; gap is `partial`, never pass; n/a aggregation can no longer produce pass.
- `HC-ACC-R1-F6`: `TIME-TODAY` (verified across DST zones) and `TIME-FORWARD-OLD-QUOTE` (6 exact timestamp/identity checks, honest fixture) added.
- `HC-ACC-R1-N3`: smoke asserts the known gaps stay `fail` and that flipping them flips requirement/overall status both ways.
- `HC-ACC-R1-N4`: provider error body redacted + prompt-echo scan in `validate_no_text`.
- `HC-ACC-R1-N5`: endpoint preserved on the text path.
- `HC-ACC-R1-N6`: `product_base_sha`/`product_diff_paths`/`product_diff_clean` recorded; candidate SHA equals the reviewed SHA.
- `HC-ACC-R1-N7`: `META-COMPAT`/`META-SEQ` are `not_applicable`, no fake pass; `META-SCOPE` pass is a diff check verified here.
- `HC-ACC-R1-N8`: evidence header/tip/test counts match the actual run (20 passed at `f0406347a`).

## 11. External and limitations

- Real Writer text was not run: provider balance is HTTP 402 (external). `HC-ACC-FREE-SPEECH`/`HC-ACC-NO-OBJECTIVITY` remain `not_executed`; static meta scan is not an answer-quality proof. Honest, not a product defect.
- History/channels run on a read-only production copy with real product code; no live bot process, no generated Writer prose, fake Bot API payloads only (allowed).
- `TIME-FORWARD-OLD-QUOTE` is a deterministic fixture; the snapshot cannot prove that shape.
- `HIST-INGESTION-GAP` remains unprovable from this snapshot by design.
- No deploy, no DDL, no flags, no production write; reviewer made no product/test/map/ledger edit. This review is not VERIFIED and does not accept on behalf of PM/Builder.

## 12. Verdict

F1, F2, F5 and F6 are fixed and independently verified; the paired round5 artifact is honest and not inflated. The only remaining blocker for ACCEPT is `HC-ACC-R2-F1`: five stale pre-B oracles in `tests/test_direct_chat.py` must be updated test-only to the approved Thread/Branch format (exact edits in section 8), then the file and only those assertions are re-reviewed.

---

# Addendum - delta re-review of HC-ACC-R2-F1 (test-only oracles)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "review_id": "HC-ACC-R2-ADD1",
  "supersedes": ["HC-ACC-R2-F1"],
  "scope": "tests/test_direct_chat.py only (five oracles from section 8)",
  "product_candidate_still": "4bb7e593c5d4b085290ff7f034f0f1b28b0233bb",
  "test_delta_commit": "e26ebc16311f83d4df5ec265ce2933ee19e11440",
  "test_delta_parent": "4bb7e593c5d4b085290ff7f034f0f1b28b0233bb",
  "test_delta_files": ["tests/test_direct_chat.py"],
  "test_delta_lines": "+12/-12",
  "product_diff_in_delta": "empty (services config handlers web main.py requirements.txt)",
  "runs": {"tests/test_direct_chat.py": "161 passed, 0 failed (15.13 s)", "collect": "161 tests collected (unchanged)", "targeted_five": "5 passed (4.00 s)", "related_trio": "test_evol015_quote_pipeline + test_p0_hc_egress_c2 + test_history_segments => 79 passed, 0 failed"},
  "blocking": [],
  "non_blocking_unchanged": ["HC-ACC-R2-N1", "HC-ACC-R2-N2", "HC-ACC-R2-N3", "HC-ACC-R2-N4", "HC-ACC-R1-N1 (carried)", "HC-ACC-R1-N2 (carried)"],
  "external_open_rows": ["HC-ACC-FREE-SPEECH (402)", "HC-ACC-NO-OBJECTIVITY (402)"],
  "verified_claim": false,
  "deploy_or_db_or_llm": false
}
```

## Delta actually reviewed

- `git log --oneline 4bb7e593c..e26ebc163` = exactly one commit (`e26ebc163`, parent `4bb7e593c`).
- `git diff --name-only 4bb7e593c e26ebc163` = `tests/test_direct_chat.py` only; 12 insertions / 12 deletions.
- `git diff --name-only 4bb7e593c e26ebc163 -- services config handlers web main.py requirements.txt` = empty; product code is byte-identical to the reviewed candidate.
- No harness, fixture, map, plan or ledger file is in the delta; no new worktree.

## Diff review (against section 8 of this artifact)

The diff contains exactly the five prescribed oracles and nothing else:

1. `test_thread_renders_top_down_with_bot_reply` - `вася [10] | tg:100 | ответ на tg:50]`; bot line `tg:50` unchanged.
2. `test_branch_block_rendered_for_reply_chain` - bot50 `| ответ на tg:40]`, row100 `| ответ на tg:50]`; row40 unchanged; block-order assertions intact.
3. `test_branch_capped_by_hops` - row100 `| ответ на tg:50]`; the `вася`/`test_bot` absence assertion intact.
4. `test_thread_full_chain_through_bot_replies` - bot40 `| ответ на tg:30]`, row50 `| ответ на tg:40]`, bot60 `| ответ на tg:50]`, row70 `| ответ на tg:60]`; row30 unchanged; strict `index` chain intact; `thread.count("[bot] |") == 2` intact.
5. `test_thread_break_after_ttl_expiry` - row70 `| ответ на tg:60]`; TTL `+4000` (TTL 3600) and the `ты кто?`/`я твой кошмар` absence assertions intact.

Cross-checks:

- Programmatic presence check: all seven expected fragments introduced by the fix are present, and the seven pre-B fragments are absent.
- The only remaining pre-B fragment is `test_thread_breaks_without_parent_link` (`test_bot [bot] | tg:40]: ...`), which is correct: in that fixture the bot reply has no parent link, the line carries no reply segment, the test is untouched and green, and it remains the no-reply byte-parity guard.
- No `pytest.mark.skip` / `xfail` / `pytest.skip` added (count 0); `--collect-only` = 161 tests, same as before the fix (156 passed + 5 failed), so no test was added, removed or deselected.
- Reply ids in the new expectations match the fixtures (`reply_to_id` and `remember_bot_reply(parent_tg_message_id=...)`); no `(uid N)` suffix appears because those fixtures set no `reply_to_author_id`, which matches the actual rendered lines.

## Runs (this review, candidate worktree, Python 3.12)

| Command | Result |
|---|---|
| `pytest tests/test_direct_chat.py -q` | **161 passed, 0 failed** in 15.13 s |
| same five tests by node id | **5 passed** in 4.00 s |
| `pytest tests/test_evol015_quote_pipeline.py tests/test_p0_hc_egress_c2.py tests/test_history_segments.py -q` | **79 passed, 0 failed** in 8.47 s (pre-existing aiosqlite-leak plugin note only) |
| `pytest tests/test_direct_chat.py --collect-only -q` | 161 tests collected |

These match the Builder evidence `accept-test-oracle-fix.md` (master `40b281d6b`) exactly.

## Verdict and remaining items

`HC-ACC-R2-F1` is closed: the failure was a stale pre-B oracle, the product was never at fault, and the applied test-only change equals the prescription in section 8 without removing or weakening any semantic assertion. With this delta, `4bb7e593c + e26ebc163` (product + test oracle) can proceed to release preparation.

Still non-blocking and unchanged: `HC-ACC-R2-N1` (fixture flag not propagated to the paired summary), `HC-ACC-R2-N2` (TG-LITERAL has no exact-text assertion), `HC-ACC-R2-N3` (TIME-*-AGO rows are pure-function only), `HC-ACC-R2-N4` (CRLF and doubled-backslash normalization on the plain path), carried `HC-ACC-R1-N1` / `HC-ACC-R1-N2`. External: `HC-ACC-FREE-SPEECH` / `HC-ACC-NO-OBJECTIVITY` remain `not_executed` (provider 402).

Limitations: this addendum re-verifies only the test delta; the product evidence of the main body and its limitations still apply. No VERIFIED claim, no deploy, no DB/flags/LLM change, no product or harness edit by the reviewer.

