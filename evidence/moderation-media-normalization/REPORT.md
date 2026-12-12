# REPORT — media filter normalization (MODERATION-MEDIA-RELEASE-01 r2, round after NEEDS_FIXES)

Candidate: the single commit that contains this directory; git parent
`6cf47f41ab4003c6df3d87884abf19a153fb1c57`; product base
`d9cb8afbd428fc7118957be5d1515d32230c1bcb` (2.58.345). SHA/tree are reported
in the handoff.

This round fixes review findings F1–F3 from
`evidence/moderation-media-normalization-review-inputs/reviewer/REVIEW.md`
(sha256 `6081678c…`, NEEDS_FIXES).

## Defect and actual cause (unchanged)

Real deployed 2.58.345 L1:

```
request_kind="admin_action", action="mute", match_media="photo_video",
duration_seconds=172800, target_username="u6003"
```

`_media_filter_tokens` split only on comma/space, so `photo_video` stayed one
unknown token; `_media_restrict_covers_filter` rejected it and `build_intent`
returned `condition_not_applicable` before preview/token/payment/vote/effect.

## Fixes in this candidate

`services/shop_moderation_intent.py`:

- The filter tokenizer ignores separator-only `-`/`_` chunks (F1), in addition
  to protocol separators `,` whitespace `/ \ | + ; &` and conjunctions
  `и`/`and`. `photo - video`, `photo _ video`, `фото - видео`,
  `фото _ видео` resolve to `{photo, video}`.
- Each remaining chunk is resolved against the closed media-kind vocabulary
  (canonical English kinds + the Russian nouns already named by the specialized
  prompt). Exact members win, so `video_note` stays one kind and
  `photo_video_note` → `photo` + `video_note`; joins without spacing
  (`photo_video`), with `_`/`-`, and with other joiners are segmented
  longest-match. Unknown/partial chunks stay unknown.
- `media_restrict` absorbs only all-media-kind filters; finite `mute` + such a
  filter normalises to `media_restrict`; `text`, `poll`, unknown tokens and
  compounds still return `condition_not_applicable`.
- `delete_new_messages` keeps its single-kind contract: `photo` accepted,
  `photo_video` rejected `condition_invalid` (F3).
- No prices, ACL, UI, DB/DDL, prompts or limits changed; no capability widened.

`tests/test_moderation_media_condition_01.py`:

- **F2:** `P2_L1_RAW_UNDERSCORE` is the exact deployed route
  (`request_kind="admin_action"`, `service_id=""`, real `service_params` from
  `evidence/virtual-semantic-executor-2.58.345/evidence/live-journey-new/llm_raw.json`
  line 51 and MANIFEST P2 `l1_raw`). The handler test is parametrised over
  `comma-managed-service` and `underscore-admin-action`; both must reach the
  real `media_restrict` preview (target 6003, 172800, price 75, current
  `sp:ic`, no order/invoice).
- **F1:** spaced hyphen/underscore forms in English and Russian are in
  `JOINED_MEDIA_FILTERS`, including `video_note - photo`.
- Non-blocking: `+`, `;`, `|`, `&`, `\`, `video_note_photo` added; `poll`,
  `photo,poll` negatives added.
- **F3:** `delete_new_messages` + `photo_video` rejection at the intent
  boundary and through the real panel/intake path (state `collecting`,
  missing `condition_invalid`, no preview/order/invoice); `photo` positive
  still previews with `match_media="photo"`.

## RED on the reviewed candidate 208093cb (new tests, base code)

Command:

```
/scratch/venvs/adminbot-sp/bin/python -m pytest tests/test_moderation_media_condition_01.py -q -p no:cacheprovider
```

With `208093cb`'s product file and the new tests: **5 failed, 31 passed**.
Raw output: `red-focused.txt`.

```
test_intent_builder_recognizes_joined_media_kinds[photo - video]
test_intent_builder_recognizes_joined_media_kinds[photo _ video]
test_intent_builder_recognizes_joined_media_kinds[фото - видео]
test_intent_builder_recognizes_joined_media_kinds[фото _ видео]
test_intent_builder_recognizes_joined_media_kinds[video_note - photo]
```

The exact admin_action fixture passes on 208093cb (the r2 tokenizer already
handled `photo_video`), confirming F2 is an evidence-exactness fix, not a new
product gap; F1 is the product gap reproduced above.

## GREEN on this candidate

| Command | Result |
|---|---|
| `pytest tests/test_moderation_media_condition_01.py -q` | **36 passed** (`green-media-file.txt`) |
| `pytest tests/test_moderation_media_condition_01.py tests/test_shop_moderation_intent.py tests/test_shop_moderation_intake.py tests/test_shop_panel.py tests/test_shop_panel_lifecycle_58.py tests/test_moderation_pricing_arch_01.py tests/test_param_catalog.py -q` | **316 passed** (`green-focused-set.txt`) |
| `pytest tests/test_moderation_*.py -q` | **303 passed, 1 failed** (pre-existing) |
| `pytest tests/test_shop_*.py -q` | **1616 passed** |
| `python -m compileall -q services/shop_moderation_intent.py tests/test_moderation_media_condition_01.py` | exit 0 |
| `git diff --check` | exit 0 |

### Pre-existing failure (not caused by this change)

`tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
fails because its local `_Bot` fixture has no `get_chat_member`
(`AttributeError`, `target_unavailable`). The same failure was recorded on the
unmodified base in `evidence/moderation-media-condition-01/README.md`; the
changed media filter parser is not on that path.

## Not verified here

- Real L1 model output after the fix (exact deployed payload is a frozen
  fixture; the model is not called).
- Real Telegram delivery, real Stars invoice/payment, live
  `restrictChatMember` effect (media false + text allowed) and ledger.
- Independent review/acceptance. Not pushed, not deployed.
