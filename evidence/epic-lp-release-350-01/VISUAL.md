# Visual evidence analysis — 2.58.350 combined candidate

## Packages present in merged tree

| Package | Review verdict | Bound candidate | Integrity |
|---|---|---|---|
| `evidence/shop-natural-purchase-01/` | APPROVED / READY_TO_SHIP (visual_review passed for group checkout + ordinary Writer distinction; live Telegram check explicitly deferred) | `b1fc8d6971a0d41e58214611109a1facfe32abd3` (tree `4f235352…`) | `sha256sum -c` 19/19 OK |
| `evidence/shop-price-display-349-visual/` | APPROVED / READY_TO_SHIP (visual_review passed for price/owner-free/disabled products and admin price/chat overrides) | `a48715b03cea9eceaf89a5d4393fcff6b9f81076` (tree `89958066…`) | `sha256sum -c` 179/179 OK |
| `evidence/shop-price-display-349-01/` | historical artifacts/logs for earlier `35c847d4a`/`b9e6360e8`; superseded by visual package above | — | `sha256sum -c` 37/37 OK |
| `evidence/moderation-release-integration-349/` | APPROVED 2.58.349 baseline | `574df719d` | `sha256sum -c` 205/205 OK |

Packaging note: `evidence/shop-price-display-349-visual/raw/telegram-run.log`
is listed in the approved `SHA256SUMS` (hash `aab98245…`) but was ignored by
`.gitignore` (`*.log`) and absent from branch commit `e9bc66633`. It was
restored from the evidence branch worktree `SHOP-PRICE-DISPLAY-349-VISUAL-FIX`
and force-added to the merged tree; the package now verifies 179/179 OK
(`checks/visual-evidence-checksums.txt`). No approved artifact was modified.

## Source-equivalence check (merged tree vs approved candidates)

Raw diff/hash log: `checks/source-equivalence.txt`.

### vs personality candidate `b1fc8d697`

- Byte-identical: `handlers/shop_panel.py`, `services/direct_chat_service.py`
  (the core group continuation/scoping fix).
- Different (from the separately approved price slice):
  `services/shop_panel.py` (+86/-57), `web/api/shop.py` (+69/-11),
  `services/shop_commercial_display.py` (new 516), `web/app.js` (+202/-61),
  `web/index.html` (+33/-1), `web/static/app.css` (+4).
- The personality package captured three deterministic states
  (`prompt-waiting`, `content-confirm`, `unrelated-reply`) whose copy/buttons
  remain the same, and the handler/context fix is byte-identical. However the
  combined personality checkout also renders tariff/preview/price via the new
  price contract (`services/shop_panel.py`), so the whole personality
  checkout visual path is **not source-identical** to the approved
  `b1fc8d697` candidate.

### vs price candidate `a48715b`

- Byte-identical UI/client and projection files: `web/app.js`,
  `web/index.html`, `web/static/app.css`, `services/shop_commercial_display.py`,
  `services/shop_avatar.py`, `services/shop_service.py`.
- `services/shop_panel.py` differs only by the personality slice's
  `IMAGE_PROMPT_UI` constant extraction; the rendered image-prompt string is
  byte-identical (diff verified in `checks/source-equivalence.txt`).
- Different server UI sources merged from 2.58.349 media-scope and
  personality slice: `services/shop_moderation_intent.py` (+467/-104),
  `services/shop_moderation_intake.py` (+13/-6), `services/shop_vote_lifecycle.py`
  (+16/-3), `web/api/shop.py` (+20/-1), `handlers/shop_panel.py` (+144/-34),
  `services/direct_chat_service.py` (+64/-31). In particular moderation
  media-restriction preview/terms/vote-condition copy and group pending
  continuation/thread-scope behavior are not source-identical to
  `a48715b`.

### Verdict and gap

The combined release tree is **not fully source-equivalent to either approved
visual candidate**. It combines both approved slices plus the deployed
2.58.349 media-scope/avatar/numeric baseline, and the two branches touch the
same shop panel/API/moderation surfaces at different bases. Byte-identical
subsets above support partial reuse only (Web client price sources; core
personality handler files), not a whole-tree visual PASS claim.

**Required follow-up (flagged for release Reviewer decision):** run a targeted
non-author visual check on the combined release candidate (Playwright +
independent Browser Use, desktop/mobile; Telegram virtual simulator for
Telegram panels) covering at least:
1. populated-group personality checkout continuation with the new combined
   price/tariff display (owner and member) through confirmation/preview;
2. combined moderation storefront/conditions + media-scope preview/vote copy +
   owner-free price labels;
3. Web/Mini App storefront/checkout/admin chat image save on the combined
   candidate (despite byte-identical client JS/HTML/CSS, server APIs include
   media-scope/personality changes).

Honest limits: all existing evidence packages use local Chromium
Playwright/Browser Use and virtual Telegram transport, not the official
Telegram client and not real Telegram/Stars/LLM.
