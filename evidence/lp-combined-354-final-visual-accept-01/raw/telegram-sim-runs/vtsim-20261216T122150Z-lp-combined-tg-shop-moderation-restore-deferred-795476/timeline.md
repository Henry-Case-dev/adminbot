# Virtual Telegram run vtsim-20261216T122150Z-lp-combined-tg-shop-moderation-restore-deferred-795476

- Scenario: lp-combined-tg-shop-moderation-restore-deferred
- Verdict: PASS
- Seed: 1234
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 11 (11 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797325800
[0002] t=1797325200 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0003] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0004] t=1797325200 product_db:shop_execution {"order_id":"54782a57c69b449384c61e0bff0ad08e","ref":"","status":"completed"}
[0005] t=1797325200 virtual_telegram:ballot user=100 poll=poll-1 options=[0]
[0006] t=1797325200 virtual_telegram:ballot user=101 poll=poll-1 options=[0]
[0007] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Голосование прошло. Действие ожидает применения.'
[0008] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0009] t=1797325200 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[],"text":"Голосование прошло: 2 за, 0 против. Участник сейчас отсутствует; действие применится сразу после его возвращения. <b>Инициатор:</b> участник #7001. <b>Покупатель:</b> участник #7001. <b>Цель:</b> Лёха (#5005). <b>Действие:</b> Бессрочный бан. <b>Срок:</b> бессрочно. <b>Окончание:</b> срок окончания не установлен (бессрочно). <b>Голосование:</b> 2 за, 0 против."}
[0011] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1003 text='Уточнение по голосованию: решение о бане принято. Участник сейчас отсу'
[0012] t=1797325200 virtual_participant:chat_member_returned {"event_key":"join:chat:target:test","name":"Лёха","user_id":5005}
[0013] t=1797325200 virtual_telegram:ban_applied user=5005 status=kicked until_date=0
[0014] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[],"text":"Голосование прошло: 2 за, 0 против. Действие выполнено. <b>Инициатор:</b> участник #7001. <b>Покупатель:</b> участник #7001. <b>Цель:</b> Лёха (#5005). <b>Действие:</b> Бессрочный бан. <b>Срок:</b> бессрочно. <b>Окончание:</b> срок окончания не установлен (бессрочно). <b>Голосование:</b> 2 за, 0 против."}
[0015] t=1797325200 check:check moderation-restore-deferred.restored_deferred_real: expected=True actual=True OK
[0016] t=1797325200 check:check moderation-restore-deferred.deferred_directive_active_and_cancellable: expected=True actual=True OK
[0017] t=1797325200 check:check moderation-restore-deferred.exactly_one_truthful_deferred_clarification: expected=True actual=True OK
[0018] t=1797325200 check:check moderation-restore-deferred.stale_pending_result_not_left_waiting: expected=True actual=True OK
[0019] t=1797325200 check:check moderation-restore-deferred.stale_pending_result_edited_in_place_to_deferred: expected=True actual=True OK
[0020] t=1797325200 check:check moderation-restore-deferred.repeat_idempotent_one_clarification: expected=True actual=True OK
[0021] t=1797325200 check:check moderation-restore-deferred.join_applies_ban_once_and_marks_vote_applied: expected=True actual=True OK
[0022] t=1797325200 check:check moderation-restore-deferred.join_no_duplicate_clarification_or_extra_message: expected=True actual=True OK
[0023] t=1797325200 check:check moderation-restore-deferred.public_result_no_stale_waiting_after_join_executed: expected=True actual=True OK
[0024] t=1797325200 check:check moderation-restore-deferred.join_edits_same_result_once_to_applied: expected=True actual=True OK
[0025] t=1797325200 check:check moderation-restore-deferred.duplicate_join_recovery_no_duplicate_edit_or_message: expected=True actual=True OK
[0026] t=1797325200 check:verdict verdict=PASS
