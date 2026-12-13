# EPIC-LP-FINAL-RELEASE-01 — frozen candidate evidence

Candidate: `70a34a62db228831c9209329a904a34441e6eb29`
Tree: `48880cc89af303e7b97871d70cf917c112d42e60`
Branch: `release/2.58.346-living-personality`
Base: production `d9cb8af` (2.58.345), version `2.58.346`.

This is the **frozen combined candidate for independent Review and visual /
virtual acceptance**. No deploy, push, master merge or DONE claim.

## What is in it

- A `cc03a4c77` + B `b4f3396a1` merge (moderation/panel/commercial, shop
  enablement r5, frontend a68, calendar 0caf, agentic initial, admin/Mini App).
- Personality 8 commits; agentic product commits; calendar r7–r11; media
  `208093cba`+`da0be8e42`; reservation `d377d6ee2` (schema 55); timers
  `6cba1876b`; web/Mini App R5 `1b1172846`.
- Full owner-free product chain `99711ca7e`…`1ba7fbe4a` (R4–R7); R7 is
  authoritative for free/vote material and copy. Owner-free R4 alone was
  NEEDS_FIXES, but R5–R7 build on it and the final R7 is approved.
- Test-only virtual oracle update `265d49c0b` («Начать голосование»); product
  behavior unchanged. Reviewer F1/F4/F5 are addressed by this evidence.
- F6 admin UI fix `70a34a62d`: logical active-action dedupe/KPI, moderation
  action+target labels, avatar/personality labels, human financial/duration/
  scope/free amount. Version unchanged.

## Evidence index

| File | Content |
|---|---|
| `IDENTITY.md` | candidate/tree/base/parents, slice SHAs, version/schema, rollback |
| `CONFLICT-MAP.md` | every A+B and slice conflict and resolution |
| `KNOWN-GAPS.md` | remaining Review/visual work, pre-existing failures, oracle adaptations |
| `VERSION-SCHEMA.txt` | exact version/schema facts |
| `changed-files-vs-production.txt` | full name-status vs `d9cb8af` |
| `source-review/` | full exact `candidate.diff` vs `d9cb8af` (no evidence), critical-file copies, IDENTITY.json, version/schema raw, hashes |
| `HARNESS-PLAN.md` | candidate-bound real-backend web + virtual populated-chat execution plan |
| `harness/check_candidate.py` | fails closed unless exact SHA/tree and clean |
| `harness/smoke_render.py` | Playwright smoke against a real backend (desktop/mobile) |
| `harness/run_virtual_acceptance.sh` | candidate-bound virtual populated-chat run |
| `logs/pytest-owner-free-42.txt` | owner-free 42/42 |
| `logs/pytest-focused-slices.txt` | focused assembly 468 passed, 1 pre-existing failure |
| `logs/pytest-shop-moderation.txt` | broad 2260 passed, 5 pre-existing failures |
| `logs/pytest-virtual-59.txt` | virtual suite 59 passed, 1 pre-existing skip (F4 fix) |
| `admin-ui-fix/` | F6 real-backend admin visual re-run: 79/79, Playwright + Browser Use, fixed labels/dedupe/KPI, desktop/mobile screens |
| `admin-ui-fix/EXECUTOR-SUMMARY.md` | F6 findings closed and residual boundaries |
| `logs/js-tests.txt` | affected JS tests |
| `logs/compileall.txt` | Python 3.12 compileall |
| `logs/preexisting-on-B.txt`, `logs/preexisting-on-d9cb8af.txt` | base reproductions |
| `logs/identity-runtime.txt` | candidate/tree/time/python |

## Remaining for Review/acceptance

Independent Review of the frozen candidate; rendered desktop/mobile/Mini App
acceptance on the real backend; virtual populated-chat run for owner-free /
personality / agentic / media / timers; deployment identity/health only after
approval. See `HARNESS-PLAN.md`.
