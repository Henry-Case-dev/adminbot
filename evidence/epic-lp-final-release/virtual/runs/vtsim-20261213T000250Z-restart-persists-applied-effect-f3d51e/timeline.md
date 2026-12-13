# Virtual Telegram run vtsim-20261213T000250Z-restart-persists-applied-effect-f3d51e

- Scenario: restart-persists-applied-effect
- Verdict: PASS
- Seed: 26
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 8 (8 ok)

- Final virtual time: 1797120771

[0001] t=1797120170 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"8e142cbb5f554444a72a082b8708db4f","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120170 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120770
[0003] t=1797120170 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120170 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120170 product_db:shop_execution {"order_id":"8e142cbb5f554444a72a082b8708db4f","ref":"","status":"completed"}
[0006] t=1797120170 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0007] t=1797120771 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120770 total=1
[0008] t=1797120771 virtual_telegram:poll_stopped {"closed_at":1797120771,"message_id":1001,"poll_id":"poll-1","total":1}
[0009] t=1797120771 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797121371
[0010] t=1797120771 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 1 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0011] t=1797120771 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0012] t=1797120771 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0013] t=1797120771 product_db:vote_result {"failure_reason":"","order_id":"8e142cbb5f554444a72a082b8708db4f","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","effect_applied_at":1797120771,"effect_capability":"mute","effect_indefinite":false,"effect_periodic":false,"effect_ref":"mute:5005:1797121371","effect_state":"applied","effect_term_seconds":600,"effect_until":1797121371,"eligible":1,"native_total":1,"no":0,"period_recorded":1,"public_result":{"attempts":1,"claimed_at":1797120771,"message_id":1003,"sent_at":1797120771,"state":"sent","token":"e4d3b0f4473241089e2b32447ad6a83f"},"reason":"","recorded":1,"stopped":true,"valid":1,"yes":1},"state":"executed","vote_id":"d3207bd49a334c4485083f40b37b6a60"}
[0014] t=1797120771 product_db:order_state {"order_id":"8e142cbb5f554444a72a082b8708db4f","status":"delivered"}
[0015] t=1797120771 check:check applied_before_restart: expected='restricted' actual='restricted' OK
[0016] t=1797120771 check:check effect_logged_once_before: expected=1 actual=1 OK
[0017] t=1797120771 scenario:process_restart {"virtual_time":1797120771}
[0018] t=1797120771 check:check state_persists_after_restart: expected='restricted' actual='restricted' OK
[0019] t=1797120771 check:check until_persists_after_restart: expected=1797121371 actual=1797121371 OK
[0020] t=1797120771 check:check poll_state_persists_after_restart: expected=True actual=True OK
[0021] t=1797120771 check:check no_duplicate_effect_after_restart: expected=1 actual=1 OK
[0022] t=1797120771 check:check vote_stays_executed_after_restart: expected='executed' actual='executed' OK
[0023] t=1797120771 check:check order_stays_delivered_after_restart: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0024] t=1797120771 check:verdict verdict=PASS
