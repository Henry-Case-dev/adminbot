# Owner hotfix — MODEL-ROUTING-UX-01 / probe + LLM runtime (2026-12-02)

Binding owner report 1: in production, «Проверить» in a service-model card shows «неизвестный блок».

Owner-identified cause of report 1:
- `services/llm_probe.py` `KNOWN_BLOCKS` / `_LLM_BLOCKS` lacks the new service connections.
- `_BLOCK_SAVED_KEY` lacks the primary/reserve service model keys.
- `probe_block` rejects new blocks before any provider call.

Required fix (targeted, no new epic/refactor/limits):
- Integrate probe with MODEL-ROUTING-UX-01 architecture; prefer the canonical connection registry and existing resolver over more independent lists/hardcodes.
- Cover primary + reserve, service + reserve, arbitrary reusable connections, individual task assignments + reserves.
- Saved API key must work without re-entering; pre-save probe only if the UI supports it.
- Show real provider errors; no false success on empty response, API error, or silent model switch.
- Verify the configured service model `nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter and actual service-task routing. Do not change saved settings/keys.
- Real browser + server API checks, not only isolated tests/button presence.
- Deliver as the nearest production hotfix, without waiting for EPIC-LIVING-PERSONALITY; continue the queue.

## Addendum 1 (owner, 2026-12-02): LLM transport lifecycle + capability detection + lag observation

Owner-confirmed production facts: after configuring the service model through OpenRouter, real logs show requests to `https://openrouter.ai/api/v1/chat/completions`, despite the UI «неизвестный блок» error. Separate defect in `LLMClient`:

- `ReadError` on the OpenRouter request.
- `LLM request retry, attempt=1/3`.
- `RuntimeError: Cannot send a request, as the client has been closed` at `services/llm_client.py:1883` `_post`, reached from `services/mca_experience_jobs.py:3115` `_semantic_llm_call`.

Required (same hotfix, no new task):
1. Fix the root cause of the httpx.AsyncClient lifecycle: shared/pooled clients, concurrent use, close and recreation, network-error handling, retries, configuration change (key/base/model switch), and the actual fallback chain between service, service reserve and main model. The exception must not be masked with another try/except.
2. Verify real context-window capability discovery for `nvidia/nemotron-3-ultra-550b-a55b:free` and `z-ai/glm-5.3-flash-uncensored`. The current `planning_window=1000000` is an unconfirmed estimate; replace it with dynamic discovery or an honest unknown, never artificial fixed limits.
3. Record the recurring `experience.fresh_stream_lag`: lag_rows=1757851, pending_rows=0, lag_source=cursor_distance, threshold=500. Check whether the actual lag computation is correct and whether it can falsely block experience processing. If it is an independent defect, update the existing memory/experience task instead of inflating this hotfix.

Constraints: do not change the owner's saved connections; no artificial limits, budgets or restrictions. Confirm with real requests that the service model, its reserve, and recovery after transport errors work. Ship as the nearest production hotfix and continue the queue.

## Addendum 2 (owner, 2026-12-02): AR-C5 F1 must stay semantic

Keep «Бот, нарисуй» and the existing direct generation path. The command must not force the request to be image-only: the bot must semantically understand the full request, context, attachments, addressees and required additional actions. Determining composition through keyword lists, regular expressions or hardcoded language constructs is prohibited. A simple request runs directly; a complex one goes through universal Action Runtime composition regardless of wording or the presence of an explicit generation command. Verify that the AR-C5 F1 fix does not violate this principle; do not create a separate task or a full new review cycle.
