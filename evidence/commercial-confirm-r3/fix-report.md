# MODERATION-DURATION-HANDOFF-01 + R3 — candidate report

Worktree: `/home/node/.local/share/opencode/worktree/76e8b5/commercial-confirm`
Parent commercial candidate: `60a5ebbbb78bd2c1ad818feac9547e8805380b01`
**Duration fix: `d1a5562f1b5efe2a314ac56318d4e227850aca2e`**
**R3 consent fix: `d11b2f3db61b8cc3543631113a3a556c6de26065`**
Test alignment: `cfaad73811b7a11c28a20dd33c0a0bf5fdeb80ef`
**Candidate HEAD at report time: `cfaad73811b7a11c28a20dd33c0a0bf5fdeb80ef`**
Evidence commit: recorded after this file.

## F1 duration handoff (fixed)

Captured P2 (exact `continuous-llm_raw.json`): L1 produced
`duration_seconds=172800`, action `mute`, target `u6003`,
`match_media=photo_video`; the second specialized call returned
`duration_seconds=null` and asked again. The panel handoff passed only the L1
description and did not carry the structured duration, so no preview/card.

Exact shared hunks:
- `handlers/shop_panel.py::execute_service_request` (MODERATION/intake branch):
  the established key list now includes `duration_seconds` and `cadence` —
  fresh structured L1 values reach `intake.describe` verbatim.
- `services/shop_moderation_intake.py`:
  - new `_apply_structured_term`: the established structured duration is the
    turn authority. Fresh finite/indefinite wins over stored/parsed; a fresh
    explicit user term still supersedes prior; absent stays absent and asks.
  - `_apply_established` + new `_canonical_media_filter`: the captured L1
    media token `photo_video` is normalized against the existing message-kind
    enum (`photo,video`), so the P2 media-restriction case can reach its
    preview. The whole valid kind `video_note` is unchanged; unknown/text
    tokens remain for the existing refusal.
  - `_describe_moderation` applies the structured term after the merge.

No keyword/phrase classification was added. Duration is carried as typed data
from L1; the panel draft's display selection is not treated as the authority
(the existing "description asks for a missing term" contract is preserved).

## R3 tier-wait timeout consent (fixed)

On timeout the code recomputed the preview and confirmed with its fresh
fingerprint if it looked free. A warning displayed as PAID could become free
during the editable window; the timeout then started a vote for terms the user
never saw.

Exact shared hunks:
- `services/shop_moderation_intake.py`:
  - new `_offer_price_xtr` and strict `_price_text`: missing/unknown price is
    not coerced to 0 = free.
  - `_duration_alternative_question` records the displayed material basis in
    the existing session `tier_wait` dict: `free`, `price_xtr`, `price_known`,
    `owner_free`, `capability`, `target_user_id` (plus the existing chosen
    duration/tier). No store schema change was needed.
  - `_preview` free classification is strict (no `int(None or 0)`)..
- `handlers/shop_panel.py`:
  - `_preview_free_state`: free only for explicit owner privilege or a known
    numeric price <= 0; `free=false` is never overridden.
  - `_tier_wait_displayed_terms_match`: compares the fresh preview against the
    warning's recorded displayed basis (free/price, chosen duration, action,
    target). A legacy warning without provenance never matches.
  - `_tier_wait_is_free_vote` uses the strict state, not `int(default 0)`.
  - `_continue_tier_wait` auto-confirms a FREE vote only when the fresh preview
    materially equals the warning the user saw; otherwise it renders the
    refreshed card and requires an explicit click. Paid terms still never
    auto-charge. The owner 2026-12-08 unchanged-free continuation is preserved.

The confirm still uses the canonical submitted fingerprint; it is accepted
only after the material comparison, never synthesized from an unseen fresh
hash. All callback/Mini App fingerprint, auth, ACL, CAS, payment and vote rules
are unchanged; `web/` was not modified.

## Tests and results

New:
- `tests/test_moderation_duration_handoff_01.py`
  - exact attempt-10 positive replay -> preview, duration 172800, target 6003,
    capability media_restrict, price 75, `sp:ic` confirm button, no order;
  - absent duration control -> asks for the term, no preview/order;
  - completed F1 control 86400 -> explicit 172800 supersedes;
  - fresh structured term wins over a stored/session value.
- `tests/test_moderation_tier_wait_consent_01.py`
  - paid warning -> tariff becomes free at timeout -> **no order/invoice/vote**;
    refreshed card + explicit click -> one order;
  - unchanged FREE warning -> auto-continuation preserved (one free order);
  - FREE warning -> paid at timeout -> no auto-charge, refreshed card;
  - missing/unknown price is not free (`_preview_free_state` unit).

GREEN: 8 passed (both new files). Broad impacted
commercial/moderation/panel: **797 passed, 5 failed**; the same 5 fail on
`60a5` (3 legacy voting-engine UI/control, execution-window guard, bot-target
wording). JS baseline unchanged: **40 passed, 13 failed** (the same 13 old JS
tests fail on `60a5`); `node tests/js/shop_ui_test.js` -> `SHOP-UI-OK`.

RED on exact `60a5` sources with the new tests present:
- duration: exact positive and 86400->172800 supersede FAIL; absent control
  PASSES;
- R3: paid->free timeout FAILS (auto-confirm); unchanged-free and free->paid
  controls PASS.
Exact output: `test-run.txt`.

## Explicitly not claimed / disposition

- Baseline 5 Python / 13 JS failure equivalence was observed here, but is not
  independently confirmed by Reviewer; it is not hidden.
- P3 effect lifecycle (43 checks/restart/expiry/no duplicate) is retained and
  was not rerun here. The separate variable `relation=edit` regression is not
  touched (unbounded scope registration).
- Preserved old `60a5` logs/source and frozen candidates; no web/API consent
  edits, no task-preview blocks, no `shop_task_plan`/store/execution writes.
- No browser/live/Telegram/Stars/prod/queue/SSH/remotes/provider/Gateway calls;
  no credentials read. Owner Telegram login was not used.
- Scratch: `/scratch/oc-abvenv312` and tests' temporary SQLite dirs retained;
  no recursive cleanup. No second worker or shared write.
