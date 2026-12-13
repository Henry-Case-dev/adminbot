# Virtual Telegram run vtsim-20261213T000250Z-poll-timer-close-eb9d11

- Scenario: poll-timer-close
- Verdict: PASS
- Seed: 25
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 8 (8 ok)

- Final virtual time: 1797120771

[0001] t=1797120170 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"352a37735ecd4a3e8aaa9781207f946c","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120170 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120770
[0003] t=1797120170 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120170 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120170 product_db:shop_execution {"order_id":"352a37735ecd4a3e8aaa9781207f946c","ref":"","status":"completed"}
[0006] t=1797120170 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0007] t=1797120170 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0008] t=1797120170 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0009] t=1797120771 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120770 total=3
[0010] t=1797120771 check:check virtual_poll_self_closed: expected=True actual=True OK
[0011] t=1797120771 check:check virtual_closed_at_matches_timer: expected=1797120770 actual=1797120770 OK
[0012] t=1797120771 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797121371
[0013] t=1797120771 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0014] t=1797120771 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0015] t=1797120771 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0016] t=1797120771 product_db:vote_result {"failure_reason":"","order_id":"352a37735ecd4a3e8aaa9781207f946c","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"self_closed","effect_applied_at":1797120771,"effect_capability":"mute","effect_indefinite":false,"effect_periodic":false,"effect_ref":"mute:5005:1797121371","effect_state":"applied","effect_term_seconds":600,"effect_until":1797121371,"eligible":3,"native_total":null,"no":0,"period_recorded":3,"public_result":{"attempts":1,"claimed_at":1797120771,"message_id":1003,"sent_at":1797120771,"state":"sent","token":"27e78d40ca244d54a8cf829ea49c5f9b"},"reason":"","recorded":3,"stopped":false,"tally_source":"durable_period_ballots","valid":3,"yes":3},"state":"executed","vote_id":"8a5f19410b9a4bf4ac784aed59262b39"}
[0017] t=1797120771 product_db:order_state {"order_id":"352a37735ecd4a3e8aaa9781207f946c","status":"delivered"}
[0018] t=1797120771 check:check executed_from_durable_ballots: expected='executed' actual='executed' OK
[0019] t=1797120771 check:check tally_yes: expected=3 actual=3 OK
[0020] t=1797120771 check:check stopped_is_false: expected=False actual=False OK
[0021] t=1797120771 check:check closed_source: expected='self_closed' actual='self_closed' OK
[0022] t=1797120771 check:check effect_applied: expected='restricted' actual='restricted' OK
[0023] t=1797120771 check:check order_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0024] t=1797120771 check:verdict verdict=PASS
