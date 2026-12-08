# SHOP-INTERFACE-LIFECYCLE-01 rev31 evidence

Base deployed candidate: `1f77eac6021b74bc418fa764abde1455d2ad2b22` (2.58.336).

## RED on 1f77eac

Detached worktree at the deployed commit; only the new regression module was
copied in:

- `red-base-1f77eac.txt` — `3 failed`:
  * offered intake alternative `6 часов` rejected as unavailable;
  * warning deadline started before delivery (30 s from persist, not delivery);
  * owner ordinary `/shop` retained the technical line and personality card
    retained owner-privilege wording.

The worktree was removed after preserving the log.

## GREEN

- `green-rev31.txt` — `3 passed` (`tests/test_shop_live_tier_rev31.py`).
- `green-affected-suite.txt` — `344 passed` across rev31/rev20/rev14/rev8,
  window/cleanup/done-retry, cancel/history/race, natural, intake, web and
  owner-free suites.
- `green-all-shop.txt` — `1467 passed` for `tests/test_shop*.py`.
- `node --check web/app.js`, `py_compile`, `git diff --check` pass.
- The 5 pinned audit failures in `test_cfg03_param_audit.py` /
  `test_param_catalog.py` remain base-identical.

## Mechanism

- `ifd` manual choice in an intake warning resolves the durable wait by CAS and
  continues through the intake edit path with the stable tier id; it no longer
  revalidates a target-less product-level offer.
- The editable deadline is written only after the warning render succeeded;
  a one-shot `loop.call_later` wakes the existing `sweep_shop_windows` at that
  deadline, and startup re-arms delivered unresolved waits.
- Ordinary owner surfaces no longer print owner-privilege or the technical
  "обновляются автоматически" line; the actual price remains `Бесплатно`.

## Residual

- Moderation `строгое большинство` / open-vote prose is a factual voting rule,
  deferred to SHOP-UX-CORRECTIVE-01 rather than changed here.
- No live Telegram/Stars/deploy or rendered UI/Playwright pass was performed
  (outside this assignment); idle-TTL deletion in the history-preserving chat,
  forum topics, paid Stars and delayed admin POST remain unverified as assigned.
