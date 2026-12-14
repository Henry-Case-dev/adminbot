# Identity — MODERATION-PRICING-01 r6 fix

- Role: Builder (r6 fix), not independent approval.
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-PRICING-R6-20261214`
- Branch: `fix/moderation-pricing-r6-2026-12-14`
- Base: `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` (deployed 2.58.347 line)
- Source/test commit: `b9db367529edcccaca7aa1cce3e7abaf0a9593ef`
  (tree `f64abc9d2f3690dc60cc8e8966cdb0122f0df4d7`)
- Prior reviewed/rejected candidate context: `012e9d9a7` (r5 review) and
  unmerged `2ad384000` (child of 012e; not merged into deployed line).
- Date: 2026-12-14

Changed product files (blob SHA-1 before commit):
- `handlers/shop_panel.py` — `20b9326ec6c4a41aacaf72a991d43b2d5faa06b8`
- `services/shop_moderation_intake.py` — `c39065da93b2dd2c2e8f2cf780e6a76a285f9873`

Changed test files:
- `tests/test_moderation_target_edit_stage_panel.py`
- `tests/test_shop_moderation_intake.py`

New evidence directory: `evidence/moderation-pricing-r6-2026-12-14/`.
No other files, branches, production state or deployment were touched.
