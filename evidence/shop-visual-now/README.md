# SHOP-NATIVE-PANEL-01 — Telegram shop visual revision (R2 follow-up)

Builder lane: `visual-revision-telegram`. Owner order:
`plans/owner_inputs/2026-12-12-visual-revision.md` (latest 2026-12-12
amendments). Independent Reviewer verdict on the previous candidate:
**NeedsFixes**. This README records the Builder follow-up; it is not
independent acceptance and it does not claim production delivery.

## Base and candidate

- Base commit: `012e9d9a7d3d590ded8e5444007676f3534d83b2`
  (parent `05658eb1bd3893fe354ae8c45d9f7213f6a9d743`).
- Product commit (services + tests): `49ee44ad5aa9ee2ad94791e0e9c2f413a66c46d1`,
  tree `2537eaa046461f4f4405ed5a9a0859381a584db5`.
- Run-time full candidate (product + frozen observation extension + probe):
  `116b580f3f28a5903d999d7cb8df12cdc17278e9`,
  tree `18d896d0331f5fbb32e2ffb54224a85f20d4dec7`.
- After runs below record commit `116b580f3…` with `dirty=false`; product
  files there are identical to `49ee44ad5…`.
- Product file changed: `services/shop_panel.py` only. Tests updated where the
  old expectation encoded wrong panel copy.
- `handlers/shop_panel.py` and `services/shop_moderation_intake.py` were read
  but not edited.
- `tools/virtual_sim_viewer/model.py`, `render.py` and
  `tests/support/virtual_telegram_sim.py` are **not edited by this lane**.
  They are handed to the sole viewer owner; the frozen `1e6eb1a` keyboard
  extension remains.

## Loaded skills

- `unslop-ui` — reloaded through the skill tool. `.unslop-ui/taste.md` does not
  exist; the owner dictionary is
  `plans/owner_inputs/2026-12-08-shop-ux-copy.md` and Law 11 in `AGENTS.md`.
- `visual-quality` — reloaded through the skill tool. Telegram message/keyboard
  surfaces are in scope; the renderer is the existing virtual simulator.

## Reviewer R2 findings fixed

1. **Owner-free double price.** The owner personality card showed both
   `• 1 час — Бесплатно` and `Цена: Бесплатно`. The aggregate line is removed;
   each tariff line carries the one actual free price. The image-pack case
   keeps one explicit `Цена` line because its tariff list is omitted.
2. **Active/history headings vs working buttons.** `Активные действия` and
   `История` now read `Мои активные услуги` and `История услуг`, matching the
   navigation. Empty states use the same nouns (`Активных услуг…`,
   `Завершённых услуг…`).
3. **Personality card heading vs navigation.** The alternate product card used
   the catalog action title `Переписать личность`; navigation says `Личность`.
   The card heading now uses the entity name `Личность`. The catalog action
   title remains available to outcome facts.

The R2 viewer defects (lost reply/deleted marks, cross-chat message id, replay
footer overlay) are explicitly left to the viewer owner. Mapping and evidence:
`reviewer-r2-fixes.md`.

## Earlier visual fixes retained

- Single normal tariff no longer repeats the price in a separate `Цена:` line;
  a genuine `от …` range is still shown for differing multi-tariff prices.
- Generation pack: one `Пакет` line, one price, no one-item tariff list, and a
  plain “Промпт не нужен” note instead of a contradictory `Что нужно:` label.
- Avatar global-change warning appears once in the structural `⚠️ Область` line.
- Vote rule states the strict majority, tie/zero rejection and single-`За` case
  once; the redundant closing sentence is removed.
- Free preview names the real menu entry `«Мои активные услуги»`.
- Home subtitle has no dash; the personality preview no longer repeats
  “на выбранное время”; the empty purchases state no longer explains the
  obvious; task copy says “поручение”.
- Non-personality preview actions use compact pairs: `(← Назад, Изменить)` and
  `(Отмена)`.

Kept: all functional emoji, established names, server prices, terms,
free/owner semantics, warnings, refund wording, callback data, authorization,
payment/vote/execution contracts.

## Observation boundary (frozen)

The shared viewer (`PID 67506`) was not restarted. The keyboard extension is
frozen at `1e6eb1a` and owned by the sole viewer owner:

- `tests/support/virtual_telegram_sim.py` records `reply_markup` and
  `message_edited` events.
- `tools/virtual_sim_viewer/model.py` and `render.py` draw the read-only
  keyboard.
- The Builder probe records the exact button and feeds the genuine
  `CallbackQuery` through the real `Dispatcher`.

The static HTML under `render/final/after/` is produced by the existing
`tools.virtual_sim_viewer.render.render_run`; it is not hand-authored. No
second viewer/server/lifecycle was created.

## Before / after runs

| Scenario | Before run | After run |
|---|---|---|
| home, cards, prompts | `vtsim-20261212T140309Z-shop-visual-home-cards-prompts-9c80f8` | `vtsim-20261212T144508Z-shop-visual-home-cards-prompts-087b32` |
| personality checkout + payment | `vtsim-20261212T140309Z-shop-visual-personality-checkout-982ac5` | `vtsim-20261212T144508Z-shop-visual-personality-checkout-1bff4a` |
| personality vote preview | `vtsim-20261212T140310Z-shop-visual-personality-vote-preview-7ddda9` | `vtsim-20261212T144509Z-shop-visual-personality-vote-preview-1c39fa` |
| purchases / active / history | `vtsim-20261212T140310Z-shop-visual-lists-terminal-686fb1` | `vtsim-20261212T144509Z-shop-visual-lists-terminal-7420a8` |
| owner-free + moderation preview | `vtsim-20261212T140310Z-shop-visual-owner-free-moderation-preview-ae8683` | `vtsim-20261212T144510Z-shop-visual-owner-free-moderation-preview-6cb852` |
| cancel after preview | — | `vtsim-20261212T144510Z-shop-visual-cancel-state-3ad2e2` |

The before owner-free run shows the old `Переписать личность` heading and the
double price; the after run shows `🧠 Личность` and one price. The before lists
run shows `Активные действия`/`История`; the after run shows the aligned names.
All after runs are `dirty=false` and PASS. Runs are preserved under
`/scratch/evidence/virtual-telegram-sim/<run_id>/`; `manifest.json` has the
exact metadata, event counts and checks.

## Rendered checks

- Playwright (local Chromium 156) opened the generated HTML at
  `1280×900`, `390×844` and `320×640`; screenshots are under
  `shots/final/after/<scenario>/`.
- Browser Use opened the same `file://` pages independently at `1440×813` and
  `390×844`; the inline keyboard is visible in the render tree.
- No horizontal overflow was observed at 320 px; long labels wrap.
- The independent Browser Use before/after owner screenshots show
  `Переписать личность` + `Цена: Бесплатно` before, and `Личность` + the single
  tariff price after. The before moderation preview also shows the old
  three-button row; the after shows the compact `(Назад, Изменить)` +
  `(Отмена)` rows.
- Screenshot-only is not action proof: every card is preceded by the recorded
  genuine callback and the handler’s actual resulting text/keyboard.
- The cancel scenario uses the real Dispatcher after the preview and checks
  the terminal text, no invoice and no order.

## Deterministic limits (honest)

- No emoji font in the container: headless Chromium draws emoji and `⭐` as
  tofu (`□`). The strings contain the real emoji; Telegram renders them.
- No product LLM/intake in the probe. The vote preview is rendered by the real
  catalog + `preview_view` after a real tariff callback. Natural-language
  intake remains covered by the semantic stand and its tests.
- Expiry/refund/execution/concurrent-window journeys remain with the
  independent non-author executor after integration. The author probe does not
  invent successful effects or LLM output.

## Commands and results

```
pytest tests/test_shop_panel.py tests/test_shop_dynamic_panel.py \
  tests/test_shop_acceptance_virtual_e2e.py \
  tests/test_shop_owner_free_privilege_01.py \
  tests/test_shop_window_float_acceptance_01.py tests/test_shop_visual_now.py
# 168 passed, 2 warnings (R2 focused set)

pytest tests/test_shop*.py
# 1639 passed, 19 warnings in 179.54s (0:02:59), R2 candidate

pytest tests/test_shop_visual_now.py
# 6 passed, 1 warning in 5.29s (candidate 116b580f3, clean tree)
```

## Retained artifacts

- `render/final/before/*.html`, `render/final/after/*.html`
- `shots/final/before/**/*.png`, `shots/final/after/**/*.png`
- `tools/render_run.py`, `tools/shoot.py`, `tools/manifest.py`
- `reviewer-r2-fixes.md`, `manifest.json`, `checksums.sha256`
- Shared run dirs under `/scratch/evidence/virtual-telegram-sim/`

No run, screenshot or failed attempt was deleted. No other worktree was
removed. The worktree is
`/scratch/worktrees/b09e23f3a1543f6e/SHOP-NATIVE-PANEL-01-375063a2eb04-e1f15716`
(registered under the SHOP-NATIVE-PANEL-01 visual unit).
