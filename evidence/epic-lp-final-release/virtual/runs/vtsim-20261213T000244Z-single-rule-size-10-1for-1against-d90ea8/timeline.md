# Virtual Telegram run vtsim-20261213T000244Z-single-rule-size-10-1for-1against-d90ea8

- Scenario: single-rule-size-10-1for-1against
- Verdict: PASS
- Seed: 10
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 7 (7 ok)

- Final virtual time: 1797120765

[0001] t=1797120164 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"4fe20d011b7b4fd4837e8cb07110bd4b","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120164 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120764
[0003] t=1797120164 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120164 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120164 product_db:shop_execution {"order_id":"4fe20d011b7b4fd4837e8cb07110bd4b","ref":"","status":"completed"}
[0006] t=1797120164 virtual_telegram:ballot user=9001 poll=poll-1 options=[0]
[0007] t=1797120164 virtual_telegram:ballot user=5005 poll=poll-1 options=[1]
[0008] t=1797120765 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120764 total=2
[0009] t=1797120765 virtual_telegram:poll_stopped {"closed_at":1797120765,"message_id":1001,"poll_id":"poll-1","total":2}
[0010] t=1797120765 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0011] t=1797120765 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0012] t=1797120765 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование завершилось ничьей: 1 за, 1 против. Действие не выполнено.'
[0013] t=1797120765 product_db:vote_result {"failure_reason":"vote_not_passed","order_id":"4fe20d011b7b4fd4837e8cb07110bd4b","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":false,"closed_source":"stop_poll","eligible":2,"native_total":2,"no":1,"period_recorded":2,"public_result":{"attempts":1,"claimed_at":1797120765,"message_id":1003,"sent_at":1797120765,"state":"sent","token":"ff75ecb10071432396ec067d12cb2b1e"},"reason":"tie","recorded":2,"stopped":true,"valid":2,"yes":1},"state":"rejected","vote_id":"215a1ffcf98e40beb4f4c8ab3d88cdda"}
[0014] t=1797120765 product_db:order_state {"order_id":"4fe20d011b7b4fd4837e8cb07110bd4b","status":"cancelled"}
[0015] t=1797120765 check:check chat_size: expected=10 actual=10 OK
[0016] t=1797120765 check:check tally_yes: expected=1 actual=1 OK
[0017] t=1797120765 check:check tally_no: expected=1 actual=1 OK
[0018] t=1797120765 check:check approved: expected=False actual=False OK
[0019] t=1797120765 check:check virtual_target_status: expected='member' actual='member' OK
[0020] t=1797120765 check:check order_status: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0021] t=1797120765 check:check bot_result_consistent: expected=True actual=True OK
[0022] t=1797120765 check:verdict verdict=PASS
