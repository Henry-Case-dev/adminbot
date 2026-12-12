# COMMERCIAL-PATH-LAW13-01 rev25 — R3-A authorization-basis consent

Worktree: `/home/node/.local/share/opencode/worktree/76e8b5/commercial-confirm`
Frozen parent: `cfaad73811b7a11c28a20dd33c0a0bf5fdeb80ef`
**R3-A fix candidate: `df7f4ee026e146db4df00993ac78e63ae13f100e`**
Source hashes:
- `handlers/shop_panel.py` `1b5a8db542e159ecc93d89b0c597bccb99a14e3d81ee56e33ffbe6ad651a5ba7`
- `services/shop_moderation_intake.py` `a6d648890ea0caae9c933fb49318fc8a17fe78a312a549b75b76bc86be21e59b`

## Defect (R3-A)

`_tier_wait_displayed_terms_match` recorded `owner_free` but did not compare
the fresh `owner_privilege`/`authorization`/`free_reason`. With public price 0:

1. warning shown as `ADMIN_BYPASS` (free, price 0);
2. privilege revoked before the timeout;
3. fresh preview became `ZERO_PRICE` (still free, still price 0);
4. the timeout accepted the fresh fingerprint and created an order/vote before
   any new card or click.

Symmetric grant (public 0 warning, admin bypass granted at timeout) had the same
problem. The shared confirm contract already treats the authorization/free
basis as material (`preview_authorization` vs current authorization), so a
price-only match was incomplete.

## Fix (owning provenance property)

- `services/shop_moderation_intake.py::_duration_alternative_question` now
  records the displayed basis in the existing durable `tier_wait` dict:
  `authorization` (sorted option values), `free_reason`, `owner_free` (with the
  existing free/price/term/tier/action/target fields). The evaluated
  `tier_id` is exposed in the preview so a changed tariff is material.
- `handlers/shop_panel.py::_tier_wait_displayed_terms_match` now requires:
  - typed provenance (`owner_free` bool, `authorization` list/tuple,
    `free_reason` string) — missing is not "false"/"empty";
  - exact `owner_privilege` equality;
  - exact `authorization` list equality;
  - exact `free_reason` equality;
  - exact price (strict known numeric; missing/unknown is not free);
  - same tier id, duration, action and target.
  Any mismatch renders the refreshed card and requires an explicit click.
- `_tier_wait_is_free_vote` remains strict (no `int(None or 0)`), and the
  paid-never-auto-charge rule is unchanged.
- `services/shop_panel_store.py` was not changed: `tier_wait` is already a
  durable JSON field and carries the new displayed basis.

## Behavior preserved

- Unchanged public-zero free warning: auto-continues.
- Unchanged public-zero `ADMIN_BYPASS` warning: auto-continues.
- Unchanged owner-positive-price bypass (public 50, actual 0): auto-continues.
- Paid warning remains paid (no auto-charge); paid→free still requires a new
  click.
- Free→paid never auto-charges.
- Invalid/missing price is not free.
- Changed target/action/duration/tier/authorization/free_reason is not the
  displayed warning and requires reconsent.

No keyword semantics, no new LLM/post-processing, no blanket free disable, no
parallel confirmation layer. The original structured duration fix is untouched.

## Verification

- GREEN R3-A + duration + tier-wait: **13 passed**.
- GREEN bounded impacted panel/intake/web-consent suite: **391 passed** (no full
  797 re-run; the changed blast radius is the panel tier-wait path and the
  additive preview `tier_id`/warning metadata).
- Baseline-unchanged proof on the candidate: the known 5 Python failures still
  fail identically (3 legacy voting-engine UI/control, execution-window guard,
  bot-target wording). JS/web files were not modified by this correction.
- RED on frozen `cfaad7381` with the new tests: both zero-price admin
  revoke/grant timeout tests fail because an order is created before any new
  card/click. GREEN on `df7f4ee02`: zero order/invoice until the refreshed card
  is explicitly clicked.
- Exact output/commands: `test-run.txt`.

## Scope / disposition

- Source only: `handlers/shop_panel.py` tier-wait, necessary
  `services/shop_moderation_intake.py` warning basis, scoped tests/evidence.
- No web/calendar/settlement/Gateway/Harness/queue/prod/remotes/provider calls;
  no shared writer; no second worker. Owner Telegram login was not used.
- `cfaad7381` and old logs/source are immutable; this candidate builds on the
  clean commercial-confirm commit.
- Relation-edit variable regression and P3 lifecycle were not touched.
- Own test processes finished; no recursive cleanup. Scratch venv/temp SQLite
  retained.
- This is a correction candidate, not author approval or full DONE; independent
  executor/reviewer acceptance remains.
