# Release 2.58.339 — combined review (2026-12-09)

- Candidate: `623df7990296927a7adce1a198c4aca784d15399` (branch `release/2.58.339-corrective`, base `9a166dad`).
- Merges two independently approved fixes: `42e69b6a` (owner single voting rule F1–F5) + `6dc6e190` (D1 long-lore raw-Markdown fix, D2 self-correction full-range own-delivery).
- Version `2.58.339`; schema 63, no DDL; no Personality Core/prompts/style; no unrelated change.

## Independent combined review — READY_TO_SHIP
- Merge integrity PASS: `42e69b6a`, `6dc6e190`, `9a166dad` are ancestors; direct-chat files byte-identical to `6dc6e190`, voting files byte-identical to `42e69b6a`; diff 33 files all attributed; version bump only pins.
- Tests: voting/shop 381 + direct-chat 275 + shared 14 + adjacent 175 = **845 passed, 0 failed**; JS `SHOP-UI-OK`.
- Fixes present: `resolve_decision_mode` always `DECISION_POLL`; new rows `quorum=0`/`single_rule`; microgroup/owner-confirm/owner-direct/unpublishable routes removed for new rows; no-fixation single rule; legacy frozen `quorum>0` completion preserved; legacy preview poll text; D1 long-lore plain fallback no raw Markdown; D2 recheck reads full ledger range incl own deliveries with honest coverage.
- No weakened/masked tests (adaptive test removed as its mechanism was removed; coverage preserved in lifecycle/identity/abuse tests).
- Non-blocking: `TelegramBadRequest` fallback still sends original text (pre-existing content-preservation path, not the long-lore fallback); `resolve_quorum` kept as unused legacy-read helper.

## Delivery
See `release-2.58.339-delivery-2026-12-09.md`: deployed `623df7990`, health 200 local+public, schema 63, PRE==POST, rollback `9a166dad`. Live Telegram acceptance is a separate step.
