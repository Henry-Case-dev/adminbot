# HC-ACC-R2-F1 — test-only oracle fix (five thread/branch assertions)

Date: 2026-11-21
Product branch: `fix/p0-hc-accept`
Product commit (fix): `e26ebc16311f83d4df5ec265ce2933ee19e11440`
Parent product candidate: `4bb7e593c5d4b085290ff7f034f0f1b28b0233bb`
Product diff: `tests/test_direct_chat.py` only, 12 insertions / 12 deletions.
Product code, fixtures, harness, maps, plan/ledger: unchanged.

## Why

Approved contract B (`HC-B-F1`, `review-b-r2.md`) added the confirmed reply edge
`| ответ на tg:<id>` to the raw Thread/Branch line. Five older assertions still
expected the pre-B line and failed with `ValueError`/`AssertionError`
(`pytest tests/test_direct_chat.py -q` on `4bb7e593c` ->
**156 passed, 5 failed**; same 5 pass on baseline `1b7d43333`).
Finding `HC-ACC-R2-F1` in `review-harness-r2.md` §8/§9 is that stale oracle,
not a product regression. This change updates exactly those oracles to the
product's approved post-B output; no assertion was removed, deselected or
weakened (order via `index`, hop cap, TTL, `count`, reply identity all kept).

## Exact changes (all in `tests/test_direct_chat.py`)

1. `TestContextPartitioning::test_thread_renders_top_down_with_bot_reply`
   - `вася [10] | tg:100]: ты кто?` -> `вася [10] | tg:100 | ответ на tg:50]: ты кто?`
   - bot line `test_bot [bot] | tg:50]` unchanged; order assertion kept.
2. `TestRound8CurrentQuestionAndBranch::test_branch_block_rendered_for_reply_chain`
   - `test_bot [bot] | tg:50]` -> `test_bot [bot] | tg:50 | ответ на tg:40]`
   - `петя [20] | tg:100]` -> `петя [20] | tg:100 | ответ на tg:50]`
   - `вася [10] | tg:40]` unchanged; block-order assertions kept.
3. `TestRound8CurrentQuestionAndBranch::test_branch_capped_by_hops`
   - `петя [20] | tg:100]` -> `петя [20] | tg:100 | ответ на tg:50]`
   - absence of `вася`/`test_bot` under `CHAT_BRANCH_CONTEXT_HOPS=1` kept.
4. `TestRound8ThreadThroughBot::test_thread_full_chain_through_bot_replies`
   - bot40 -> `| tg:40 | ответ на tg:30]`; row50 -> `| tg:50 | ответ на tg:40]`;
     bot60 -> `| tg:60 | ответ на tg:50]`; row70 -> `| tg:70 | ответ на tg:60]`
   - `row30` line unchanged; full strict `index` chain kept;
     `thread.count("[bot] |") == 2` kept.
5. `TestRound8ThreadThroughBot::test_thread_break_after_ttl_expiry`
   - `вася [10] | tg:70]` -> `вася [10] | tg:70 | ответ на tg:60]`
   - TTL shift (`+4000`, TTL 3600) and absence of `ты кто?` / `я твой кошмар` kept.

## Verification (actual runs, product worktree, Python 3.12.0, pytest 9.1.1)

- After fix: `py -3 -m pytest tests/test_direct_chat.py -q`
  -> **161 passed, 2 warnings** (warnings are the pre-existing unknown
  `timeout`/`timeout_method` config options from pytest.ini), exit 0.
- Before fix, same command on `4bb7e593c` -> **156 passed, 5 failed**
  (exactly the five tests above; failure text shows product lines with
  `| ответ на tg:NN]`, e.g.
  `[01.01.1970 00:05 UTC | вася [10] | tg:70 | ответ на tg:60]: вот это новости`).
- Related suites: `py -3 -m pytest tests/test_evol015_quote_pipeline.py
  tests/test_p0_hc_egress_c2.py tests/test_history_segments.py -q`
  -> **79 passed, 0 failed**, exit 0 (unchanged files; pre-existing
  "29 leaked aiosqlite connection(s)" plugin note only).
- `git diff --name-only` = `tests/test_direct_chat.py`; no product file in the diff.

## Limitations

- Test-only delta re-review scope: the five assertions above; no product
  behavior re-verified here.
- Real Writer/Telegram runs remain as recorded in `review-harness-r2.md` §11
  (provider 402, fake Bot API payloads only); this evidence claims nothing more.
- No deploy, no DB/flags/LLM change, no worktree created, no Reviewer/Arbiter run.
