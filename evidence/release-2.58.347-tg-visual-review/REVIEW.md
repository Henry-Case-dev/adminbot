# Independent visual/source-binding review — RELEASE-TG-VISUAL-347-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8b69df72ffeMn5lJO6ME8y4gx` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval.

## Verdict: NEEDS_FIXES

Visual surface is clean, but the source binding of the `confirm` card contains a
material mismatch with the declared S5 p2 scenario: the poll timer is taken from
a different stage (p3).

**Candidate:** `6bc4810a8fa164d9918e99126fc8a754851b3302` (tree
`56cd7ecb35c98f3dc3435561d2e9572242d0a715`); code
`7a0694942b888d6afa876ab0eab13f7244017632` (tree
`4534099541956190bd58813ab6a6f5c97fc91a04`); moderation fix
`74fcbadcfcdce7e44f12365b5391d519288b764e` (tree `43e547f6`); version
2.58.347.

Scopes: preview 360/1024 PASS; confirm 360/1024 visual PASS but source fact
FAIL (poll duration); result 360/1024 visual PASS with non-blocking fallback
copy observation; code identity PASS; scenario-fact binding FAIL for confirm.

## Confirmed

- 12 PNG and 12 per-card JSON; 3 cards × 2 widths × 2 engines; 19 assertions
  per scenario = 228/228 PASS, 0 failed scenarios.
- Playwright Chromium `160.0.8195.19`; independent Browser Use local Chrome
  `156.0.8078.129` via CDP, DPR 2; BU is not a copy of PW (different sizes,
  engine, DPR, JSON, PNG bytes).
- No document/body/overflow nodes, no internal overflow, no clipped buttons;
  real `<button type="button">`, clicks delivered; contrast 13.33/10.86,
  font-size 15 px.
- Visible text clean of `fingerprint`, `capability`, `target_user_id`,
  `callback_data`, JSON/hex service IDs; `#7001/#6003` are real product
  identity labels.
- `identity.json`: exact candidate/code/moderation and 8 UI files byte-identical
  `74fcbadc` ↔ `7a069494`; `candidate_clean: true`; `SHA256SUMS` 42 entries;
  `verification.json` PASS.
- Preview: target `@u6003`, 2 days, 75 ⭐, refund, buttons «Оплатить 75 ⭐» /
  «Изменить» / «Отмена».
- Result: target `Сергей (#6003)`, «Запрет медиа», 2 days, end
  `2026-12-16 11:38 UTC`, 3 yes / 0 no, effect applied.

## Material finding: confirm mixes p2 and p3

- Expected S5 p2: `poll_created ... "open_period": 3600`
  (`evidence/moderation-fix-d08e-r3/real-l1/s5-run/vtsim-.../events.jsonl:19`);
  p2 quote `vote_policy_snapshot.poll.duration_seconds = 3600`
  (`reverse_report.json:97`). Real p2 poll = 60 minutes.
- Actual: `cards.json:151` `"open_period": 600`;
  `html/confirm.html:59` «Открытое голосование, 10 мин»; `build_cards.py:287`
  hardcodes `poll_seconds=600`. This is the p3 timer (`events.jsonl:71`, p3
  `open_period=600`), while the card uses p2 vote_id, p2 payment/price and p2
  result facts.
- Impact: the confirm card is not a faithful render of the declared S5 p2;
  the visible voting condition (10 min instead of 60) is material to a user's
  decision. The 228 assertions do not catch it because `expected_contains` and
  `footer` are built from the same 600 value; `cards.json`
  `independent_expectations` lacks poll duration and `verification.json` does
  not compare `open_period` with p2.
- Required: take `poll_seconds` from p2
  (`vote_policy_snapshot.poll.duration_seconds` / `events.jsonl`
  `open_period=3600`), update footer/`expected_contains`, add poll duration to
  independent expectations and verification, rebuild HTML/PNG/JSON, and rerun
  PW + BU on exact candidate. Then source binding can be accepted.

## Non-blocking/gaps

- Confirm question «Запретить Сергей отправлять медиа…» is product wording;
  grammatically better «Запретить Сергею…», not introduced by the renderer.
- Result fallback repeats tally «3 за, 0 против» in lead and vote line; copy
  observation.
- Official Telegram client, native poll chrome, real Stars/payment/delivery
  were not tested; local Chromium only. Deterministic fallback result, not
  Writer text. `⭐`→`★` only in local HTML. These gaps are disclosed and do
  not block the visual gate by themselves.

## Russian outcome

Preview/confirm/result render cleanly: no overflow/clip, real clickable
buttons, normal contrast/sizes, BU genuinely independent. But evidence cannot
be READY_TO_SHIP: confirm shows 10 minutes while its own S5 p2 source says 60;
the timer comes from p3, and the assertions only check a self-consistent
render. Rebuild confirm with p2 `open_period=3600`, update independent
expectations, and rerun PW+BU on exact candidate; then the cards can ship.
