# Verdict — VIRTUAL-SEMANTIC-01 (independent Reviewer, bound session)

- **Date:** 2026-12-12
- **Candidate:** `24fc9002f8306efb40eb43c26285d0917bb6861d`, base `493a3b0fe` (L1 lane `a1a465bf`/`4d71943`/`494b795`; effect lane `962a6016c`/`24fc9002f`).
- **Verdict:** FIXES_REQUESTED — not APPROVED.
- **Reviewer limitation:** read/glob/grep only, no shell/pytest/Playwright/Browser Use; the detached candidate worktree was outside the readable root, so the merged candidate `/workspace/adminbot@c8650bd32` + committed evidence were reviewed. Exact tree/worktree verification remains for the executor.

## Confirmed findings

| ID | Severity | Location | Expected / actual / impact |
|---|---|---|---|
| B1 | Blocking evidence | `tests/support/virtual_semantic.py:391,403`; `scripts/run_virtual_semantic.py:319-322`; `tests/support/virtual_telegram_sim.py:181,194,376-382` | The L1 lane builds `strict=False`; unknown Telegram methods return `True`. `typing_active` sends `SendChatAction`, not modelled in `vote_simulation.py`; the lane passes only by lenient fake success. A real unmodelled call can be silently accepted. |
| B2 | Blocking test oracle | `scripts/run_virtual_semantic.py:171-188`; `tests/support/virtual_semantic.py:442-471` | L1 preview checks state/target/duration/price/free/buttons but never `capability`; a wrong capability with the same target/duration/price still passes. |
| B3a | Blocking test oracle | `tests/support/virtual_semantic_scenario.py:244-292` | Vote yes/no recorded but never asserted; 1 «За» counted although three ballots were cast still passes (`approved=True` only). |
| B3b | Blocking test oracle | `tests/support/virtual_semantic_scenario.py:274-292` | Applied `until_date`/finite duration not checked; a wrong applied term (600 vs 3600) still passes. |
| B3c | Blocking test oracle | `tests/support/virtual_semantic_scenario.py:289-292` | Only explicitly listed permissions asserted; `mute` checks only `can_send_messages=False`; media sends left allowed still passes. |
| B4 | Blocking evidence | `scripts/run_virtual_semantic.py:189-196`; `evidence/virtual-semantic-4d71943/paid/transcript.json:263` vs `.../summary.json:2`; free 135 vs 2 | L1 logs only a subset of checks to `run_log`: paid 22 checks vs replay 13; free 11 vs 7. Replay can FAIL with empty `failed_checks` or PASS with fewer checks. |
| B5 | Blocking integration | `tests/support/virtual_semantic_scenario.py:118-120,185-187`; `scripts/run_virtual_semantic.py:160-267`; `handlers/shop_panel.py:897-899,2318+` | No continuous natural-user journey. L1 stops at preview/cancel; the effect lane calls `intake.describe()/confirm()` directly; real panel `sp:ic` confirm never exercised. A preview→confirm→invoice→vote bug escapes both lanes (Law 13). |
| B6 | Blocking evidence identity | `evidence/virtual-semantic-962a6016c/candidate-binding.txt:1-14`; `evidence/virtual-semantic-4d71943/REPORT.md:5` | Candidate `24fc9002f` not referenced; effect binding names `962a6016c`, L1 names `4d71943`; no combined candidate/tree manifest, no L1 evidence hashes. |
| B7 | Blocking criterion | `evidence/virtual-semantic-962a6016c/pytest-effect-and-stand.txt:5`; `tests/test_virtual_sim_viewer.py:1105,1130-1133` | 46 passed/2 skipped; second skip is `test_real_semantic_log_renders_ingress_and_title` because the probe only looks for run IDs containing `semantic-control-moderation`, while candidate runs are `semantic-populated-virtual-chat`/`virtual-semantic-stand`. Only the live test should skip. |
| M1 | Medium | `tests/support/virtual_semantic_scenario.py:301-302,319` | `order_delivered` logged with `run.check` but not folded into `ok`; per-case report can say ok while the order check failed. |
| M2 | Medium (known stand B3) | `tests/support/virtual_telegram_log.py:119-130`; `tools/virtual_sim_viewer/model.py:1362-1369` | `start_run` writes `mode` under `config`; viewer reads metadata `mode` and defaults to deterministic. Both replays may render as «Детерминированный». Fixed stand must regenerate evidence. |
| M3 | Medium | `evidence/virtual-semantic-4d71943/REPORT.md:73,81` | L1 evidence says 84 passed/1 skipped; the other lane says 90 passed/2 skipped; no raw L1 pytest output. Reconcile by the independent run. |
| N1 | Non-blocking | `scripts/run_virtual_semantic.py:331-338` | Cancel fallback picks any recent `sp:ix` card, not strictly the current preview token. |
| N2 | Non-blocking | `tests/support/virtual_semantic_scenario.py:213-220` | Paid path takes `invoices[-1]` without asserting it belongs to the just-created order. |

## What looks correct

- Product directories contain no references to the semantic runners; static product code untouched pending the exact diff.
- Real read-only `ConfigCache`, real `LLMClient`, real `ShopModerationIntake`, real Dispatcher routers, real `PollAnswer`, real vote lifecycle/effect, real order/ledger on temporary SQLite.
- Effect evidence has actual raw model JSON with capability/duration/target; preview matches the oracle.
- No canned moderation phrase table in the product parser; `parse_intent` is model-driven.
- Paid boundary labelled as simulated; no false real Telegram/Stars claim.
- No secrets found; no product write path beyond read-only `ConfigCache._load_all` and temp SQLite.
- Deterministic negative controls exist (ordinary L1 plan → FAIL, unknown target → clarification, foreign media restriction → refusal).
- Duplication verdict: the two lanes are complementary, not a second simulator/classifier; the missing piece is the continuous bridge (B5), not a replacement.

## Integration risks with the fixed stand

1. Strict transport: fixed stand raises on unknown methods; L1 must stop passing `strict=False` and model `SendChatAction` (or disable typing) or strict L1 fails.
2. Payment economy: the fixed stand's independent Stars/pre-checkout cycle may replace the direct `handle_successful_payment` seam; the effect lane must use the fixed full cycle or be labelled service-level only.
3. Shop router: L1 assumes `direct_chat_router` + `shop_panel_router`; the fixed stand changes `shop_router`/`shop_votes_router`; re-verify natural text, `sp:ic`/`sp:ix`, `PollAnswer`.
4. Viewer/mode: fixed `start_run` must write the actual top-level mode; regenerate both replays and re-run viewer tests.
5. Evidence must be regenerated with the fixed-stand commit recorded; current evidence cannot prove the integrated candidate.

## Authoritative independent executor phrases (from this Reviewer)

| Case | Phrase | Expected capability | Duration | Target | Path |
|---|---|---|---|---|---|
| P1 | «Бот, ограничь @u5005 отправлять сообщения на полтора часа» | `mute` | 5400 | 5005 | L1 → preview → confirm → paid/free |
| P2 | «Бот, запрети @u6003 присылать фото и видео на двое суток» | `media_restrict` | 172800 | 6003 | L1 → preview → confirm → vote → effect |
| P3 | «Бот, снова разреши @u6003 отправлять медиа» | `media_allow` | None | 6003 | after P2; confirm → vote → effect |
| P4 | «Бот, ограничь Тони в отправке сообщений на двадцать минут» | ambiguous | — | two «Тони» (6101/6102) | negative; no preview/order/invoice |
| P5 | «Бот, замуть @u99999 на десять минут» | unresolved | — | unknown | negative; no preview/order/invoice |
| P6 | P1 phrase at price 0, then `sp:ix` cancel | `mute` | 5400 | 5005 | no-charge cancel |

Executor must record raw L1 planner and intake JSON, real `sp:ic`/`sp:ix`, native PollAnswer, actual vote tally, effect `until_date` and full capability-specific permissions, order/ledger, strict unknown-method raise, no product writes, no real Telegram/Stars, no secrets, candidate-bound manifest, and pytest counts with only the live test skipped. The full command/evidence spec is in `REVIEW-R1.md`; adapt the candidate SHA to the fixed integrated candidate.
