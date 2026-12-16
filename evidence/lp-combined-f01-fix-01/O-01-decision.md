# O-01 (LOW) — 320px active module tab partially offscreen

Status: **documented pre-existing residual; no product/CSS change in
LP-COMBINED-F01-FIX-01.**

Finding `evidence/lp-combined-visual-accept-01/FINDINGS.md` (O-01, commit
`c2dfdef83e80933366c02995783a05d4ce999f77`) records that at `320x640` on
`#/modules/sleep/history` the active `История` tab button (`left=274`,
`right=362`) extends past the viewport inside the horizontally scrollable
`.workspace-tabs--scroll` strip (`scrollWidth=337`, `clientWidth=270`,
`scrollLeft=0`), while the page itself has no horizontal overflow
(`docOverflow=0`) and the strip is scrollable. It is a shared
`workspace-tabs` affordance, not specific to the combined merge or to F-01.
Browser Use rendered this page at all four widths without page errors.

Decision: leave unchanged in this focused F-01 fix. A fix would alter the
shared workspace-tab strip behaviour (auto-scroll active tab on route/tab
change or wrapping/layout policy) across all module widths, requiring a broad
rendered re-check for unrelated surfaces. The strip is already horizontally
scrollable and the tab remains reachable by touch/wheel, so this LOW
observation is a pre-existing residual rather than a regression of the F-01
save/idempotency fix. No files under `web/static/app.css` or workspace-tab
markup/template were modified in this task.

No new CSS/DOM evidence was collected for O-01; rely on the finding's
candidate-bound measurements above.
