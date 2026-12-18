# BROWSER-USE-CAPABILITY-01 — Builder report

**Product code commit:** `7a9f8ca75afb46dac25c22922f9581f38fefd447`
**Semantic-harness commit:** `bce6b83a8a83351211f6e566f7c453f9ed3a79aa`
(tree `2badc1e84a63bdced0d757cf340b9902d02f6efe`)
**Base:** `ebba4dcd5` (production 2.58.364 + LP closure)
**Branch:** `feature/browser-use-capability-01`
Production/app version and authorial prompts/personality were not changed.

## Implemented outcome

Minimal universal headless-Chromium browsing capability integrated through the
existing architecture:

- `services/browser_use.py`: one lazily-started shared Chromium process
  (Playwright) reused across calls; one fresh incognito `BrowserContext` per
  chat session (no persistent profile/cookies, service workers blocked,
  downloads disabled, popups not persisted). Operations: `open`, `text`
  (visible page/DOM text), `elements` (accessible roles/names/selectors,
  links, forms, `img src`), `scroll`, `click`, `fill`, `press`, `screenshot`
  (viewport/full-page/element, PNG/JPEG), `analyze` (existing Vision),
  `close`. Chat-scoped sessions with idle cleanup and full shutdown cleanup.
- `services/capability_catalog.py`: one canonical `CapabilityDeclaration`
  (`capability_id="browser_use"`, `tool_name="browser"`, external_read,
  composable, truthful runtime availability `available()` requiring
  Playwright + Chromium executable). It synchronizes into existing
  tool_schemas, direct_capabilities, action_policy, capability_registry,
  tool_result and self_capability_truth — Planner/Writer/SelfModel see the
  contract automatically; no authorial prompt list or second registry.
- `services/universal_capabilities.py`: thin capability handler; publishes
  typed Artifact/Media outputs and records the fresh artifact in
  `ctx.turn_fetched_media_ids` for external-media grounding.
- `services/direct_execution.py`: existing simple/adaptive composition can
  bind a browser `screenshot` artifact to `send_media` (same path as
  fetch_media→send_media); no new executor/agent/planner/scheduler.
- `services/postgen_vision.py`: small generic `analyze_image_bytes` entry to
  the existing MCA-19 Vision pipeline/state/validator (shared by post-gen and
  browser screenshots; no second Vision pipeline).
- `bot.py`: existing shutdown closer releases browser/contexts.
- Screenshots persist through existing `media_artifacts` with
  `origin="web_screenshot"` (distinct from chat_history/current/reply,
  external_download/external_link/web_search and generated_image), are sent by
  existing `send_media`, and can be analyzed by existing Vision.
- Network isolation reuses existing SafeFetcher + EgressGuard: URL precheck
  and per-request `safe_fetch.aguarded_target(..., trusted=False)`, Chromium
  launched with loopback EgressGuard proxy and no loopback bypass;
  non-HTTP(S) schemes blocked; `data:`/`blob:` only as non-navigation
  subresources; localhost/private/link-local/metadata/CGNAT/credentials-in-URL
  refused; no host files, secrets, production cookies or authorized Telegram
  profile are exposed. CAPTCHA/login/paywall are never bypassed; HTTP errors
  and blocked/unreachable sources return truthful errors and never substitute
  an unrelated image.

## Verification

- `evidence/browser-use-capability-01/targeted-tests.txt`: **196 passed**
  (new capability suite 15 tests + prompt audit + tool schemas + identity/media
  source-grounding regressions + Action Runtime contract/e2e/authorization;
  one pre-existing unrelated node excluded — see below).
- `evidence/browser-use-capability-01/browser-use-tests.txt`: **15 passed**
  standalone new suite.
- New deterministic/integration tests cover: catalog/registration/self-model/
  L1 context; schema + free-task/loop and simple derivation; blocked URLs
  (localhost, private, metadata, DNS-to-loopback, file/ftp/credentials);
  route guard for non-http/private/data/blob; fresh incognito cookies and
  chat isolation; real public static + dynamic-JS page (example.com `/s.js`),
  MDN can-store fetch-rendered DOM with role/name fill+press+click filtering,
  real link follow, real scroll, W3C ARIA table element screenshot; viewport
  PNG / full-page JPEG / element PNG validation, media_artifacts persistence,
  send_media delivery with real bytes + role origins, real public image
  download/send; Action Router composite screenshot→send_media→Vision via
  typed bind; search-first composite (existing execute_web_search → browser →
  send_media) via `run_tool_phase`; unavailable 404 source + blocked source
  no-substitution and preserved intentional history resend; periodic public
  page check through existing durable free-task directive scheduler; browser
  process reuse/idle cleanup/shutdown; unavailable runtime honesty.
- `evidence/browser-use-capability-01/real-model-semantic.json`: real product
  model (`nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`) in
  isolated populated virtual Telegram simulator: **4/4 PASS** on final
  candidate — interactive public-page fill/click/read, screenshot capture +
  `send_media` delivery with real bytes/origin, blocked localhost honest
  refusal/no image, and periodic browser screenshot check executed by the
  existing durable task scheduler. Raw failed/stochastic attempts are recorded
  in `attempts.json` and `real-model-command.txt`.
- `evidence/browser-use-capability-01/samples/` + `samples.json`: real public
  page screenshots (example.com viewport PNG, full-page JPEG; W3C table
  element PNG) with sizes/dimensions/SHA-256.
- `git diff --check` and Python compilation clean.

## Unrelated pre-existing failures observed

Not caused by this change (files/contracts untouched or already failing on
base): `test_action_runtime_authorization.py::test_only_known_tools_declare_chat_scope_claims`
(`read_source_code` declares `target` in base), Settings field count pin
(479 vs 478 in `test_decision_making_round1026` /
`test_telegram_reactions_round1026` / `test_tool_coordinator_round1026`),
`test_checkup_contract::TestB1PromptTelemetry`, existing `mca20`/`asap5_w3`
nostalgia/tool-loop repeat tests and two `test_self_capability_truth_natural_01`
stub signature tests. The prior broad base-identical list is at
`evidence/shop-universal-agency-01/base-identical-failures.txt`; affected
schema-count tests were updated for the new canonical 32nd tool and pass.

## Honest gaps

- **Live Telegram «Тестовая»** was not executed: the container has no
  authorized Telegram test profile, and existing `tools.telegram_e2e` gateway
  reports `endpoint_stale` / no listener (`telegram-e2e-status.json`). No live
  Telegram delivery is claimed; browser screenshot delivery was verified
  through existing `send_media` with the virtual Telegram transport preserving
  messages/media. See `telegram-gap.md`.
- **Real Vision provider call** was not invoked in acceptance; screenshot bytes
  are verified to pass through the existing Vision adapter/validator/pipeline
  with the provider boundary isolated. Existing Vision tests remain green.
- **Production Chromium prerequisite:** capability availability is honest and
  gated on Playwright + a Chromium executable. The checked production host has
  Playwright Python but no system Chromium or cached Playwright engine at the
  time of this task; deployment must install the engine
  (`playwright install chromium --with-deps`, or set `BROWSER_EXECUTABLE_PATH`
  / system chromium). Until then the capability is honestly reported disabled
  rather than failing silently.
- **CAPTCHA/login/paywall** are not bypassed by design; pages that require
  them are returned as real loaded/error pages with truthful status and no
  credential/profile reuse.
- Periodic real-model phrasing is semantic: one stochastic attempt was
  classified as a managed_service task checkout instead of a free periodic
  task (recorded in `attempts.json`); the natural browser screenshot periodic
  request passed and the deterministic scheduler test verifies exact behavior.
