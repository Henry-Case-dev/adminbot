# Owner instruction — ADMINBOT-TELEGRAM-E2E-01 (2026-12-02)

Source: owner message in the current session, 2026-12-02. Binding.

## Test account

- Dedicated Telegram account **LightNight**, username `@LightNight33`, phone `+905341096661`.
- Already logged in on the owner's phone and already in the test group «Тестовая».
- Bot API chat id `-1005778012842` (raw peer `5778012842`).
- LightNight is an administrator of the test group.
- The phone-number access was time-limited (~5 min); MTProto direct from this host timed out 6 times, so the owner authenticated the account in Telegram Web by QR. The Web session works.

## Required infrastructure

1. One-time MTProto/Telethon authorization where the network allows it, with the session stored outside the repository and temp worktrees.
2. A permanent, reusable Telegram E2E runner (Telethon or equivalent single harness) with primitives:
   - send text, photos, albums, video, documents, voice;
   - reply to a specific message/attachment, edit messages, press inline buttons, vote in native polls;
   - receive messages/results, wait for asynchronous completion;
   - correlate requests, responses, artifacts, logs and DB records;
   - delete own test messages;
   - compose arbitrary multi-step scenarios.
3. Do not hardcode the runner to the current two tests; it is permanent infrastructure for future Adminbot features.
4. Use `config/test_environment.py` as the canonical test-group identity.
5. Complete the missing AR-C3 2.58.288 real E2E: generate, original photo, reply-to-photo edit, original image reference, correct reply delivery, artifact/ledger/reservation/quota, no duplicate send/debit.
6. Then use the infrastructure for the rest of ACTION-RUNTIME, Stars and EPIC-LIVING-PERSONALITY.
7. Create `.opencode/skills/adminbot-telegram-e2e/SKILL.md`.
8. Add to canonical `AGENTS.md`: agents must run Telegram E2E themselves; no owner requests to send messages, photos, press buttons or check results. Distinguish real Telegram E2E from integration/mock tests. Do not create a second dev harness, a dedicated always-on LLM tester, excessive requirement maps or bureaucracy.
9. Security: session and secrets outside repo/logs/reports; restrict the client to the test group; check numeric chat id; no test messages to owner chats; no global Adminbot admin rights for the test account; no production bypass; no real Stars without separate permission; financial scenarios in official Telegram test environment; destructive fault injection on an isolated stand; respect FloodWait; detect revoked sessions and re-auth safely.
10. Do not use the owner's main account. Do not terminate existing test-account sessions or change its security settings.

## Current execution notes

- MTProto direct is blocked from this workstation (timeouts; no local proxy). Web QR auth is the temporary transport; the permanent Telethon session still needs a reachable MTProto path/proxy.
- AR-C3 generate path passed in «Тестовая»; edit returns honest `references_unsupported` because the configured provider has no reference support. A reference-capable provider is an external product/config decision.
- Owner provides technical access once, not QA.
