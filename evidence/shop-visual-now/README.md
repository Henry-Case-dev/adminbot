# SHOP-NATIVE-PANEL-01 — Telegram shop visual revision

Builder lane: `visual-revision-telegram`. Owner order:
`plans/owner_inputs/2026-12-12-visual-revision.md` (latest 2026-12-12
amendments). This is a candidate-bound Builder probe and render record; it is
not independent acceptance and it does not claim production delivery.

## Base and candidate

- Base commit: `012e9d9a7d3d590ded8e5444007676f3534d83b2`
  (parent `05658eb1bd3893fe354ae8c45d9f7213f6a9d743`).
- Candidate commit: `793ba6fb85ba52f2ca1a05da52dfd984accf4e8d`
- Candidate tree: `7837584868c472ec0401560c112927a9244689cd`
- Product file changed: `services/shop_panel.py` only.
- `handlers/shop_panel.py` and `services/shop_moderation_intake.py` were read
  but not edited (their moderation semantic fixes remain with the owning
  author).

## Loaded skills

- `unslop-ui` — loaded through the skill tool. `.unslop-ui/taste.md` does not
  exist in this project, so no owner taste-file overrides apply. The
  owner-facing shop dictionary is
  `plans/owner_inputs/2026-12-08-shop-ux-copy.md`; Law 11 in `AGENTS.md` is
  the governing UI-copy contract.
- `visual-quality` — loaded through the skill tool. Telegram keyboard/message
  surfaces are in scope; the actual renderer is the existing virtual Telegram
  simulator, not a new stand.

## Visual scope

Rendered Telegram shop surfaces:

- `/shop` home: live state (active / in process / recently completed), menu
  sections, info buttons.
- Product cards: personality, task, moderation, personality vote, avatar,
  image-generation pack.
- Personality choice (immediate vs vote), prompt, content confirmation,
  tariff choice, final preview.
- Payment view after a real invoice, vote preview, owner-free card, paid
  moderation preview.
- Personal lists: purchases, active services, service history.

## What changed (presentation only)

1. **Repeated price removed.** A single normal tariff no longer repeats the
   same price in a separate `Цена:` line; each tariff line carries the exact
   server price. A genuine `от …` range is still shown for differing
   multi-tariff prices. The owner-free and generation-pack cases keep one
   explicit price line because their tests/contract require it.
2. **Generation pack.** A one-item generation tariff list is replaced by the
   existing `Пакет` line plus one `Цена` line; the pack size is not repeated.
   The `Что нужно:` label is removed for this product (nothing is required),
   keeping the honest "Промпт не нужен" note.
3. **Avatar warning de-duplicated.** The global-change warning stays once in
   the structural `⚠️ Область` line instead of also appearing in the
   description.
4. **Vote rule tightened.** The one strict-majority rule is stated once,
   including the tie/zero rejection and the single-`За` case; the redundant
   closing sentence is removed.
5. **Honest cross-reference.** The free preview now names the real menu entry
   `«Мои активные услуги»` instead of the non-existent `«Активных действиях»`.
6. **Redundant phrases removed.** Home subtitle no longer uses a dash;
   "личность изменится" no longer repeats "на выбранное время"; the empty
   purchases state no longer explains the obvious.
7. **Task wording.** "действие" is now "поручение" in the task description,
   matching the product name.

Kept: all functional emoji, established menu names, server prices, terms,
free/owner semantics, warnings, refund wording, callback data, authorization,
payment/vote/execution contracts.

## Observation extension (interface boundary)

The shared viewer (`PID 67506`) was not restarted. Its in-memory renderer did
not record or draw inline keyboards for edited shop panels, so the smallest
extension was made to the **same** simulator/viewer:

- `tests/support/virtual_telegram_sim.py` now emits `reply_markup` on
  `message_sent` and a `message_edited` event with the actual text and
  keyboard. It also updates the stored message. No callback is executed by
  the viewer.
- `tools/virtual_sim_viewer/model.py` and `render.py` project those events and
  draw a read-only Telegram-like inline keyboard (`role="group"`, no click
  handlers).
- The Builder probe `tests/test_shop_visual_now.py` records a
  `callback_pressed` event with the exact button label and callback data, then
  feeds the genuine `CallbackQuery` through the real `Dispatcher`.

The static HTML under `render/final/after/` is produced by the existing
`tools.virtual_sim_viewer.render.render_run`; it is not hand-authored. The
shared viewer still opens the run dirs (HTTP 200) but has the old code frozen
in memory, so it shows the transcript without the new keyboard block. No
second viewer, server or lifecycle was created.

## Before / after runs

| Scenario | Before run | After run |
|---|---|---|
| home, all cards, prompts | `vtsim-20261212T140309Z-shop-visual-home-cards-prompts-9c80f8` | `vtsim-20261212T140348Z-shop-visual-home-cards-prompts-6219d4` |
| personality checkout + payment | `vtsim-20261212T140309Z-shop-visual-personality-checkout-982ac5` | `vtsim-20261212T140349Z-shop-visual-personality-checkout-29c3dd` |
| personality vote preview | `vtsim-20261212T140310Z-shop-visual-personality-vote-preview-7ddda9` | `vtsim-20261212T140350Z-shop-visual-personality-vote-preview-7b8ff4` |
| purchases / active / history | `vtsim-20261212T140310Z-shop-visual-lists-terminal-686fb1` | `vtsim-20261212T140350Z-shop-visual-lists-terminal-93b494` |
| owner-free + moderation preview | `vtsim-20261212T140310Z-shop-visual-owner-free-moderation-preview-ae8683` | `vtsim-20261212T140350Z-shop-visual-owner-free-moderation-preview-219d79` |

All runs live under `/scratch/evidence/virtual-telegram-sim/<run_id>/` and are
preserved. `manifest.json` contains the exact scenario metadata, event counts,
checks and verdicts.

## Rendered checks

- Playwright (local Chromium 156) opened the generated HTML at
  `1280×900`, `390×844` and `320×640`; full-page and transcript-element
  screenshots are under `shots/final/after/<scenario>/`.
- Browser Use opened the same `file://` pages independently at `1440×813` and
  `390×844`; the inline keyboard is visible in the accessibility/render tree.
- No horizontal overflow of the chat card or keyboard was observed at 320 px;
  long labels wrap inside their button.
- Screenshot-only was not used as action proof: every card in the transcript
  is preceded by the recorded genuine callback (`callback_pressed` event) and
  the handler's actual resulting text/keyboard.

## Deterministic limits (honest)

- The container has no emoji font, so headless Chromium draws emoji and `⭐`
  as tofu boxes (`□`). The strings contain the real emoji; Telegram renders
  them normally. This is a renderer-environment gap, not a product change.
- The probe has no product LLM/intake. The personality/task/personality-vote
  description steps that need the semantic intake are represented by the real
  `preview_view`/catalog render after the real tariff callback. Natural
  language intake is covered by the existing semantic stand and its tests,
  not by this visual probe.
- Expiry/refund/concurrent-window branches are covered by existing shop
  lifecycle/acceptance tests; this probe does not claim to replace them.

## Commands and results

```
pytest tests/test_shop_panel.py tests/test_shop_dynamic_panel.py \
  tests/test_shop_acceptance_virtual_e2e.py \
  tests/test_shop_owner_free_privilege_01.py \
  tests/test_shop_ux_overhaul_01.py tests/test_shop_ui_backend.py \
  tests/test_shop_window_cleanup_03.py \
  tests/test_virtual_sim_viewer.py \
  tests/test_virtual_telegram_sim_populated.py
# 253 passed, 1 skipped

pytest tests/test_shop*.py
# 1638 passed, 19 warnings in 235.57s (0:03:55)

pytest tests/test_shop_visual_now.py
# 5 passed, 1 warning in 5.28s (candidate 793ba6fb, clean tree)
```

## Retained artifacts

- `render/final/before/*.html`, `render/final/after/*.html`
- `shots/final/before/**/*.png`, `shots/final/after/**/*.png`
- `tools/render_run.py`, `tools/shoot.py`, `tools/manifest.py`
- Shared run dirs under `/scratch/evidence/virtual-telegram-sim/`
- This README and `manifest.json`

No run, screenshot or failed attempt was deleted. No other worktree was
removed. The worktree is
`/scratch/worktrees/b09e23f3a1543f6e/SHOP-NATIVE-PANEL-01-375063a2eb04-e1f15716`
(registered under the SHOP-NATIVE-PANEL-01 visual unit).
