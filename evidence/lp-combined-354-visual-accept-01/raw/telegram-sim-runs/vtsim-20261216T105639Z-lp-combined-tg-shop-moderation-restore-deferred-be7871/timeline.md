# Virtual Telegram run vtsim-20261216T105639Z-lp-combined-tg-shop-moderation-restore-deferred-be7871

- Scenario: lp-combined-tg-shop-moderation-restore-deferred
- Verdict: FAIL
- Seed: 1234
- Commit: fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2
- Checks: 8 (6 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797325800
[0002] t=1797325200 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0003] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0004] t=1797325200 product_db:shop_execution {"order_id":"11407954b2744954986dc77d8ca8fc2e","ref":"","status":"completed"}
[0005] t=1797325200 virtual_telegram:ballot user=100 poll=poll-1 options=[0]
[0006] t=1797325200 virtual_telegram:ballot user=101 poll=poll-1 options=[0]
[0007] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Голосование прошло. Действие ожидает применения.'
[0008] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0009] t=1797325200 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0010] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1003 text='Уточнение по голосованию: решение о бане принято. Участник сейчас отсу'
[0011] t=1797325200 virtual_participant:chat_member_returned {"event_key":"join:chat:target:test","name":"Лёха","user_id":5005}
[0012] t=1797325200 virtual_telegram:ban_applied user=5005 status=kicked until_date=0
[0013] t=1797325200 check:check moderation-restore-deferred.restored_deferred_real: expected=True actual=True OK
[0014] t=1797325200 check:check moderation-restore-deferred.deferred_directive_active_and_cancellable: expected=True actual=True OK
[0015] t=1797325200 check:check moderation-restore-deferred.exactly_one_truthful_deferred_clarification: expected=True actual=True OK
[0016] t=1797325200 check:check moderation-restore-deferred.stale_pending_result_not_left_waiting: expected=True actual={'stale_message_after': {'message_id': 1003, 'chat_id': -1005778012842, 'text': 'Голосование прошло. Действие ожидает применения.', 'plain': 'Голосование прошло. Действие ожидает применения.', 'reply_to_message_id': None}, 'messages': ['Голосование прошло. Действие ожидает применения.', 'Уточнение по голосованию: решение о бане принято. Участник сейчас отсутствует, поэтому бан применится сразу после его возвращения.']} MISMATCH
[0017] t=1797325200 check:check moderation-restore-deferred.repeat_idempotent_one_clarification: expected=True actual=True OK
[0018] t=1797325200 check:check moderation-restore-deferred.join_applies_ban_once_and_marks_vote_applied: expected=True actual=True OK
[0019] t=1797325200 check:check moderation-restore-deferred.join_no_duplicate_clarification_or_extra_message: expected=True actual=True OK
[0020] t=1797325200 check:check moderation-restore-deferred.public_result_no_stale_waiting_after_join_executed: expected=True actual={'message_id': 1003, 'chat_id': -1005778012842, 'text': 'Голосование прошло. Действие ожидает применения.', 'plain': 'Голосование прошло. Действие ожидает применения.', 'reply_to_message_id': None} MISMATCH
[0021] t=1797325200 check:verdict verdict=FAIL
