# Targeted re-review — RELEASE-TG-VISUAL-347-01, final

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8b69df72ffeMn5lJO6ME8y4gx` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval.

## Verdict: READY_TO_SHIP

Previous finding is closed: the `confirm` card is bound to S5 p2 `3600`, not
p3 `600`.

**Candidate:** `6bc4810a8fa164d9918e99126fc8a754851b3302` (tree
`56cd7ecb35c98f3dc3435561d2e9572242d0a715`); code
`7a0694942b888d6afa876ab0eab13f7244017632` (tree
`4534099541956190bd58813ab6a6f5c97fc91a04`); moderation fix
`74fcbadc` (tree `43e547f6`); version 2.58.347. Evidence-only commit
`8fe4fc5f03af2a723e1e4456995024d10ae51aa5` on feat; evidence dir
`evidence/release-2.58.347-tg-visual/`; `verification.json` sha256
`1b73007acc6779d28841f88917d6e32a0583d80f680645ab09644e70d016502d`.

## Scopes

- `tg-moderation/confirm@360,1024` — PASS; timer corrected to p2 `3600 s /
  60 min`.
- `tg-moderation/preview@360,1024` — PASS; unchanged.
- `tg-moderation/result@360,1024` — PASS; unchanged.
- `evidence/source-binding` — PASS; p2 `3600` independently confirmed;
  p3 `600` only as not-used metadata.

## Verified

- `cards.json:160-161` `open_period: 3600`, footer «Открытое голосование,
  60 мин»; `html/confirm.html:59` and PW/BU confirm JSON show 60 min.
- `cards.json` `source_binding.p2_poll_seconds=3600`,
  `p2_poll_seconds_quote=3600`, `p2_poll_id=poll-1`;
  `independent_expectations` holds the same 3600.
- `verification.json` independently reads p2 `events.jsonl` `poll_created →
  open_period=3600` and p2 quote
  `vote_policy_snapshot.poll.duration_seconds=3600`; checks
  `p2_poll_seconds_event_3600`, `p2_poll_seconds_quote_3600`,
  `p2_poll_seconds_independent`, `confirm_uses_p2_poll_seconds` all true.
  The value comes from the p2 source, not the render contract.
- p3 `600` remains only in metadata `p3_poll_seconds` /
  `p3_poll_seconds_not_used` and negative assertions; it is absent from
  confirm `open_period`, footer, HTML and expected text. Old «10 мин»/600 is
  absent.
- **240/240 assertions**: 12 scenarios × 20 checks; PW 120/120, BU 120/120,
  failed scenarios 0. Each confirm JSON has `poll_timer_p2_fact: true`.
- 12 PNG + 12 JSON; PW Chromium `160.0.8195.19`, BU local Chrome
  `156.0.8078.129` via CDP, DPR 2; BU PNG `720×1800`/`2048×1800`, separate
  engine/JSON, bytes differ from PW — not a copy.
- Overflow/clip 0; visible internal tokens/service hex IDs 0; real buttons,
  clicks delivered; contrast 13.33/10.86, font 15 px.
- Preview/result HTML and PNG hashes unchanged relative to previously
  accepted evidence; only the confirm timer changed. No regression of other
  cards/visual surface.
- `SHA256SUMS` 43 entries including `secret-scan.log`; secret-scan CLEAN,
  43 files, 0 findings. `verification.json` PASS; identity/code binding
  unchanged; product code unchanged by the evidence commit.

## Non-blocking gaps

- Local Chromium, not official Telegram; native poll chrome, real
  Stars/payment/delivery not tested.
- Result is deterministic fallback, not Writer text.
- `⭐`→`★` in local HTML due to font.
- `#7001/#6003` are product identity labels, not service IDs.
- Result fallback repeats the tally; non-blocking copy. The previously noted
  product confirm wording is unchanged and not a new regression.

## Russian outcome

The fix is confirmed: confirm shows 60 minutes, `open_period=3600`, source
binding comes from p2 `events.jsonl` and the p2 quote, p3 600 is not used.
240/240 PW+BU assertions PASS, PNG/JSON real, BU independent, no overflow or
internal tokens, preview/result not worsened. Ready to ship for exact
candidate `6bc4810a…` / 2.58.347 and evidence ref `8fe4fc5f…`.
