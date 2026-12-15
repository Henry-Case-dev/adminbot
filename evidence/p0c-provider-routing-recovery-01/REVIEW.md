# Independent review — P0C-PROVIDER-ROUTING-RECOVERY-01 (final)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d843cea64ffe32iIqmv0K06UCf` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-p0c` at evidence HEAD
> `2f73decc858b5f1537b06a34e666329c5eca5e3b`.

## Verdict: APPROVED / READY_TO_SHIP (controlled deployment)

**Exact product candidate:** `5cba24c79104959e22ee6c0572eb35c30c82172e`
**Reviewed evidence HEAD:** `2f73decc858b5f1537b06a34e666329c5eca5e3b`
(branch `fix/p0c-provider-routing-2026-12-16`, base `4e3eee74f`)
**Recommended `review_ref`:** `evidence/p0c-provider-routing-recovery-01/REVIEW.md`

## Blocker closure verified

- `services/llm_probe.py:299-313,357-366`: central configured-purpose
  capability guard in `probe_openai(kind="chat")` returns `ok=False`,
  `status="unsupported_capability"`,
  `error_category="unsupported_capability"`, `error_code=reason`,
  `capability_reason=reason` **before** any HTTP client/post to
  `/chat/completions`.
- `services/llm_probe.py:375-378`: embeddings branch not blocked, same endpoint
  usable for configured embedding purpose.
- `services/llm_probe.py:601-610`: `probe_block` delegates to `probe_openai`
  without duplicate guard and propagates capability/taxonomy fields.
- `services/status_service.py:272-289`: `llm_registry()` checks
  configured-purpose chat capability for legacy `models.llm_fallback_*`,
  exposes `chat_capable`/`capability_denied`/`capability_reason`; production
  APINet fallback rejected via configured embedding-purpose evidence.
- `services/status_service.py:1438-1453`: denied fallback card bypasses network
  probe, reports honest `ok=False`/`status="unsupported_capability"` with
  category/code/reason, not healthy.
- `services/status_service.py:425-452`: `_ping_provider` propagates
  `error_category`, `error_code`, `retry_after_seconds`, `capability_reason`;
  metadata exposed at `1478-1480`.
- `tests/test_p0c_provider_routing_recovery.py:1163-1268`: regression covers
  snapshot, direct `probe_openai`, `_ping_provider` with zero
  `/chat/completions` to embedding-only fallback; main chat probe works; denied
  card fields/not healthy; embeddings probe allowed.

## Prior verified work / evidence

- F1 main/fallback/stream/summary paths, F2 shared taxonomy + circuit
  summary/stream/probe, F3 cancelled half-open probe lease release remain
  present and covered by 26 p0c tests; evidence reports extended 810 passed,
  moderation 113 passed, embeddings 85 passed with 3 unchanged base failures,
  compileall rc0.
- Evidence sanitized: config summary secret-presence booleans only; production
  log/config/route evidence no keys/tokens/private message content/provider
  request IDs.
- No owner config overwrite, version/AGENTS change or deploy performed per
  inspected evidence.

## Blocking findings

None.

## Nonblocking gaps / required before full acceptance

- Deployment/live acceptance pending for DevOps/acceptance: verify exact
  deployed ref, `/api/status` behavior, production logs show zero APINet
  `/chat/completions` calls (incl status/health probe) + expected circuit/
  cooldown recovery.
- `tests.json` Builder-bound; read-only Reviewer inspected code/tests/evidence
  but did not independently re-execute pytest; separate authorized-executor
  artifact optional if workflow requires.
- Proposed `REVIEW.md` now persisted at recommended path.

## Russian outcome

Последний блокер по `/api/status` и probe-пути закрыт: embedding-only fallback
(APINet) больше не получает `/chat/completions`, карточка честно показывает
`unsupported_capability`, обычный chat-probe и embeddings-probe сохранены. Код
готов к контролируемому деплою; полная продуктовая приёмка — после проверки
задеплоенного кандидата и журналов на отсутствие APINet chat-запросов.
