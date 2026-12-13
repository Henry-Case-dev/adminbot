# Virtual Telegram run vtsim-20261213T000249Z-late-vote-after-close-211628

- Scenario: late-vote-after-close
- Verdict: PASS
- Seed: 24
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 7 (7 ok)

- Final virtual time: 1797120770

[0001] t=1797120169 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"81ddf17049184644a42065f4b9dba8eb","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120169 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120769
[0003] t=1797120169 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120169 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120169 product_db:shop_execution {"order_id":"81ddf17049184644a42065f4b9dba8eb","ref":"","status":"completed"}
[0006] t=1797120169 virtual_telegram:ballot user=11 poll=poll-1 options=[1]
[0007] t=1797120770 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120769 total=1
[0008] t=1797120770 check:check poll_closed_before_late_update: expected=True actual=True OK
[0009] t=1797120770 virtual_telegram:poll_stopped {"closed_at":1797120770,"message_id":1001,"poll_id":"poll-1","total":1}
[0010] t=1797120770 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0011] t=1797120770 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0012] t=1797120770 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование не прошло: 0 за, 1 против. Действие не выполнено. <b>Иници'
[0013] t=1797120770 product_db:vote_result {"failure_reason":"vote_not_passed","order_id":"81ddf17049184644a42065f4b9dba8eb","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":false,"closed_source":"stop_poll","eligible":1,"late_excluded":1,"native_total":1,"no":1,"period_recorded":1,"public_result":{"attempts":1,"claimed_at":1797120770,"message_id":1003,"sent_at":1797120770,"state":"sent","token":"c9b7bf09a63e46d9877352f5639db742"},"reason":"vote_not_passed","recorded":2,"stopped":true,"valid":1,"yes":0},"state":"rejected","vote_id":"793394c18b24488b9222555d5cf51f63"}
[0014] t=1797120770 product_db:order_state {"order_id":"81ddf17049184644a42065f4b9dba8eb","status":"cancelled"}
[0015] t=1797120770 check:check late_yes_not_counted: expected=0 actual=0 OK
[0016] t=1797120770 check:check real_no_counted: expected=1 actual=1 OK
[0017] t=1797120770 check:check late_excluded_reported: expected=1 actual=1 OK
[0018] t=1797120770 check:check not_approved: expected=False actual=False OK
[0019] t=1797120770 check:check target_untouched: expected='member' actual='member' OK
[0020] t=1797120770 check:check order_cancelled: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0021] t=1797120770 check:verdict verdict=PASS
