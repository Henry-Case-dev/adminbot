# Result — PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1

**Candidate:** `23bfdfccfc0fed478d4ca7fde7fb059ec2981d68`, tree
`9131e4e9184fcda99e9382b7261107f772d5395a` (base
`a763df868eec9debe2c34aefe7c921d3be7d0616`, previous visual candidate
`539dca5aba913ccdf72159dd764bb9cc96d2ea99`).
**Evidence branch/head tested:** `evidence/prompt-library-inheritance-checkup-visual-f1`
at `19b3e74cd0b0469b862f1256c08ece72e6cedba6`.

## Verdict

Fresh independent non-author visual re-verification is **complete with 0 failed
candidate checks**. **F-1 closed** (immediate own-version card/editor status,
inherit button, source/text/dirty/history correct without reload/reopen; global
scope no reset button; all 27 keys; inherit/restore/own-again). **F-2 closed**
(inline role=alert on active editor with history closed for 409 and 404 with
unsaved draft; actionable message; draft/server state preserved; no partial
write/extra dialog; dismiss/discard; accessible touch target desktop/mobile).

One **pre-existing base observation F-3** is recorded (history panel header
with long chat scope title squeezes title vertically and clips close button at
1440; base markup/CSS identical; not introduced by this candidate, non-blocking
for F-1/F-2). No final approval / DONE mark is given by this non-author
executor.

## Totals

- **1,639 checks total, 0 failed.**
- Playwright rendered live local UI: **1,216 checks** — 1440x900 328,
  1280x900 260, 390x844 350, 320x640 278; 0 failed.
- Independent MCP Browser Use `browser_exec` (own Chromium, not Playwright):
  desktop 1440x900 **38/38**, mobile 390x844 **37/37**, deterministic checkup
  viewer **15/15**.
- Real HTTP backend all supported chat prompt keys: **27 keys, 270/270**.
- Deterministic checkup contour (real product services, deterministic provider
  boundary): **33/33**.
- Deterministic checkup viewer render via Playwright: **18/18**.
- Static scope/byte check: **12/12**.
- **75 PNG screenshots** under `shots/` (Playwright four widths, Browser Use
  desktop/mobile/viewer, deterministic viewer three widths); compact JSON/TXT
  under `checks/`.

## Layer distinction

- **Rendered live local UI:** real candidate `web.app.create_app`, real HTTP
  APIs/config/prompt services/HTML/JS/CSS on isolated in-memory stand
  (`scripts/stand.py`); Playwright Chromium at 1440x900, 1280x900, 390x844,
  320x640; independent Browser Use own Chromium at 1440x900 and 390x844.
- **Deterministic checkup contour:** real saved prompt resolution,
  `CheckupService`, real capability schemas, real
  `ToolRouter.read_source_code` dispatch, real server diagnostic policy,
  deterministic provider boundary, verbatim model final text and addendum
  checks.
- **Real-model/live gap:** no provider config/credential or real
  Telegram/production access in this container; no real-model quality or
  production effect claimed. No production files, workflow state, product,
  tests, version or AGENTS files changed.
