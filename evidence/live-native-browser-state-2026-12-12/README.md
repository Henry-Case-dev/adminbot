# Live native browser — authorized «Тестовая» tab (2026-12-12)

- **Fresh `tabs.list`:** `tab_f9869023-8d63-40f4-aa2e-7c8718500511` = foreign EGE bot `#8565773543` («Базовичок», `@rudenko_math`); `tab_da89084a-242e-4904-92a3-2d520b8c2d2c` = target `#-1005778012842`, title «Тестовая», 4 members. The target is the existing authorized tab; no new tab was opened for this check.
- **Account:** LightBaller (`@LightNight35`, id `9191771888`) — verified from the rendered send-as avatar and the "You" messages, not from a cached snapshot.
- **Target bot:** our `@PERMsoc_bot` (the chat contains `/shop@PERMsoc_bot` and the bot's messages). The EGE bot `@rudenko_math` is foreign; it was not interacted with.
- **Fresh evidence:** `01-testovaya-authorized.png` (viewport screenshot after `wait({text:"Тестовая"})` met, page loaded, composer present and focused; no message sent).
- **Earlier false negative — root cause:** the target tab was evaluated while Telegram Web was still showing its initial login/loading shell before the persistent session restored and the chat loaded; the agent had also navigated the foreign EGE bot tab to `/a/` and had opened a new tab by default instead of first reusing the existing target tab. Auth was never lost. The fresh `tabs.list`/screenshot/DOM prove the authorized target tab.
- **No** profile reset, cookie clearing, new login, or new Telegram tab. The target tab is reused by its actual tabID.
