# Virtual Telegram run vtsim-20261215T151300Z-accept-moderation_full_paid_effect-a186d8

- Scenario: accept-moderation_full_paid_effect
- Verdict: PASS
- Seed: 17
- Commit: 0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f
- Checks: 19 (19 ok)

- Final virtual time: 1797348181

[0001] t=1797347580 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, запрети @alex_petrov писать сообщения в этот чат на 20 минут","user_id":7001}
[0002] t=1797347580 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Замутить @alex_petrov на 20 минут?\n\n200 ⭐. При отклонении голосования '
[0003] t=1797347580 product_observation:assistant_turn {"bot_messages":["Замутить @alex_petrov на 20 минут?\n\n200 ⭐. При отклонении голосования — возврат."],"tools":[],"user_id":7001}
[0004] t=1797347580 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:st:1e640bb08f76b1a0dd8c90107128e0c5","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0005] t=1797347580 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=600 closes_at=1797348180
[0006] t=1797347580 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0007] t=1797347580 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Оплачено: 200 ★\n\nОдобрено, если «За» больше «Против». При отклонении —'
[0008] t=1797347580 virtual_telegram:ballot user=9001 poll=poll-1 options=[0]
[0009] t=1797347580 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0010] t=1797347580 virtual_telegram:ballot user=7002 poll=poll-1 options=[0]
[0011] t=1797347580 virtual_telegram:ballot user=9002 poll=poll-1 options=[0]
[0012] t=1797347580 virtual_telegram:ballot user=55003 poll=poll-1 options=[0]
[0013] t=1797347580 virtual_telegram:ballot user=55002 poll=poll-1 options=[0]
[0014] t=1797348181 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797348180 total=6
[0015] t=1797348181 virtual_telegram:poll_stopped {"closed_at":1797348181,"message_id":1003,"poll_id":"poll-1","total":6}
[0016] t=1797348181 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797349381
[0017] t=1797348181 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=1003 text='<b>Алексей</b> отправлен в мут на <b>20 минут</b> по итогам голосовани'
[0018] t=1797348181 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0019] t=1797348181 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1003}
[0020] t=1797348181 check:check moderation_full_paid_effect:preview_target_5005_username: expected=5005 actual=5005 OK
[0021] t=1797348181 check:check moderation_full_paid_effect:preview_duration_1200: expected=1200 actual=1200 OK
[0022] t=1797348181 check:check moderation_full_paid_effect:preview_member_price_200_not_free: expected=(200, False) actual=(200, False) OK
[0023] t=1797348181 check:check moderation_full_paid_effect:preview_no_order_no_invoice: expected=(0, 0) actual=(0, 0) OK
[0024] t=1797348181 check:check moderation_full_paid_effect:preview_card_confirm_button: expected=True actual=True OK
[0025] t=1797348181 check:check moderation_full_paid_effect:invoice_amount_matches_independent_price: expected=200 actual=200 OK
[0026] t=1797348181 check:check moderation_full_paid_effect:confirm_creates_one_order: expected=1 actual=1 OK
[0027] t=1797348181 check:check moderation_full_paid_effect:confirm_sends_one_invoice: expected=1 actual=1 OK
[0028] t=1797348181 check:check moderation_full_paid_effect:payment_ledger_credit_200: expected=200 actual=200 OK
[0029] t=1797348181 check:check moderation_full_paid_effect:duplicate_payment_replay_no_double_credit: expected=200 actual=200 OK
[0030] t=1797348181 check:check moderation_full_paid_effect:moderation_poll_published: expected=1 actual=1 OK
[0031] t=1797348181 check:check moderation_full_paid_effect:moderation_effect_not_delivered_before_vote: expected=0 actual=0 OK
[0032] t=1797348181 check:check moderation_full_paid_effect:poll_is_real_telegram_poll: expected=True actual=True OK
[0033] t=1797348181 check:check moderation_full_paid_effect:vote_executed: expected='executed' actual='executed' OK
[0034] t=1797348181 check:check moderation_full_paid_effect:vote_approved_true: expected=True actual=True OK
[0035] t=1797348181 check:check moderation_full_paid_effect:target_actually_restricted_in_virtual_telegram: expected='restricted' actual='restricted' OK
[0036] t=1797348181 check:check moderation_full_paid_effect:target_mute_permission_removed: expected=False actual=False OK
[0037] t=1797348181 check:check moderation_full_paid_effect:order_delivered_after_real_effect: expected='delivered' actual='delivered' OK
[0038] t=1797348181 check:check moderation_full_paid_effect:duplicate_payment_after_delivery_no_new_poll: expected=1 actual=1 OK
[0039] t=1797348181 check:verdict verdict=PASS
