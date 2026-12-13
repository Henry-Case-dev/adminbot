# Virtual Telegram run vtsim-20261213T000240Z-virtual-state-participants-2f5dd5

- Scenario: virtual-state-participants
- Verdict: PASS
- Seed: 3
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 13 (13 ok)

- Final virtual time: 1800000000

[0001] t=1800000000 check:check missing_username_stays_missing: expected=None actual=None OK
[0002] t=1800000000 check:check same_name_is_not_identity: expected='Ivan' actual='Ivan' OK
[0003] t=1800000000 check:check same_name_different_id: expected=True actual=True OK
[0004] t=1800000000 check:check admin_role: expected='administrator' actual='administrator' OK
[0005] t=1800000000 check:check configured_restricted_role: expected='restricted' actual='restricted' OK
[0006] t=1800000000 check:check configured_banned_role: expected='kicked' actual='kicked' OK
[0007] t=1800000000 check:check configured_left_role: expected='left' actual='left' OK
[0008] t=1800000000 check:check member_count: expected=6 actual=6 OK
[0009] t=1800000000 check:check username_change_visible: expected='changed_name' actual='changed_name' OK
[0010] t=1800000000 check:check leave_visible: expected='left' actual='left' OK
[0011] t=1800000000 check:check return_visible: expected='member' actual='member' OK
[0012] t=1800000000 check:check seeded_composition_repeatable: expected=True actual=True OK
[0013] t=1800000000 check:check seeded_composition_count: expected=8 actual=8 OK
[0014] t=1800000000 check:verdict verdict=PASS
