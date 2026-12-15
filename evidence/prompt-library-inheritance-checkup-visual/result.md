# Result — PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL

**Candidate:** `539dca5aba913ccdf72159dd764bb9cc96d2ea99`, tree
`a148ea9178a7628e38828470be869734e809284d` (base
`a763df868eec9debe2c34aefe7c921d3be7d0616`).
**Evidence branch/head tested:** `evidence/prompt-library-inheritance-checkup-visual`
at `6674162e5fc7bd1e5481b32d6362b02725d99240`.

## Verdict

Independent visual re-verification is **complete with one confirmed finding**
(F-1, reproduced at all four Playwright widths): the prompt version card does
not refresh its status/inherit button after saving a new own chat version from
the existing editor, leaving the server state (`chat_override`) and UI copy
(«Наследуется глобальная версия», no inherit button) contradictory until
reload/reopen. All other checked states, copy, history/restore, canonical
requests, conflict/404/loading handling, chat independence, layout/focus/touch
targets, all 27 backend prompt keys, and the deterministic checkup contour
passed.

**No final approval / DONE mark is given by this non-author executor.** The
candidate should receive owner/Builder review/fix for F-1 before visual
acceptance; F-2 is recorded as a minor UX observation. The real-model live
checkup gap remains explicit (no provider config in this container).

## Totals

- 1,081 checks total, 1,077 passed, 4 failed = F-1 repeated at 1440x900,
  1280x900, 390x844, 320x640.
- 47 PNG screenshots; compact JSON/log evidence under `checks/`; deterministic
  viewer HTML under `raw/`.
- Playwright live local UI: 685 checks (681 pass, 4 x F-1).
- Independent MCP Browser Use: 35/35 desktop + 33/33 mobile + 8/8 viewer.
- Real HTTP backend all supported chat prompt keys: 27 keys, 270/270.
- Deterministic checkup contour on real product code: 24/24.
- Deterministic checkup viewer render: 18/18.
- Static byte/scope check: 8/8.

## Layer distinction

- **Rendered live local UI:** real candidate `web.app.create_app`, real HTTP
  APIs/config/prompt services/HTML/JS/CSS on isolated in-memory stand
  (`scripts/stand.py`); Playwright Chromium at 1440x900, 1280x900, 390x844,
  320x640; independent Browser Use own Chromium at 1440x900 and 390x844.
- **Deterministic checkup contour:** real saved prompt resolution,
  `CheckupService`, real capability schemas, real `ToolRouter.read_source_code`
  dispatch, real server diagnostic policy, deterministic provider boundary
  (no real model claim), real final-text pass-through and addendum checks.
- **Real-model/live gap:** no provider config/credential or real Telegram/
  production access in this container; no real-model quality or production
  effect claimed. No production files or workflow state changed.
