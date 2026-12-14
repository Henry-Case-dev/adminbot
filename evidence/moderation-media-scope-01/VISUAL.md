# VISUAL / UI copy scope — MODERATION-MEDIA-SCOPE-01

## User-visible copy changed

Subset media restriction preview/poll/result wording now names the restricted
kinds truthfully instead of the generic "медиа" that implied all media kinds:

- Telegram preview/poll question (`build_question`):
  - photo-only: `Запретить @u6003 отправлять только фото на 1 час?`
  - photo+video: `Запретить @u6003 отправлять только фото и видео на 1 час?`
  - generic whole media (unchanged): `Запретить @u6003 отправлять медиа на 1 час?`
- Preview action label (`action_text` / preview intent action):
  `запретить только фото`, `запретить только фото и видео`; generic unchanged
  `запретить медиа`.
- Lifecycle factual result action label for scoped restriction:
  `Запрет только фото` (generic unchanged `Запрет медиа`).
- Failure text for an inapplicable condition (`condition_not_applicable`) no
  longer falsely says the condition belongs only to standing delete; it now
  says the condition cannot be applied to the chosen action.
- Admin vote conditions (`web/api/shop.py`) render scoped media kinds as
  human labels (`только фото и видео`) and use the same field-aware phrase for
  the shared animation/sticker permission (`только анимации и стикеры`).

## Rendered evidence (candidate-bound, local reconstruction)

Command:
`/scratch/venvs/adminbot-sp/bin/python evidence/moderation-media-scope-01/runner/render_scope_cards.py`

The runner captures actual text and keyboard labels from the real panel
handler + durable intake preview and actual public result text from the real
vote lifecycle/executor, then renders them in local HTML/Chromium at
`360x1024` and `1024x1024` (device scale 2). It is clearly labelled as a local
reconstruction, not the official Telegram client. The container has no color
emoji font, so the local renderer draws the product's `⭐` glyph with its own
gold `★` fallback; the exact captured strings are preserved in
`rendered_cards.json` and the UI text itself is unchanged.

- `rendered_cards.json`: exact captured product text/buttons and source path.
- `rendered_checks.json`: 8 renders, 0 horizontal overflow, expected copy in
  every render.
- `screens/photo-only-preview-360x1024.png` (+1024)
- `screens/photo-video-preview-360x1024.png` (+1024)
- `screens/whole-media-preview-360x1024.png` (+1024)
- `screens/photo-only-result-360x1024.png` (+1024)

All captured cards/result are readable at both widths; buttons are rendered
from the real inline keyboard labels (confirm/edit/cancel). No separate
native-app layout was changed in this task.

## Follow-up source-equivalent reuse check

The follow-up candidate (`9b25333a9` + snapshot-merge fix) changes no
user-facing copy, keyboard, callback or rendered state. The only product diff
from `9b25333a9` is `_merge_accumulated_media_snapshot` and the accumulation
snapshot block in `services/shop_moderation_intent.py`; `web/api/shop.py`,
`services/shop_vote_lifecycle.py`, `services/shop_moderation_intake.py`,
`services/shop_vote_effects.py`, `services/managed_directives.py`,
`services/direct_l1.py` and `services/prompt_registry.py` have no diff. See
`VISUAL-REUSE.txt`; the existing rendered cards/screens remain
source-equivalent for this candidate.
