# Virtual Telegram run vtsim-20261216T193034Z-extra-moderation_deferred_join-b4f1b9

- Scenario: extra-moderation_deferred_join
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 17 (17 ok)

- Final virtual time: 1797450095

[0001] t=1797449434 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=201 text='Замутить @alex_petrov на 20 минут?\n\n75 ★. При отклонении голосования —'
[0002] t=1797449434 virtual_participant:user_message {"message_id":201,"text":"Бот, запрети @alex_petrov писать сообщения в этот чат на 20 минут","user_id":7001}
[0003] t=1797449434 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:st:1b69b191440d2a055b5a101b674ff95d","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0004] t=1797449434 virtual_participant:button_pressed {"data":"sp:ic:695d0f45:206393d477b5","message_id":1001,"user_id":7001}
[0005] t=1797449434 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=600 closes_at=1797450034
[0006] t=1797449434 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0007] t=1797449434 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0008] t=1797449434 virtual_telegram:ballot user=9001 poll=poll-1 options=[0]
[0009] t=1797449434 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0010] t=1797449434 virtual_telegram:ballot user=9002 poll=poll-1 options=[0]
[0011] t=1797449434 virtual_telegram:ballot user=7002 poll=poll-1 options=[0]
[0012] t=1797449434 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0013] t=1797449434 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0014] t=1797449434 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0015] t=1797450035 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797450034 total=7
[0016] t=1797450035 virtual_telegram:poll_stopped {"closed_at":1797450035,"message_id":1003,"poll_id":"poll-1","total":7}
[0017] t=1797450035 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797451235
[0018] t=1797450035 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0019] t=1797450035 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1003}
[0020] t=1797450035 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=1003 text='<b>Алексей</b> отправлен в мут на <b>20 минут</b> - до <b>2026-12-16 2'
[0021] t=1797450035 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797451235
[0022] t=1797450095 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797451235
[0023] t=1797450095 check:check moderation_deferred_join:target_present_before_request: expected='member' actual='member' OK
[0024] t=1797450095 check:check moderation_deferred_join:natural_request_builds_moderation_preview: expected=True actual=True OK
[0025] t=1797450095 check:check moderation_deferred_join:preview_targets_alex_petrov: expected=True actual=True OK
[0026] t=1797450095 check:check moderation_deferred_join:preview_term_20_minutes: expected=True actual=True OK
[0027] t=1797450095 check:check moderation_deferred_join:preview_price_75_member: expected=True actual=True OK
[0028] t=1797450095 check:check moderation_deferred_join:no_order_before_confirm: expected=0 actual=0 OK
[0029] t=1797450095 check:check moderation_deferred_join:confirm_creates_paid_moderation_order: expected=(1, 75) actual=(1, 75) OK
[0030] t=1797450095 check:check moderation_deferred_join:native_poll_published: expected=1 actual=1 OK
[0031] t=1797450095 check:check moderation_deferred_join:poll_question_names_target_and_term: expected=True actual=True OK
[0032] t=1797450095 check:check moderation_deferred_join:target_left_before_vote_closed: expected=(False, 'left') actual=(False, 'left') OK
[0033] t=1797450095 check:check moderation_deferred_join:approved_vote_executed: expected='executed' actual='executed' OK
[0034] t=1797450095 check:check moderation_deferred_join:deferred_or_guarded_enforcement_recorded: expected=True actual=True OK
[0035] t=1797450095 check:check moderation_deferred_join:absent_target_not_active_member_after_vote: expected=False actual=False OK
[0036] t=1797450095 check:check moderation_deferred_join:order_delivered_payment_preserved: expected='delivered' actual='delivered' OK
[0037] t=1797450095 check:check moderation_deferred_join:return_applies_real_restriction: expected=('restricted', True, False) actual=('restricted', True, False) OK
[0038] t=1797450095 check:check moderation_deferred_join:restriction_term_is_finite_and_original: expected=True actual=True OK
[0039] t=1797450095 check:check moderation_deferred_join:leave_return_restores_same_finite_end: expected=(1797451235, 'restricted') actual=(1797451235, 'restricted') OK
[0040] t=1797450095 check:verdict verdict=PASS
[0041] t=1797450095 check:verdict verdict=PASS
