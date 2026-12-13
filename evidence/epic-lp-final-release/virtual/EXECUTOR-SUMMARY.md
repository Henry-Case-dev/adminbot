# Independent executor — virtual populated-chat acceptance

Status: prepared virtual stand run is **58 passed / 1 failed / 1 skipped**.
The single failure is a **stale test expectation**, not a product failure:
the test expects `Подтвердить бесплатно`, while the frozen candidate (owner-free
R7) correctly renders `Начать голосование`. Independent owner-free run:
**PASS**. Focused seam tests: **212 passed**.

Candidate binding: product code identical to
`46d43fe97cf99bc7dc1908ffe6ff45b7016325fd` (tree
`b9a56b07b3b56807ac082c49a78161bd29a53ff3`); `candidate-check.txt` shows
`CANDIDATE-BOUND OK` from a clean detached worktree at evidence HEAD
`53602fccdb93bfb69b1c921d8ef50f70a7d29447`.

## Prepared wrapper (`harness/run_virtual_acceptance.sh`)

Files: `pytest-virtual.txt`, `wrapper.out`; run root `runs/` (36 persisted
runs, all `PASS`, `events.jsonl` + `summary.json` + `final_state.json` +
`timeline.md`). Telegram is virtual; product Dispatcher/state/vote lifecycle/
effects/SQLite are real; L1 transport is frozen (no model key).

Result: `1 failed, 58 passed, 1 skipped`.

- `tests/test_virtual_semantic_stand.py::test_virtual_semantic_stand_real_path_with_frozen_transport`
  fails **only** on `mute:confirm_label`, `media_restrict:confirm_label`,
  `media_allow:confirm_label`: expected `Подтвердить бесплатно`, actual
  canonical `Начать голосование`. The live run log (`semantic-fail-run/`)
  records 45 checks; all non-label checks pass, including
  `vote_executed=executed`, `approved=true`, `effect_state=applied` and
  target `restricted`. The expectation is stale relative to the accepted
  owner-free CTA and needs a test update by the author; this is not a
  candidate defect.
- `tests/test_virtual_sim_viewer.py:1133` is skipped: «real semantic run
  evidence is not available». No live model key exists in this container;
  that live evidence remains a gap.

## Independent owner-free populated run (PASS)

`_exec/virtual_owner_free.py` (evidence tooling, not product code) builds the
same populated virtual stand with a real price of 75 ★ and the trusted owner
identity, then drives the real intake/vote/effect path:

- moderation and personality_vote previews: `free=true`,
  `owner_privilege=true`, `price_xtr=0`, `effective_price_xtr=75`, one
  «Бесплатно», CTA «Начать голосование»;
- confirm: `free_authorized=true`, `invoice_sent=false`, order
  `financial_state=admin_bypass`, `payment=None`, ledger `[]`, no invoice;
- real poll, 3 yes ballots, `executed`/`approved`; moderation effect
  `applied` and target `restricted` (`can_send_messages=false`);
  personality_vote wrote the real persona (`writes=1`, proposal present).

Raw: `owner-free-record.json`, `owner-free-run/` (`events.jsonl`,
`summary.json`, `final_state.json`, `timeline.md`).

## Focused seam tests (212 passed)

`pytest-focused-seams.txt` covers owner-free privilege/stale offer, media
P2/P3 (`media_condition_01`: spaced/compound/underscore/`s photo_video` and
negative unknown filters), tier-wait/timer consent, reservation
ownership/concurrency/refund-path, agentic execution and calendar
r8–r11. JS timer-preview race: `node tests/js/moderation_timers_preview_race_test.js`
→ `MODERATION-TIMERS-PREVIEW-RACE-OK`.

## Gaps

- No live model: semantic language behavior and the live semantic viewer
  evidence are not verified; the deterministic/frozen transport is labelled.
- Media/timers/reservation/agentic/calendar are focused integration tests,
  not additional populated-chat scenarios; the populated stand covers
  moderation/vote/state/viewer.
- Telegram itself is simulated; no real client/Stars/QR/session is used.
