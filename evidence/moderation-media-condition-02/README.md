# MODERATION-FINAL-ACCEPT-01 — compound L1 media filter (P2/P3 unblock, 2.58.345)

- **Workflow task:** MODERATION-FINAL-ACCEPT-01 (parent MODERATION-COMPLETE-01 / EPIC-LIVING-PERSONALITY)
- **Worktree:** `/home/node/.local/share/opencode/worktree/76e8b5/release-2-58-345`
- **Branch:** `moderation-media-condition-02` (from deployed `d9cb8afbd`, 2.58.345)
- **Fix candidate:** `1e78281e441a313b96cb19a82ccb3d1a831c7713` (parent `d9cb8afbd`; see `candidate.txt`)
- **Previous fix:** `42cdb6dec` (already deployed in 2.58.345; handles comma/space forms only)
- **Defect evidence:** `/workspace/adminbot/evidence/virtual-semantic-executor-2.58.345` (commit `9c8a2a2b`)
- **Scope:** product fix + deterministic regression + compact evidence. Not pushed, not deployed, no version bump. The independent executor re-runs P2/P3 with the real product LLM after review/deploy; live acceptance is **not** claimed here.

## Defect

The deployed 2.58.345 fix absorbed `match_media="photo,video"`, but the real L1 planner emitted the canonical compound form `match_media="photo_video"` (underscore) for the same P2 phrase. The deployed tokenizer split only on comma/space, so `photo_video` was one unknown token; `build_intent` again returned `condition_not_applicable`, the preview stayed collecting, and P3 was blocked.

## Root cause

The media-filter normalizer treated the model-supplied string as a flat list separated only by comma/space. The L1 structured plan may join formal media kinds with structural separators, including `_` (and `-`, `+`, `/`). A plain split is also unsafe because `video_note` is itself a valid enum member containing `_`.

## Fix

`services/shop_moderation_intent.py` — structural media-filter tokenizer:

- Skip structural separators (`, ; | + / - _ &` and whitespace) and match the **longest known enum kind** at each position.
- `photo_video`, `photo-video`, `photo+video`, `photo/video`, `photo,video`, `photo video` → `("photo", "video")`.
- `video_note` stays one kind; `video_note_photo` → `("video_note", "photo")`.
- Unknown or plural tokens (`photos`, `photo_banana`) make the filter unparseable; `text` is a known kind but is not covered by `media_restrict`.
- `build_intent` behavior is unchanged: `media_restrict` absorbs a covered media filter; a finite `mute` + covered media filter normalizes to `media_restrict`; text/unknown filters still return `condition_not_applicable`; `delete_new_messages` keeps exactly one formal kind; plain mute is unchanged.
- No phrase table; only enum members and structural separators.

## Regression tests (`tests/test_moderation_media_condition_01.py`)

Added:
- Handler-level exact 2.58.345 L1 plan (`request_kind=admin_action`, `action=mute`, `match_media="photo_video"`, `duration_seconds=172800`, target `u6003`) → real panel preview `media_restrict`, target `6003`, term `172800`, price `75`, current `sp:ic`, no `condition_not_applicable`, no order/invoice.
- Unit: `media_restrict` and finite `mute` absorb/normalize `photo_video`.
- Tokenizer: comma/space/underscore forms, `video_note` preservation, `photos`/`photo_banana` rejection.
- Negative: unknown and `text` filters still rejected; `delete_new_messages` compound filter still `condition_invalid`; existing comma-form, delayed-delete and plain-mute tests remain.

Before/after (same test file; deployed code with fix stashed / fix applied):

```
before fix: 4 failed, 8 passed  (the underscore cases fail)
after fix:  12 passed
```

## Test counts

| Command | Result |
|---|---|
| `pytest tests/test_moderation_media_condition_01.py` | **12 passed** |
| `pytest tests/test_moderation_*.py tests/test_shop_*.py` | **1895 passed, 1 failed** |
| `pytest tests/test_commercial_path_law13_e2e.py tests/test_commercial_path_parity_01.py tests/test_shop_acceptance_virtual_e2e.py` | **86 passed** |

The single failure is `tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window` (`_Bot` fixture has no `get_chat_member`); it also fails on unmodified `d9cb8afbd`, so it is pre-existing and unrelated. Raw check: `preexisting-failure-at-d9cb8afbd.txt`.

The executor's `test_virtual_semantic_*` harness files are not present on the release branch; the relevant semantic checks here are the commercial Law-13 E2E, parity, and shop acceptance virtual E2E above. The executor will re-run its own harness after deploy.

- `compileall` exit 0; `git diff --check` exit 0.

## Executor negative-control note

The 2.58.345 executor negative `media_restrict + "photo_video" → condition_not_applicable` is now obsolete by design. It should be replaced by the new text/unknown negatives; the independent executor must update that control when re-running.

## Files changed

- `services/shop_moderation_intent.py`
- `tests/test_moderation_media_condition_01.py`
- `evidence/moderation-media-condition-02/`

## Must be reviewed / deployed

- Review the longest-match tokenizer and the preserved negatives (`text`, unknown, `delete_new_messages`, plain mute).
- Deploy in the 2.58.346 assembly; the independent executor then re-runs P2 (preview/`sp:ic`/payment/vote/effect/ledger) and P3 with the real configured LLM and updates the obsolete underscore negative.
- No real Telegram/Stars was used here; no secrets were read or printed.
