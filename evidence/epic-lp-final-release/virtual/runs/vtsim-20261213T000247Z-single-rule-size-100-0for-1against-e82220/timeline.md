# Virtual Telegram run vtsim-20261213T000247Z-single-rule-size-100-0for-1against-e82220

- Scenario: single-rule-size-100-0for-1against
- Verdict: PASS
- Seed: 100
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 7 (7 ok)

- Final virtual time: 1797120768

[0001] t=1797120167 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"56e6a6fe610f4317a9100f5605e8a047","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120167 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120767
[0003] t=1797120167 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120167 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120167 product_db:shop_execution {"order_id":"56e6a6fe610f4317a9100f5605e8a047","ref":"","status":"completed"}
[0006] t=1797120167 virtual_telegram:ballot user=9001 poll=poll-1 options=[1]
[0007] t=1797120768 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120767 total=1
[0008] t=1797120768 virtual_telegram:poll_stopped {"closed_at":1797120768,"message_id":1001,"poll_id":"poll-1","total":1}
[0009] t=1797120768 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0010] t=1797120768 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0011] t=1797120768 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование не прошло: 0 за, 1 против. Действие не выполнено. <b>Иници'
[0012] t=1797120768 product_db:vote_result {"failure_reason":"vote_not_passed","order_id":"56e6a6fe610f4317a9100f5605e8a047","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":false,"closed_source":"stop_poll","eligible":1,"native_total":1,"no":1,"period_recorded":1,"public_result":{"attempts":1,"claimed_at":1797120768,"message_id":1003,"sent_at":1797120768,"state":"sent","token":"7ccb25fbf97e4a3897224dba41ebe939"},"reason":"vote_not_passed","recorded":1,"stopped":true,"valid":1,"yes":0},"state":"rejected","vote_id":"fbdf59f2098847949a8b13bfb13a7d4f"}
[0013] t=1797120768 product_db:order_state {"order_id":"56e6a6fe610f4317a9100f5605e8a047","status":"cancelled"}
[0014] t=1797120768 check:check chat_size: expected=100 actual=100 OK
[0015] t=1797120768 check:check tally_yes: expected=0 actual=0 OK
[0016] t=1797120768 check:check tally_no: expected=1 actual=1 OK
[0017] t=1797120768 check:check approved: expected=False actual=False OK
[0018] t=1797120768 check:check virtual_target_status: expected='member' actual='member' OK
[0019] t=1797120768 check:check order_status: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0020] t=1797120768 check:check bot_result_consistent: expected=True actual=True OK
[0021] t=1797120768 check:verdict verdict=PASS
