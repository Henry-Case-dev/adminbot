# MODERATION-MEDIA-SCOPE-01 — subset media restriction keeps its scope

## Defect and root cause

`services/shop_moderation_intent.py` treated every per-kind filter on
`media_restrict` as covered by the whole-media effect: `_media_restrict_covers_filter`
absorbed `photo` / `photo,video` / `photo_video` into `match_media=""`.
The executor then set every Telegram media permission field to false. Asking
to restrict only photos or photos+videos consequently blocked documents, audio,
voice messages, video notes, stickers and other media too — broader than the
requested scope. Reverse `media_allow` also assumed one whole-media permission
set and checked all media fields for a shop origin.

## Follow-up fix (Reviewer NEEDS_FIXES)

Reviewer reproduced a stale-snapshot defect during accumulation: after
`media_restrict(photo)` stored an all-true snapshot, an administrator could set
`can_send_videos=False`, then a second shop `media_restrict(video)` accumulated
the scope to photo+video while reusing the old all-true snapshot; the later
`media_allow` then restored video to true and lifted the independent admin
restriction.

`execute_capability` now merges the snapshot per field on media accumulation:
fields already owned by the shop retain their original snapshot from the
previous effect, while newly added fields take their freshly observed value
(and a missing observed value removes a stale snapshot entry instead of
granting it). The merged snapshot is stored in the new effect's
`desired_json`, so restart, expiry, renewal and whole-media accumulation keep
the same ownership boundary and `media_allow` never lifts an independent admin
restriction. New regressions cover the exact photo → admin video → accumulate
video → allow case, whole-media accumulation, restart accumulation, and an
expired origin followed by a fresh admin-restricted video action; the existing
single-origin test still passes.

## Fix

- Formal canonical media-kind scope: `MEDIA_RESTRICT_KIND_ORDER`,
  `MEDIA_KIND_PERMISSION_FIELDS`, `media_permission_fields_for_match_media`.
- Bot API 3.34/Telegram `ChatPermissions` granular mapping:
  `photo -> can_send_photos`, `video -> can_send_videos`,
  `document -> can_send_documents`, `audio -> can_send_audios`,
  `voice -> can_send_voice_notes`, `video_note -> can_send_video_notes`,
  `animation`/`sticker -> can_send_other_messages` (Bot API has no separate
  animation/sticker fields; preview names both formal kinds when that shared
  field is used).
- `build_intent`/`validate_frozen_intent`: `media_restrict` preserves a
  canonical comma-separated proper subset in `match_media` and persists it in
  intent params/policy/quote; generic `media`/`медиа`/full 8-kind set remains
  the canonical empty value (whole media, text still allowed). `mute` narrowed
  to media kinds normalizes to `media_restrict` with the same subset. Text,
  unknown, mixed generic+kind filters stay `condition_not_applicable`;
  `delete_new_messages` keeps single-kind contract (`condition_invalid` on
  compounds); partial `media_allow` filters stay fail-closed.
- Executor/journal: records `restricted_fields` and `match_media` in durable
  effect `desired_json`; `_media_restrict_permissions` blocks only requested
  fields, preserving observed text/non-media and independent restrictions;
  accumulation unions active shop-owned fields. `effect_matches_state`,
  `with_durable_term`, renewal directives, `reconcile_execution`,
  `shop_vote_effects` and `managed_directives` preserve the exact scope across
  restart/expiry/renewal/admin restore.
- `media_allow` generic reverse restores only the fields the origin shop
  restriction actually removed (from the pre-restriction snapshot); other
  media fields keep their live value, so a subset allow never widens an
  independent admin restriction. Narrow `media_allow` filters remain refused.
- Prompt registry labels/seals updated for the two changed functional
  moderation prompts (`shop-moderation-intent-10`,
  `shop-moderation-edit-intent-06`, fingerprint `487057e586e7`); no prompt
  migration ladder entry is needed (code-scope blocks).
- Preview/poll/result copy renders the restricted kinds; see `VISUAL.md`.

## Tests / evidence

- RED on base product `817b4d8bf` with the updated regression file:
  `RED-new-tests-base.txt` — **25 failed, 27 passed**.
- RED on previous candidate `9b25333a9` (before this follow-up source fix):
  `RED-accumulation-prefix-9b25333a.txt` — **3 failed, 49 passed** (exact
  subset accumulation, whole-media accumulation, restart accumulation).
- GREEN new regression file: `GREEN-new-tests.txt` — **52 passed**.
- Focused media/moderation suite: `GREEN-focused-suite.txt` — **388 passed**
  (command in `commands.txt`).
- Broad moderation suite (`tests/test_moderation_*.py`,
  `tests/test_shop_moderation_intent.py`,
  `tests/test_shop_moderation_intake.py`): `GREEN-moderation-broad.txt` —
  **632 passed, 5 failed**; base run `BASE-moderation-broad.txt` —
  **578 passed, 5 failed** with the identical five pre-existing failures:
  `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`,
  `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`,
  `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`,
  `test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`,
  `test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`.
- Shop/media acceptance suites: `GREEN-shop-media-suites.txt` —
  **733 passed, 1 skipped** (includes panel/vote/lifecycle/result/periodic/
  shop_web/shop_core/acceptance/virtual semantic harness/live; see commands).
- Prompt-registry seals/audit after the two prompt bumps:
  `GREEN-prompt-seals.txt` — **13 passed**
  (`tests/test_evol018_prompt_audit.py` and
  `tests/test_moderation_interaction_live_230.py::test_referenced_prompt_keys_resolve`).
  Two other legacy tests hardcode an older pin `cc3004e9b28f` and fail
  identically on base `817b4d8bf` and candidate (`BASE-prompt-pins.txt`,
  2 failed on both); not caused by this change.
- All source files compile; `git diff --check` exits 0.
- Visual: `VISUAL.md`, `rendered_cards.json`, `rendered_checks.json`,
  `screens/*.png` (8 renders at 360x1024 and 1024x1024, no overflow). The
  follow-up changes no user-facing copy/keyboard/callback source; source-
  equivalent reuse check is recorded in `VISUAL-REUSE.txt`.

## Gaps / not claimed

- No deployment or version bump; real Telegram/Stars/live LLM are not
  exercised here. Screens are local HTML/Chromium reconstructions clearly
  labelled as such, not official client rendering.
- `photo_video`/`photo,video` for `media_allow` stays fail-closed (existing
  explicit decision; generic whole-media `media_allow` restores only the
  origin restricted kinds). No partial media_allow feature added.
- Legacy pre-existing failures listed above are unchanged between base and
  candidate; unrelated full-repository suites were not rerun beyond the
  recorded media/moderation/shop/prompt-seal scope.
