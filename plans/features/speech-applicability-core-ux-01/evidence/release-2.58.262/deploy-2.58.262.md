# Release 2.58.262 — deploy evidence (speech/personality corrective + row_media_marker)

Deployed 2026-11-27T19:12:28Z (restart 19:12:31Z). Role: DevOps. All actions on the
production host `192.255.209.205:/var/www/admin_bot`, single sequential SSH connections.

## Authorisation

- Delta review: `review-r1/review-r1.md` sha256 `7e32d1a0…` — **APPROVED_FOR_DEPLOY**
  (candidate `c0db22aa9`, product tip `9d592ac6f`, base `f0dc7d878`).
- Assembly: `assembly.md` sha256 `09048e5c…`; both slices independently
  APPROVED_FOR_RELEASE_PREPARATION (`b404d7b1f` speech, `583840fb1` row_media).
- Map-level `requirements_gate.py check --stage deploy` (both maps) reports
  `errors=60`, rows `PENDING` and not individually candidate-bound. As in
  2.58.250–2.58.261, the release authorisation is the per-release independent delta
  review; maps were not modified.

## Identity

| Field | Value |
|---|---|
| pre-deploy HEAD | `f0dc7d87841a6f3089fb4153474768f34c567e22` (2.58.261, detached) |
| deployed_sha (actual HEAD) | `c0db22aa957da51ea39e75b24de3e0dbdc8c1509` |
| product tip (bump) | `9d592ac6ffb0f05f0b6eb7b918903f8e0c15166b` |
| delta product tip → HEAD | 0 files (`services tests web bot.py manage.py config tools`) |
| previous | `f0dc7d878` / 2.58.261 |
| manifest | `effect=deploy`, `version=2.58.262`, `deployed_sha=c0db22aa9…`, `previous_sha=f0dc7d878…`, `previous_version=2.58.261`, `dirty_tracked=false`, `schema=1`, `deployed_at=2026-11-27T19:12:28.697861Z` |
| unit | `active/running`, MainPID 1072076, `NRestarts=0`, one `bot.py` process, ExecMainStart 19:12:31 UTC |
| checkout | `git fetch --prune` + `git checkout --detach c0db22aa9` (fast-forward from `f0dc7d878`), tracked-dirty 0 |
| changed paths | 85 files, `chown adminbot:adminbot` + 644, `umask 022`; unreadable by service user = 0; `IMPORT_OK 2.58.262` |
| manifest regeneration | `tools/release_manifest.py --effect deploy` re-run on the host; the assembly dry-run value `9d592ac6f` was **not** used — `deployed_sha` is the actual HEAD `c0db22aa9` |

## Version — three sources

`config/settings.py` `APP_VERSION = "2.58.262"`; local `/healthz` → `{"status":"ok","version":"2.58.262"}`;
public `https://admin-bot.duckdns.org/healthz` → `{"status":"ok","version":"2.58.262"}`.

## Routes pin / bundle

- host `sha256(web/api/routes.py)` = `b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a` (= `ROUTES_SHA256_F11`).
- pin tests on the deployed checkout: `TestFrozenInvariants::test_routes_file_unchanged` **1 passed**.
- `web/app.js`: disk `3631e82de2a82b506b63d13914902678e31a28d1aa1abb7d41c79501c4b0282a` = served `3631e82d…`.
- Served `index.html` on the live origin referenced a browser-cached `app.js?v=2.58.257`; with cache
  disabled the live page loads `app.js?v=2.58.262` (not a server defect, a client cache observation).

## Speech / face (substance of the fix)

- `/api/config` live on production (read-only GETs, existing authorised TMA session in the browser):
  global 200 / 631 items, chat scope 200 / 631 items;
  `limits.chat_temperature_preset_default` → `type=str`, `value=balanced`, no `status`/`reason_inactive`
  field (the false «не применяется» mark is gone). Source on host restricts `inactive` to
  `spec.group == "limits_temperature" and spec.type == "float"`.
- Live UI on production origin, bundle `2.58.262` (`#/ai/speech`, «Личность»): «Ядро личности
  (Personality Core)» is the first block («ЧАТ», «включено в речь»), the «Характер» field is absent
  (labels: Имя, Биография, Осознаёт себя ИИ), scope selector = «Киберконфа **ЧАТ** ▾».
- Journal since restart: `NameError` 0, `row_media_marker` 0, `legacy fail-open` 0, `speech` 0,
  `temperatur` 0.
- Deployed-code tests: `tests/test_speech_applicability_core_ux.py` **15 passed**,
  `tests/test_p0_row_media_marker_live_selection.py` **2 passed**.

## Schema and preserved state (before = after restart)

`user_version=49`, sqlite tables 131, DDL unchanged (no migrations on the host, product diff has none).
PostgreSQL `bot_settings` 549 rows, md5 `5328d0e05bbaa682724f466a62c45b4d` (before = after);
`category='prompts'` 29 rows, md5 `44034cdc74f3912a13ef2cd5cfd4eb1d` (before = after).
Embedding generations unchanged (4 rows; active `graph_facts_vec` gen1 `gemini-embedding-001` 3072 `default`).

## Rollback (dry-run only, not executed)

Temporary worktree at `f0dc7d878` + current manifest: `tools/release_manifest.py --effect rollback --dry-run`
→ `rc=0`, `{deployed_sha: f0dc7d878, version: 2.58.261, effect: rollback, previous_sha: c0db22aa9, previous_version: 2.58.262, dirty_tracked: false}`.
DDL Δ=0 → rollback is code-only. Worktree removed.

## Disk

`df -h /` before/after: 99G total, 51G used, **43G available (54%)**. `disk audit`: forecast
`bytes_per_day=1710927167`, `projected_30d=47.8 GiB`, top category `jsonl_retention`.
`disk cleanup --apply`: `deleted=0 bytes_freed=0 errors=0` (deploy pool keep=2 satisfied).

## Journal window (19:12:31 → 19:29:04 UTC, 16.5 min)

1281 lines; HTTP 5xx = 0; `Traceback` = 0; ERROR = 2, both pre-existing
`services.anticliche_worker - [pipeline] event=pipeline_step` (same pattern as before the release);
`row_media_marker` / `NameError` / `speech` / `temperatur` / `legacy fail-open` = 0.
The 3 `ERROR`/traceback lines seen at 19:12:28 belong to the **old** process (PID 1022067) and are
the shutdown cancellation of a running Summary job (`CancelledError`, `reason=interrupted`).

## Limitations (honest)

- Live direct-chat smoke was **not triggered**: no natural owner message occurred in the 16.5 min window
  (`[direct] reply sent` = 0). No artificial message was injected into a real chat. The Direct path was
  covered by the deployed-code suites above and by `IMPORT_OK`; natural reply remains unobserved.
- `/api/config` was read with the browser's existing authorised TMA session (read-only GET, no writes).
- UI check was performed on the real production origin with cache disabled; the earlier cached
  `2.58.257` render is a client cache artefact, confirmed by the served bundle hash.

## Artefacts

Nothing created on production except the standard `.deploy/release.json` (regenerated) and the
regenerated service process; temporary worktree, journal dumps and the changed-file list were removed
(`/tmp/rb262*`, `.git/j262*.txt`, `.git/deploy-changed-262.txt`). No database copy was made (DDL 0).
