# P0 incident — immediate production ban restoration `p0-incident-current-ban-01`

- **Time (UTC):** pre-checks `2026-12-16T06:38:52Z`; authorized ban `2026-12-16T06:40:30Z`; after-verification `2026-12-16T06:40:31Z`.
- **Target:** production `192.255.209.205:/var/www/admin_bot`, deployed `2.58.352` (commit `a061aacd4`), systemd `admin_bot` active.
- **Authorized object:** username `@ghostsofm3` used only to match existing production records; `target_user_id=479167456`, chat `-1002661910336` (supergroup).
- **Vote/order:** vote `235506abaff844579b648dc51417decb`, order `ad403a76eb6b7b47a2e2425df4504098`.

## Pre-checks (read-only)

- Production DB opened only via SQLite URI `mode=ro` + `PRAGMA query_only=ON`; `PRAGMA user_version=64`, schema migrations count 53.
- Telegram Bot API via production bot token inside production venv Python: only `getMe`, `getChat`, `getChatMember` (GET).
- **Identity verified:** bot is `@PERMsoc_bot` (id `8802473181`), status `administrator` with `can_restrict_members=true`; chat `-1002661910336` is `supergroup`; target `479167456` username matches `ghostsofm3` case-insensitively, status before ban `left` (not kicked/banned).
- **Decision verified legitimate:** frozen vote policy schema `60`, `quorum=0`, `required_quorum=0`, approval `1/2 strictly_greater`, single-rule true in frozen `intent_json`, capability `ban`, indefinite `true`; policy hash matches preflight. Persisted ballots 23 rows = `12` for / `10` against / `1` retracted, unchanged in count/composition from preflight. Result `approved=true`, `yes=11`, `no=10`, `eligible=21`, `valid=21`, `recorded=22`; `11 > 10`. Preflight native Telegram poll `14/10` also strictly greater. Vote failed reason `target:target_not_member`.
- **Payment/order:** `financial_state=admin_bypass`, `payment_json=null`, `payment_charge_id=null`, `refund_json=null`, ledger rows mentioning order = 0. Order transitioned to `cancelled` after the poll deadline (`06:07:21Z`, `failure_reason=moderation_target_unavailable`) with no charge/ledger.

## Authorized mutation result

- Called `banChatMember(chat_id=-1002661910336, user_id=479167456)` **once** without `until_date`, using production bot token inside process.
- **Result: SUCCESS** — HTTP 200, `ok=true`, `result=true`.
- **After-verification `getChatMember`:** status `kicked`, `until_date=0` (permanent indefinite ban confirmed).
- No retry, no other mutating Telegram method, and no production DB/order/vote/ballot/ledger/message modification in this immediate step.

## Files

- `pre-state.json` — sanitized pre-checks and identity/decision/payment proof.
- `ban-result.json` — sanitized Telegram action result and after-verification.
- `SHA256SUMS` — checksums.
