# P0 group delivery + free pricing — acceptance reconciliation (2026-12-24)

Tasks reconciled by this record:
- `P0-HOTFIX-INTEGRATE-2.58.386`
- `P0-RELEASE-2.58.386`

## Authority

- Owner directive `plans/owner_inputs/2026-12-24-simulation-acceptance-and-llm-testing.md`
  (integrated as Law 15 in `AGENTS.md`, commit `e77190ad0` on
  `release/2.58.387-final`): local Telegram simulation with real application
  code is the primary functional acceptance; live Telegram session is optional
  and its absence is not a blocker; available model or agent-in-the-loop is
  allowed for model checks; honest separation of simulation vs live.
- Owner requirement `plans/ADMINBOT-P0-GROUP-DELIVERY-AND-FREE-PRICING.md` and
  amendment `plans/owner_inputs/2026-12-24-p0-group-delivery-amendment.md`.

## Candidate, review, delivery

- Integrated hotfix candidate: `1735c69c001c2639e517a599897b32d8b6929510`
  (`release/2.58.386-hotfix`), product runtime retained unchanged in
  2.58.387 (`0496555b8b07f65f9ee1cdceea535bbbe8cc5335` -> release metadata
  `1eeff34bc80e82d3479beb78683f0446c14bb0ae`).
- Independent review: r1 (`3a77421a7`) FAIL with two blockers; r2 review of
  `1735c69c` READY_TO_SHIP (both blockers closed, 51 focused tests, delivery
  and pricing probes exit 0). Review inputs/probes:
  `evidence/p0-group-delivery-free-pricing/`, r1 verdict and r2 probe outputs
  recorded in `evidence/review-source-inputs-p0-hotfix-2.58.386-r2/` (working
  bundle) and `evidence/release-2.58.386-p0/README.md`.
- Deployed: 2.58.386 `9568103ae45a0e15623045dc577271fd38e99e15` on
  2026-12-24 09:16 UTC; then 2.58.387 `1eeff34bc80e82d3479beb78683f0446c14bb0ae`
  on 2026-12-24 10:38 UTC retains the same product runtime. Evidence:
  `evidence/release-2.58.386-p0/` and `evidence/release-2.58.387-audit/`.
- Live read-only production pricing on deployed 2.58.386/2.58.387: moderation
  target chat kick `CONFIGURED / price_xtr=0 / DEFAULT_FREE / payment_mode=free`,
  user offer `can_purchase=true / free / ZERO_PRICE`; paid neighbor settings
  untouched.

## Simulation acceptance (primary, per owner directive)

- `evidence/simulation-acceptance-2.58.387-2026-12-24/` on
  `release/2.58.387-final` (candidate `49a17787f`, independent Reviewer PASS
  `fb36939f9`).
- Real Dispatcher/Update and product services on isolated virtual Telegram:
  - group/topic delivery of per-user menu, no automatic DM, DM only on
    technical unavailability, public actions/results;
  - free moderation kick: intake -> confirm -> public poll -> 2 for / 1 against
    -> actual kick (ban+unban) -> delivered order; no invoice, no ledger
    posting, 0 Stars;
  - paid neighboring chat preserved, explicit paid price/mode preserved,
    missing price = free, corrupt config blocked;
  - idempotent repeated confirm callback and vote worker: one order, one poll,
    one sanction, one public tally; repeated update no duplicate effect;
  - kick leaves no lingering ban and participant can rejoin;
  - populated-chat and vote simulator fixtures aligned to moderation target
    identity; product `target_identity_changed` check unchanged.
- Result: 16 focused simulation/acceptance files `261 passed, 1 skipped`
  (skip: absent local semantic-run artifact for a viewer test); 3 targeted
  identity-change regressions passed.

## Honest limits

- Live Telegram Web user journey was not executed in the container (no
  authorized session/gateway/native browser; canonical test chat is not a
  forum). Under the owner directive 2026-12-24 this is optional and not a
  blocker; simulation with real application code is the primary acceptance.
- No product code, prompts, owner settings or PERMsoc changed by the
  simulation acceptance work; UI cards unchanged (existing visual evidence
  `evidence/audit-2.58.385-corrective/` reused).
