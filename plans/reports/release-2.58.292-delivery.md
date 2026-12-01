# Release 2.58.292 вЂ” delivery + live photo-edit observation

- Candidate: `5e1fcc12678530c44fb1b17fe5255e82c91c60a7` (tree `7346e45b454cf182c37eecc7fd6cd31a6a2438ef`)
- Base / rollback: `bfea4f1646adf9f678f3070f08d6b447dafb2aa6` (2.58.291)
- Review: `plans/reports/release-2.58.292-review.md` commit `123d4c3bd` вЂ” APPROVED_FOR_DEPLOY; docs-only delta `5e1fcc12..123d4c3bd` outside `plans/reports` is empty.
- Branch `release/2.58.292` pushed without force (tip `123d4c3bd`); production deployed the exact candidate.
- 14 paths / `config/settings.py` 1+1 (version only); no prompts/media/web/DDL/migrations.

## Deployment

- Pre: HEAD `bfea4f164`, 2.58.291, tracked-clean, unit active, NRestarts 0, 41.3 GB free.
- Fetch + ancestry `bfea4f164 в†’ 5e1fcc12`; checkout `release/2.58.292` at the candidate; tree matches, `git diff HEAD` empty.
- `systemctl restart admin_bot`; local and public `/healthz` 200 `{"status":"ok","version":"2.58.292"}`; unit active, NRestarts 0, MainPID 2711051 (19:26:45 UTC).
- `/api/status`: `bot.version=2.58.292`, `state=polling`, disk 57.8%.
- Schema unchanged: `user_version=51`, 134 tables, `quick_check=ok` (earlier run), no migration.
- Settings untouched: `bot_settings` 566 rows, md5 of key/value pairs `8c06ebfdвЂ¦` and `max(updated_at)=2026-12-01 09:10:22` unchanged; `.env` sha256/mtime unchanged.
- Disk: audit 19.5 GiB before/after, `disk cleanup --apply` deleted 0, free ~41.3 GB.
- Journal (new PID, 19:26:45вЂ“19:51): 0 ImportError, 0 `client has been closed`, 0 HTTP 500, 0 CRITICAL; 4 tracebacks = 2Г— `mca_experience_jobs` semantic-batch warning (known class); 6 ERROR = 2 expected restart takeover incidents (one resolved), 2 known `anticliche_worker` wikipedia fetch errors, 2 `memory.topics.consolidate` worker-lost takeover incidents after restart (unrelated code area, retries continue).
- Rollback: `git checkout -B release/2.58.292 bfea4f164 && systemctl restart admin_bot` (code-only).
- Deployed-checkout tests (read-only, no cache): `test_diagnostic_probes` + `test_selfdiag_corrective_research` + `test_direct_execution_image_edit_derivation` + `test_p0_media_phantom_intent` в†’ 132 passed, 3 failed: 2 are the review-documented pre-existing `_Stub._l1_reply_block(preserve=вЂ¦)` fixture drift, 1 passes in isolation (order-dependent). No product regression.

## Live photo-edit turn in В«РўРµСЃС‚РѕРІР°СЏВ» (19:39:49вЂ“19:46:45 UTC)

- Ingest: `smart_messages` id 2452428, `tg_message_id=23`, 19:39:49 UTC, user 9190579388 (LightNight), `media_type=photo`, caption В«Р‘РѕС‚, РѕС‚СЂРµРґР°РєС‚РёСЂСѓР№ СЌС‚Рѕ РёР·РѕР±СЂР°Р¶РµРЅРёРµ: СЃРґРµР»Р°Р№ С„РѕРЅ СЃРёРЅРёРјВ»; `ingestion_live success message_id=23`. Addressed: `DIRECT_TRIGGER trigger_type=keyword, addressed=True`, `DECISION_COMPLETE action=reply reason=explicit_request`.
- Vision: asset `32908a0cвЂ¦` (`-1005778012842:23`), ingest 19:39:50, validate 19:39:55, vision 19:39:55 (model `nvidia/nemotron-3.5-super-vl`), job `2a149a9bвЂ¦` completed.
- Deferral: 19:40:10 `[direct] media readiness вЂ¦ analysis=pending reason=vision_queued` в†’ `vision_readiness pending_external/final_deferred`; `vision.pending_intent` job `ce110a79вЂ¦` queued (deadline 20:10:10). Turn resumed at 19:45:50 (~5m40 later) without claiming that job (still queued).
- L1 (`run a163968e1a84471d8096ccc24c61ab8f`): 19:45:50 `L1_PLAN` action=reply, response_act=creative, `capabilities=media_download,image_edit`, `tools=download_media,edit_image`; L1 latency 357981 ms.
- Execution: `[direct-exec] media_download superseded by image_edit`; `TOOL_CALL_START edit_image`; `ACTION_POLICY allowed auth_class=paid_media policy=user_quota`; provider edit 19:45:51в†’19:46:44 (53 s); `ACTION_PRODUCED asset art_8f56ae8bc131edbddf33e2d788d22f18 asset_kind=edited image/png 378981 B`; `ACTION_DELIVERED message_id=24`, `[image] sent`, `TOOL_CALL_COMPLETE ok`, `[direct-exec] simple chain done steps=1 ok=1 limitations=0`.
- Reply: `mca_bot_outputs` 2162, `tg_message_id=24`, `media_caption`, `delivered`, 19:46:45, `content_ref=artifact:art_8f56вЂ¦`, `source_feature=image_edit` (image only, no text).
- No `tool_not_active`, `unknown_tool_argument`, `edit_capability_unknown`, `references_unsupported`, `no_source_image`, `download_failed` anywhere in the window.
- Metering: no `image_reservation` row (`image_reserve_mode=('legacy','budgets_off')`, `flags.budgets_enabled=False`); `worker_budget.image_calls` unchanged by the edit (chat 2026-12-01 = 1 at 08:27:42; no chat row for 2026-12-02; global 2026-12-02 = 1 at 19:15:04). Code path: `_reserve_or_consume` returns `legacy`, and the edit executor does not call `generate`'s `_consume_budget`; `deliver_artifact` gets an empty idem_key в†’ no commit. Editing is currently unmetered in legacy mode.

## Baseline for correlation (as of deploy 19:26, before the Orchestrator's own message)

- `image_reservation` for the test chat: 0 rows (global table 14 rows, all 2026-10-19).
- `mca_media_assets` for the chat: 2 (`art_df9bвЂ¦` generated 08:28:18; `bd08cfвЂ¦` photo 17:10:53).
- `worker_budget.image_calls`: chat `2026-12-01` = 1 (08:27:42); chat `2026-12-02` = no row; global `2026-12-02` = 1 (19:15:04).
- After the Orchestrator's own tg:23: assets = 4 (`+32908a0cвЂ¦` photo, `+art_8f56вЂ¦` edit), outputs = 10 (+2162), reservations still 0, image_calls unchanged.

## В«РџРѕСЃРјРѕС‚СЂРё СЃРІРѕР№ РєРѕРґВ» вЂ” external blocker, not executed

No authenticated Telegram session is available to this subagent: Telethon session `auth_key` length 0 (logged out); durable browser profile reports `login_required`; MCP Chromium and Brave both show the QR login screen; MTProto unreachable. The live photo message itself proves the Orchestrator holds a working authenticated client elsewhere (not reachable from here), so the В«РїРѕСЃРјРѕС‚СЂРё СЃРІРѕР№ РєРѕРґВ» message was not sent and no `source_code`/`read_source_code`/`deep_diagnostics` journal lines exist (counts 0 since restart). This is an access prerequisite, not a candidate defect; no mock is reported as live. Substitutes on the deployed checkout: exact candidate identity, deployed tests above, and the live edit turn above.

## Live source-reader turn (19:53:27вЂ“19:59:23 UTC) вЂ” rejected with `tool_not_active`

- Ingest: `smart_messages` id 2452428в†’ next, `tg_message_id=25`, 19:53:27, text В«Р‘РѕС‚, РїРѕСЃРјРѕС‚СЂРё СЃРІРѕР№ РєРѕРґ: РєР°Рє СѓСЃС‚СЂРѕРµРЅ СЃРµСЂРІРёСЃ image_generation?В»; `ingestion_live success`; `DIRECT_TRIGGER trigger_type=keyword addressed=True`; `DECISION_COMPLETE action=reply reason=question`; run `60bd1829c6cd4243a5e204a23d143ae2`.
- `L1_PLAN` 19:58:06.341: `action=reply response_act=explanation extent=detailed capabilities=source_code tools=read_source_code latency_ms=15654 finish_reason=stop`.
- 19:58:06.410 `L1_CAPABILITY_REJECTED capability=source_code reason=tool_not_active`; no `read_source_code` `TOOL_CALL_START/COMPLETE`; instead `execute_web_search` ran (ok, 6791 chars); `[direct-exec] simple chain done steps=2 ok=1 limitations=1`.
- Delivered: `mca_bot_outputs 2163`, `tg_message_id=26`, 19:59:23, `direct_reply`, `delivered`; answer says the code reader failed and gives only generic external architecture (HTTP service/queue/PNG, DALLВ·E/Stable Diffusion), no project files, no commit.
- Live gate probe (same venv/hot config): `SOURCE_READ_ENABLED=True`, `read_source_code_enabled()=True`, `active_tools_for_chat` = 17 tools incl. `read_source_code` and `inspect_runtime`, `capability_registry.resolve("source_code")` = `ready/announced`, `resolve("deep_diagnostics")` = `ready/announced`.
- Contradiction: the capability layer now reports the tool active, but the turn-time resolution rejected it. The 2.58.292 announced-snapshot union (`authoritative = fetched | turn_announced`) did not prevent it in this live path; the rejection is the `resolve_capabilities` "known capability without active tool" branch (`services/direct_capabilities.py:140`) or the post-hoc drift branch (`direct_chat_service.py:10038`). Same production class as the 2.58.276 incident the release targeted. No `tool-state resolve failed`, no `unknown_tool_argument`, no `inspect_runtime` use.
- `image_reservation` / budget unchanged: chat rows still 0; edit remains unmetered in `legacy`/`budgets_off` mode (image_calls: chat 2026-12-01 = 1; global 2026-12-02 = 1 at 19:15:04).

## Non-blocking observations

- Vision-readiness race cost ~5m40 of the ~7 min latency: analysis was already `success` at 19:39:55 but the turn saw `analysis=pending` at 19:40:10 and deferred; the `vision.pending_intent` job `ce110a79вЂ¦` remains queued (deadline 20:10:10) though the turn already continued.
- `memory.topics.consolidate` jobs interrupted by the restart produce `worker_lost` takeover incidents (ERROR) and requeue up to 3 attempts; code area untouched by 2.58.292.
