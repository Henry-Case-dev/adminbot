# PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1 — independent visual re-verification

Non-author visual re-verification evidence for
`PROMPT-LIBRARY-INHERITANCE-CHECKUP-01` on exact product candidate
`23bfdfccfc0fed478d4ca7fde7fb059ec2981d68` (tree
`9131e4e9184fcda99e9382b7261107f772d5395a`, base
`a763df868eec9debe2c34aefe7c921d3be7d0616`; previous visual candidate
`539dca5aba913ccdf72159dd764bb9cc96d2ea99`).

Tested on evidence branch `evidence/prompt-library-inheritance-checkup-visual-f1`
at `19b3e74cd0b0469b862f1256c08ece72e6cedba6`. The evidence commit containing
this directory is evidence-only; product/test/workflow/production/version/AGENTS
files were not edited by this executor. No final approval is given.

## What was freshly verified

1. **F-1 closure — rendered real local admin prompt library.**
   `scripts/stand.py` serves the real candidate `web.app.create_app`, real
   `/api` routes, real `ConfigCache`/`chat_params`/prompt registry/journal
   services and real `web/index.html` + `web/app.js` + static assets. Only the
   external PostgreSQL boundary (in-memory `StandConn`), product
   `MemoryPromptJournal` storage binding, isolated Telegram initData and a
   labelled Telegram chat-title shim are stand-side. Playwright Chromium ran
   full flows at **1440×900, 1280×900, 390×844, 320×640**; independent MCP
   Browser Use `browser_exec` (own Chromium, not Playwright) ran flows at
   **1440×900 and 390×844**.
   Covered: inherited chat C → edit/save own version via existing editor →
   immediate (no reload/reopen) status «Действует собственная версия чата»,
   inherit button visible/enabled, exact text, dirty cleared, source/scope
   correct, history active label/detail exact, server oracle chat override/new
   revision; inherit global immediately (one canonical scoped `DELETE` with
   token, global untouched, local historical revision + inherit event kept);
   restore prior local version from history as chat override only; own version
   again; global scope with no reset/inherit button and exact global bytes;
   loading/404/409/chat switching/unsaved-draft guard; copy/readability/
   accessibility/focus/touch targets/overflow/clipped/normal console+page
   errors; exact owner prompt bytes len 3462 sha256
   `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`.
2. **F-2 closure — 409/404 inline error on active editor.**
   Forced concurrent 409 with unsaved draft and history closed shows visible
   inline `role="alert"` `aria-live="assertive"` with actionable message;
   draft/local state preserved, server override unchanged, no partial write,
   no extra replace dialog; dismiss/discard; mobile touch target. 404 with
   unsaved draft ends in true inherited state with inline alert, draft
   preserved, no extra server events. Checked desktop/mobile in Playwright and
   independent Browser Use. Screenshots: `shots/bu_f2_*`, `shots/pw_*409*`,
   `shots/pw_*404*`.
3. **All supported chat prompt keys over real HTTP.**
   `scripts/backend_keys_probe.py` exercised all **27** visible per-chat
   `prompts.*` keys (including select-valued `prompts.verbilizer_default_mode`)
   through real local→inherit(history)→restore→new-own-save endpoints: 270/270.
4. **Checkup contour (deterministic provider boundary, not a real model).**
   `scripts/checkup_contour.py` exercised saved chat/global prompt resolution,
   context construction, real capability schema subset, real
   `ToolRouter.read_source_code` dispatch with an external source-boundary
   stub, real diagnostic policy decisions (owner/member/prompt hard-deny/matrix
   override), multi-round investigation depth, verbatim model final text,
   addendum format alignment and no forced report/table coercion, no stale
   cache after inherit/global edit/restore, and no raw structured tool dump:
   33/33.
5. **Deterministic checkup message viewer.**
   `scripts/render_checkup_viewer.py` and independent Browser Use rendered the
   exact deterministic final text in a labelled isolated viewer
   (1440×900, 390×844, 320×640): 18/18 Playwright + 15/15 Browser Use; no
   overflow/clipping, readable text, no raw tool markers.
6. **Static scope/bytes.** Candidate product/test diff expected files only;
   worktree product files identical to candidate; owner/factory prompt and
   previous editions byte-identical to base; no dictionary/postprocessor/joke
   hardcode in product diff; no product/test/workflow files touched: 12/12.

## Outcome and residual finding

- **Total checks:** 1,639; **passed 1,639; failed 0** (Playwright 1,216;
  Browser Use desktop 38, mobile 37, viewer 15; backend keys 270 across 27
  keys; deterministic contour 33; viewer render 18; static 12). **75 PNGs**.
- **F-1: CLOSED** on exact candidate 23bfdfcc (all four Playwright widths + two
  independent Browser Use viewports). **F-2: CLOSED** desktop/mobile.
- **F-3 (residual, pre-existing base UI debt, non-blocking):** history panel
  header with long chat scope title squeezes title vertically and clips
  «Закрыть» beyond right edge at 1440 (`shots/bu_f1_desktop_restored.png`,
  measured in `checks/browser-use-desktop.json` observations). Base
  markup/CSS is identical to `a763df86`; candidate adds only F-2 inline alert
  and touch-target rule here. Recorded for follow-up, not a candidate
  regression.
- **No candidate findings** for exact copy, F-1/F-2, overflow/focus/touch/
  accessibility on normal paths, history/restore/global preservation,
  deterministic contour/tool schemas/permissions/depth/no hardcoded
  postprocessing, or static prompt bytes.
- **Harness corrections (non-product):** partial scripts left by interrupted
  child had incorrect oracle strings/substring comparisons and one incorrect
  owner-only assumption for `deep_diagnostics`; corrected to exact actual
  product DOM/server semantics (see `findings.md`) with no product/test edits.
- **Gaps:** real owner production revision bytes not accessible here (seeded
  candidate bytes len 3462 full sha256 checked); no real model/provider in
  container -> deterministic provider boundary only, no real-model style
  claim; no real Telegram/production/paid effects; old direct cold deep-link
  route note predates candidate. See `findings.md` for details.

## Evidence map

- `identity.json` — exact candidate/base/evidence branch/tree and environment.
- `findings.md` — F-1/F-2 closure, F-3 pre-existing observation, confirmed
  passing areas, gaps/non-claims, harness corrections.
- `result.md` — concise verdict/totals and layer distinction.
- `checks/playwright-visible.json` + `checks/playwright-run.txt` — 1,216
  Playwright checks at four widths (0 failed).
- `checks/browser-use-desktop.json`, `checks/browser-use-mobile.json`,
  `checks/browser-use-checkup-viewer.json` — independent Browser Use results
  (38/38, 37/37, 15/15) including F-1/F-2 closure and panel observation.
- `checks/backend-all-keys.json` + `.txt` — 27 keys / 270 checks.
- `checks/checkup-contour.json` + `.txt` — deterministic contour 33/33.
- `checks/checkup-viewer-render.json` + `.txt` — viewer render 18/18.
- `checks/static-scope-check.json` + `.txt` — diff/byte/no-hardcode static
  checks 12/12.
- `checks/summary.json`, `checks/SUMMARY.txt`, `checks/commands.txt`.
- `shots/` — 75 PNG screenshots (Playwright four widths, Browser Use desktop/
  mobile/viewer, deterministic viewer three widths).
- `raw/checkup_message_viewer.html`, `raw/stand-meta.json`, `raw/stand.log` —
  labelled viewer source and stand identity/log (no DB retained).
- `scripts/` — non-product evidence stand/probe/render/browser-use scripts for
  reproducibility; no runtime/product code.

## Reproduce

See `checks/commands.txt`. All product code and tests in the worktree remain
unchanged relative to candidate `23bfdfcc` plus existing evidence commit
`19b3e74c`; stand/probes live only under this evidence directory. Disposable
stand DB/temp files and Browser Use tabs were cleaned; only labelled evidence
and scripts are retained.
