# Release 2.58.289 — delivery evidence

- Candidate: `47ca9e6c5e66ae6963bb27bd09fce056023fe4fb` (tree `3dc8622c45a32ef82939f9953f24b7b1509ea975`)
- Base: `e10582249745b68bb218c40dbb0fe3cd067a977d` (2.58.288)
- Review: `plans/reports/release-2.58.289-review.md` commit `991988e6c` — APPROVED_FOR_DEPLOY
- Assembly: `plans/reports/release-2.58.289-assembly.md` (9 reviewed files byte-identical to the approved probe `e98550b8` and llm-client `414bd5ed` candidates; 5-file / 9-occurrence version-only bump; no third paths)

## Deployment

- Branch `release/2.58.289` pushed without force; remote ref exact; `git fetch` + ancestry check + `git merge --ff-only` → 15 files, +1911/−187.
- Production HEAD/tree exact; `APP_VERSION=2.58.289`; `.deploy/release.json` stale pre-existing (2.58.275), identity proven by HEAD + tree + version + `/healthz`.
- `/healthz` local and public 200/2.58.289; `/api/health` 200; `/api/status` local 200, public 401 by TMA-auth contract.
- Unit active, MainPID 2566252, NRestarts 0, ExecMainStatus 0; restart 2428 ms graceful (`Polling stopped`, drain in_flight=0/cancelled=0, sqlite closed), no SIGKILL.

## Journal

- After deploy (2290 lines): 5 tracebacks, all pre-existing classes (mca_experience wait_for timeouts, initiative_observer truncated_reasoning); 2 baseline ERROR (anticliche/wikipedia); 0 × HTTP 500; 0 ImportError.
- `Cannot send a request, as the client has been closed` = 0 and `RuntimeError` = 0, versus the 2.58.288 baseline window with 8 and 8.

## Disk

- `/` 99G, 54G used (58%), 40G free before and after; `disk audit` 19.5 GiB (db_backup 1, deploy_backup 2 with keep=2); `cleanup --apply` deleted 0; agent temp files removed.

## Live UI (both required tools)

- Playwright 1440×1200: service card shows `nvidia/nemotron-3-ultra-550b-a55b:free · openrouter`, badge «настроена»; «Проверить» → «OK 200 · 1479 мс»; reserve sub-block «Не настроен» → «не задан base_url»; «неизвестный блок» absent.
- Browser Use independent click: «OK 200 · 1199 мс»; reserve «не задан base_url»; same chain; no unknown block.
- HTTP equivalent `POST /api/llm/test`: `service_primary` → ok, requested=returned model; `service_reserve` → `not_configured` «не задан base_url». No secrets or foreign endpoints in logs (`llm_probe` silent by R17, no `sk-or-`, no bearer).

## Real provider and fallback

- `POST https://openrouter.ai/api/v1/chat/completions` with the saved service key: 200, 2058 ms, requested=returned `nvidia/nemotron-3-ultra-550b-a55b:free`, finish_reason=stop, usage 17/41 (37 reasoning), cost 0, no key in body.
- Read-only chain: `task_call_kwargs("mca.experience")` → role service; service.primary → answers.primary → answers.reserve. Owner's service_reserve is not configured, so that leg is inactive in runtime (honest).
- Real fallback observed in the journal 11:26:24–11:26:31Z: openrouter finish_reason=length → nano-gpt 200 → apinet 200, three `LLM request OK`, no closed-client error.
- Transport probe on the same LLMClient with an unreachable endpoint: first call, warm-pool retry, concurrent calls and a call after `close()` all raise `LLMTransportError`; double `close()` fine; 0 `RuntimeError`.
- Payload-only probe: invalid key → honest 401 error, no false success; `ftp://` → `not_configured`.

## Context capability truthfulness

- Production really fetches the OpenRouter catalog (200, 472 models, 152 ms): `nvidia/nemotron-3-ultra-550b-a55b:free` provider-verified 1,000,000 / 65,536.
- `z-ai/glm-5.3-flash-uncensored` is provider-verified from the nano-gpt catalog: 1,048,576 / 32,768 (machine catalog exists, so honest-unknown would be wrong here).

## Limitations

- N-1 (material, tracked as `PROBE-REASONING-EMPTY-01`): the probe uses `max_tokens=32`; for the reasoning service model 4/9 raw calls returned `content=null` with `finish_reason=length`, so the button can intermittently show `empty_response` on a working model. No false success; all acceptance-window probes were green. Fix queued for 2.58.290.
- `service_reserve` is not configured by the owner, so the real reserve leg cannot be exercised.
- A true transport failure through the service path was not induced (it would require changing owner settings); proven in-process on the same client plus the real multi-leg fallback from the journal.

## Rollback

Code-only: `git reset --hard e10582249745b68bb218c40dbb0fe3cd067a977d` + `systemctl restart admin_bot`; verify `/healthz` 2.58.288, unit active, `user_version` 51. No migrations/DDL/data/prompt/media changes; `.env` sha16 `a490fc0c814143a7` unchanged.
