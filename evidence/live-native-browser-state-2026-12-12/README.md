# Live native browser — authorized «Тестовая» tab (2026-12-12)

- **Fresh `tabs.list`:** `tab_f9869023-8d63-40f4-aa2e-7c8718500511` = foreign EGE bot `#8565773543` («Базовичок», `@rudenko_math`); `tab_da89084a-242e-4904-92a3-2d520b8c2d2c` = target `#-1005778012842`, title «Тестовая», 4 members. The target is the existing authorized tab; no new tab was opened for this check.
- **Account:** LightBaller (`@LightNight35`, id `9191771888`) — verified from the rendered send-as avatar and the "You" messages, not from a cached snapshot.
- **Target bot:** our `@PERMsoc_bot` (the chat contains `/shop@PERMsoc_bot` and the bot's messages). The EGE bot `@rudenko_math` is foreign; it was not interacted with.
- **Fresh evidence:** `01-testovaya-authorized.png` (viewport screenshot after `wait({text:"Тестовая"})` met, page loaded, composer present and focused; no message sent).
- **Earlier false negative — original interpretation, subsequently qualified:** the earlier agent attributed the result to Telegram Web's initial login/loading shell and premature evaluation, together with selection of the foreign bot tab and creation of an additional tab. The successful fresh inspection proves authorization at that inspection time. It does not prove that authorization was never lost, that a transient shell caused every earlier result, or that the profile survives Docker/container replacement.
- **No** profile reset, cookie clearing, new login, or new Telegram tab. The target tab is reused by its actual tabID.

## Follow-up after the owner's Docker restart report

The owner reported a QR tab and another tab showing `Telegram [Inactive]` / `Many logins. So conflict. Please, keep only one tab open during login.` This is an observed tab-conflict report, not proof of logout or a demonstrated persistence failure mechanism. The previous blanket resilience claim is withdrawn.

Fresh top-level discovery on 12 December returned only `tab_f9869023-8d63-40f4-aa2e-7c8718500511`, generation 14, `/a/`, title Telegram. Fresh DOM showed a loaded account/chat list including LightBaller and «Тестовая», no composer, no detected login form or conflict marker. Opening the existing «Тестовая» chat-list link in that same tab produced `/a/#-1005778012842`, title «Тестовая» and a visible composer (`wait` met in 131 ms). No new tab, reload, login or message was sent. Fresh DOM subsequently exposed account send-as `data-peer-id=9191771888`; bot-message avatars exposed `8802473181`, whose canonical username binding still requires an independent trusted check before new test effects.

Screenshot `02-native-recovered-existing-tab.jpeg` records this recovered chat surface. It establishes current Native availability only. Docker restart, container recreation, independent Chromium authentication, profile persistence and transport switching remain unverified in this evidence.
