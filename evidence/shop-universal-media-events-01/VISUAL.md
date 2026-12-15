# VISUAL / UI scope — SHOP-UNIVERSAL-MEDIA-EVENTS-01

## Affected user-facing surface
Telegram task/event result message: an event-triggered `deliver` step sends
the stored photo bytes as a Telegram photo reply with the model-authored
caption. The planner may also ask a model-generated clarification with
`parameter="media"` when the referenced attachment is missing or ambiguous;
no new static UI labels were added (formal errors are short factual Russian
strings such as «Медиа недоступно или не сохранено»).

## Copy / visual review (unslop-ui + visual-quality)
- No decorative chrome, badges, arrows, status dots, numbering or filler copy
  added. The new user-facing result is the actual media message itself; its
  caption is produced by the product Writer/planner, not hardcoded in code.
- Failure and ambiguity messages state the factual state and next step
  without promising success or substituting a random attachment.
- Existing Telegram inline keyboard/callback contracts were not changed.

## Rendered evidence (candidate-bound, local reconstruction)
`run_deterministic_fixture.py` runs the real product path on isolated SQLite
and simulated Telegram transport (`VirtualTelegramSession`): direct chat
event entry -> durable `action_directive_events` (duplicate update deduped)
-> `DirectiveRunner` -> `deliver` media step -> simulated Telegram photo send.
`render_telegram_result.py` renders the captured event message and actual
sent PNG/caption in local HTML/Chromium at `360x1024` and `1024x768`.

Command:
`/scratch/oc-abvenv312/bin/python evidence/shop-universal-media-events-01/render_telegram_result.py --input evidence/shop-universal-media-events-01/results/deterministic-run.json --out evidence/shop-universal-media-events-01/results`

Outputs:
- `results/deterministic-run.json` — actual event text, stored asset id,
  duplicate count, sent media count, reply_to, byte hash match, source file
  SHA-256 binding.
- `results/telegram-event-media-360.png` / `.html`
- `results/telegram-event-media-1024.png` / `.html`
- `results/rendered-checks.json` — all checks true at both widths:
  no horizontal overflow, event text exact, photo loaded, photo within
  viewport, reply caption exact, bubbles within viewport, no bubble overflow,
  readable font size.

The rendered page is clearly labelled «Локальная реконструкция интерфейса
Telegram (не официальный клиент). Виртуальный Telegram, детерминированный
прогон.» It is not the official Telegram client and not a real-model run.
