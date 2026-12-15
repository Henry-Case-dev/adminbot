# PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL — independent visual re-verification

Non-author visual re-verification evidence for
`PROMPT-LIBRARY-INHERITANCE-CHECKUP-01` on exact product candidate
`539dca5aba913ccdf72159dd764bb9cc96d2ea99` (tree
`a148ea9178a7628e38828470be869734e809284d`, base
`a763df868eec9debe2c34aefe7c921d3be7d0616`).

Tested on evidence branch `evidence/prompt-library-inheritance-checkup-visual`
at `6674162e5fc7bd1e5481b32d6362b02725d99240`. Evidence-only: no product,
test, workflow, production, version or AGENTS files were edited by this
executor. No final approval is given.

## What was verified

1. **Rendered live local admin prompt library (real app stand).**
   `scripts/stand.py` serves the real candidate `web.app.create_app`,
   real `/api` routes, real `ConfigCache`/`chat_params`/prompt registry/journal
   services and real `web/index.html` + `web/app.js` + static assets. Only the
   external PostgreSQL boundary (in-memory `StandConn`), the product
   `MemoryPromptJournal` storage binding, isolated Telegram initData and a
   labelled Telegram chat-title shim are stand-side. Playwright Chromium ran
   full flows at **1440×900, 1280×900, 390×844, 320×640**; independent MCP
   Browser Use `browser_exec` (own Chromium, not Playwright) ran flows at
   **1440×900 and 390×844**.
   Covered: local-override status/button, inherited status, global scope with
   no inherit/reset control, exact owner/global prompt bytes unchanged,
   inheritance confirm/cancel with unsaved draft warning, canonical scoped
   `DELETE` + optimistic token, history preservation/events (own -> inherit ->
   restore), restore as chat override only (global untouched), save own version
   from existing editor, loading/disabled state, concurrent 409 without loss,
   404, chat switching/isolation, second supported prompt key, layout/overflow/
   clipped/obscured/focus/accessible labels/touch targets, console/page errors.
2. **All supported chat prompt keys over real HTTP.**
   `scripts/backend_keys_probe.py` exercised all **27** visible per-chat
   `prompts.*` keys (including select-valued `prompts.verbilizer_default_mode`)
   through real local→inherit(history)→restore→new-own-save endpoints: 270/270.
3. **Checkup contour (deterministic provider boundary, not a real model).**
   `scripts/checkup_contour.py` exercised saved chat/global prompt resolution,
   context construction, real capability schema subset, real
   `ToolRouter.read_source_code` dispatch with an external source-boundary
   stub, real diagnostic policy decisions, deterministic provider calls,
   verbatim model final text, addendum format alignment, no stale cache after
   inherit/global edit/restore, and no raw structured tool dump. 24/24.
4. **Deterministic checkup message viewer.**
   `scripts/render_checkup_viewer.py` and Browser Use rendered the exact
   deterministic final text in a labelled isolated viewer (1440×900, 390×844,
   320×640): no overflow/clipping, readable text, no raw tool markers.

## Outcome and findings

- **Total checks:** 1081; passed 1077; failed 4 = one finding **F-1** repeated
  at the four Playwright widths.
- **F-1 (confirmed, high/blocker for visual acceptance of this requirement):**
  saving a new own version from the existing editor on an inherited chat saves
  on the server (`effective_origin=chat_override`) but the version card stays
  stale («Наследуется глобальная версия», no «Наследовать глобальную версию»)
  until reload/reopen. Details and screenshots in `findings.md`.
- **F-2 (minor observation):** 409 conflict message appears only inside the
  history panel result; no toast/inline alert when panel is closed; state and
  draft are preserved and no partial write occurs.
- **No findings** for exact copy, overflow/obscuring/clipping, normal-path
  console/page errors, focus/accessible labels/touch targets, all-key backend
  parity, history/restore/global preservation, deterministic contour/tool
  permissions/no hardcoded postprocessing, static prompt bytes.
- **Gaps:** real owner prompt revision bytes in production storage were not
  accessible/allowed here (byte-preservation verified with candidate's actual
  `CHECKUP_SYSTEM_PROMPT`, len 3462, full sha256 `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`); no real
  model/provider configured in container; no real Telegram/production calls.
  See `findings.md` for full gaps/non-claims.

## Evidence map

- `identity.json` — exact candidate/base/evidence branch/tree and environment.
- `findings.md` — F-1/F-2, confirmed passing areas, gaps/non-claims.
- `result.md` — concise verdict/totals and honest layer distinction.
- `checks/playwright-visible.json` + `checks/playwright-run.txt` — 685
  Playwright checks at four widths (4 failed = F-1).
- `checks/browser-use-desktop.json`, `checks/browser-use-mobile.json`,
  `checks/browser-use-checkup-viewer.json` — independent Browser Use results
  (35/35, 33/33, 8/8).
- `checks/backend-all-keys.json` + `.txt` — 27 keys / 270 checks.
- `checks/checkup-contour.json` + `.txt` — deterministic contour 24/24.
- `checks/checkup-viewer-render.json` — viewer render 18/18.
- `checks/static-scope-check.json` — diff/byte/no-hardcode static checks 8/8.
- `checks/summary.json`, `checks/SUMMARY.txt`, `checks/commands.txt`.
- `shots/` — 47 PNG screenshots (Playwright four widths, Browser Use desktop/
  mobile, deterministic viewer at three widths).
- `raw/checkup_message_viewer.html` — labelled deterministic viewer source.
- `scripts/` — non-product evidence stand/probe/render scripts for
  reproducibility; no runtime/product code.

## Reproduce

See `checks/commands.txt`. All product code and tests in the worktree remain
unchanged relative to candidate `539dca5a` plus the existing evidence commit;
the stand/probes live only under this evidence directory.
