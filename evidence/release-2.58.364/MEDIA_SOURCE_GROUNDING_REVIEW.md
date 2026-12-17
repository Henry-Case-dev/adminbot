# MEDIA-SOURCE-GROUNDING-01 — independent reconciliation and visual review

Task: `MEDIA-SOURCE-GROUNDING-01` (P0, parent `EPIC-LIVING-PERSONALITY`).
Deployed candidate: `e3ec7c4a1cc47c48b44fda8febbbdf1c1c606484` (product `9d58adbf5bfad876ab2284ff365ebf9f06d287fa`;
source-grounding product `f993635de260c4cc5973ba60d95f6b68351e6320`), production version 2.58.364.
Independent Reviewer session: `ses_d7a323344ffel0vD7eapuwzhGa`.
Verdict: **READY_TO_SHIP**, no blocking findings.
Visual scope acceptance: **PASS** for `Telegram-чат: доставка медиа из поиска/истории/скриншота и сообщения об ошибке/источнике`.

## Verified contract

- Typed media origin: `services/media_artifacts.py` defines canonical `ORIGIN_*`/`EXTERNAL_ORIGINS` and
  `origin_for_source()`/`effective_origin()` (safe default `chat_history`); origin is preserved through
  `media_references.py` (`persist_descriptor`, `hydrate_candidate`, `ensure_artifact_for_reference`,
  `resolve_tool_media_path`).
- External request rejects history substitution: `universal_capabilities.py` (`_origin_allowed`,
  `send_media`, `fetch_media`, `_load_reply_media_to_path`) requires fresh external/current/reply media
  when `external_media_required`; missing external result returns truthful `source_mismatch`/`no_source`
  with no history image. `direct_l1.plan_requires_external_media` derives the flag only from typed plan
  fields (`web_search`, `knowledge_origin` open_world/mixed, `search_intent` required/beneficial, explicit
  URL, previous external), without phrase dictionaries or fixed history counts.
- Intentional history resend still works with `external_media_required=False`; history lookup uses the
  chat media registry, not a fixed message window. DirectChatService removes history media refs/candidates
  only on external turns; P0 delta does not alter these paths.
- Composite/tool flows preserve origin in persisted artifacts and `ar1:`/asset references; ambiguous
  references fail safely instead of choosing a random file.

## Root cause and acceptance evidence

- `evidence/identity-media-incident-364/PRODUCTION_TRACE.md` §3 records production trace `e15a…`:
  `fetch_media` failed `download_failed`, the model passed an explicit history `asset_id` `med_3bc9…`,
  baseline `send_media` lacked origin checking and delivered a photo from another branch (tg 1287268);
  latent `source=auto`/`allow_context=True` fallback had the same class of defect.
- `evidence/identity-media-incident-364/results.json` (README/verification): real model
  `deepseek/deepseek-v4.1-flash-1017-uncensored`, populated simulator: 11/11 scenarios / 50/50 checks PASS,
  including scenario 21 (external search with no result: `media_sent=[]`, no history substitution, truthful
  reply) and scenario 22 (intentional history resend of `kot-vchera.png`, bytes SHA-256 match, origin
  `chat_history`, previous-day history not a fixed count).
- Deterministic tests (`tests/test_identity_media_incident_364.py`) exercise real
  universal_capabilities/media_artifacts/media_references/direct_l1/ToolRouter/ToolContext with only
  transport/HTTP substituted; 30 tests in that file, 373 in expanded set on `f993635de`, 132 on VPS,
  63 passed combined targeted set on `e3ec7c4a1`.

## Visual/UX judgment

For the task's declared Telegram scope on deployed `e3ec7c4a1`:

- Valid external image is delivered as an actual photo with truthful text (scenarios 17–18).
- HTML stub / corrupt image are not delivered; replies explain the failure and next action without fake
  success (scenarios 19–20).
- Empty external search explicitly says nothing was sent and does not substitute an unrelated photo
  (scenario 21).
- Intentional history resend names its history source and delivers the matching bytes (scenario 22).
- Source/error messages do not expose internal JSON IDs; one free-speech mention of code `corrupt_media`
  in scenario 20 is factually accurate and non-blocking.
- Non-blocking boundaries: the exact live scenario 21 relied on removal of history references plus
  deterministic rejection tests (no explicit history asset_id call in that live turn); web-screenshot
  generation/delivery is explicitly out of scope in owner input §2; current/reply photo resend remains
  allowed by design and covered by tests.
