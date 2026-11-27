# Independent review r1 — P0-ROW-MEDIA-MARKER-01

- Reviewer: DeepSeek V4.1 Flash 1017 (independent), date 2026-11-28.
- Candidate: `583840fb1527d281cd5d9ab625e88d03f1fc5775`, tree `13c7c5cc04db278c76e24503913d86a5d2d3e7b8`, branch `fix/row-media-marker`, base `f0dc7d87841a6f3089fb4153474768f34c567e22` (= production 2.58.261 / `release/2.58.261`).
- Implementation commit: `449e9ee34` (tree `716b4a0ec`), test commit `0df7f4da2`, evidence commit `583840fb1`. README names 449e9ee as the implementation candidate; the final tree differs only by added evidence files — consistent, not a rebind.
- Verdict: **APPROVED_FOR_RELEASE_PREPARATION**

## 1. Candidate identity and delta
- Branch head == `583840fb1527d281cd5d9ab625e88d03f1fc5775`; `git rev-parse fix/row-media-marker^{tree}` == `13c7c5cc…` (matches handoff).
- `git diff --stat f0dc7d878..fix/row-media-marker`: 12 files, +419/-1 — `services/direct_chat_service.py` (+2/-1), new `tests/test_p0_row_media_marker_live_selection.py` (154), evidence 10 files.
- `git merge-base --is-ancestor f0dc7d878 fix/row-media-marker` == 0; `rev-list --count` = 3.
- No changes to `bot.py`, `services/factcheck_planner.py`, `services/search_aggregator.py`, `services/mca_retrieval_context.py`, `web/**`, `pyproject.toml`, `requirements.txt`, version files (diff restricted to the two product/test paths + evidence). Isolation OK.

## 2. Fix minimality and correctness
- Only hunk in product code:
  `from services.media_marker import (MEDIA_MARKER_RE, media_context_enabled, media_marker, message_media_type, row_media_marker)` — one added name in an existing import block; no logic, no algorithm, no fail-open change.
- `row_media_marker` is genuinely exported: `services/media_marker.py:126 def row_media_marker(row, item_id=None, *, projection=None) -> str`; already consumed identically by `services/chat_context.py:256` and `services/thread_chain.py:400`.
- Call site in candidate: `services/direct_chat_service.py:19330 text = row_media_marker(row, item_id=item_id, projection=projection)` inside `DirectChatService._context_row_line`, gated by `projection is not None and speech_projection_enabled()`.
- `git grep -n row_media_marker fix/row-media-marker -- services`: import (169) + single call (19330) + media_marker def (126) + pre-existing peer consumers. No shadowing assignment in the module.

## 3. RED / GREEN (executed independently)
- Base `f0dc7d878` in a clean throwaway worktree + the candidate test only:
  `1 failed, 1 passed in 10.04s`
  `NameError: name 'row_media_marker' is not defined. Did you mean: 'media_marker'?` at `direct_chat_service.py:19329`, then
  `WARNING ... direct: live selection failed — legacy fail-open | chat=-100777`.
- Candidate `583840fb1`: `2 passed in 6.11s`.
- Corroboration of "pre-existing": at `7b68bd25` (2.58.260) the module contains exactly 1 `row_media_marker` occurrence (the call), no import — same defect class before 2.58.261.

## 4. Test discrimination (assertions read, not the report)
- `test_live_selection_renders_media_row_marker_without_fail_open`: real `svc._compose_user_content(chat_id=..., window=..., live_selection=True)`; asserts `projection.message_label("tg:991")` exists, `"[медиа: photo <label>]"` present in payload, spy on `direct_context_composer.allocate_selection` called exactly once, and no record containing `live selection failed`. RED failure proves the spy path is the live path actually used.
- `test_genuine_live_failure_still_falls_back`: forces allocator `RuntimeError`; asserts `live selection failed` appears AND payload still carries context. Passes on both base and candidate — it is a safety-net regression guard (the fail-open must survive), not the discriminating test. Documented honestly here; the discriminating assertion is the first test's spy + marker + no-fail-open triple.
- Assertions are external-contract based (payload text, allocator invocation, log absence), not implementation mirrors; no mock replaces the target (LLM is not called; DB is real temp SQLite via `tests/test_ur_c_3_real_fts._db`).

## 5. Independent challenge beyond builder's success
- AST probe of the whole `_context_row_line` in the candidate: undefined names loaded = `[]`; `row_media_marker` present among module globals. This covers the entire function, not only the one repaired name, and finds no residual NameError class defect there.
- Extra suites run by me on the candidate: `tests/test_direct_chat.py + tests/test_ur_c_3_real_fts.py` → **171 passed**; `tests/test_vmq_mem07_oldrow_reservation.py + tests/test_direct_chat_prompts.py` → **51 passed**. Claims in raw evidence (326 passed / 294 passed) are consistent with those live runs; I did not reproduce those exact command compositions.
- No UI/route change → visual gate (Playwright/Browser Use) not applicable.

## 6. Evidence integrity
- `SHA256SUMS`: 9 declared, recomputed all 9 on the candidate worktree — **ok=9 bad=0**.
- README records base `f0dc7d878`, implementation `449e9ee34`, RED on base and GREEN on candidate; matches my measurements.
- No secrets, no large binary blobs; production not involved.

## Findings
- IN_SCOPE blocking: none.
- BACKLOG_ONLY / observation: canonical checkout `master` (`bd84df04a`) does **not** have `f0dc7d878` as ancestor (`merge-base --is-ancestor` exit 1; `f0dc7d878..master` = 6296 files). The fix must be released from the `fix/row-media-marker` / `release/2.58.261` line; Orchestrator should confirm which checkout carries 2.58.261 before merging docs/master, otherwise the import fix can be lost. This is a workspace-lineage observation, not a defect of this candidate.
- Test lifecycle: one new focused test file, no assertions deleted or weakened anywhere in the delta, helpers reused rather than duplicated.

## Proof limitations
- Did not run the full claimed 326/294 command sets verbatim (independent subsets 171 + 51 instead); did not verify production effective state (no deploy performed in this review).
- Static-only claim: no other module below `services/direct_chat_service.py` re-checked for the same missing-import class beyond the AST probe of the repaired function.

Cleanup: temporary base worktree at f0dc7d878 removed (`git worktree remove`, no --force, exit 0); probe script deleted.
