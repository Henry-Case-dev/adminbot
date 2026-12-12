# EPIC-LP-FINAL-RELEASE-01 — base assembly evidence

Candidate: `05db154b438ef3db706410a8953eadcb453811f8`
Tree: `35ffe30688a0fba8ff6a8eb5d5d598c2e4ba9554`
Branch: `release/2.58.346-living-personality`
Base: production `d9cb8af` (2.58.345).

This is the **base combined candidate** from A + B + approved slices + web/Mini
App R5. It is not the final frozen candidate: owner-free R5 and the final
2.58.346 bump are pending. No deploy, push, master merge or acceptance claim.

## What is in it

- A `cc03a4c77` (moderation/panel/commercial, includes `1dd0292ad`).
- B `b4f3396a1` (shop enablement r5, frontend a68, calendar `0caf`, agentic
  initial, admin/Mini App).
- Personality 8 commits (`012dcbc0c` + `4bcba948b`) applied onto the newer
  multi-holder tree.
- Agentic product commits after `1fd2908de`; calendar r7–r11; media
  `208093cba` + `da0be8e42`; reservation `d377d6ee2`; timers `6cba1876b`.
- Web/Mini App R5 `1b1172846` (product commits only).

## Evidence index

| File | Content |
|---|---|
| `IDENTITY.md` | candidate/tree/base/parents, applied slice SHAs, omitted work |
| `CONFLICT-MAP.md` | every A+B and slice conflict and its resolution |
| `KNOWN-GAPS.md` | pending owner-free/freeze, pre-existing failures, unverified surfaces |
| `changed-files-vs-production.txt` | full name-status vs `d9cb8af` |
| `VERSION-SCHEMA.txt` | exact version/schema facts |
| `logs/compileall.txt` | Python 3.12 compileall on the candidate |
| `logs/js-tests.txt` | affected JS tests (shop panel/UI/duration/offer/timers/dup keys) |
| `logs/pytest-shop-moderation.txt` | broad 113 shop/moderation files: 2260 passed, 5 pre-existing failed |
| `logs/pytest-focused-slices.txt` | focused slices + web/panel/prompts: 468 passed, 1 pre-existing failed |
| `logs/preexisting-on-B.txt` | same 5 broad failures reproduced on `b4f3396a1` |
| `logs/preexisting-on-d9cb8af.txt` | prompt-surface failure reproduced on production `d9cb8af` |
| `logs/identity-runtime.txt` | candidate/tree/time/python runtime |

## Next stage

Apply the final owner-free R5 commit (not R4 `b495ff4f`/`9e5049123`, which has
NEEDS_FIXES), re-run affected tests, then freeze 2.58.346 with the release
note, registry pin and rendered/virtual acceptance.
