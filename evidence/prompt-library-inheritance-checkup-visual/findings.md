# Findings — PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL

Independent non-author re-verification on candidate `539dca5aba913ccdf72159dd764bb9cc96d2ea99`
(base `a763df868eec9debe2c34aefe7c921d3be7d0616`, tested evidence branch head
`6674162e5fc7bd1e5481b32d6362b02725d99240`). No product/test/AGENTS/workflow/
production files were changed by this executor. No final approval is given.

## F-1 — Stale version-card state after creating own version from the existing editor (confirmed, high/blocker for visual acceptance of this requirement)

**Area:** `state` / UI copy (`web/index.html` / `web/app.js` prompt-version-card host integration).

**Requirement affected:** owner directive §2: «Пользователь должен иметь
возможность снова создать собственную версию чата через существующий
редактор»; status/source must reflect the actual saved state.

**Reproduction (rendered live local UI, all four Playwright widths; same UI
code exercised independently in the stand):**

1. Start from an inherited chat (`Чат C`, status «Наследуется глобальная
   версия», no inherit button, editor text = global prompt).
2. Edit the prompt textarea to a new own version and click «Сохранить».
3. Server really saves the chat override: HTTP 200 `POST /api/config`, and
   independent `GET /api/prompts/prompts.checkup_system_prompt/versions` returns
   `effective_origin=chat_override`, `effective_status=matched`, and the new
   value in `GET /api/config` chat scope.
4. **Observed UI:** the textarea keeps the new saved text and the dirty
   indicator clears, but the version card still says «Наследуется глобальная
   версия» and the «Наследовать глобальную версию» button is absent. The
   status lies until the editor is reopened/reloaded.
5. After page reload/reopening the editor, the card correctly shows «Действует
   собственная версия чата» and the inherit button.

**Evidence:**
- `checks/playwright-visible.json`: four failed checks
  `1440x900/1280x900/390x844/320x640: immediate UI state after own-version save`
  with details `{'state': 'Наследуется глобальная версия', 'inherit': False,
  'textMatches': True}`; the tasks after reload pass.
- `checks/playwright-run.log`.
- `shots/pw_1440x900_own_save.png`, `shots/pw_1280x900_own_save.png`,
  `shots/pw_390x844_own_save.png`, `shots/pw_320x640_own_save.png`.

**Why it happens (code inspection, not changed):** `saveConfigItem` /
`persistItems` reloads `/api/config`, but the prompt library host does not
increment `promptVersionReload` on save; `prompt-version-card` re-reads
`/api/prompts/{key}/versions` only on `promptKey`, `chatIdNum` or `reloadToken`
changes (`web/app.js` `watch` in `prompt-version-card`, `saveConfigItem`).
Other actions (`inherit`, history `activate`) emit `refresh` →
`afterPromptVersionChange`, which increments `promptVersionReload`.

**Impact:** false status on the affected prompt card; the user cannot see that
the chat now has its own version and cannot immediately switch back to global
inheritance from that card without reloading/reopening the editor.

## F-2 — Minor UX observation: 409 conflict message is only visible after opening «История» (confirmed behavior)

**Area:** `state` / error feedback.

With the history panel closed, a concurrent-edit 409 triggered from the inherit
button preserves the server override, the unsaved draft and the current local
status, and produces no false success. However, no toast or inline alert is
shown on the editor surface; the explanatory text («Конфликт: настройки
изменены в другом окне… Переопределение чата не изменилось.») appears in the
sticky `[data-prompt-history-result]` only after opening the history panel.
The 404 path visibly updates the card to inherited state; its explanatory text
is likewise in the history result. This is recorded as an observation, not a
blocker for state integrity (state is preserved, no partial write).
Evidence: `checks/playwright-visible.json` 409/404 checks at 1440x900 and
390x844; `shots/pw_1440x900_409_conflict.png`,
`shots/pw_390x844_409_conflict.png`.

## Confirmed passing areas (no findings)

- **Exact copy/state:** local override «Действует собственная версия чата» +
  «Наследовать глобальную версию»; inherited «Наследуется глобальная версия»;
  global scope «Действует глобальная версия» with **no** inherit/reset button
  (`[data-pv-inherit-global]` count 0) at all widths.
- **Inheritance action:** one canonical `DELETE /api/config/chat/{key}` scoped
  to the selected chat with `expected_updated_at`; server removes the override,
  keeps global bytes/revision untouched, saves/reuses local history revision,
  records `chat_inherit_reset` with label «переход к наследованию» and reason
  «…собственная версия чата сохранена в истории»; UI updates text/status/
  source, replaces draft only after explicit confirmation.
- **History/restore:** local revision retained; events visible; restoring via
  history emits one `POST /api/prompts/{key}/activate` with the local revision
  and optimistic token, activates a chat override only, preserves global,
  records manual_rollback label «восстановлена сохранённая версия»; history
  survives reload/reopen.
- **Draft/loading/conflict/404/chat switching:** dirty warning and cancel keep
  draft/state; loading state disables inherit/save/discard and shows
  «Наследование…» until real response; 409/404 do not lose state or write
  partial changes; chat A/B independence verified; switching UI works.
- **Owner prompt bytes:** the checkup editor displays the seeded global prompt
  length/hash unchanged (len 3462, full sha256 `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`); local
  history detail displays exact local bytes; global scope displays exact global
  bytes. Factory/previous prompt editions unchanged vs base.
- **Multiple supported keys:** real HTTP flow (local → inherit → history →
  restore → create own again) passed for all 27 visible per-chat prompt keys
  (`checks/backend-all-keys.json`, 270/270), including the select-valued
  `prompts.verbilizer_default_mode`; UI second key
  `prompts.summary_narrator_system_prompt` passed at 1440 and 390.
- **Layout/accessibility:** no horizontal overflow, no clipped/obscured key
  controls, keyboard focus ring visible, accessible labels present, mobile
  touch targets 44px at 390 and 320 widths, no console/page errors on normal
  path; no private/technical IDs exposed in ordinary card copy.
- **Checkup contour (deterministic provider boundary):** saved prompt bytes
  reach system context with chat precedence and telemetry layer/hash; inherit
  switches immediately to global; global edit reaches inheriting chat without
  stale cache; restore returns local override without global mutation; real
  schemas + real `ToolRouter.read_source_code` dispatch works; structured tool
  marker reaches model messages but not final text; final text is exact model
  text (no postprocessor/term dictionary/joke hardcode); addendum defers form
  to active prompt and no longer forces report/table ban; server diagnostic
  policy allows owner source tool and denies prompt content to member.
- **Static scope:** candidate diff changes only expected product/test paths;
  no prompt default/previous edition change; no added anglicism/jargon
  dictionary/postprocessor/hardcode.

## Gaps / non-claims

1. **Real owner prompt revision bytes are not available in this container.**
   The owner directive says an owner-prepared revision of
   `prompts.checkup_system_prompt` exists in production storage, but no
   production DB/secret access was allowed/used here. Byte-preservation in
   the rendered editor was checked by seeding the isolated stand with the
   candidate's actual `CHECKUP_SYSTEM_PROMPT` bytes (len 3462, full sha256
   `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`, saved as
   `global_prompt_sha256` in `checks/playwright-visible.json`) and an exact local fixture. A final
   check against the literal production owner revision remains for the
   environment that holds it.
2. **No real configured product model/provider was available here.** The
   checkup investigation/answer contour is a deterministic provider-boundary
   probe on real product services; it is not a live real-model/Telegram run.
   Subjective speech/style quality is not claimed.
3. **No production / real Telegram / paid effect** was touched; all captures
   are isolated local stand or evidence viewer.
4. **Cold direct deep-link note:** reloading the browser directly on
   `#/ai/prompts/checkup/...` in the local stand lands on the prompt library
   hub because the module registry is loaded asynchronously; reopening via the
   in-app library/editor route then shows persisted state. This route parser
   behavior is outside the candidate diff and was not asserted as a candidate
   regression; persistence itself was verified.
