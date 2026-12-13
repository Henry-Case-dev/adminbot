# Virtual Telegram run vtsim-20261213T000240Z-virtual-state-messages-polls-9742b3

- Scenario: virtual-state-messages-polls
- Verdict: PASS
- Seed: 11
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 8 (8 ok)

- Final virtual time: 1800000030

[0001] t=1800000000 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='hello'
[0002] t=1800000000 check:check message_created: expected=True actual=True OK
[0003] t=1800000000 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1800000000 check:check message_deleted_from_state: expected=False actual=False OK
[0005] t=1800000000 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='pin me'
[0006] t=1800000000 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1002}
[0007] t=1800000000 check:check pin_present: expected=True actual=True OK
[0008] t=1800000000 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1002}
[0009] t=1800000000 check:check pin_removed: expected=False actual=False OK
[0010] t=1800000000 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=30 closes_at=1800000030
[0011] t=1800000000 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0012] t=1800000029 check:check poll_open_before_deadline: expected=False actual=False OK
[0013] t=1800000030 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1800000030 total=1
[0014] t=1800000030 check:check poll_closed_by_timer: expected=True actual=True OK
[0015] t=1800000030 check:check poll_total_is_real: expected=1 actual=1 OK
[0016] t=1800000030 virtual_telegram:poll_stopped {"closed_at":1800000030,"message_id":1003,"poll_id":"poll-1","total":1}
[0017] t=1800000030 check:check stop_poll_returns_closed: expected=True actual=True OK
[0018] t=1800000030 check:verdict verdict=PASS
