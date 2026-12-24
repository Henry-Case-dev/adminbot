# Legacy delivered task reconciliation (2026-12-24)

Bookkeeping reconciliation for four legacy completed tasks whose old
tokenless Builder assignment records kept them in `dispatch.active` with
non-canonical `VERIFIED`/old-format delivery objects. The actual work was
completed, independently reviewed and deployed in Nov 2026; no product change
is made here. This record maps each task to existing immutable Git evidence.

| Task | Deployed candidate | Version | Review evidence | Delivery evidence |
|---|---|---|---|---|
| `MODEL-ROUTING-UX-01` | `d774d75223fdf6488fa8fae72d6f252c37cf9707` | 2.58.280 | `b0cdbef94:plans/reports/release-2.58.280-delta-review-r3.md` | `bbddc9a01:plans/reports/release-2.58.280-delivery.md` |
| `HOTFIX-MODEL-PROBE-01` | `47ca9e6c5e66ae6963bb27bd09fce056023fe4fb` | 2.58.289 | `47ca9e6c5:plans/reports/release-2.58.289-assembly.md` (records r2 approval of probe + LLM client candidates; review commit `4a536eff1` no longer in refs) | `16792e014:plans/reports/release-2.58.289-delivery.md` |
| `PROBE-REASONING-EMPTY-01` | `24d7c24392d5558d9c5f6d44a66bcb23b135022b` | 2.58.290 | `bac929b20:plans/reports/release-2.58.290-review.md` (APPROVED_FOR_DEPLOY) | `97fbd9c76:plans/reports/release-2.58.290-delivery.md` |
| `SELF-DIAG-SOURCE-READER-INCIDENT-01` | `47d399e2257c8e152bd80a901960d116de2223a0` | 2.58.295 | `b50cb281d:plans/reports/release-2.58.295-review.md` (APPROVED_FOR_DEPLOY) | `20e6616a3:plans/workflow_state.md` (production 2.58.295 recorded) |

Legacy `plans/reports/release-2.58.289-review.md` and
`plans/reports/probe-reasoning-review-r1.md` are referenced by old payloads
but are not present in current reachable Git history; the committed assembly
and workflow-state records above preserve the contemporaneous review/deploy
facts. No new review or product test is claimed by this bookkeeping record.

Also closed as superseded/optional under the owner directive 2026-12-24
(`plans/owner_inputs/2026-12-24-simulation-acceptance-and-llm-testing.md`):
the 2026-12-10 recovery diagnostics `REC-00..REC-12` (stale blocker: owner
permission/queue import; queue imported and product work resumed) and
`WAITING_EXTERNAL` engineering-closed tasks whose only remaining rows were
optional live observations or external provider waits (`llm-vision-scheduler-p0`,
`smart-corrective-01`, `p0-history-coverage-temporal-egress-01`,
`p0-followup-nostalgia`, `p0-factcheck-post-release`). Historical results and
engineering-closure notes are preserved in the task rows.
