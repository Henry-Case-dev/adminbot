# Virtual Telegram run vtsim-20261211T191550Z-populated-parallel-votes-stars-8e38f9

- Scenario: populated-parallel-votes-stars
- Verdict: PASS
- Seed: 77
- Commit: 64d8c206c93fe8b0677e6e3b4ca51c49581a712a
- Checks: 11 (11 ok)

- Final virtual time: 1797017151

[0001] t=1797016550 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"6be03f3e53a44531bc7f5e21a9586b96","price":50,"product":"moderation","status":"awaiting_payment"}
[0002] t=1797016550 virtual_telegram:poll_created poll=poll-1 msg=1002 open_period=600 closes_at=1797017150
[0003] t=1797016550 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1002}
[0004] t=1797016550 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Оплачено: 50 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0005] t=1797016550 product_db:shop_execution {"order_id":"6be03f3e53a44531bc7f5e21a9586b96","ref":"","status":"completed"}
[0006] t=1797016550 product_db:shop_order_created {"buyer":7002,"duration_seconds":600,"order_id":"14598272a2b24b2e9408a0529210e8cf","price":50,"product":"moderation","status":"awaiting_payment"}
[0007] t=1797016550 virtual_telegram:poll_created poll=poll-2 msg=1005 open_period=600 closes_at=1797017150
[0008] t=1797016550 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1005}
[0009] t=1797016550 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Оплачено: 50 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0010] t=1797016550 product_db:shop_execution {"order_id":"14598272a2b24b2e9408a0529210e8cf","ref":"","status":"completed"}
[0011] t=1797016550 virtual_participant:user_message {"name":"Первый","text":"Предлагаю замутить Цель","user_id":11}
[0012] t=1797016550 virtual_participant:user_message {"name":"Второй","text":"И Цель-2 тоже","user_id":12}
[0013] t=1797016550 virtual_participant:user_message {"name":"Админ","text":"Голосуем","user_id":13}
[0014] t=1797016550 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0015] t=1797016550 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0016] t=1797016550 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0017] t=1797016550 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0018] t=1797017151 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797017150 total=2
[0019] t=1797017151 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797017150 total=2
[0020] t=1797017151 virtual_telegram:poll_stopped {"closed_at":1797017151,"message_id":1002,"poll_id":"poll-1","total":2}
[0021] t=1797017151 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797017751
[0022] t=1797017151 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=1002 text='Голосование прошло: 2 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0023] t=1797017151 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0024] t=1797017151 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1002}
[0025] t=1797017151 virtual_telegram:poll_stopped {"closed_at":1797017151,"message_id":1005,"poll_id":"poll-2","total":2}
[0026] t=1797017151 virtual_telegram:restriction_applied user=5006 status=restricted until_date=1797017751
[0027] t=1797017151 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=1005 text='Голосование прошло: 2 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0028] t=1797017151 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1006}
[0029] t=1797017151 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1005}
[0030] t=1797017151 check:check vote_5005_executed: expected='executed' actual='executed' OK
[0031] t=1797017151 check:check vote_5005_yes: expected=2 actual=2 OK
[0032] t=1797017151 check:check target_5005_restricted: expected='restricted' actual='restricted' OK
[0033] t=1797017151 check:check order_5005_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0034] t=1797017151 check:check vote_5006_executed: expected='executed' actual='executed' OK
[0035] t=1797017151 check:check vote_5006_yes: expected=2 actual=2 OK
[0036] t=1797017151 check:check target_5006_restricted: expected='restricted' actual='restricted' OK
[0037] t=1797017151 check:check order_5006_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0038] t=1797017151 check:check stars_balance: expected=100 actual=100 OK
[0039] t=1797017151 check:check first_order_credited: expected=50 actual=50 OK
[0040] t=1797017151 check:check second_order_credited: expected=50 actual=50 OK
[0041] t=1797017151 check:verdict verdict=PASS
