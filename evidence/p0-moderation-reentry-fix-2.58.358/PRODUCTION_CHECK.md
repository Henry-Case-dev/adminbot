# PRODUCTION_CHECK — 2026-12-16 18:15:52 UTC (read-only)

Host: production `192.255.209.205`, working tree `/var/www/admin_bot`.
Deployed code: `2.58.356`, ref `864e7a2bda60e493f7b03e5531f6545375727e6b`.
Systemd: `ActiveState=active`, `SubState=running`, `MainPID=652470`, `NRestarts=0`, started `2026-12-16 16:27:31 UTC`.
Local health: `GET http://127.0.0.1:8000/healthz` -> HTTP `200`.

## Official Telegram Bot API (direct from production host, token omitted)

- `getChatMember(chat_id=-1002661910336, user_id=479167456)` -> `ok=true`, `status=kicked`, `until_date=0`.
- `getChatMember(chat_id=-1002661910336, user_id=8802473181)` -> `ok=true`, `status=administrator`, `can_be_edited=false`, `can_restrict_members=true`, `can_delete_messages=true`, `can_edit_messages=true`, `can_pin_messages=true`, `can_promote_members=false`.

No `banChatMember` or `unbanChatMember` was sent in this check. The previously applied prohibition remains active in Telegram; no repeat ban was performed.

## Durable state (read-only SQLite query)

- `tg_chat_membership(chat_id=-1002661910336, user_id=479167456)`: `status=kicked`, `is_member=0`, `source=bot_api_event`, `updated_at=2026-12-16 18:01:57 UTC`, `generation=68`.
- `action_directives`: `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` -> `state=active`, `indefinite=1`, `capability=ban`, `effect_state=none`, `deferred_reason=reconciled_applied_guard`, `target_user_id=479167456`, `order_id=ad403a76eb6b7b47a2e2425df4504098`, `vote_id=235506abaff844579b648dc51417decb`.
- `shop_votes`: `235506abaff844579b648dc51417decb` -> `state=executed`, `effect_state=applied`, `execution_ref=reconciled:ban:479167456`.
- `shop_orders`: `ad403a76eb6b7b47a2e2425df4504098` -> `status=delivered`.
- `action_directive_audit`: create at `09:37:04 UTC`; join events/step completions at `17:28:31-33 UTC`; no later correction/cancellation.
- Journal `18:00 UTC–18:15 UTC`: no moderation errors/exceptions for the target or directive; service health active.

## Interpretation boundary

The admin-action log supplied by the owner (`22:28/22:29/22:33` chat-local = `17:28/17:29/17:33 UTC`) identifies a legitimate external administrator lift at `17:29Z`, followed by the bot's confirmed re-ban. Stored app data did not persist raw `ChatMemberUpdated.from`, so this actor came from the independent Telegram admin log, not from an invented reconstruction.
