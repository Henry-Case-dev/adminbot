# ROOTCAUSE — P0 durable moderation reliability (2.58.358)

## Production facts and admin-log correlation

- Chat `-1002661910336`; target `479167456` (`@ghostsofm3`).
- Authorized obligation remained live: vote `235506abaff844579b648dc51417decb` `executed`, order `ad403a76eb6b7b47a2e2425df4504098` `delivered` v9, directive `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` `active` (`kind=moderation_deferred`, `capability=ban`, `indefinite=true`).
- At `17:28:31-33Z` Telegram delivered real join updates (`chat_member` and `new_chat_members`). The directive runner logged two runs: first `ban-permanent:479167456` applied, second `deferred-existing:ban:479167456` already-applied.
- Independent Telegram administrator-action log supplied by the owner (chat-local time, UTC+5 matches the chat's Asia/Yekaterinburg clock):
  - `22:28` (`17:28Z`) — Базовичок blocked `@ghostsofm3`;
  - `22:29` (`17:29Z`) — another administrator changed the user's restrictions, restoring rights;
  - `22:33` (`17:33Z`) — Базовичок blocked the user again.
- This matches the stored app directive/audit timestamps at `17:28:31-33Z` and the official Bot API observations at `17:33/17:38Z` and `18:01:43Z` (`left` after the external administrative lift). The stored application tables only retained the resulting membership row/status; they did not persist `ChatMemberUpdated.from`, so the initiator was not visible in the earlier app-only inspection.
- Therefore the prior hypothesis that the `kicked→left` transition was explained solely by membership-row overwrite was incomplete. An external administrator lifting the restriction is a legitimate cancellation decision. The durable moderation path had two real defects:
  1. `reconcile_deferred_obligations` used mutable membership-row observation (`_membership_was_absent`) as cancellation evidence instead of a real Telegram actor/action fact, and intermediate observation/join handlers could overwrite confirmed `kicked` with `member`;
  2. `ChatMemberUpdated` actor (`from_user`) and old/new restriction transition were not used to honor an external administrator's restriction lift. A naive "active directive always wins" fix would fight an authorized admin decision.
- The previous emergency direct `banChatMember` (without `until_date`) was applied by the owner's agent only as incident containment; it is not part of the product obligation path.

## Current production check (read-only, no repeated ban)

At `2026-12-16 18:15:52 UTC` on production `192.255.209.205` (`2.58.356`, ref `864e7a2bda60e493f7b03e5531f6545375727e6b`, PID `652470`, `ActiveState=active`, `NRestarts=0`):

- Official Bot API `getChatMember(chat_id=-1002661910336, user_id=479167456)` -> `ok=true`, `status=kicked`, `until_date=0`.
- Official Bot API `getChatMember(chat_id=-1002661910336, user_id=8802473181)` (bot) -> `status=administrator`, `can_restrict_members=true`, `can_edit_messages=true`, `can_delete_messages=true`, `can_promote_members=false`.
- Local service health `http://127.0.0.1:8000/healthz` -> HTTP `200`.
- DB: directive `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` `active`, `indefinite=1`, `effect_state=none`; order `delivered`; vote `executed`; `tg_chat_membership` target `kicked` (`updated_at=18:01:57Z`, source `bot_api_event`).
- No second `banChatMember` was sent; no monitoring/timer was created.

## Design correction

The authoritative chain is: **authorized decision → durable obligation (`action_directives`/`obligation_effects`) → existing `DirectiveRunner` execution → Telegram-confirmed result**.

- Technical loss / return with an active obligation: live Telegram state is re-read and the existing runner re-applies the approved effect; mutable membership-row observations are not treated as cancellation.
- Legitimate external administrator/bot restriction lift: a real `ChatMemberUpdated` with `from_user` distinct from the target and old→new Telegram status/permissions proving the restriction was removed cancels matching active obligations (`reason=external_admin_lift`, real actor recorded in the existing `action_directive_audit`). Later reconciliation/return does not resurrect it.
- Voluntary target exit/join (`from_user == target`) never cancels an obligation; return re-applies with original term.
- Expiry, authorized reverse action, supersession, restart/idempotency remain on the existing directive/effect paths. No new scheduler, guard layer, hardcoded target, schema change or LLM call is introduced.
