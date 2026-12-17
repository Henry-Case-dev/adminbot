# PROMPT-LIBRARY-INHERITANCE-CHECKUP-01 — Builder handoff

Candidate: `23bfdfccfc0fed478d4ca7fde7fb059ec2981d68` (follow-up F-1/F-2)
Initial candidate: `539dca5aba913ccdf72159dd764bb9cc96d2ea99` (evidence `6674162e5`)
Base: `a763df868eec9debe2c34aefe7c921d3be7d0616`
Branch: `feat/prompt-inheritance-checkup-2026-12-15`

## Follow-up fixes (non-author visual recheck F-1 / F-2)

- **F-1 (blocking) — stale version card after saving own version.** Root
  cause: `persistItems`/`saveConfigItem` reloaded `/api/config`, but no path
  bumped the existing `promptVersionReload` token, and `prompt-version-card`
  only re-reads `/api/prompts/{key}/versions` on `promptKey`, `chatIdNum` or
  `reloadToken` change. Fixed centrally in `persistItems` after successful
  saves containing a prompt key (covers library editor, module cards and
  creating own version from inherited chat), plus legacy `saveConfigItem`,
  generic `resetChatOverride`, and speech save/factory-reset/chat-reset
  paths that update `character.core`/speech prompts. After own-version save,
  status, source label, displayed text, dirty indicator, history reload and
  inherit button update immediately without page reload/reopen.
- **F-2 (non-blocking) — conflict error only in closed history panel.**
  Root cause: action feedback lived only in `hist.result`, rendered inside the
  teleported history panel. Added visible inline alert (`role="alert"`) in the
  active card/editor when the history panel is closed; for card variant it is
  placed next to the footer actions so it is in viewport on mobile. 409 text
  is explicit and actionable: «Конфликт: переопределение чата изменено в
  другом окне. Данные обновлены; проверьте черновик и повторите —
  переопределение чата не изменилось.».
- Conflict/404 refresh now uses `afterPromptVersionChange({preserveDraft:true})`:
  reloads server config/token and version history without a draft-replacing
  confirm dialog, restores the unsaved workspace prompt draft after reload,
  keeps `configSnapshot` server-based so dirty remains true, and guards
  against applying a stale draft after chat/scope switch (`scopeEpoch`).
  No partial write; server override preserved; dismiss/discard work.

## Initial outcome (preserved)

- Chat with local override shows «Действует собственная версия чата» and
  «Наследовать глобальную версию»; inheriting chat shows «Наследуется
  глобальная версия». Global scope never shows the inherit button.
- Inherit saves/reuses local chat revision through the existing journal,
  records `chat_inherit_reset`, removes the override through canonical
  `DELETE /api/config/chat/{key}` with optimistic token/ACL/409 handling,
  preserves local history, and switches to true global inheritance (later
  global edits reach inheriting chats; no text copying).
- Restoring a historical local version activates it as a chat override only;
  global bytes remain unchanged. History labels distinguish «переход к
  наследованию», «восстановлена сохранённая версия», saves/applies.
- Mechanism covers all supported chat prompt keys. Checkup contour retains
  saved prompt resolution → chat/global precedence → context → tool
  investigation → model-authored final answer; only the hidden addendum was
  aligned to defer final form to the active prompt. Owner prompt bytes,
  defaults and migrations unchanged; no linguistic postprocessor/anglicism
  dictionary/term substitution/joke table/artificial research limit added.

## Actual checks (all on candidate 23bfdfccf)

- `tests-focused-green.log`: **620 passed, 1 skipped** (2 warnings, 54.89s)
  including new `tests/test_prompt_library_inheritance_01.py`, prompt
  versioning/history/ACL/audit/migration suites, checkup service/prompts/
  handlers/tool-loop suites, diagnostic policy/source egress and JS unit
  wrapper.
- `js-tests.log`: `node --check web/app.js`, `compileall` OK; JS tests
  `PVR-S4-CARD-OK`, `PVR-UI-STATE-OK`, `SPEECH-CORE-SCOPE-CTX-OK`,
  `MEME-UI-FIELDS-OK`, `EVOL-W4-UI-OK`, `INITIATIVE-UI-OK`. New
  `promptReloadTest` covers token bump on successful prompt save only (not
  non-prompt/failed), preserveDraft reload without confirm and draft retention.
- `rendered/render-ui.log` + `rendered/render-ui.json`: rendered Playwright
  check of real `web/index.html` + `web/app.js` with local stub API, desktop
  1440×900 and mobile 390×844: **103 checks, 0 failures**
  (`UI-PROMPT-INHERITANCE-OK`). Includes F-1 own-version save immediate
  status/button/text/source/dirty update (no reload), F-2 409 with dirty
  draft/history closed inline alert visible in viewport, server state/draft
  preserved, no draft-replacing dialog, dismiss/discard; plus prior
  inherit/history/restore/global/overflow/console checks.
- `rendered/pvr-e2e.log` + `rendered/pvr-e2e.json`: existing version-card
  rendered matrix across 7 widths: **1220 checks, 0 failures** (`PVR-S4-OK`).
- `rendered/*.png`: 12 desktop/mobile screenshots including
  `inherit_conflict_*` and `inherit_own_save_*`.
- `checkup-contour.md`: code contour and programmatic coverage.

## Scope / visual quality

Affected surfaces: prompt library editor card, history panel, module prompt
bars, meme/speech prompt cards on desktop/mobile. `unslop-ui` and
`visual-quality` loaded; exact owner status/button copy used. Inline error is
a compact warning callout using existing palette/border, placed near actions
so visible on mobile without redesign; new dismiss button meets mobile 44px
touch target. Rendered screenshots checked: no overlap, clipping or
horizontal scroll; no console/page errors.

## Gaps

- No product LLM provider credential/config in this container/worktree
  (`relevant_env_present_boolean: {}`; `.env` absent), so live real-model
  checkup generation was not run; deterministic provider-boundary tests cover
  prompt resolution/tools/verbatim final text (`checkup-contour.md`). Real
  provider/style quality remains for configured environment/owner use.
- Baseline unrelated failures reproduced on unchanged base
  `a763df868eec9debe2c34aefe7c921d3be7d0616` are in
  `baseline-unrelated-failures.log`; additionally 4
  `tests/test_webapp_round1014_ui.py` failures (catalog size 762 vs 703 and
  ribbon markup) reproduce on base sibling and are untouched by this diff.
- No production deployment, live Telegram/paid effect, fresh workflow task
  registration or DONE mark; no self-approval.

## Merge notes

Shared-lane files are localized: `web/app.js`, `web/index.html`,
`web/static/app.css` around the prompt-version-card component/refresh
helpers; prompt policy/routes and checkup addendum as before. Shop/unrelated
code was not refactored. `tests/ui_prompt_version_card_e2e.py` stub includes
existing `/api/config.modules` DTO required by current app. Re-run JS tests,
`tests/test_prompt_library_inheritance_01.py`, affected checkup tests and both
rendered scripts after merge touches shared files. `candidate.diff` is
base..follow-up-candidate source/test diff.
