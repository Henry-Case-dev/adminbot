# P0D-REPLY-DUPLICATION-QUALITY-01 — reply duplication investigation and fix

## Identity

| | |
|---|---|
| Base | `4e3eee74f12f699126854d752602b107262f3a1d` (production 2.58.350 code; production file hashes match base for direct-chat files) |
| Code candidate | `1e22471bcded10ef789fd0f56f1729c352c66732` |
| Branch | `fix/p0d-reply-quality-2026-12-16` |
| Production (read-only recon) | `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`, version `2.58.350`, `admin_bot` active, `/healthz` 200 |
| Production writes/restarts/deploy | none |
| Test chat messages in production | none |

## Finding — root cause (two independent outage fallbacks, not duplicate delivery)

Production read-only correlation is in `production-correlation.json` (IDs,
UTC timestamps, hashes; raw chat content and personal identifiers are not
published). Two distinct direct-chat turns occurred to two different
participants:

- **Turn A** — source message `1283988` at `2026-12-15T19:46:39Z`, author ref
  `cd94f1a7ba69`, reply to bot message `1283731`, trigger `reply_to_bot`.
  L1 failed on NanoGPT HTTP 402 `insufficient_balance` (19:47:17Z) and APINet
  HTTP 403 `insufficient_user_quota` (19:47:22Z); deterministic L1 fallback
  ran; L2 failed on APINet 403 at 19:47:24.059Z (`[direct] LLM failed`).
- **Turn B** — source message `1283995` at `2026-12-15T19:47:42Z`, author ref
  `71b56172b024`, reply to bot message `1283994`, trigger `reply_to_bot`.
  L1 failed on the same providers at 19:47:58Z/19:48:05Z; L2 failed at
  19:48:06.884Z.

Displayed screenshot times `07:47`/`07:48` correspond to these UTC times at
UTC+12 (`19:47:24Z` → `07:47:24`, `19:48:07Z` → `07:48:07`); the chat clock
config itself is `Asia/Yekaterinburg`, so the visual clock was not treated as
UTC.

Exact phrase source (diagnostic search only): `services/smartmodule_phrases.py:223`
in the 3-phrase canonical `CHAT_ERROR_PHRASES` pool. Base
`services/direct_chat_service.py:9690` / `:9707` called
`random.choice(CHAT_ERROR_PHRASES)` in `except LLMError` / `except Exception`.
Both distinct turns independently picked the same phrase (probability 1/3 for
two draws); this is a technical outage fallback, not a model generation, cache
replay, stale context or duplicate update delivery:

- distinct source message IDs, authors, timestamps and idempotency keys;
- distinct `direct_turn_context` traces with the correct current source/reply
  author (`5a1bb5f7…` for A, `c32dc5bb…` for B);
- Writer and delivery trace events are `skipped` with empty completion — no
  successful generation was recorded;
- no answer-replay cache exists in the direct path (EVOL-031), and update
  dedup is by `(chat, tg_message_id, revision, user)`;
- bot reply IDs `1283994` and `1283996` are inferred from the contiguous
  Telegram ID gaps in `smart_messages` (bot IDs `1283987`, `1283994`,
  `1283996` absent; B's source message replies to `1283994`). This inference
  boundary existed because the old error path used best-effort `_reply` and
  did not record delivery identity.

Provider context: the same outage window repeated 402/403 errors through
19:46–20:00Z and at 20:29Z (OpenRouter 429 / NanoGPT 402 / APINet 403).
Production recovered by 20:50–20:53Z (NanoGPT chat HTTP 200 observed from
20:53Z onward). APINet used for chat completions contradicts its
embedding-only role; that provider-routing defect belongs to P0C and was not
changed here.

## Fixes (general, no phrase blacklist / identical-message ban / reply mandate)

1. **Neutral honest failure fallback** (`services/direct_chat_service.py`):
   Direct-chat provider/internal failure now uses the existing neutral
   in-character `CHAT_LLM_DOWN_PHRASES` pool instead of the aggressive
   `CHAT_ERROR_PHRASES` response path. The canon pools themselves were not
   edited or blacklisted. `CHAT_ERROR_PHRASES` is no longer returned from the
   direct-chat LLM/unexpected failure paths; ordinary dialogue and meaningful
   repetition of model-written replies are untouched.
2. **Fallback delivery identity/provenance** (`services/direct_chat_service.py`):
   `_deliver_error_fallback` sends via the existing egress-safe `_send_once`,
   captures the real Telegram `message_id`, logs `kind/tg_message_id/
   phrase_digest` (no raw text), and emits existing-contract event
   `direct_fallback_delivery` (outcome `success`/`failed`, `fallback_kind`,
   `tg_message_id`, `phrase_digest`, `phrase_chars`, `trace_id`). It does not
   write the fallback phrase to `mca_bot_outputs` as a generated answer and
   does not mark Writer/delivery as successful. A turn whose text was already
   delivered no longer appends a second emergency reply if a post-send phase
   raises.
3. **Atomic duplicate-update claim** (`services/smart_cache.py`,
   `services/response_freshness.py`, `services/direct_chat_service.py`):
   replaced the non-atomic `check_update_seen` + awaited `mark_update_seen`
   pair with a single SQLite UPSERT claim (`claim_update_marker` /
   `claim_update_once`). With the default per-chat concurrency pool (`3`)
   two concurrent copies of one Telegram update could previously both pass
   the check and generate/send twice. Compatibility fallback remains for test
   doubles without the new method; fail-open behavior is preserved.

## Verification (populated virtual chat, matrix D01)

`tests/test_p0d_reply_duplication_quality.py` drives the existing populated
virtual Telegram stand (real aiogram Dispatcher, real DirectChatService, real
L1 Planner/Writer seams, real SmartCache, real transport seam; only external
model/Telegram network simulated):

- multiple participants, rapid topic switches, bot keyword/reply/mention
  triggers, two different generated replies in a row, correct author and
  reply-parent trace binding, Writer prompt carrying the current question;
- human-to-human reply, forwarded/reposted message and unaddressed chatter
  are not hijacked (zero LLM/transport output);
- active real moderation vote stays `open`, unchanged poll/ballots while
  dialogue runs;
- model unavailable (402/403-shaped `LLMAuthError`) → one neutral
  `CHAT_LLM_DOWN_PHRASES` fallback per turn addressed to the current author's
  message, never `CHAT_ERROR_PHRASES`; `direct_turn_writer` /
  `direct_turn_delivery` remain `skipped`, `direct_fallback_delivery` records
  actual `tg_message_id`, fallback not in `mca_bot_outputs`; duplicate delivery
  of the failed update is idempotent; model recovery produces a fresh Writer
  reply and successful delivery ledger row;
- two concurrent deliveries of the same update produce exactly one
  generation/reply; Telegram `429 TelegramRetryAfter` on send is retried and
  delivers once;
- `SmartCache.claim_update_marker` atomicity under 16 concurrent claims.

Run result (scoped suite):
`313 passed, 1 warning in 43.62s` — includes new D01 suite,
`test_direct_chat.py`, `test_rlr_no_second_author.py`, `test_smart_cache.py`,
`test_evol031_smart_cache_retirement.py`, `test_p0_meme_image_only.py`,
`test_rlr_observability.py`, `test_direct_chat_prompts.py`,
`test_p0_trigger_force_l1.py`, `test_p0t_reply_target.py`,
`test_virtual_semantic_stand.py`.
`tests/test_rlr_proof_restart.py`: 4 passed.

Also observed on this candidate, in untouched files, two unrelated baseline
failures: `tests/test_outgoing_guard_round1022.py::TestSendPointsCoverage::
test_every_send_point_is_registered_or_allowlisted` (`services/shop_avatar_effect.py`
unregistered in base) and `tests/test_rlr_negative_matrix.py::test_search_unavailable_honest_evidence_and_no_sentence_dropped`
(extra `orchestrator` model step in base). Neither file is changed by this
candidate.

## Gaps / boundaries

- Telegram `update_id` is not persisted by production logs/DB; correlation uses
  source `tg_message_id`, trace_id and observed timestamps.
- Old error fallback did not store the outgoing `tg_message_id`; bot reply IDs
  are inferred from contiguous message-ID gaps. New code records the real ID
  in `direct_fallback_delivery` for future incidents.
- The exact per-turn random draw was not logged by old code; mechanism is
  proven by source + 3-phrase pool + two independent error paths, while the
  screenshot confirms identical displayed text.
- No production message was sent and no production DB/service was modified.
- Provider routing/quota recovery (NanoGPT 402, APINet chat misroute 403) is
  P0C scope; this branch relies on its separate fix for root outage removal.

## Visual / UX scope

Affected user-facing surface: Telegram direct-chat fallback message text only.
No new copy was introduced: the old aggressive fallback pool is no longer used
on DirectChat LLM/internal failure; the existing neutral in-character
`CHAT_LLM_DOWN_PHRASES` pool is reused. Rendered messages were checked in the
populated virtual chat (current recipient/reply target, short plain text,
no HTML/markup or keyboard changes); no web/Mini App surface or layout was
changed. Active vote/keyboard behavior was checked unchanged.
