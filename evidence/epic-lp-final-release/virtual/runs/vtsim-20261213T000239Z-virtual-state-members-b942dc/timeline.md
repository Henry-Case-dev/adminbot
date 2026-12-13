# Virtual Telegram run vtsim-20261213T000239Z-virtual-state-members-b942dc

- Scenario: virtual-state-members
- Verdict: PASS
- Seed: 7
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 13 (13 ok)

- Final virtual time: 1800000060

[0001] t=1800000000 check:check owner_is_creator: expected='creator' actual='creator' OK
[0002] t=1800000000 check:check admin_preserved: expected='administrator' actual='administrator' OK
[0003] t=1800000000 virtual_telegram:restriction_applied user=11 status=restricted until_date=1800000060
[0004] t=1800000000 check:check restricted_status: expected='restricted' actual='restricted' OK
[0005] t=1800000000 check:check restricted_is_member: expected=True actual=True OK
[0006] t=1800000000 check:check restricted_until: expected=1800000060 actual=1800000060 OK
[0007] t=1800000000 check:check restricted_send_denied: expected=False actual=False OK
[0008] t=1800000059 check:check still_restricted_before_expiry: expected='restricted' actual='restricted' OK
[0009] t=1800000060 virtual_telegram:restriction_expired user=11 status=member until_date=1800000060
[0010] t=1800000060 check:check expired_to_member: expected='member' actual='member' OK
[0011] t=1800000060 check:check expired_until_cleared: expected=0 actual=0 OK
[0012] t=1800000060 virtual_telegram:ban_applied user=12 status=kicked until_date=0
[0013] t=1800000060 check:check banned_status: expected='kicked' actual='kicked' OK
[0014] t=1800000060 check:check banned_not_member: expected=False actual=False OK
[0015] t=1800000060 virtual_telegram:unban_applied user=12 status=member until_date=0
[0016] t=1800000060 check:check unbanned_status: expected='member' actual='member' OK
[0017] t=1800000060 check:check unbanned_is_member: expected=True actual=True OK
[0018] t=1800000060 check:verdict verdict=PASS
