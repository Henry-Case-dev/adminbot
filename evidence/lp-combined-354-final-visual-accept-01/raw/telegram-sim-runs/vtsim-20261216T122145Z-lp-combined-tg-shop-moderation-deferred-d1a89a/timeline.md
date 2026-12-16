# Virtual Telegram run vtsim-20261216T122145Z-lp-combined-tg-shop-moderation-deferred-d1a89a

- Scenario: lp-combined-tg-shop-moderation-deferred
- Verdict: PASS
- Seed: 1234
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 16 (16 ok)

- Final virtual time: 1797325801

[0001] t=1797325200 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797325800
[0002] t=1797325200 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0003] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0004] t=1797325200 product_db:shop_execution {"order_id":"8bfd1cbf3265474297f97ac0a6c31850","ref":"","status":"completed"}
[0005] t=1797325200 virtual_telegram:ballot user=100 poll=poll-1 options=[0]
[0006] t=1797325200 virtual_telegram:ballot user=101 poll=poll-1 options=[0]
[0007] t=1797325801 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797325800 total=2
[0008] t=1797325801 virtual_telegram:poll_stopped {"closed_at":1797325801,"message_id":1001,"poll_id":"poll-1","total":2}
[0009] t=1797325801 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0010] t=1797325801 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0011] t=1797325801 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 2 за, 0 против. Участник сейчас отсутствует; дейст'
[0012] t=1797325801 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0013] t=1797325801 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1004,"name":"U7001","user_id":7001}
[0014] t=1797325801 virtual_telegram:message_sent chat=7001 msg=1005 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Модерация</b> — бан — Лёха — действу'
[0015] t=1797325801 virtual_participant:callback_pressed {"button_text":"Остановить: Модерация — бан — Лёха · чат: Тестовая","callback_data":"sp:oc:8bfd1cbf3265474297f97ac0a6c31850","message_id":1005,"name":"U7001","user_id":7001}
[0016] t=1797325801 virtual_telegram:message_edited {"chat_id":7001,"message_id":1005,"reply_markup":[],"text":"⏳ <b>Мои активные услуги</b>\nАктивных услуг пока нет."}
[0017] t=1797325801 check:check moderation-deferred.vote_executed_deferred_real: expected=True actual=True OK
[0018] t=1797325801 check:check moderation-deferred.order_delivered_pending_enforcement: expected=True actual=True OK
[0019] t=1797325801 check:check moderation-deferred.durable_deferred_obligation_active: expected=True actual=True OK
[0020] t=1797325801 check:check moderation-deferred.no_false_ban_applied: expected=True actual=True OK
[0021] t=1797325801 check:check moderation-deferred.one_truthful_deferred_result_message: expected=True actual=True OK
[0022] t=1797325801 check:check moderation-deferred.no_duplicate_result_or_clarification_before_restore: expected=True actual=True OK
[0023] t=1797325801 check:check moderation-deferred.result_no_tokens: expected=True actual=True OK
[0024] t=1797325801 check:check moderation-deferred.home_shows_active_deferred_service: expected=True actual=True OK
[0025] t=1797325801 check:check moderation-deferred.active_shows_deferred_obligation: expected=True actual=True OK
[0026] t=1797325801 check:check moderation-deferred.active_control_bound_to_order: expected=True actual=True OK
[0027] t=1797325801 check:check moderation-deferred.active_no_tokens: expected=True actual=True OK
[0028] t=1797325801 check:check moderation-deferred.stop_toast_one_truthful: expected=True actual=True OK
[0029] t=1797325801 check:check moderation-deferred.stop_marks_order_cancelled_session: expected=True actual=True OK
[0030] t=1797325801 check:check moderation-deferred.stop_cancels_deferred_directive: expected=True actual=True OK
[0031] t=1797325801 check:check moderation-deferred.active_refresh_empty_after_stop_no_duplicate_msg: expected=True actual=True OK
[0032] t=1797325801 check:check moderation-deferred.stop_no_duplicate_clarification: expected=True actual=True OK
[0033] t=1797325801 check:verdict verdict=PASS
