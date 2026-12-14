# Independent executor re-run — OWNER-LIMITS-REMOVAL-01

Fresh, reproducible rendered proof of the admin L1 copy change, produced by a
**distinct authorized non-authoring test executor**. It closes the provenance
gap recorded in `../limits-removal-74fc-review/REVIEW-R2.md`: the previous
artifacts were authored by Builder and had no executor identity or committed
Browser Use driver/log.

- Executor role: **independent non-authoring test executor** (distinct from
  the Builder author of product commit `1cd61431`).
- Executor session: `ses_d8b2e2959ffe1D9OWqbZ6k7g9c`.
- Branch: `evidence/limits-removal-executor-2026-12-14`.
- Base check-out: `b566de3186b0d81cca6a6cd128aed632f19406ea` (evidence tree
  `e05fbaccab1ffb12f1eba37e6367d09e7f6328e8`).
- Product code: `1cd61431c689cf4898e33f87d428f72f04c12b70`, product tree
  `381b876cc98a8fac168af0784ab2f920273664f0`; base `74fcbadc`.
- This executor made **no product, test or source change**. The only new
  content is this evidence directory (plus the transcribed Reviewer report,
  see the note at the end). `git diff 1cd61431..HEAD -- . ':!evidence'` is
  empty.

## Result

**PASS — 748 independent checks, 0 failures** across two different browser
engines.

| engine | checks | failures | screenshots | artifact |
|---|---|---|---|---|
| Playwright 1.66.0 / Chromium 160.0.8195.19 | 375 | 0 | 42 | `json/playwright-result.json` |
| Browser Use 1.0.12 / browser-harness 0.1.16 / Chromium 156.0.8078.129 | 373 | 0 | 18 | `json/browseruse-result.json` |

Both engines ran against **their own fresh isolated stand** (separate port,
separate in-memory settings store, separate browser profile). The two engines
are not the same process under two names:

- Playwright: Chromium 160 with Playwright's own context/viewport emulation and
  locators;
- Browser Use: `Browser('chromium')` launched the system Chromium 156 in a
  throw-away `--user-data-dir`, driven through browser-harness raw CDP with
  real `Input.dispatchMouseEvent` clicks and real key events
  (`scripts/bu_check.py`), separate daemon (`bue11d4164` in the committed
  result), separate user agent (`HeadlessChrome/156.0.0.0`).

## What was rendered

Isolated admin stand (`scripts/admin_stand.py`, copied from the earlier
evidence and extended with executor provenance):

- real `web.app.create_app`, real admin HTML/JS/CSS, real `GET /api/config`;
- the real `services/param_catalog` registry and its catalog defaults;
- only the external PostgreSQL settings/roles store is an in-memory
  `ConfigCache` subclass, and `/api/access/me|chats` is a labelled stand shim
  (external Telegram chat directory). No production DB, network, Telegram or
  Stars; signed throw-away `initData`; all state under a throw-away run root.

UI path (the current UI places the two changed surfaces on two Direct tabs):

- Modules → «Ответы в чате» (Direct) → **«Модели»**: card
  `[data-direct-l1-planner]`;
- same module → **«Лимиты»**: section «Direct: планировщик (L1): лимиты»
  with the `limits.direct_l1_max_output_tokens` description.

Widths: **320×568, 390×844, 1280×800** (mobile contexts use `is_mobile` +
`has_touch` / CDP mobile emulation; device scale factor 1).

## Empty state

Both engines, all three widths:

- the card shows exactly the new copy: «Транспортный таймаут модели»,
  «Максимум выбранной модели», «По окну выбранной модели»;
- the old placeholders «15 с», «512», «1600» are absent from the card;
- the «Температура / таймаут» and «Бюджет ответа / контекст» rows stay inside
  the card; values stay inside the rows; no horizontal page/card/row overflow;
- limits fields are empty and visible; the max-output description equals the
  server catalog text exactly, wraps (`scrollHeight == clientHeight`), has no
  horizontal scroll and no ellipsis, and stays inside its card.

Representative screenshots: `png/pw-empty-*`, `png/bu-empty-*`.

## Filled state, save, reload and reopen

The values were typed through the real UI and saved with the real sticky-save
panel (not by direct API seeding). Both engines independently reached:

- save panel «Изменено: 3» → `POST /api/config` → toast
  «Изменения сохранены (3)» → HTTP 200;
- independent stand oracle (not the product UI) confirms persisted
  `20 / 32000 / 128000`;
- after `reload` and after leaving/reopening the module through the Modules
  catalog, the three inputs still show `20`, `32000`, `128000`; the card shows
  «20 с» and «32000 · 128000» at every width.

Screenshots: `png/pw-filled-*-reload-*`, `png/pw-filled-*-reopen-*`,
`png/bu-filled-*`.

## Measured geometry (empty state, scrollWidth / clientWidth)

| width | engine | card | «Бюджет ответа / контекст» row | page |
|---|---|---|---|---|
| 320 | PW / BU | 304 / 304 | 244 / 244 | 320 / 320 |
| 390 | PW / BU | 374 / 374 | 314 / 314 | 390 / 390 |
| 1280 | PW | 333 / 333 | 273 / 273 | 1280 / 1280 |
| 1280 | BU | 328 / 328 | 268 / 268 | 1265 / 1280 (scrollbar) |

No horizontal overflow at page, card, row, section or description level in
either engine; the value span stays inside the row and the row inside the
card at every width.

## Artifacts

```
scripts/admin_stand.py       isolated stand (real app + in-memory settings store)
scripts/pw_check.py          Playwright 320/390/1280 checks + screenshots
scripts/bu_check.py          committed Browser Use driver (browser-use/browser-harness CDP)
scripts/run_executor.sh      one-command reproduction (both stands, both engines)
scripts/secret_scan.py       path-only scan generator
json/expected-server.json    server catalog text/values used as oracle
json/playwright-result.json  375 checks, geometry, save/reload/reopen, engine identity
json/browseruse-result.json  373 checks, geometry, save/reload/reopen, engine identity
json/stand-meta.json         sanitized binding identity of both stands (no initData/token)
png/pw-*.png                 42 Playwright screenshots
png/bu-*.png                 18 Browser Use screenshots
raw/run-executor.log         timestamped commands, identity, exits
raw/playwright-run.log       Playwright run stdout
raw/browseruse-run.log       Browser Use run stdout (driver output)
raw/stand-pw.log             Playwright stand log
raw/stand-bu.log             Browser Use stand log
raw/tool-versions.log        exact tool versions and executables
secret-scan.txt              path-only secret scan (no values)
SHA256SUMS                   hashes of the payload above
```

## Reproduce from the committed scripts

The run root must be a throw-away directory (it holds the in-memory stand
state and the throw-away browser profile):

```
LIMITS_EXEC_RUN_ROOT=/tmp/limits-executor-run \
  evidence/limits-removal-74fc-executor/scripts/run_executor.sh
```

Defaults: `LIMITS_EXEC_PW_PYTHON=/scratch/oc-abvenv312/bin/python`,
`LIMITS_EXEC_BU_PYTHON=/tmp/buvenv/bin/python`,
`PLAYWRIGHT_BROWSERS_PATH=/scratch/cache/xdg/ms-playwright`, ports 47841/47842.
The Browser Use environment is `uv venv && uv pip install browser-use==1.0.12`
(installs the pinned `browser-harness==0.1.16`); it launches `/usr/bin/chromium`.
Exact command lines and timestamps are in `raw/run-executor.log`.

## Gaps and boundaries (honest scope)

- Virtual sandbox only: no real Telegram, Stars, production database or
  production deployment. This re-run proves the rendered admin copy and
  save/reload/reopen behavior on the exact candidate; it does not re-prove
  unrelated backend behavior or the virtual-chat semantic scenarios of the
  broader task.
- The stand replaces only the external PostgreSQL settings/roles store and the
  Telegram chat directory. Other admin pages that read PostgreSQL
  (`/api/config/overrides-map`, memory/experience endpoints) return the app's
  own 503 in the stand; the affected Direct «Модели»/«Лимиты» surfaces read
  `/api/config` and render and save correctly. This is a stand-boundary
  limitation, not a product defect and not introduced by the L1 copy change.
- Pre-existing non-blocking copy observation from the earlier pass still
  applies and was not changed: «Максимум выбранной модели» is accurate when
  the model capability exposes `max_output`; with an unknown capability the
  provider default applies. This is wording-level, not a layout defect.
- `REVIEW-R2.md` is included unchanged as the Orchestrator's transcription of
  the Reviewer verdict; this executor did not author or edit it (SHA-256
  `45df4012b001664dfffc1f9aa07d4dbdc5bd3f0139acd1c3106c801eac8b5a2c`).
