# Virtual Telegram run vtsim-20261213T000250Z-restart-mid-vote-0750d3

- Scenario: restart-mid-vote
- Verdict: PASS
- Seed: 27
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 8 (8 ok)

- Final virtual time: 1797120771

[0001] t=1797120170 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"ca9375c011c6439aa0ccf99e8ba43662","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120170 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120770
[0003] t=1797120170 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120170 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120170 product_db:shop_execution {"order_id":"ca9375c011c6439aa0ccf99e8ba43662","ref":"","status":"completed"}
[0006] t=1797120170 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0007] t=1797120170 check:check ballot_before_restart: expected=[0] actual=[0] OK
[0008] t=1797120170 scenario:process_restart {"virtual_time":1797120170}
[0009] t=1797120170 check:check poll_still_open_after_restart: expected=False actual=False OK
[0010] t=1797120170 check:check ballot_persists_after_restart: expected=[0] actual=[0] OK
[0011] t=1797120170 check:check scheduler_clock_aligned: expected=1797120170 actual=1797120170 OK
[0012] t=1797120170 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0013] t=1797120771 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120770 total=2
[0014] t=1797120771 virtual_telegram:poll_stopped {"closed_at":1797120771,"message_id":1001,"poll_id":"poll-1","total":2}
[0015] t=1797120771 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797121371
[0016] t=1797120771 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 2 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0017] t=1797120771 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0018] t=1797120771 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0019] t=1797120771 product_db:vote_result {"failure_reason":"","order_id":"ca9375c011c6439aa0ccf99e8ba43662","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","effect_applied_at":1797120771,"effect_capability":"mute","effect_indefinite":false,"effect_periodic":false,"effect_ref":"mute:5005:1797121371","effect_state":"applied","effect_term_seconds":600,"effect_until":1797121371,"eligible":2,"native_total":2,"no":0,"period_recorded":2,"public_result":{"attempts":1,"claimed_at":1797120771,"message_id":1003,"sent_at":1797120771,"state":"sent","token":"8b8e73a0026f4dd1998e460e788f19e2"},"reason":"","recorded":2,"stopped":true,"valid":2,"yes":2},"state":"executed","vote_id":"c04a60ca7f334a2698f6b234b217f575"}
[0020] t=1797120771 product_db:order_state {"order_id":"ca9375c011c6439aa0ccf99e8ba43662","status":"delivered"}
[0021] t=1797120771 check:check mid_vote_restart_executed: expected='executed' actual='executed' OK
[0022] t=1797120771 check:check tally_after_restart: expected=(2, 0) actual=(2, 0) OK
[0023] t=1797120771 check:check effect_after_restart: expected='restricted' actual='restricted' OK
[0024] t=1797120771 check:check single_effect_after_restart: expected=1 actual=1 OK
[0025] t=1797120771 check:verdict verdict=PASS
