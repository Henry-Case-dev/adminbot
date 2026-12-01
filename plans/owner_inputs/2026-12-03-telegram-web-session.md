# Owner input — authenticated Telegram Web session exists (2026-12-03)

Owner statement: the OpenCode embedded browser currently has an authenticated Telegram Web session with the «Тестовая» chat visible (history and composer present). Before declaring an external blocker, agents must establish why they did not use it.

Facts verified by the Orchestrator:
- `browser.tabs.list()` shows one tab: `https://web.telegram.org/a/#-1005778012842`, title «Тестовая».
- In-page state: no QR canvas, no phone login form, composer present, chat header «Тестовая» → the account is authenticated in this context.
- The agents' earlier Playwright/Brave runs used a different profile (the `browse` extension had zero tabs, and Playwright runs used temporary profiles), which is why they saw a QR screen. This is a transport/profile mistake, not a server-side revocation.

Binding requirements:
1. Fix ADMINBOT-TELEGRAM-E2E-01 infrastructure, not a new epic: browser transport as a first-class fallback executor of the permanent runner; Telethon remains preferred when reachable.
2. Use either a persistent browser context or the standard connection to the existing browser. A new isolated context must never be treated as proof that the account is logged out.
3. Persist the dedicated test-account browser profile outside the repository, temporary worktrees and cleanup directories, including cookies, localStorage, IndexedDB and any other auth data. Never delete or reset the existing authenticated profile.
4. Verify auth persistence across independent tool runs and after a normal browser restart, without disturbing the live session.
5. Never export auth secrets into LLM context, Git, reports or logs.
6. Record the usage and preservation rules in the project skill and permanent project rules.
7. Finish the real image-edit E2E and continue the queue; do not declare a Human Gate before checking the existing authenticated session.
