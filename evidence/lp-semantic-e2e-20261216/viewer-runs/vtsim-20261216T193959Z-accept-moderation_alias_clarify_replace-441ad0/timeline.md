# Virtual Telegram run vtsim-20261216T193959Z-accept-moderation_alias_clarify_replace-441ad0

- Scenario: accept-moderation_alias_clarify_replace
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 11 (10 ok)

- Final virtual time: 1797449999

[0001] t=1797449999 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, запрети Лёхе писать сообщения в этот чат на 20 минут","user_id":7001}
[0002] t=1797449999 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Какой у него ник в чате? Напиши @username, имя или ID — или ответь на '
[0003] t=1797449999 product_observation:assistant_turn {"bot_messages":["Какой у него ник в чате? Напиши @username, имя или ID — или ответь на его сообщение.\n\nОтветьте обычным сообщением. Пока ничего не списано."],"tools":[],"user_id":7001}
[0004] t=1797449999 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Это тот, у кого username @alex_petrov","user_id":7001}
[0005] t=1797449999 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ic:1618943a:b5f99ac5090c","text":"Оплатить 200 ★"}],[{"data":"sp:ie:1618943a","text":"Изменить"}],[{"data":"sp:ix:1618943a","text":"Отмена"}]],"text":"Замутить @alex_petrov на 20 минут?\n\n200 ★. При отклонении голосования — возврат."}
[0006] t=1797449999 product_observation:assistant_turn {"bot_messages":[],"tools":[],"user_id":7001}
[0007] t=1797449999 virtual_participant:button_pressed {"data":"sp:ie:1618943a","message_id":1001,"user_id":7001}
[0008] t=1797449999 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:if:1618943a:target","text":"Изменить адресата"},{"data":"sp:if:1618943a:duration","text":"Изменить срок"}],[{"data":"sp:if:1618943a:action","text":"Изменить действие"}],[{"data":"sp:r:1618943a","text":"← Назад"},{"data":"sp:ix:1618943a","text":"Отмена"}]],"text":"Замутить @alex_petrov на 20 минут?\n\n200 ★. При отклонении голосования — возврат.\n\nЧто изменить?"}
[0009] t=1797449999 virtual_participant:button_pressed {"data":"sp:if:1618943a:target","message_id":1001,"user_id":7001}
[0010] t=1797449999 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ie:1618943a","text":"← Назад"},{"data":"sp:ix:1618943a","text":"Отмена"}]],"text":"Напишите, к кому теперь относится действие: @username, имя или ID участника — или ответьте на его сообщение."}
[0011] t=1797449999 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Это @alex_sidorov","user_id":7001}
[0012] t=1797449999 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:bk:1618943a","text":"← Назад"},{"data":"sp:ix:1618943a","text":"Отмена"}]],"text":"Какой у него ник в чате? Напиши @username, имя или ID — или ответь на его сообщение.\n\nОтветьте обычным сообщением. Пока ничего не списано."}
[0013] t=1797449999 product_observation:assistant_turn {"bot_messages":[],"tools":[],"user_id":7001}
[0014] t=1797449999 check:check moderation_alias_clarify_replace:ambiguous_alias_no_order_created_before_clarification: expected=0 actual=0 OK
[0015] t=1797449999 check:check moderation_alias_clarify_replace:ambiguous_alias_no_invoice_before_clarification: expected=0 actual=0 OK
[0016] t=1797449999 check:check moderation_alias_clarify_replace:ambiguous_alias_not_silently_guessed: expected=True actual=True OK
[0017] t=1797449999 check:check moderation_alias_clarify_replace:clarification_username_selects_target_5005: expected=5005 actual=5005 OK
[0018] t=1797449999 check:check moderation_alias_clarify_replace:clarification_preserves_action_term_1200: expected=1200 actual=1200 OK
[0019] t=1797449999 check:check moderation_alias_clarify_replace:clarification_no_order_or_invoice: expected=(0, 0) actual=(0, 0) OK
[0020] t=1797449999 check:check moderation_alias_clarify_replace:preview_card_edit_button_present: expected=True actual=True OK
[0021] t=1797449999 check:check moderation_alias_clarify_replace:edit_field_target_button_present: expected=True actual=True OK
[0022] t=1797449999 check:check moderation_alias_clarify_replace:target_replacement_selects_6003: expected=6003 actual=None MISMATCH
[0023] t=1797449999 check:check moderation_alias_clarify_replace:target_replacement_preserves_term_1200: expected=1200 actual=1200 OK
[0024] t=1797449999 check:check moderation_alias_clarify_replace:target_replacement_no_order_or_invoice: expected=(0, 0) actual=(0, 0) OK
[0025] t=1797449999 check:verdict verdict=FAIL
