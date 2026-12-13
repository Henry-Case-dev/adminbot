# Virtual Telegram run vtsim-20261213T000241Z-single-rule-size-3-1for-1against-fac602

- Scenario: single-rule-size-3-1for-1against
- Verdict: PASS
- Seed: 3
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 7 (7 ok)

- Final virtual time: 1797120762

[0001] t=1797120161 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"f5063d47f1824309afa60e2f6d51448b","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120161 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120761
[0003] t=1797120161 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120161 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120161 product_db:shop_execution {"order_id":"f5063d47f1824309afa60e2f6d51448b","ref":"","status":"completed"}
[0006] t=1797120161 virtual_telegram:ballot user=9001 poll=poll-1 options=[0]
[0007] t=1797120161 virtual_telegram:ballot user=5005 poll=poll-1 options=[1]
[0008] t=1797120762 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120761 total=2
[0009] t=1797120762 virtual_telegram:poll_stopped {"closed_at":1797120762,"message_id":1001,"poll_id":"poll-1","total":2}
[0010] t=1797120762 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0011] t=1797120762 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0012] t=1797120762 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование завершилось ничьей: 1 за, 1 против. Действие не выполнено.'
[0013] t=1797120762 product_db:vote_result {"failure_reason":"vote_not_passed","order_id":"f5063d47f1824309afa60e2f6d51448b","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":false,"closed_source":"stop_poll","eligible":2,"native_total":2,"no":1,"period_recorded":2,"public_result":{"attempts":1,"claimed_at":1797120762,"message_id":1003,"sent_at":1797120762,"state":"sent","token":"bb815407e9574398857441692ef52e9a"},"reason":"tie","recorded":2,"stopped":true,"valid":2,"yes":1},"state":"rejected","vote_id":"e46a1ee799564c5f82ae3d5e9c63c636"}
[0014] t=1797120762 product_db:order_state {"order_id":"f5063d47f1824309afa60e2f6d51448b","status":"cancelled"}
[0015] t=1797120762 check:check chat_size: expected=3 actual=3 OK
[0016] t=1797120762 check:check tally_yes: expected=1 actual=1 OK
[0017] t=1797120762 check:check tally_no: expected=1 actual=1 OK
[0018] t=1797120762 check:check approved: expected=False actual=False OK
[0019] t=1797120762 check:check virtual_target_status: expected='member' actual='member' OK
[0020] t=1797120762 check:check order_status: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0021] t=1797120762 check:check bot_result_consistent: expected=True actual=True OK
[0022] t=1797120762 check:verdict verdict=PASS
