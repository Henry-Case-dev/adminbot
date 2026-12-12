# MODERATION-FINAL-ACCEPT-01 — L1 media plan fix (P2/P3 unblock)

- **Workflow task:** MODERATION-FINAL-ACCEPT-01 (parent MODERATION-COMPLETE-01 / EPIC-LIVING-PERSONALITY)
- **Assignment token:** 61a79186-f35e-4493-a5bb-daf983d3030c (rev 7)
- **Worktree:** `/home/node/.local/share/opencode/worktree/76e8b5/virtual-stand`
- **Branch:** `moderation-media-condition` (created from `integration-semantic-stand` HEAD `65eb4982a`)
- **Fix candidate:** `42cdb6decb2e4964a8d447c66d3c7fc38f9fc330` (parent `65eb4982a`; see `candidate.txt`)
- **Code candidate under repair:** `030696fc8`; **product base:** 2.58.344 `c8465e442`
- **Defect evidence:** independent executor run `evidence/virtual-semantic-executor-030696f` (commit `a00e2fed2`), P2/P3.
- **Scope:** product fix + deterministic regression only. Not pushed, not deployed. The independent executor re-runs P2/P3 with the real product LLM after review/deploy; full live acceptance is **not** claimed here.

## Defect

Phrase: «Бот, запрети @u6003 присылать фото и видео на двое суток».

- L1 plan (real model): `request_kind=managed_service`, `action=mute`, `match_media="photo,video"`, `duration_seconds=172800`, target `u6003`.
- Specialized intake (real model): `capability=media_restrict`, `duration_seconds=172800`, target `6003` — already correct.
- Product preview: `state=collecting`, `missing=["condition_not_applicable"]`, no `sp:ic`, price `null`, no order/invoice/vote/effect/ledger. P3 was then blocked by the still-open P2 session.

## Root cause

`normalize_service_params` forwards the L1 structured `match_media` verbatim, and `_apply_established` re-applies it to the capability independently parsed by the specialized intake. `media_restrict` has no per-kind filter field (its intent is the whole media set while text stays allowed), so `build_intent` rejected the carried filter with `condition_not_applicable` and the checkout dead-ended.

Authoritative semantics: a finite `action=mute` narrowed to media kinds is a media restriction of those kinds. The whole-media capability already blocks every named media kind (photo, video, document, animation, audio, voice, video note, sticker) and keeps text, so the carried filter is covered and must be absorbed — not rejected, and not silently widened into a plain mute.

## Fix

`services/shop_moderation_intent.py` — the shared intent decision boundary (`build_intent`):

- `media_restrict` + a filter whose tokens are all media kinds → absorb the filter (`match_media=""`); the whole-media effect covers it.
- `mute` + a finite term + a media-kind filter (no schedule) → normalize the capability to `media_restrict` and absorb the filter. Applying a plain mute would also block text; dropping the filter without changing the capability would silently widen the request.
- Anything the capability cannot honour (for example a `text`-only filter, or an unknown token) still returns `condition_not_applicable`; a real `delete_new_messages` keeps its formal `match_media`; a plain mute without a filter is unchanged.
- The token splitter is a formal enum normaliser (comma/space separators), not a phrase table.

No L1 prompt or phrase table was changed. No owner/subscriber protection, grant, pricing or executor path was modified.

## Deterministic proof

`tests/test_moderation_media_condition_01.py` (6 tests):

1. Frozen L1 P2 plan → panel preview `media_restrict`, target `6003`, duration `172800`, price `75`, current `sp:ic` token, no `condition_not_applicable`, no order/invoice.
2. Negative: real delayed delete (`delete_new_messages`, `match_media=photo`) keeps its filter and still previews.
3. Negative: plain mute (no filter) stays a plain mute.
4–6. Intent-boundary tests for absorb, mute→media_restrict, and text-filter rejection.

Before/after (same test file; fix stashed / fix applied):

```
before fix: 3 failed, 3 passed  (the three positive assertions fail)
after fix:  6 passed
```

## Test counts (this worktree, `.venv/bin/python`)

| Command (summary) | Result |
|---|---|
| `pytest tests/test_moderation_media_condition_01.py` | **6 passed** |
| `pytest tests/test_moderation_*.py tests/test_shop_*.py` | **1889 passed, 1 failed** |
| `pytest tests/test_shop_*.py` | **1616 passed** |
| `pytest` executor 11-file semantic suite (same files as independent executor) | **154 passed, 1 skipped** (matches executor baseline) |
| executor 11-file suite + new regression file | **160 passed, 1 skipped** |
| `pytest tests/test_commercial_path_law13_e2e.py tests/test_virtual_semantic_*.py tests/test_virtual_telegram_sim_*.py tests/test_virtual_sim_viewer*.py` | **98 passed, 1 skipped** |

The single failure is `tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window` (`_Bot` fixture has no `get_chat_member`). It was reproduced on unmodified `65eb4982a` with this change stashed, so it is pre-existing and unrelated to the match_media path.

- `python -m compileall -q services/shop_moderation_intent.py tests/test_moderation_media_condition_01.py` → exit 0.
- `git diff --check` → exit 0.

## Files changed

- `services/shop_moderation_intent.py` — media-filter applicability in `build_intent` (+ formal token helper).
- `tests/test_moderation_media_condition_01.py` — deterministic regression and negatives.
- `evidence/moderation-media-condition-01/` — this compact evidence.

## Must be reviewed / deployed

- Review the `build_intent` media-filter branch and both negatives (real `delete_new_messages`, plain mute).
- Deploy the product candidate; then the independent executor re-runs P2 (preview/`sp:ic`/payment/vote/effect/ledger) and P3 (media_allow after P2) with the real configured LLM.
- No real Telegram/Stars was used here; the virtual Telegram/Stars state is simulated by the existing stand. Secrets were not read or printed.
