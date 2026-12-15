# Findings — PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1

Non-author visual re-verification on exact product candidate
`23bfdfccfc0fed478d4ca7fde7fb059ec2981d68` (tree
`9131e4e9184fcda99e9382b7261107f772d5395a`, base
`a763df868eec9debe2c34aefe7c921d3be7d0616`), tested on evidence branch
`evidence/prompt-library-inheritance-checkup-visual-f1` at
`19b3e74cd0b0469b862f1256c08ece72e6cedba6`. Evidence-only; no
product/test/workflow/production/version/AGENTS files edited. No final approval.

## Previous findings — closure status

### F-1 — CLOSED (stale version card after saving own version from editor)

Observed fixed on exact responsive widths/resolutions:

- Playwright Chromium at 1440x900, 1280x900, 390x844, 320x640: all immediate
  post-save checks pass (`checks/playwright-visible.json`, 1216/1216):
  after editing an inherited chat C and clicking «Сохранить» through the
  existing editor, with no reload/reopen, the card immediately shows
  «Действует собственная версия чата», the «Наследовать глобальную версию»
  button is visible/enabled, editor text equals the saved own bytes, dirty
  indicator is cleared, source metadata says
  «Локальное переопределение для этой области (настройки чата/PERMsoc)»,
  scope stays on chat C, and server oracle confirms `effective_origin=chat_override`,
  `effective_status=matched`, a new local revision and exact value.
- Immediately opened history shows active label «локальная версия чата», lists
  the new own revision, and its detail displays exact saved bytes.
- Immediate inherit from the refreshed card sends one canonical scoped
  `DELETE` with optimistic token, removes override, leaves global bytes and
  revision untouched, keeps local revision in history, records
  `chat_inherit_reset` with label «переход к наследованию»; restoring the local
  revision from history activates chat override only and preserves global;
  repeating inherit + create own version again also updates immediately.
- Global scope shows «Действует глобальная версия», exact global bytes
  (len 3462, sha256
  `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`) and no
  inherit/reset button or «Наследовать глобальную версию» text.
- Independent MCP Browser Use `browser_exec` (own Chromium, not Playwright)
  reproduced the whole F-1 closure at 1440x900 (38/38) and 390x844 (37/37),
  including native text input/click, immediate status/button/source/text/dirty,
  history detail, inherit, restore, own again, global scope, and API/server
  oracles. Evidence: `checks/browser-use-desktop.json`,
  `checks/browser-use-mobile.json`, and `shots/bu_f1_*`.

### F-2 — CLOSED (409 feedback only in history panel)

Observed fixed on desktop 1440x900 and mobile 390x844 in both Playwright and
independent Browser Use:

- Forced concurrent 409 with an unsaved draft and history closed shows an
  inline `role="alert"` `aria-live="assertive"` block on the active editor
  card, visible/inside viewport/not clipped, with actionable message:
  «Конфликт: переопределение чата изменено в другом окне. Данные обновлены;
  проверьте черновик и повторите — переопределение чата не изменилось.»
- Draft and local state are preserved; the effective server detail refreshes to
  the external edit (`LOCAL_A_2`) without placing draft text in server state;
  server override remains `chat_override` with the same hash and no new events;
  no partial write; only the inherit confirm appears (no extra replace dialog).
- Dismiss button has accessible name/title «Скрыть сообщение», >=43px touch
  target on mobile; dismiss hides alert while keeping draft/state; discard
  restores server text and clears dirty.
- 404 with unsaved draft and history closed ends in true inherited state,
  preserves draft, shows inline alert «Переопределение уже отсутствует — чат
  наследует глобальную версию.», writes no extra server events, is dismissible;
  loading state shows no false error/success alert and keeps current status until
  response. Evidence: `checks/playwright-visible.json` 409/404/loading checks,
  `checks/browser-use-desktop.json`, `checks/browser-use-mobile.json`, and
  `shots/bu_f2_*`, `shots/pw_*409*`, `shots/pw_*404*`.

## Residual observation (pre-existing base UI debt, not introduced by candidate)

### F-3 — History panel header overflows with a long chat scope title (pre-existing, non-blocking)

Observed during independent Browser Use flow on chat C
(«Тестовая (локальный стенд, чат без переопределения)»):

- At 1440x900 the 520px history panel header contains a 457px scope badge,
  squeezing `.pv-panel__title` to width 0 / height 453.8px (title renders
  vertically), and the «Закрыть» button extends to x=1483.25 beyond the
  1440px viewport (only ~41px visible). Measured values are recorded in
  `checks/browser-use-desktop.json` (`observations.history_panel_header_chat_c`)
  and shown in `shots/bu_f1_desktop_restored.png`.
- At 390x844 the scope badge width remains 457px while panel width is 390px
  (measured in `checks/browser-use-mobile.json`); detail-mode mobile header
  itself is clean (`shots/bu_f1_mobile_own_save_history.png`).
- **Base status:** the relevant markup/CSS (`pv-panel__head`,
  `pv-panel__scope`, badge) is byte-identical to base
  `a763df868eec9debe2c34aefe7c921d3be7d0616`; candidate `23bfdfcc` only adds
  the F-2 inline alert and touch-target rule in this area. This is recorded as
  existing base UI debt on the affected surface, not a regression of the
  candidate and not a blocker for F-1/F-2 closure. A future UI task can make the
  long scope label truncate/wrap without pushing the close button off-screen.

## Confirmed passing areas (no candidate findings)

- Exact UI copy: «Действует собственная версия чата», «Наследуется глобальная
  версия», «Наследовать глобальную версию», global «Действует глобальная
  версия»; no reset/inherit control in global scope; human title/scope labels;
  textarea accessible label «Текст промпта».
- History/restore events and labels; owner/global prompt bytes and previous
  prompt editions unchanged vs base; all 27 visible per-chat `prompts.*` keys
  pass real HTTP local→inherit→history→restore→own-again flow (270/270),
  including select-valued `prompts.verbilizer_default_mode`.
- Loading, 404, 409, dirty draft/inherit confirmation, cancel, chat switching
  and A/B isolation, reopen/reload persistence, keyboard focus ring, touch
  targets, no horizontal overflow on normal paths, accessible inline alert,
  normal-path console/page errors clean (Playwright comprehensive; Browser Use
  independent confirms).
- Deterministic checkup contour on real product code (33/33): saved chat/global
  resolution, immediate inherit/global edit/restore without stale cache,
  owner bytes at top of system context, addendum defers final form to active
  prompt and treats tool data as material (no forced report format/table ban),
  real capability schemas (including read_source_code path/symbol/line/cursor/
  follow/additionalProperties), real `ToolRouter.read_source_code` dispatch,
  multi-round investigation depth preserved, structured tool data reaches model
  messages only and not final text, final answer is exact model text with no
  postprocessor/term dictionary/joke hardcode, server diagnostic policy
  evaluates owner/member and explicit chat-matrix deny decisions.
- Static scope/bytes (12/12): candidate product/test diff expected files only;
  worktree product files identical to candidate; no product prompt constant
  changes; no forbidden dictionary/postprocessor additions.

## Gaps / non-claims

1. **Real owner production prompt revision bytes not accessible here.** The
   owner directive states an owner-prepared revision of
   `prompts.checkup_system_prompt` exists in production storage; no production
   DB/secret access was used. Byte preservation was checked against seeded
   candidate/owner bytes (len 3462, full sha256
   `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`) and exact
   local fixtures. Literal production revision comparison remains for the
   environment that holds it.
2. **No real configured product model/provider in container.** Checkup
   investigation/final-message contour is a deterministic provider-boundary
   probe on real product services, not a live real-model/Telegram run; no
   subjective style/speech quality claim.
3. **No production / real Telegram / paid effect touched.** All captures are
   isolated local stand or evidence viewer.
4. **Cold direct deep-link note:** as in previous evidence, direct cold reload
   on `#/ai/prompts/...` in local stand routes to the prompt hub until module
   registry loads; in-app navigation/reopen is exercised. This route-parser
   behavior predates/candidate diff does not touch it; persistence was verified.
5. **Possible user-visible old base layout issue F-3** above is not fixed by
   this non-author executor (no product edits allowed); it is registered here
   for follow-up.

## Evidence harness corrections (non-product, transparent)

The interrupted previous child left partial `scripts/` copied from the prior
visual run. On fresh execution, 24 Playwright assertions initially failed
because the partial script had invented/incorrect oracle strings
(`Источник: настройки чата` expected in visible meta while product renders
configSourceTitle «Локальное переопределение для этой области…»,
`собственная версия чата` expected in history active label while actual
existing label is «локальная версия чата», and substring comparison against
JSON-escaped POST body). Those assertions were corrected to exact actual
product DOM/API semantics (including full POST payload JSON equality and
server oracle validation), not weakened; all 1216 Playwright checks then
passed. Likewise, one contour assertion assumed `deep_diagnostics` is
owner-only, but authoritative product policy/tests define it as
`CHAT_SCOPED` with server matrix default (`allowed_public_class_default` for
member); it was corrected to verify the real server decision plus an explicit
chat matrix override denying member, alongside the existing prompt-content
member hard-deny. No product contract or test file was changed.
