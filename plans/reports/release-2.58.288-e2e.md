# Release 2.58.288 — real Telegram E2E (AR-C3 media produce/deliver)

Date: 2026-12-02 (local UTC+12), production 2.58.288 @ `e10582249`.

## Authentication / environment

- MTProto/Telethon direct connection from this workstation failed: 6 consecutive `TimeoutError`, `ConnectionError: Connection to Telegram failed 5 time(s)`. No local HTTP/SOCKS proxy is listening (checked 2080/1080/7890/10808/9050). The test account is not reachable over direct MTProto from this host.
- Temporary fallback used: Telegram Web (`web.telegram.org/a/`) in the OpenCode browser, logged in as the dedicated test account **LightNight** (`+905341096661`) by the owner via QR.
- Verified identity in the Web client: LightNight; chat «Тестовая» (`-1005778012842`, supergroup, 3 members: owner, bot, LightNight).
- The bot is **Базовичок** (`@PERMsoc_bot`).

## Generate E2E — PASS

- Sent: `Бот, нарисуй красный круг на белом фоне` at 20:27 local.
- Bot replied with **exactly one photo** at 20:28; no duplicate photo.
- Ledger (`local_database.db`, `mca_bot_outputs`): output_id **2145**, chat_id -1005778012842, `content_ref=artifact:art_df9b3506e38ac3b0cc1e1410781c7fb7`, `tg_message_id=10`, `output_kind=media_caption`.
- Asset (`mca_media_assets`): `asset_id=art_df9b3506e38ac3b0cc1e1410781c7fb7`, `size_variant=artifact`, `content_hash=7a9bb645cd0c3940bca0a228a330b6bcb2860919fbd2cf7b343fb9f7c9a6cede`.
- File: `var/image_artifacts/art_df9b3506e38ac3b0cc1e1410781c7fb7.png`, 527740 B, sha256 exactly `7a9bb6…6cede` — equals the asset hash.
- Quota (`worker_budget`): chat `-1005778012842` `image_calls=1`; global `image_calls=3` (baseline 2) — exactly +1.
- `image_reservation`: no row for this chat. The effective path is the legacy/consume mode (budgets master/kill-switch configuration or fail-open), so the reservation journal is not used; the soft quota counter is updated once. No duplicate call or debit was observed.
- `mca_events`: `image_generate` success for the chat at 1796113699.

## Edit E2E — HONEST UNSUPPORTED (provider capability gap)

- Replied to the bot photo (message id 10) with: `Отредактируй это изображение: сделай фон синим` at 20:29.
- Bot replied with text at 20:30: "Редактировать картинки не могу — модуль не подключён…" (paraphrase of `references_unsupported`).
- Code path: `tool_router._edit_image` resolves `image_capabilities.resolve_capabilities(provider, base_url, model, operation=edit).references_available`; for the configured provider it is 0/None, so the tool returns `{"status":"error","reason":"references_unsupported"}` before any provider call. This is the designed COMP-13 honest fallback; no text-to-image was presented as edit.
- No `image_edit` event, no artifact, no ledger row, no extra `image_calls`; no duplicate or debit.
- To pass a real edit E2E, production needs a reference-capable provider (base URL/model/key whose `references_available >= 1`). This is an external configuration/product decision, not a code defect in AR-C3.

## Observation (non-blocking)

- A plain prompt `Сгенерируй изображение: красный круг на белом фоне` produced a text SVG code block, not a photo, at 20:26. The documented explicit command `Бот, нарисуй …` correctly invoked `generate_image`. This is model phrasing behaviour, not the C3 delivery contract; note for prompt/L1 quality, not a C3 blocker.

## Cleanup / limits

- Test messages remain in «Тестовая» temporarily (user prompts, bot SVG text/photo/refusal) as visible evidence; they can be deleted after the report is accepted. Bot photo artifact remains in the bounded `var/image_artifacts` store (keep=500).
- No second bot, fake webhook or mock was used for the real path. MTProto remains unavailable from this host; Web QR is the temporary transport. Full Telethon runner still needs a reachable MTProto path (proxy/VPN) or a host with Telegram TCP access.

## Verdict

Generate produce→deliver→ledger→artifact→quota is proven in the real test chat. Edit is **not** proven end-to-end because the configured provider does not support reference edits; the code correctly returns `references_unsupported`. AR-C3 code is delivered and safe, but the edit acceptance remains a provider-configuration gap.
