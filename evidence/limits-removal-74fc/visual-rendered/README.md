# Rendered admin copy — OWNER-LIMITS-REMOVAL-01

Bound to the exact candidate under review: evidence HEAD
`ba853509161d58062ed514de8a74f4d8fd57111d` (code
`1cd61431c689cf4898e33f87d428f72f04c12b70`, code tree
`381b876cc98a8fac168af0784ab2f920273664f0`; base `74fcbadc`).
Product code was not modified.

## What was rendered

Isolated admin stand (evidence tooling, non-authoring):

- real `web.app.create_app`, real admin HTML/JS/CSS and the real
  `GET /api/config` handler;
- the real `services/param_catalog` registry with its full 186 PG-only catalog
  defaults;
- only the external PostgreSQL settings/roles store is replaced by an
  in-memory `ConfigCache` subclass, and the Telegram chat-directory reads
  (`/api/access/me|chats`) are a labelled stand shim — the same external
  boundary pattern as the committed
  `evidence/epic-lp-final-release/rendered/_exec/server_stack.py` stand;
- no production database, no network, no real Telegram/Stars; authenticated
  with throw-away isolated `initData`; every state lives under a throw-away
  run root.

Actual UI path (the reviewer checklist said “Settings”; the current UI places
the two changed surfaces on two existing tabs of the Direct module):

- Modules → «Ответы в чате» (Direct) → **«Модели»**:
  card `[data-direct-l1-planner]`;
- same module → **«Лимиты»**: section
  «Direct: планировщик (L1): лимиты» with the
  `limits.direct_l1_max_output_tokens` description.

Widths: **320×568, 390×844, 1280×800**. Mobile contexts use `is_mobile` +
`has_touch`; all use device scale factor 1.

## Result

**PASS — 468 independent checks, 0 failures.**

- Playwright (Chromium 160): **375 checks / 0 failures**,
  `json/playwright-result.json`.
- Browser Use (local Chromium 156 headless, independent engine/profile):
  **93 checks / 0 failures**, `json/browseruse-result.json`.
  18 independent screenshots (`png/bu-*.png`).

Measured geometry (scrollWidth / clientWidth; page = document scroll width /
inner width):

| width | card | «Бюджет ответа / контекст» row | page | description |
|---|---|---|---|---|
| 320 | 302 / 302 | 244 / 244 | 320 / 320 | 236 / 236 |
| 390 | 372 / 372 | 314 / 314 | 390 / 390 | 306 / 306 |
| 1280 | 331 / 331 (PW), 326 / 326 (BU) | 273 / 273 | 1280 / 1280 (PW), 1265 / 1280 (BU) | 452–459 / same |

No horizontal overflow at page, card, row, section or description level; the
value span stays inside the row and the row inside the card at every width.

## Empty state

- Card shows exactly the new copy: «Транспортный таймаут модели»,
  «Максимум выбранной модели», «По окну выбранной модели»; the
  «Температура / таймаут» and «Бюджет ответа / контекст» rows stay inside
  the card.
- The old placeholders «15 с», «512», «1600» are absent from the card at all
  three widths.
- Limits fields are empty; the `limits.direct_l1_max_output_tokens`
  description equals the server catalog text, wraps, has
  `scrollHeight == clientHeight`, contains no ellipsis and no horizontal
  scroll. Screenshots: `pw-empty-*`, `bu-empty-*`.

## Filled state, reload and reopen

- The three fields were filled through the real UI and saved with the real
  sticky-save panel («Сохранить изменения»), not by direct API seeding:
  `POST /api/config` → HTTP 200,
  `{"updated":["limits.direct_l1_max_output_tokens",
  "limits.direct_l1_context_tokens",
  "limits.direct_l1_timeout_seconds"]}`, toast «Изменения сохранены (3)»,
  independent stand state confirms `20 / 32000 / 128000`.
- After `page.reload()` and after leaving/reopening the module through the
  Modules catalog, the values are still `20`, `32000`, `128000`; the card
  shows «20 с» and «32000 · 128000»; item cards show the values with
  «секунд» / «токенов» titles and no clipping. Screenshots:
  `pw-filled-*-reload-*`, `pw-filled-*-reopen-*`, `bu-filled-*`.

## Traceability: two deselected affected tests

The affected run command (from the Builder session) was:

```
pytest tests/test_bgs05_budgets.py tests/test_history_segments.py \
  tests/test_free_task_cancel_interval.py \
  tests/test_free_task_interval_canonical_2026_12_10.py \
  tests/test_free_task_interval_dedupe_2026_12_05.py \
  tests/test_free_task_execution.py \
  tests/test_free_task_cancel_target_resolution_2026_12_06.py \
  tests/test_managed_directives.py \
  tests/test_managed_directives_full_sequence_2026_12_04.py \
  tests/test_shop_task_plan_contract_2026_12_12.py \
  tests/test_param_catalog.py tests/test_debug_config.py \
  tests/test_debug_config_handler.py \
  tests/test_unified_reply_ur_b_search_first.py \
  tests/test_lvs_l1_discovery_partial.py tests/test_p0_l1_model_switch.py \
  -k "not dedicated_key_never_crosses_endpoint and not dedicated_without_key_skips_leg_never_leaks_key" -q
```

The two deselected IDs (base-failing, confirmed in
`../raw/base-preexisting-failures.log`) are:

1. `tests/test_p0_l1_model_switch.py::TestL1RouteContract::test_dedicated_key_never_crosses_endpoint`
2. `tests/test_p0_l1_model_switch.py::TestL1Turn::test_dedicated_without_key_skips_leg_never_leaks_key`

## Copy observation (non-blocking, no product change)

«Максимум выбранной модели» is accurate when the model capability exposes
`max_output`. If the capability is unknown, `l1_plan_output_budget()` returns
`None` with source `OUTPUT_SOURCE_MODEL_DEFAULT`: the output key is not sent
and the provider default applies. The wording could therefore be slightly
clearer («максимум модели, иначе ограничение провайдера»). Rendered layout
and the actual behavior were not changed; this is a wording-level
non-blocking finding for the Reviewer.

Separate pre-existing observation outside this copy contract: in global
scope the generic sticky-save path calls `loadConfig()` before the POST for
`per_chat=true` keys; that in-flight GET can restore the previous values in
the form immediately after the success toast. The required reload/reopen
state shows the server-confirmed `20 / 32000 / 128000` and the correct copy.
No product file was changed; this is existing generic save behavior, not
introduced by the L1 copy change.

## Artifacts

```
scripts/admin_stand.py        isolated stand (real app + in-memory settings)
scripts/pw_check.py           Playwright 320/390/1280 measurement + screenshots
scripts/secret_scan.py        path-only scan generator
json/expected-server.json     server catalog text/values used as oracle
json/playwright-result.json   375 checks, geometry, save/reload details
json/browseruse-result.json   93 checks, engine metadata, screenshot list
json/browseruse-empty-scan.json / browseruse-filled-scan.json
json/stand-meta.json          sanitized binding identity (no initData/token)
png/pw-*.png                  42 Playwright screenshots
png/bu-*.png                  18 independent Browser Use screenshots
../secret-scan.txt            path-only secret scan (no values)
```

All screenshots were produced from the rendered admin UI of the stand at the
same candidate; Browser Use used its own Chromium process and profile, so it
is not a Playwright screenshot relabeled as independent.

## Reproduce

```
ADMINBOT_SKIP_DOTENV=1 python evidence/limits-removal-74fc/visual-rendered/scripts/admin_stand.py \
  --worktree <candidate-worktree> --root <throw-away-dir> --port 47841
python evidence/limits-removal-74fc/visual-rendered/scripts/pw_check.py
```

`pw_check.py` reads the stand metadata/initData from the run root and writes
the JSON/PNG files above. Browser Use checks were run through the same
Browser Use local daemon against the same stand URL at the three widths.
