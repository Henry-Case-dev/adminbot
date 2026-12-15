# PROMPT-LIBRARY-INHERITANCE-CHECKUP-01 — Builder handoff

Candidate: `539dca5aba913ccdf72159dd764bb9cc96d2ea99`
Base: `a763df868eec9debe2c34aefe7c921d3be7d0616`
Branch: `feat/prompt-inheritance-checkup-2026-12-15`

## Outcome

Prompt library per-chat inheritance is implemented on the existing library,
existing version journal and existing canonical endpoints:

- Chat with a local override shows «Действует собственная версия чата» and
  «Наследовать глобальную версию»; inheriting chat shows «Наследуется
  глобальная версия». Global scope never shows the inherit button.
- The button saves the current local version as/reuses an existing
  chat-scope revision, records `chat_inherit_reset` in the same journal, and
  removes the local override through `DELETE /api/config/chat/{key}`.
  The global value is not copied into chat config; the chat senses global
  changes afterwards through normal resolution (including cache invalidation).
- Local history is preserved. History labels distinguish «переход к
  наследованию», «восстановлена сохранённая версия» and save/apply events.
  Restoring a historical local version activates it as a chat override only
  and never writes global.
- The inherit action respects a dirty draft (explicit warning in the
  confirmation), uses the existing `updated_at` optimistic token, returns a
  conflict without a partial write, ignores a late response after switching
  chats, and refreshes editor text/source/status after success.
- Same mechanism applies to every supported chat prompt key (verified on all
  visible `prompts.*` per-chat registry entries, including select-valued keys).
- Checkup contour (`saved prompt → chat/global resolution → context → tool
  investigation → final message`) keeps existing diagnostic tools, depth,
  server permission/sensitive-data filtering and model-authored final text.
  Only the hidden diagnostic addendum was aligned: the forced technical-report
  format line was removed and final form/tone/length now defer to the active
  prompt; tool data is explicitly analysis material, not outgoing text. The
  default checkup prompt, previous prompt editions and migrations were not
  modified, and no linguistic postprocessing, anglicism dictionary, term
  substitution, artificial research limit or joke table was added.

## Actual checks (all on candidate 539dca5ab)

- `tests-focused-green.log`: **605 passed, 1 skipped** (2 warnings,
  63.01s). Includes new `tests/test_prompt_library_inheritance_01.py` (8
  behavioral tests), prompt versioning/history/ACL/audit/migration suites,
  checkup service/prompts/handlers/tool-loop suites, diagnostic policy and
  source-reader egress suites, plus the JS unit wrapper.
- `js-tests.log`: `PVR-S4-CARD-OK`, `PVR-UI-STATE-OK` (card/inherit,
  dirty/cancel/confirm, token/CAS, 409, stale-chat race, status strings).
- `rendered/render-ui.log` + `rendered/render-ui.json`: rendered Playwright
  check of the real `web/index.html` + `web/app.js` with local stub API,
  desktop 1440×900 and mobile 390×844: **59 checks, 0 failures**
  (`UI-PROMPT-INHERITANCE-OK`). Covers local status/button, unsaved-draft
  warning, canonical DELETE scoped to chat with token, inherited
  status/text/button removal, reopen via route, history preservation and
  restore, global scope without inherit button, no horizontal overflow and
  no console/page errors. Mobile inherit button touch height ≥43.5px passed.
- `rendered/pvr-e2e.log` + `rendered/pvr-e2e.json`: existing version-card
  rendered matrix across 7 widths: **1220 checks, 0 failures** (`PVR-S4-OK`).
- `rendered/*.png`: desktop/mobile screenshots of local override, inherited
  state, history panel and restored local version.
- `checkup-contour.md`: code contour and claims covered by programmatic
  tests.

## Scope / visual quality

Affected user-facing surfaces: prompt library prompt editor card in chat
scope and its history panel (desktop and mobile). `unslop-ui` and
`visual-quality` were loaded; no decorative chrome, redesign, extra badges or
background changes were added. Exact owner status/button copy is used.
Existing glass tokens/layout are preserved; the extra footer button uses the
existing `btn-ghost` control, wraps on mobile and follows the existing 44px
mobile touch target rule. Checked rendered desktop/mobile screenshots:
clean, no overlap or horizontal scroll.

## Gaps

- No product LLM provider credential/config is present in this container or
  worktree (`relevant_env_present_boolean: {}`; `.env` absent), so a live
  real-model checkup run was not possible here. Programmatic checkup tests
  assert the real saved-prompt resolution, tool schemas/router execution and
  verbatim model-authored final text with a deterministic provider boundary
  (`checkup-contour.md`). A live model quality check remains for an
  environment with configured provider credentials; subjective style quality
  stays with the owner during normal use per directive.
- Unrelated baseline failures confirmed on unchanged base
  `a763df868eec9debe2c34aefe7c921d3be7d0616` are recorded in
  `baseline-unrelated-failures.log`; they are not in changed paths and were
  not expanded into this scope.
- No production deployment, fresh workflow task registration or DONE mark
  was made (out of this Builder assignment). No live Telegram or paid effect
  was attempted.

## Merge notes

- Shared-lane files touched are localized: `web/app.js`/`web/index.html`
  (only the prompt-version-card component and its existing `@refresh`
  handlers), plus prompt library/policy/routes and the checkup addendum.
  Shop/card unrelated code was not refactored.
- `tests/ui_prompt_version_card_e2e.py` now includes the existing
  `/api/config.modules` registry DTO in its stub payload (the current app
  requires it to build module prompt cards); this is a test-only fix that
  also unblocked the existing 1220-check suite at this base.
- Integrate with other active lanes by re-running the two JS tests,
  `tests/test_prompt_library_inheritance_01.py`, the affected checkup
  prompt/service tests and the two rendered scripts after any merge touches
  the shared files. `candidate.diff` is the base..candidate source/test diff.
