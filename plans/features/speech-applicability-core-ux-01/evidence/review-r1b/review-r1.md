# Independent review r1 — SAC-S1 / personality-core UX

- Candidate: `0f59db8e18c07a6cb2e0c43fd794a487563ed7ff` (tree `ae967522c98bbdbce08138738c5f73aa851a3489`)
- Branch: `feat/speech-applicability-core-ux`; base `886d11073` (2.58.258)
- Worktree: `.../Worktrees/.../speech-applicability-core-ux-fb0425f048bb-6f9fc4ad` (clean, 1 commit)
- Builder evidence: `plans/features/speech-applicability-core-ux-01/evidence/evidence.md`
  sha256 `e291ae8650622385c7b96f09a1821478d7e7ca18a8ddce2fe1bdb6b3d47ce6fa` (verified, matches)
- Contract sources (read):
  - `plans/owner_inputs/2026-11-28-speech-applicability-personality-core-ux.md` (18 + 40 = 58 required rows)
  - `plans/owner_inputs/2026-11-28-unified-personality-architecture.md` (priority; 52 required rows, §5 — 11 criteria)
- Review mode: read-only. Product/tests/ledger unchanged. Production touched read-only (one key-based SSH session, read-only transaction).

## VERDICT: NEEDS_FIXES

2 blocking IN_SCOPE findings (F1, F2) + 1 BACKLOG_ONLY (F3). Everything else in the checked scope passed.

## Findings

### F1 — IN_SCOPE (blocking) — candidate's own Playwright e2e is broken by a double toggle
- File: `tests/ui_p0a_ux_speech_compact_e2e.py`
- Lines 1260-1263 open `<details data-speech-core-editions>`; lines 1288-1291 click the same `<summary>` again, closing it; line 1293 then `select_option` on `select[aria-label='Редакция по умолчанию']` inside the collapsed details.
- Actual: `Page.select_option: Timeout 15000ms exceeded ... element is not visible`; script aborts in `run_core_extras`, so the rest of the speech e2e (history, dirty/save, etc.) never runs.
- Base check: same script at `886d11073` (unmodified test, old layout) → `== ИТОГ: failures=0, POST=21`.
- Expected: candidate e2e completes on the new layout (one open, no second toggle).
- Why blocking: the modified speech surface's mandatory deterministic Playwright harness cannot run; the candidate introduced the regression in its own test.

### F2 — IN_SCOPE (blocking) — "действует … редакция" now describes the *viewed* edition, contradicting the runtime line
- File: `web/index.html` lines 13571-13575: source line uses `speechCore.editions[speechCoreEdition].differs_from_factory` (viewed edition). Runtime line (line 13578) uses `speechCore.selection.level`.
- Base `886d11073`, `web/index.html:13860`: both used `speechCore.selection.level` (runtime). Candidate changed the first one.
- Reproduction (real UI, API stubs; runtime = compact/factory, full = owner-edited):
  - initial view compact: `Источник: задано глобально · действует заводская редакция` + `Действует: компактная редакция — выбрана вами`
  - switch view to full: `Источник: задано глобально · действует ваша редакция` + `Действует: компактная редакция — выбрана вами`
  - runtime select stays `compact`.
- Expected (owner §3 Block 1): "Выбор просматриваемой редакции и выбор редакции, используемой в runtime, должны быть однозначно различимы. Просмотр другой редакции не должен незаметно менять активный промпт."
- Actual: two adjacent lines use "действует" for different editions; the UI claims an edition "действует", which is not selected in runtime. No data change (runtime selection untouched) — this is a false/contradictory state label, not a write.
- Minimal fix: base the source line on `speechCore.selection.level` again (or reword to "эта редакция изменена/заводская").

### F3 — BACKLOG_ONLY — main Core screen carries several explanatory paragraphs
- `web/index.html` 13567-13582 and 13678-13682: description + source + `permanent_note` + edition reason + a 2-line "Владельческий первоисточник … контракты / Компактная редакция экономит контекст … не LLM-пересказ" note.
- Owner: short purpose description on the main screen, no several paragraphs of technical explanations. No hashes/revision IDs are shown (good), so this is polish, not a contract breach. Not blocking.

## What I verified personally (source + callers)

1. Defect nature: only UI indication; no runtime gate.
   - `web/api/routes.py` GET `/api/config` diff vs base: the only change is `and spec.type == "float"` + new reason wording. `limits_temperature` has exactly 3 `float` keys (`chat_temperature_precise|balanced|chatty`) and 1 `str` selector (`chat_temperature_preset_default`), `services/param_catalog.py:2263-2279`.
   - `effective_meta()` statuses: all four keys are `active` in `EFFECTIVE_STATUS_META`; `inactive` is added only by the route for temperature.
   - `web/app.js::speechModeStatus` returns `inactive` only for own `no_op`/`legacy`; temperature `inactive` no longer reaches the card. Note stays at the temperature key (`configItemNotice` + `configEffBadge` unchanged).
   - No model-family gate in `services/direct_chat_service.py` / `services/prompt_composer.py` / `services/mca_vision.py` for text layers. `mca_vision._is_reasoning_model` only raises the vision output-token limit (line 2299). `provider_ignores_temperature` used only in routes/param_catalog.
   - Core/Identity gated only by `gates.character_core_enabled` / `persona_enabled` (`prompt_composer.py:1642-1726`).

2. Payload: real composer build on reasoning model contains Core + Identity + speech.
   - Candidate test `tests/test_speech_applicability_core_ux.py` passed; plus my own probe (below).
   - `_duplicate_character_segment` unchanged (`prompt_composer.py:2123`), removes a legacy character line only when its normalized text is contained in Core.

3. Character duplication: no «Характер» field and no replacement (`#speech-persona` has 2 textareas: Core + biography; 3 inputs: name + 2 checkboxes; no `system_prompt_overrides` binding, no "Дополнительный характер"/"Расширенный Core"/"Переопределение личности").
   - `savePersona()` sends `{name, biography, is_aware_ai, updated_at}` — verified in the real UI (PUT body captured): no `system_prompt_overrides`.
   - `services/bot_persona.save_persona` unchanged: `_field()` keeps the existing value when the key is absent (`bot_persona.py:895-904`). Independent probe: two sequential saves (name, then biography) preserved `LEGACY_ХАРАКТЕР_ТЕКСТ` and did not drop each other's fields.
   - Legacy banner renders only when `personaMeta.values.system_prompt_overrides` is non-empty in the own scope (`personaLegacyCharacterText`), read-only, inside details. Verified positive case with an injected legacy value (banner present, no field), and negative case (no banner).
   - Production read-only (see below): both `personas` rows have `length=0` → "непустых нет" confirmed. Column retained (`information_schema` count=1), no DDL/migration in the candidate (only web/, tests/, evidence changed).

4. Persona tab: Core is the first child of `#speech-persona`, immediately visible; Identity below; acquired-traits link; advanced settings at bottom; no second Core page (`speechSection === 'core'` absent); deep-link `#/ai/persona` and `openSpeechSection('core')` (rules link + hub) lead to the same `#speech-core-editor`.

5. Saving: Core save is `POST /api/speech/block/<block>` (verified payload `{text, scope, reason}`), identity is `PUT /api/persona`; no cross-writes. Viewing another edition does not change the runtime select (`speechCoreEdition` is view-only; `saveSpeechCoreLevel` is the only writer). Opening does not materialize inheritance (only `_loadSpeechCore` + `loadPersona` reads).

6. Route pin `ROUTES_SHA256_F11`: recomputed `sha256(web/api/routes.py) = b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a`; matches both pins (`test_round1025_f8_registry.py`, `test_mca23_planned_vs_actual.py`). Route decorator set identical: 64 → 64, added [], removed []. Diff vs base touches only the 18-line temperature block. No other routes.py edits. Pin test passes.
   - `services/param_catalog.py` untouched → `PARAM_CATALOG_SHA256_FOLLOWUP` intact.

7. Test runs (candidate worktree, `.venv` py3.12, node v24.16.0):
   - `tests/test_speech_applicability_core_ux.py` → **13 passed**
   - profile set (ur_ui_effective_config, soul1_w6, evol017, webapp_round1014 + TestPersonaForm, evol_w10 TestEvol028AiHub, f8_registry, mca23, webapp_api) → **320 passed, 3 failed** (`TestTraitsRibbon` 2, `TestStatusLayoutOrderF7` 1). Reproduced identically on base `886d11073` → pre-existing, not candidate.
   - RED: candidate test copied into base worktree (temporary probe, removed; base worktree clean) → **8 failed / 5 passed**; includes all 4 tests Builder named. Builder's "4 failed, 9 deselected" is a selected subset; RED claim honest.
   - JS: ur_ui_settings (UR-F-UI-OK), prompt_version_card (PVR-S4-CARD-OK), evol_w12, initiative_ui_rework, app_methods_dup_keys_guard (0 dup problems) → all OK.
   - `ui_p0a_ux_speech_compact_e2e.py`: candidate **FAIL** (F1); base **failures=0**.
   - `ui_prompt_version_card_e2e.py`: candidate FAIL on `[data-prompt-history-toggle]`; **same failure on base** (stub/journal), not a candidate regression.

8. Risk counterexamples (my own probes, not Builder's tests):
   - (a) non-empty legacy character different from Core → still rendered exactly once in system, Core still present, identity conflict empty (no merge, no deletion).
   - (b) empty legacy → no «Характер» block; Core rendered.
   - (c) Core save + Identity save sequentially → persona fields/legacy preserved; PUT body has no override key (real UI).
   - (d) reasoning model → `/api/config` marks only the 3 float keys `inactive`, preset `active`; card state active; badge still shown at the temperature key (candidate test + JS test + source).

9. Nothing lost: candidate changes only `web/*`, `tests/*`, evidence. `services/`, `web/api/speech.py`, `web/api/persona.py`, schema, pins for other files untouched. Production (base 1defb4e05, 2.58.258) read-only:
   - `personas`: `global` len 0 / md5 d41d8cd9…; `-1002661910336` len 0 / md5 d41d8cd9… (no non-empty legacy, matches Builder).
   - `prompt_revisions` 196, `prompt_activations` 194; Core active revision `rev:f3c5d07999a1` (created 2026-11-27), history rows present; column `personas.system_prompt_overrides` exists.
   - Candidate is not deployed; user revisions/settings not modified by the candidate.

## UI measurements (my Playwright run, real `index.html`/`app.js`/`app.css`, API stubs)

| viewport | Core first | textarea h (min) | Core / persona width | overflowX | textareas | inputs | «Характер» field | legacy banner | history card | deep-link | rules→core |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1280×900 | yes | 300 px (300) | 1008 / 1008 px | 0 | 2 | 3 | none | no | 1 | same block | same block, top=80 |
| 1366×768 | yes | 300 px (300) | 1094 / 1094 px | 0 | 2 | 3 | none | no | 1 | — | — |
| 390×844 | yes | 273 px (220) | 350 / 350 px | 0 | 2 | 3 | none | no | 1 | — | — |
| 320×568 | yes | 239 px (220) | 280 / 280 px | 0 | 2 | 3 | none | no | 1 | — | — |

Console errors 0 in all states. Screenshots: `C:\Users\main\AppData\Local\Temp\opencode\rev-speech2\ui\` (persona_*.png, after_rules_link.png, contradiction_full_view.png).
Visual check of screenshots: hierarchy Core→Identity→traits→advanced correct; no clipping/horizontal scroll; Core text visible in the textarea; legacy read-only block only when a value exists; identity card intentionally narrower.

## Proof limitations
- Browser Use (independent human-like lens) could NOT be completed: the host restarted repeatedly during the review and the `browseruse` tool namespace disappeared 3 times; one attempt reached the page but the app stayed on «Загружаем настройки…» because the local stub process was killed by the restart. The Playwright lens (deterministic measurements + screenshots) was completed. Given the verdict is NEEDS_FIXES, this does not change the outcome; Browser Use is required on re-review of the repair.
- Real journal-backed version history/restore was not executed end-to-end (stub has no journal: "журнал недоступен"); the `prompt-version-card` component and its prompt-key binding are unchanged, static boundary checks pass. This is a stub/stand limitation, not a proven defect.
- Production "before/after" is not a deployment comparison: the candidate is not deployed, so the recorded DB state is the current reference only.

## Administrative observation (not a code finding, for Orchestrator)
- Canonical `plans/features/speech-applicability-core-ux-01/requirements-map*.json` still have all required rows `PENDING` with empty `evidence`; the maps are not part of the candidate commit. Row status/evidence binding must be done by the owner of the maps, not by Reviewer.

## Covered IDs
- Map 1 (58 required): SAC-CORE-01…09; SAC-ACC-01…05; SAC-REP-01…04; S-SPEECH additional rows (18) — inspected via diff/source/tests.
- Map 2 (52 required): P2-ARCH 12, P2-IDENTITY 2, P2-B1 7, P2-B2 3, P2-B4 4, P2-UI 4, P2-VIS 4, P2-ACC 16 — inspected; §5 criteria 1-11 checked individually (criteria 7 history/restore partially, see limitations).
