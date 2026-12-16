# Independent re-review — P0-VOTE-HOTFIX-2.58.352-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d82ed555dffezKj2GQUg057285` (2026-12-16, urgent pre-deadline review).
> Read-only; no Reviewer file edits.

## Verdict: APPROVED for controlled deployment / READY_TO_SHIP (runtime code)

**Exact hotfix product:** `c943afe93` (full SHA verified in review)
**Reviewed evidence HEAD:** `c76b9773b7575f7fbd3b99b0526eceac4f8697f2`
**Branch:** `release/2.58.352-p0-vote-hotfix`
**Base production:** `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7` (2.58.351)
**Reviewer:** independent Reviewer on both full fix branch and exact hotfix.

## Verified

- Mathematical fix sound: on any native/durable mismatch, options `[Ny,Nn]`
  allow eligible `0≤y≤Ny`, `0≤n≤Nn`; strict majority `(0,0)` reject is always
  feasible and approval feasible only if `Ny>0`; positive yes (production
  14/10 vs 12/10 and reviewer counterexample 11/10 vs 11/9) => honest
  `VOTE_FAILED incomplete_ballots`, no ban/effect, refund-attention; `Ny==0`
  or total 0 => reliable `VOTE_REJECTED` (`outcome_verified=true`,
  `tally_verified=false`); legacy quorum>0 any mismatch =>
  `legacy_quorum_mismatch_fail_closed`; invalid options =>
  `native_record_inconsistent`; non-v60 old reject; exact match keeps normal
  `_tally`.
- Production-shape 12/10 vs 14/10 code yields VOTE_FAILED not approve/no ban;
  stopPoll closed snapshot/total-only 24 also fail-closed.
- Spool write-ahead file+dir fsync, replay/restart, polling offset gate
  preserved; CAS transitions exclude double effect; tests cover production
  shape, counterexamples, zero-yes reject, inconsistency, matching tally,
  spool/gate/restart, legacy quorum; counts 24+136+95+2 consistent; no test
  weakening.
- Hotfix minimal scope: memory commit `9553a07ea` and `mca_experience_jobs`
  changes excluded; critical vote/lifecycle/spool/gate/tests match full
  product; version 2.58.352 consistent settings/meta/README/CHANGELOG with
  2.58.351 history preserved; schema 64/56; seals intent-10/edit-06; factory
  `487057e586e7`; rollback code-only to 2.58.351 after quiesce safe; no DB
  restore over votes.

## Nonblocking finding (docs-only, fix before stable tag/release notes)

`CHANGELOG.md:7` and `config/settings.py:3643` still describe old worst/best
build and invariant-approval wording; actual fixed code never approves on
mismatch (fail-closed VOTE_FAILED or reliable reject for zero possible yes).
Fix docs-only before stable tag/publication; runtime bytes `c943afe93`
unchanged. Test docstring lines 3–9 outdated; assertions correct.

## Gaps

- Builder-run tests evidence; Reviewer read-only no shell rerun. For urgent
  controlled deploy this may be confirmed post-deploy via actual terminal
  state/ledger after deadline.
- Live Telegram `Poll.options[].voter_count` not queried before deadline (no
  non-mutating Bot API read; do not call stopPoll early); contract/simulation
  evidence.
- Production post-deadline outcome must be checked separately.

## Russian outcome

Код обеих веток исправляет найденные ошибки: при любом расхождении с
Telegram бот больше не одобряет и не банит по неполным данным;
production-случай 12/10 против 14/10 завершится честным VOTE_FAILED без бана,
а нулевые «за» дают надёжный отказ. Минимальный хотфикс `c943afe93` можно
контролируемо деплоить до deadline; перед стабильным релизом нужна
docs-правка CHANGELOG/комментария версии.
