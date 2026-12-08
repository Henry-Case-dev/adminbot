# LP-VOTING-ENGINE-01 — active-list effective expiry (2026-12-08)

Finding (independent Reviewer, candidate `345885a7`, P2 presentation/query):
all three active-grant list variants in `web/api/shop.py` filtered only the
persisted `state='active'`.  An elapsed `expires_at` therefore stayed in the
admin active list, could occupy the page/LIMIT slot and inflated the
active-actions count.  Effect authority already denied expired grants; this was
not an authorization bypass.

## Fix

Before `ORDER BY … LIMIT` in every existing scope branch:

```sql
AND (expires_at IS NULL OR expires_at > :effective_now)
```

* `NULL` keeps true indefinite grants;
* `expires_at > now` keeps valid/current grants;
* `expires_at == now` and past values are excluded (the authority boundary is
  already expired);
* all/global, chat+global and chat-only branches use the same rule;
* no mass revoke, no history/DB deletion, no change to rejected/no_votes or
  approved-expired historical records, no background cleanup/subsystem.

The KPI `active_actions` and the returned list consume the same filtered
producer, so the count cannot disagree with the rows.

## Tests

`tests/test_shop_admin_actions_expiry.py` uses the real `DatabaseService` +
`action_grants.init_schema` + real `_admin_actions` producer at controlled
timestamps:

* expired global (now-3600), exact-boundary global (now), revoked-future
  global, expired chat and future other-chat are absent;
* future global, future chat and indefinite (NULL) global are present;
* chat+global contains 3 eligible grants; chat-only contains exactly the
  future chat grant;
* no mocked grants or expiry decisions.

Command: `.venv/Scripts/python.exe -m pytest
tests/test_shop_admin_actions_expiry.py tests/test_shop_web.py -q`
result: **63 passed**.

## Boundary

* Commits: `1dca7b1b` (fix + test) on `feat/lp-voting-rich-notify-01`;
  Rich contract is the preceding `3ea4667d` commit.
* No `handlers/shop_panel.py`, cancel/window-delete/TTL-cleanup path or
  cancel tests were changed; that remains the separate focused Builder's
  scope.
* No production writes/SSH/Telegram/Stars.
* Reviewer scratch `WorkspaceData/runs/…/LP-VOTING-ENGINE-01-c9dd09e19843/
  probe-b52a717bc0` (17350841 bytes, protected fixture DBs/pytest output) and
  report evidence were left untouched.
