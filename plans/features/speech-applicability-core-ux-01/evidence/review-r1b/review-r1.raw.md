# raw — SAC review r1 (commands / outputs)

## Candidate identity
git rev-parse HEAD            -> 0f59db8e18c07a6cb2e0c43fd794a487563ed7ff
git rev-parse HEAD^{tree}     -> ae967522c98bbdbce08138738c5f73aa851a3489
git status --short            -> (empty)
git log --oneline 886d11073..0f59db8e1
  0f59db8e1 feat(personality): single Core on Persona tab, speech applicability without temperature gate

## Diff stat vs base
 .../evidence/evidence.md                  | 251 +
 tests/js/prompt_version_card_test.js      |  10 +-
 tests/js/ur_ui_settings_test.js           |  33 +-
 tests/test_evol017_prompt_history_ui.py   |   8 +-
 tests/test_mca23_planned_vs_actual.py     |   2 +-
 tests/test_round1025_f8_registry.py       |  10 +-
 tests/test_soul1_w6_speech_ui.py          |  12 +-
 tests/test_speech_applicability_core_ux.py| 287 +
 tests/test_webapp_evol_w10_sections.py    |   5 +-
 tests/test_webapp_round1014_ui.py         |  20 +-
 tests/ui_p0a_ux_speech_compact_e2e.py     |   8 +
 tests/ui_prompt_version_card_e2e.py       |   4 +-
 web/api/routes.py                         |  18 +-
 web/app.js                                | 134 ++-
 web/index.html                            | 521 +++--
 web/static/app.css                        |  18 +
16 files changed; services/ untouched.

## routes.py diff (full)
@@ -782,15 +782,25 @@ async def get_config(
-        # UR-21.23: ...
+        # UR-21.23 + SAC-S1-TEMP-KEY-ONLY ...
         if (spec is not None and spec.group == "limits_temperature"
+                and spec.type == "float"
                 and not eff["reason_inactive"]
                 and provider_ignores_temperature(_primary_model_name())):
             eff["reason_inactive"] = (
                 "Текущая модель ответов относится к reasoning-семейству: "
-                "провайдер принимает, но игнорирует temperature — режим "
-                "«Свобода формулировок» на неё не влияет.")
+                "провайдер принимает, но игнорирует temperature — значение "
+                "влияет только на подбор слов и не отключает инструкции "
+                "личности и речи.")
             eff["status"] = "inactive"

## param_catalog group
CHAT_TEMPERATURE_PRECISE   float limits_temperature (2263)
CHAT_TEMPERATURE_BALANCED  float limits_temperature (2266)
CHAT_TEMPERATURE_CHATTY    float limits_temperature (2269)
CHAT_TEMPERATURE_PRESET_DEFAULT str limits_temperature (2274)
python: effective_meta(all four) -> status active, reason_inactive ''

## route set
base 64  cand 64  added []  removed []
sha256(web/api/routes.py) = b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a
(pins in test_round1025_f8_registry.py, test_mca23_planned_vs_actual.py = same)

## pytest candidate
tests/test_speech_applicability_core_ux.py -q
  13 passed, 1 warning in 5.87s

profile set (ur_ui_effective_config, soul1_w6, evol017, webapp_round1014,
webapp_round1014::TestPersonaForm, evol_w10::TestEvol028AiHub,
round1025_f8_registry, mca23, webapp_api):
  3 failed, 320 passed, 1 warning in 35.05s
  FAILED TestTraitsRibbon::test_third_ribbon_markup
  FAILED TestTraitsRibbon::test_grid_columns_responsive
  FAILED TestStatusLayoutOrderF7::test_f4_third_ribbon_kept_inside_cognition

## pytest base 886d11073 (ur-ban02 worktree)
same 3 tests -> 3 failed, 13 passed in 5.34s  (pre-existing)

## RED (candidate test copied into base worktree, then removed; git status clean)
tests/_rev_probe_sac.py on 886d11073 -> 8 failed, 5 passed
  FAILED test_reasoning_model_marks_only_temperature_values
  FAILED test_core_block_is_first_and_inside_persona
  FAILED test_legacy_entry_points_target_the_same_editor
  FAILED test_core_data_loads_with_persona_tab
  FAILED test_editor_height_and_mobile_without_global_redesign
  FAILED test_character_field_removed_from_main_ui
  FAILED test_identity_save_does_not_send_or_erase_legacy_value
  FAILED test_direct_modes_card_ignores_temperature_metadata

## JS
node tests/js/ur_ui_settings_test.js        -> UR-F-UI-OK
node tests/js/prompt_version_card_test.js   -> PVR-S4-CARD-OK
node tests/js/evol_w12_internals_test.js    -> EVOL-W12-INTERNALS-OK
node tests/js/initiative_ui_rework_test.js  -> INITIATIVE-UI-OK
node tests/js/app_methods_dup_keys_guard_test.js -> METHODS-DUP-KEYS-OK blocks=10 keys=1879 duplicate-problems=0 behavioral=ok

## e2e
candidate ui_p0a: Page.select_option Timeout 15000ms exceeded:
  locator(".speech-section select[aria-label='Редакция по умолчанию']")
  resolved ... element is not visible
base ui_p0a: "[p0a-ux-e2e] webroot = ..." → "== ИТОГ: failures=0, POST=21"
candidate ui_prompt_version_card_e2e: Timeout [data-prompt-history-toggle] at 1536/1440/1366/768/390/360/320
base ui_prompt_version_card_e2e: identical failures (pre-existing)

## my payload probe (probe_payload.py)
A distinct kept: True count: 1
A core present: True identity conflict:
A identity text contains full persona: True
B no Характер line: True core: True
C duplicated removed: True core count: 1
D1 after name save: Новое | bio: Био | overrides: LEGACY_ХАРАКТЕР_ТЕКСТ | aware: True
D2 after bio save: Новое | bio: Новое био | overrides: LEGACY_ХАРАКТЕР_ТЕКСТ

## my UI probe (ui_probe*.py, real web/, API stubs)
desktop1280: first=speech-core-editor, core 1008/persona 1008, ta 300 min 300px, overflowX 0,
  textareas 2, inputs 3, identity true, legacyBanner false, hasCharLabel false, versions 1,
  runtimeSelect compact, consoleErrors [].
laptop1366: first=speech-core-editor, 1094/1094, ta 300, overflowX 0.
mobile390: first=speech-core-editor, 350/350, ta 273 min 220px, overflowX 0.
mobile320: first=speech-core-editor, 280/280, ta 239 min 220px, overflowX 0.
deeplink #/ai/persona: speechSection=persona, core visible, top block.
rules link count 1; after click speechSection=persona, scrollY=178, coreTop=80.
legacy injected: legacyBanner=true, textarea count still 2, no «Характер» field.
PUT /api/persona body: {"name":"Бот2","biography":"Био","is_aware_ai":true,"updated_at":"..."} (no overrides)
POST block body: {"text":"ТЕКСТ ЯДРА ПРАВКА","scope":"global","reason":"owner_edit:core.compact"}

contradiction probe (ui_probe3.py):
RUNTIME_VIEW {"sourceLine":"Источник: задано глобально · действует заводская редакция",
 "reasonLines":["Действует: компактная редакция — выбрана вами"],
 "editionLabel":"Компактная редакция (runtime) · 32 зн.","runtimeValue":"compact",
 "selLevel":"compact","viewed":"compact","differs":{"full":true,"compact":false}}
VIEW_FULL {"sourceLine":"Источник: задано глобально · действует ваша редакция",
 "reasonLines":["Действует: компактная редакция — выбрана вами"],
 "editionLabel":"Полная редакция · 32 зн.","runtimeValue":"compact",
 "selLevel":"compact","viewed":"full","differs":{"full":true,"compact":false}}
base web/index.html:13860 used speechCore.selection.level; candidate web/index.html:13573 uses speechCoreEdition.

## production read-only (one key SSH, readonly transaction)
GIT=1defb4e05, SVC=active
PERSONAS [('-1002661910336', 0, 'd41d8cd98f00b204e9800998ecf8427e', '2026-09-13 10:46:34.807153+00'),
          ('global', 0, 'd41d8cd98f00b204e9800998ecf8427e', '2026-09-13 09:15:16.177298+00')]
REV_TOTAL 196 / ACT_TOTAL 194
CORE_REVS [('core.personality','global',None,'rev:f3c5d07999a1','2026-11-27 11:48:18.243139+00'), ...]
CORE_ACTS [..., ('core.personality','global',None,'rev:f3c5d07999a1')]
SCHEMA_COL 1

## Browser Use
3 attempts; namespace removed by host restarts during review. One page load reached 127.0.0.1:8910
(#/ai/speech) but stayed on «Загружаем настройки…» because the local stub process was killed by restart.
Lens incomplete — reported as limitation.

## Evidence hash
plans/features/speech-applicability-core-ux-01/evidence/evidence.md
E291AE8650622385C7B96F09A1821478D7E7CA18A8DDCE2FE1BDB6B3D47CE6FA
