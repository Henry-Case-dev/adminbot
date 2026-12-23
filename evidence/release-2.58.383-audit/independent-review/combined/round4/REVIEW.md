# Combined audit round 4 — B2 current-member gate targeted recheck

## Verdict

**PASS — engineering release readiness for candidate `feature/audit-shop-addressee-unmute-2026-12-23` HEAD `3994063089304c4ef3c3d8f107cc984c8ff83e34` (code `399406308`).**

The round-3 B2 residual is fixed: `historical_candidate = not current_member`; active-obligation resolution is now queried/used only for historical/absent candidates, while current members (`member`/`administrator`/`creator`/`restricted`) require `roster_complete` regardless of active/wrong/expired/no obligation. Independent probes confirm all required positive/negative cases; prior B1/B3/universal/UI and old-test PASS preserved.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c`, branch `feature/audit-shop-addressee-unmute-2026-12-23`, HEAD `3994063089304c4ef3c3d8f107cc984c8ff83e34`, tree `5b8033d2c3e8105850e17bb839b1f70f7c0eb9be`, `HEAD == origin/...`, clean;
- base production 2.58.381 `ef156bd5c` and previous `14809fa67` are ancestors;
- READ-ONLY; no product edits/deploy/paid/secrets.

## Independent verification (B2)

Probe (`independent_probe_r4.log` / `independent_probe_r4.py`) on real `resolve_explicit_target`:
- **Current member, incomplete roster** (`member`, `identity_complete=False`): no obligation → `ambiguous`; active `ban`+`unban` → `ambiguous`; active `mute`+`unmute` → `ambiguous`; wrong capability/chat, expired/stopped/paused/completed obligations → `ambiguous`; never `resolved`, `target_user_id=None`.
- **Current member, complete roster** (`identity_complete=True`): no obligation/active/wrong/stale obligations → `resolved`, `target_user_id=5005`.
- **Historical/absent left/banned** with `identity_complete=True/False`: no obligation (with and without DB) → `ambiguous`; wrong capability/chat/expired/stopped/paused/completed → `ambiguous`; exact active obligation → `resolved`.
- **Conflicting historical identities** (two IDs same name, complete) → `ambiguous`.
- Old red test `test_natural_unban_preview_for_absent_target_with_active_obligation` passes; new regression test covers member incomplete with active ban/unmute and wrong/stale obligations (21 tests total in new/UI/old-red run).

## Preserved scope / regression

- B1/B3/universal/UI unchanged since prior PASS: `tests/test_audit_combined_round1_fixes_2026_12_23.py` + `tests/test_chat_links_ui_e2e.py` + old unban: **21 passed** (`new_and_ui_tests.log`); synchronized old addressee/moderation/shop suites: **260 passed** (`old_suites.log`).
- Diff since `14809fa67` touches only `services/shop_moderation_intent.py`, its regression test, and evidence README; B1 chat-links runtime/API/UI, B3 durable ingress recovery, universal search→fetch→chart→delivery real-path evidence, E1/E2 and UI flows remain as previously independently verified PASS.
- Branch clean/pushed; base ancestor; `node --check web/app.js` OK; `py_compile` changed files OK; `git diff --check` clean. No new owner prompt/settings/PERMsoc changes in this fix; TZ1/TZ2/addendum preserved; no parallel router/catalog/fitting.

## Residual / live notes

- Live real Telegram/Stars/paid generation/real product LLM and live TMA client remain unexecuted, as previously recorded; deterministic real-route/simulator/local-Chromium evidence is complete for this targeted fix.
- No deploy performed.

## Raw logs

- `independent_probe_r4.log` (+ `independent_probe_r4.py`) — full B2 matrix.
- `new_and_ui_tests.log`, `old_suites.log` — preserved new/UI/old-test runs.
