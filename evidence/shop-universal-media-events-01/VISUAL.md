# VISUAL / UI scope — SHOP-UNIVERSAL-MEDIA-EVENTS-01

## Affected user-facing surface
Telegram task/event surfaces:
- planner clarification card when the missing parameter is media (photo
  attachment is now an accepted answer);
- confirmation/preview card after the photo answer;
- event-triggered result message: stored photo bytes sent as a Telegram photo
  reply with the model-authored caption.
Planner may also ask a model-generated clarification with `parameter="media"`
when the referenced attachment is missing or ambiguous; no new static UI
chrome was added. Formal errors remain short factual Russian strings.

## Copy / visual review (unslop-ui + visual-quality)
- No decorative chrome, badges, arrows, status dots, numbering or filler copy
  added. The result message is the actual media message itself; its caption is
  produced by the product Writer/planner, not hardcoded in code.
- Media clarification copy now truthfully says a photo attachment (or a text
  explanation of which media) continues the task:
  «Пришлите фотографию или напишите, какое медиа имеете в виду. Я пересоберу
  поручение и покажу подтверждение.» (plus «Звёзды пока не списаны.» when the
  offer is paid). Non-media clarification keeps «Ответьте обычным сообщением…».
- Callback alerts for a media clarification say to send the needed photo or
  answer the clarifying question; other clarifications keep the ordinary
  message wording.
- Failure and ambiguity messages state the factual state and next step
  without promising success or substituting a random attachment.
- Existing Telegram inline keyboard/callback contracts were not changed.

## Rendered evidence (candidate-bound, local reconstruction)
`run_visual_states.py` captures actual product cards from the real
`panel.clarification_view` and `shop_panel_pending_input` with a bare photo
answer, then renders them in local HTML/Chromium at `360x1024` and `1024x1024`:

- `results/visual-states.json` — captured clarification + confirmation card
  text/buttons, planner calls (1), persisted media asset id, download calls,
  source file hashes and product candidate commit/tree.
- `results/media-clarification-360.png` / `-1024.png` (+ `.html`)
- `results/media-confirmation-360.png` / `-1024.png` (+ `.html`)
- `results/visual-states-checks.json` — all checks true at both widths:
  no horizontal overflow, text/buttons within viewport, expected copy
  present, exact button labels, clarification has no confirm/pay button,
  confirmation has confirm button.

`run_deterministic_fixture.py` runs the real product path on isolated SQLite
and simulated Telegram transport (`VirtualTelegramSession`): direct chat
event entry -> durable `action_directive_events` (duplicate update deduped)
-> `DirectiveRunner` -> `deliver` media step -> simulated Telegram photo send.
`render_telegram_result.py` renders the captured event message and actual
sent PNG/caption in local HTML/Chromium at `360x1024` and `1024x768`:

- `results/deterministic-run.json`
- `results/telegram-event-media-360.png` / `-1024.png` (+ `.html`)
- `results/rendered-checks.json` — all checks true at both widths.

The container has no color-emoji font, so the local renderer draws the
product's emoji glyphs with simple local fallbacks (★ for ⭐, ▤ for 📋, ? for
❓); the captured product strings in `visual-states.json` are unchanged.

The rendered pages are clearly labelled «Локальная реконструкция интерфейса
Telegram (не официальный клиент). Виртуальный Telegram, детерминированный
прогон.» They are not the official Telegram client and not real-model runs.
