# Virtual Telegram run vtsim-20261216T200751Z-extra-moderation_ban_unban-aeab09

- Scenario: extra-moderation_ban_unban
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 14 (11 ok)

- Final virtual time: 1797455273

[0001] t=1797451671 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=201 text='Забанить @alex_petrov на 20 минут?\n\n75 ★. При отклонении голосования —'
[0002] t=1797451671 virtual_participant:user_message {"message_id":201,"text":"Бот, забань @alex_petrov в этом чате на 20 минут","user_id":7001}
[0003] t=1797451671 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:st:da8c15f1a293219c7cb2812ec5eb11c0","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0004] t=1797451671 virtual_participant:button_pressed {"data":"sp:ic:d973d68c:6351a80b4c77","message_id":1001,"user_id":7001}
[0005] t=1797451671 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=1800 closes_at=1797453471
[0006] t=1797451671 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0007] t=1797451671 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0008] t=1797451671 virtual_telegram:ballot user=9001 poll=poll-1 options=[0]
[0009] t=1797451671 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0010] t=1797451671 virtual_telegram:ballot user=9002 poll=poll-1 options=[0]
[0011] t=1797451671 virtual_telegram:ballot user=7002 poll=poll-1 options=[0]
[0012] t=1797451671 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0013] t=1797451671 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0014] t=1797451671 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0015] t=1797453472 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797453471 total=7
[0016] t=1797453472 virtual_telegram:poll_stopped {"closed_at":1797453472,"message_id":1003,"poll_id":"poll-1","total":7}
[0017] t=1797453472 virtual_telegram:ban_applied user=5005 status=kicked until_date=1797454672
[0018] t=1797453472 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0019] t=1797453472 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1003}
[0020] t=1797453472 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=1003 text='<b>Алексей (#5005)</b> отправляется в бан на <b>20 минут</b>, окончани'
[0021] t=1797453472 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=202 text='Разбанить @alex_petrov?\n\n75 ★. При отклонении голосования — возврат.'
[0022] t=1797453472 virtual_participant:user_message {"message_id":202,"text":"Бот, разбань @alex_petrov в этом чате","user_id":7001}
[0023] t=1797453472 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1006,"reply_markup":[[{"data":"sp:st:dcfa96eb3b0453a26bed70fa1f78e723","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0024] t=1797453472 virtual_participant:button_pressed {"data":"sp:ic:379d4c8f:eed279ecd5b9","message_id":1006,"user_id":7001}
[0025] t=1797453472 virtual_telegram:poll_created poll=poll-2 msg=1008 open_period=1800 closes_at=1797455272
[0026] t=1797453472 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1008}
[0027] t=1797453472 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0028] t=1797453472 virtual_telegram:ballot user=9001 poll=poll-2 options=[0]
[0029] t=1797453472 virtual_telegram:ballot user=7001 poll=poll-2 options=[0]
[0030] t=1797453472 virtual_telegram:ballot user=9002 poll=poll-2 options=[0]
[0031] t=1797453472 virtual_telegram:ballot user=7002 poll=poll-2 options=[0]
[0032] t=1797453472 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0033] t=1797453472 virtual_telegram:ballot user=12 poll=poll-2 options=[0]
[0034] t=1797453472 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0035] t=1797455273 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797455272 total=7
[0036] t=1797455273 virtual_telegram:poll_stopped {"closed_at":1797455273,"message_id":1008,"poll_id":"poll-2","total":7}
[0037] t=1797455273 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1009}
[0038] t=1797455273 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1008}
[0039] t=1797455273 virtual_telegram:message_sent chat=-1005778012842 msg=1010 reply_to=1008 text='Голосование за разбан <b>Алексея (#5005)</b> прошло: <b>за 7, против 0'
[0040] t=1797455273 check:check moderation_ban_unban:ban_natural_preview_has_confirm: expected=True actual=True OK
[0041] t=1797455273 check:check moderation_ban_unban:ban_preview_targets_alex_petrov: expected=True actual=True OK
[0042] t=1797455273 check:check moderation_ban_unban:ban_confirm_creates_order_75: expected=(1, 75) actual=(1, 75) OK
[0043] t=1797455273 check:check moderation_ban_unban:ban_poll_published: expected=1 actual=1 OK
[0044] t=1797455273 check:check moderation_ban_unban:ban_vote_executed_approved: expected=('executed', True) actual=('executed', True) OK
[0045] t=1797455273 check:check moderation_ban_unban:ban_order_delivered: expected='delivered' actual='delivered' OK
[0046] t=1797455273 check:check moderation_ban_unban:ban_actually_removed_target: expected=('kicked', False) actual=('kicked', False) OK
[0047] t=1797455273 check:check moderation_ban_unban:unban_natural_preview_has_confirm: expected=True actual=True OK
[0048] t=1797455273 check:check moderation_ban_unban:unban_preview_targets_alex_petrov: expected=True actual=True OK
[0049] t=1797455273 check:check moderation_ban_unban:unban_confirm_creates_order_75: expected=(1, 75) actual=(1, 75) OK
[0050] t=1797455273 check:check moderation_ban_unban:unban_poll_published: expected=1 actual=1 OK
[0051] t=1797455273 check:check moderation_ban_unban:unban_vote_executed_approved: expected=('executed', True) actual=('failed', True) MISMATCH
[0052] t=1797455273 check:check moderation_ban_unban:unban_order_delivered: expected='delivered' actual='executing' MISMATCH
[0053] t=1797455273 check:check moderation_ban_unban:unban_actually_restored_member: expected=('member', True) actual=('kicked', False) MISMATCH
[0054] t=1797455273 check:verdict verdict=FAIL
[0055] t=1797455273 check:verdict verdict=FAIL
