# MODERATION-342-REGRESSIONS-01 — independent executor evidence

Task: independently run the Reviewer-required suites for the approved candidate
`ae1db59db67e676d2c5600259e14c29a6612173d`.

Executor role: non-authoring test executor. Product, tests, docs and the
workflow queue were not edited. This run does not report DONE for the whole
moderation task and is not a semantic/live product acceptance.

## Exact tested candidate

| Item | Value |
|---|---|
| Approved candidate commit | `ae1db59db67e676d2c5600259e14c29a6612173d` |
| Candidate tree | `58cb9301c763a07f8bd8da171344d88327b369ac` |
| Candidate parent | `86136f49a737c0850932c0bef356e7e4fbaab7aa` |
| Product base commit | `758f221c5` |
| Tested worktree | `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-342-REGRESSIONS-01-857fa1a494f5-9841fce8` |
| Worktree HEAD | `ae1db59db67e676d2c5600259e14c29a6612173d` |
| Worktree status before/after | clean (0 porcelain lines) |
| Current main HEAD (not tested) | `1acd6e408ad8161a791c5e5894df15ba413f3e78`, tree `8ef8710d1bb9184277c607701daf9cfdea330585` |

A detached managed worktree was created for the exact candidate commit, then
registered with `workflow_housekeeping.py register-worktree`. Python imports
were verified to resolve to that worktree, not to `/workspace/adminbot`:

```
services -> /scratch/worktrees/.../services/__init__.py
web      -> /scratch/worktrees/.../web/__init__.py
tests    -> /scratch/worktrees/.../tests/__init__.py
```

Candidate files and current main differ materially, so running current main is
not equivalent to running the approved candidate. Full hashes are in
`hashes.txt`. Key facts:

- `tests/test_moderation_342_regressions.py` is byte-identical between the
  candidate and current main: `f3c307f03d4abc1095e8a412ed8d9768d9442572`.
- `tests/js/shop_chat_config_web_test.js` differs: candidate
  `8bb5f36fd8b56830f427668d0a882cc7e8c08415`; current main
  `93bae50a0910a97d7d2de8dfadadccf38366d844` (current main has the later
  MODERATION-UI-POLISH-01 block). The candidate version was tested.
- Product files touched by the candidate slice also differ from current main,
  e.g. `services/shop_context.py`, `services/shop_service.py`,
  `services/shop_execution.py`, `web/api/shop.py`, `web/app.js`,
  `web/index.html`, `tests/support/vote_simulation.py`.

## Required checks

Environment: `/home/node/.venvs/adminbot` (`Python 3.12.16`, `pytest 9.2.0`),
`node v22.24.0`. Full output files are retained beside this README.

1. `pytest tests/test_moderation_342_regressions.py -v`
   - full output: `pytest-moderation-342.txt`
   - result: **11 collected, 11 passed, 0 failed, 1 warning in 3.15s**
   - the module's own 422 test also launches the candidate JS suite; that
     subprocess passed.
2. `node tests/js/shop_chat_config_web_test.js`
   - full output: `node-shop-chat-config.txt`
   - result: **exit 0, `SHOP-CHAT-CONFIG-WEB-OK`**
   - this is the candidate blob `8bb5f36f...` (not the current-main blob).

Optional adjacent moderation suites, same candidate worktree, run for extra
independent confidence without widening product scope:

3. `pytest tests/test_moderation_pricing_arch_01.py tests/test_moderation_admin_rights_01.py -q`
   - full output: `pytest-moderation-adjacent.txt`
   - result: **73 passed, 0 failed, 2 warnings in 7.31s**
   - these are adjacent pricing/admin contracts, not additional acceptance of
     the Reviewer-noted M1 media/admin-note fix (that fix is not part of this
     candidate tree).

No test failed, so there is no failed-run artifact to preserve. All raw stdout
/ stderr is retained verbatim.

## Reviewer-noted nonblocking limits (tests intentionally not rewritten)

The Reviewer approved this slice with notes. The executor confirms these remain
descriptive limitations of the candidate tests, not runtime failures:

- The checkout/effect test asserts five queued `poll_requests` and completed
  worker results; that proves poll *publication requests*, not actual
  user-visible Telegram delivery. The module/evidence wording about "publishes
  native polls" overstates the proof.
- The module docstring says no product module is monkeypatched, while the test
  replaces `context_provider._moderation_state_port` with its controllable port.
  This is a documentation overclaim.
- The zero-grid case loops only four duration actions at one hour and checks
  `price_xtr == 0`; it does not prove every duration/one-shot combination, so
  free-upto behaviour can partly mask grid coverage.
- The JS 422 case exercises a singular action (`unban`, with a one-element
  `actions` list); the plural-actions / multiple-error edge is not covered.

These notes are recorded for the Reviewer/Orchestrator. They were not repaired
here because this executor is non-authoring and the Reviewer explicitly kept
them nonblocking.

## Non-claims

- No real Telegram chat, native poll rendering, Gateway/browser, live model or
  production service was exercised.
- No claim is made about current main `1acd6e408` or the later P2/M1
  cherry-picks; only the exact candidate tree above was run.
- Unit/integration/JS results do not establish full MODERATION-342 semantic or
  live acceptance.

## Artifacts

- `pytest-moderation-342.txt` — required pytest suite, 11/11 pass
- `node-shop-chat-config.txt` — required node suite, pass
- `pytest-moderation-adjacent.txt` — optional adjacent moderation suites, 73 pass
- `hashes.txt` — candidate/HEAD commit, tree and per-file blob hashes
- `env.txt` — tool versions and paths
- `SHA256SUMS` — checksums of the retained text artifacts

Disposable test context retained: the registered managed worktree
`/scratch/worktrees/b09e23f3a1543f6e/MODERATION-342-REGRESSIONS-01-857fa1a494f5-9841fce8`
is clean and still at the exact candidate. It was not removed because
worktree/destructive cleanup is not authorized in the current recovery state.
Owner/next event: Orchestrator or the owning unit may close it via the existing
housekeeping workflow after this evidence is consumed.
