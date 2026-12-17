# Independent review — PROMPT-LIBRARY-INHERITANCE-CHECKUP-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84b70484ffetdBPbctopnn449` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-prompt-library` at evidence HEAD
> `e641648e296d1b95fcb4674edc4a1fb9423cac38`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact product candidate:** `23bfdfccfc0fed478d4ca7fde7fb059ec2981d68`
(tree `9131e4e9184fcda99e9382b7261107f772d5395a`, base
`a763df868eec9debe2c34aefe7c921d3be7d0616`)
**Reviewed evidence HEAD:** `e641648e296d1b95fcb4674edc4a1fb9423cac38`
(branch `evidence/prompt-library-inheritance-checkup-visual-f1`)
**Recommended `review_ref`:** `evidence/prompt-library-inheritance-checkup-visual-f1/REVIEW.md`

Owner directive file not accessible in review worktree/master path; assessed from
task brief, repo AGENTS and retained evidence (owner sha256 `b1b590f8…`).

## Independently verified

1. **Inheritance/version contract** (source + rendered/API evidence):
   - UI copy/status: chat override «Действует собственная версия чата» +
     «Наследовать глобальную версию»; inherited «Наследуется глобальная
     версия»; global «Действует глобальная версия», no inherit/reset button —
     `web/app.js:57712-57766`, `web/index.html:23815-23825`, rendered
     1216/1216.
   - Inherit uses canonical
     `DELETE /api/config/chat/{key}?expected_updated_at=…`, preserves/reuses
     local revision, records `chat_inherit_reset`, removes chat override; true
     inheritance follows later global edits; restore activates chat override
     only leaving global untouched — `web/app.js:58853-58932`,
     `web/api/routes.py:3413-3495`, `services/prompt_release_policy.py:3434-3537,
     3649-3805`; Python tests + independent 27-key HTTP 270/270.
   - History labels/reason: `manual_rollback` «восстановлена сохранённая
     версия», `chat_inherit_reset` «переход к наследованию», reason «Чат перешёл
     к наследованию…» — `prompt_release_policy.py:629-708`; verified in HTTP.
   - All 27 visible per-chat `prompts.*` keys exercised end-to-end (local→
     inherit→history→restore→own again), incl select-valued key: 270/270.
   - Draft guard, optimistic 409 conflict without partial write, 404
     true-inherited state, scope/chat-switch epoch guard, ACL/edit gate
     preserved — routes/service/template + rendered checks.
2. **F-1 root fix:** central `promptVersionReload` bump in `persistItems` after
   successful prompt saves, legacy `saveConfigItem`, `resetChatOverride`, meme
   save and speech save/reset paths (`web/app.js:42446-42459,42532-42565,
   23448-23469,49100-49132,49205-49222,49245-49259,50629-50651`), card reload on
   token watcher. Independent rendered checks 1440×900, 1280×900, 390×844,
   320×640 + Browser Use desktop/mobile confirm immediate card/editor source/
   status/text/dirty/history update without reload, own-save→inherit→restore→
   own-again, global scope no reset.
3. **F-2 fix:** inline `role="alert"` `aria-live="assertive"` on active
   card/editor with closed history, actionable 409/404 text, preserved draft/
   state/server override, no extra replace dialog, dismiss/discard, accessible
   mobile touch target — `web/index.html:23722-23731,23805-23814`,
   `web/app.js:58853-58932`, `web/static/app.css:10002-10014,10059-10064`;
   Playwright + Browser Use desktop/mobile confirm.
4. **Checkup prompt contour:**
   - `services/checkup_prompts.py` diff changes only hidden diagnostic addendum:
     removes forced «Форма отчёта» / table ban / report wording; defers final
     form/tone/volume to active saved prompt; explicitly treats tool results as
     analysis material, not public text; no linguistic postprocessor/anglicism
     dictionary/term substitution/joke table; tool access/runtime/source code/
     diagnostic schemas/depth preserved.
   - Saved prompt resolution `chat → global → code` via existing
     `resolve_chat_speech_ex`, only `{max_symbols}` substitution, addendum
     appended only with real tool schemas, final model text returned existing
     outbound path only — `services/checkup_service.py:112-157,602-631,836-844`.
   - Owner/factory prompt bytes and previous editions byte-identical to base:
     len 3462, sha256
     `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`; no
     stale cache after inherit/global edit/restore; real capability schemas/
     ToolRouter `read_source_code` dispatch/multi-round depth/server diagnostic
     policy/no raw tool dump — deterministic contour 33/33 on real product
     services with provider-boundary stub.
5. **Scope/evidence:** product/test diff exactly 12 files; no AGENTS/version/
   deploy/workflow/product prompt-constant changes. Independent visual package
   75 PNGs, **1639/1639 checks passed, 0 failed** (Playwright 1216 4 widths;
   Browser Use 90 desktop/mobile/viewer; backend 270 over 27 keys; checkup
   contour 33; viewer render 18; static scope 12). No secrets/private production
   data in evidence.

## Blocking findings

None.

## Nonblocking notes / honest gaps

- **F-3 pre-existing base UI debt (nonblocking):** history panel header with
  long chat scope title squeezes `.pv-panel__title` vertically and clips
  «Закрыть» at 1440 (`web/index.html:23866-23880`; measured in
  `checks/browser-use-desktop.json`). Base markup/CSS unchanged; candidate only
  adds F-2 inline alert/touch-target. Record for follow-up.
- **Builder evidence packaging gap (nonblocking):**
  `evidence/prompt-library-inheritance-checkup-01/MANIFEST.sha256` and README
  reference `tests-focused-green.log`, `js-tests.log`,
  `baseline-unrelated-failures.log`, `rendered/*.log` absent from retained
  worktree. `rendered/render-ui.json` (103), `rendered/pvr-e2e.json` (1220) and
  independent visual package present; 620/1 pytest and JS/node log claims not
  independently re-readable from retained artifacts.
- **Real model/Telegram/production gap:** no provider credential/config or real
  Telegram/production access in container. Checkup contour/final message
  deterministic provider-boundary + labelled isolated viewer evidence, not
  real-model style quality or live Telegram delivery; production owner revision
  bytes inaccessible (seeded bytes checked).
- Visual package tested evidence head `19b3e74c`; review worktree at evidence
  descendant `e641648e`; static check confirms candidate `23bfdfcc` ancestor
  and product/test files identical.

## Independent visual_review

Candidate `23bfdfccfc0fed478d4ca7fde7fb059ec2981d68`:
- `Админка: библиотека промптов — наследование глобальной версии, статус чата, история версий и редактор чекапа` — **passed** (F-1/F-2 closed; F-3 pre-existing nonblocking; desktop/mobile/narrow rendered evidence).
- `Telegram: чекап — фактическое применение выбранного промпта и итоговый ответ` — **passed** for deterministic prompt-application/tool/depth/verbatim final-text contour and rendered isolated message viewer; real-model/real-Telegram live rendering explicit unclaimed gap, not failure.

## Russian outcome

Кандидат `23bfdfcc` готов к контролируемой поставке: наследование версий
промптов, история/восстановление, F-1/F-2 исправления и контур чекапа
подтверждены независимой отрисовкой/HTTP-проверками и реальным кодом;
блокирующих дефектов нет. Остаются известный старый дефект шапки панели истории
(F-3), отсутствие части логов Builder в evidence-каталоге и честный пробел живой
проверки реальной моделью/Telegram.
