# Virtual Telegram run vtsim-20261213T000241Z-single-rule-size-3-2for-1against-c5df9c

- Scenario: single-rule-size-3-2for-1against
- Verdict: PASS
- Seed: 3
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 7 (7 ok)

- Final virtual time: 1797120762

[0001] t=1797120161 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"f9be4ddbd1854a1ca51e6b6a8b5744ea","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120161 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120761
[0003] t=1797120161 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120161 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120161 product_db:shop_execution {"order_id":"f9be4ddbd1854a1ca51e6b6a8b5744ea","ref":"","status":"completed"}
[0006] t=1797120161 virtual_telegram:ballot user=9001 poll=poll-1 options=[0]
[0007] t=1797120161 virtual_telegram:ballot user=5005 poll=poll-1 options=[0]
[0008] t=1797120161 virtual_telegram:ballot user=40000 poll=poll-1 options=[1]
[0009] t=1797120762 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120761 total=3
[0010] t=1797120762 virtual_telegram:poll_stopped {"closed_at":1797120762,"message_id":1001,"poll_id":"poll-1","total":3}
[0011] t=1797120762 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797121362
[0012] t=1797120762 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 2 за, 1 против. Действие выполнено. <b>Инициатор:<'
[0013] t=1797120762 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0014] t=1797120762 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0015] t=1797120762 product_db:vote_result {"failure_reason":"","order_id":"f9be4ddbd1854a1ca51e6b6a8b5744ea","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","effect_applied_at":1797120762,"effect_capability":"mute","effect_indefinite":false,"effect_periodic":false,"effect_ref":"mute:5005:1797121362","effect_state":"applied","effect_term_seconds":600,"effect_until":1797121362,"eligible":3,"native_total":3,"no":1,"period_recorded":3,"public_result":{"attempts":1,"claimed_at":1797120762,"message_id":1003,"sent_at":1797120762,"state":"sent","token":"915fc61202b946c0b0f40f3a50752ea5"},"reason":"","recorded":3,"stopped":true,"valid":3,"yes":2},"state":"executed","vote_id":"0e37f498f7214cb6a3c61703242b2622"}
[0016] t=1797120762 product_db:order_state {"order_id":"f9be4ddbd1854a1ca51e6b6a8b5744ea","status":"delivered"}
[0017] t=1797120762 check:check chat_size: expected=3 actual=3 OK
[0018] t=1797120762 check:check tally_yes: expected=2 actual=2 OK
[0019] t=1797120762 check:check tally_no: expected=1 actual=1 OK
[0020] t=1797120762 check:check approved: expected=True actual=True OK
[0021] t=1797120762 check:check virtual_target_status: expected='restricted' actual='restricted' OK
[0022] t=1797120762 check:check order_status: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0023] t=1797120762 check:check bot_result_consistent: expected=True actual=True OK
[0024] t=1797120762 check:verdict verdict=PASS
