# Virtual Telegram run vtsim-20261216T105637Z-lp-combined-tg-shop-moderation-restore-applied-db96e2

- Scenario: lp-combined-tg-shop-moderation-restore-applied
- Verdict: PASS
- Seed: 1234
- Commit: fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2
- Checks: 13 (13 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797325800
[0002] t=1797325200 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0003] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0004] t=1797325200 product_db:shop_execution {"order_id":"f51883bb16ff43fa8463b05310b01cc7","ref":"","status":"completed"}
[0005] t=1797325200 virtual_telegram:ballot user=100 poll=poll-1 options=[0]
[0006] t=1797325200 virtual_telegram:ballot user=101 poll=poll-1 options=[0]
[0007] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Голосование прошло. Действие ожидает применения.'
[0008] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0009] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1004,"name":"U7001","user_id":7001}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер, поручить мне что-нибудь или предложить действие в отношении участника чата.\nВыбери услугу и опиши, чего хочешь. Перед запуском покажу условия и стоимость; если каких-то данных не хватает, уточню.\n\nСейчас нет активных услуг.\n\n<b>Недавно завершено</b>\n✗ ⚖️ <b>Модерация</b> — бан — Лёха — Покупатель · Отменено · только что\n"}
[0011] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои покупки","callback_data":"sp:mine","message_id":1004,"name":"U7001","user_id":7001}
[0012] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1005 reply_to=None text='🧾 <b>Мои покупки</b>\n• <b>Модерация</b> — бан — Лёха · чат: Тестовая —'
[0013] t=1797325200 virtual_participant:callback_pressed {"button_text":"status","callback_data":"sp:st:f51883bb16ff43fa8463b05310b01cc7","message_id":790,"name":"U7001","user_id":7001}
[0014] t=1797325200 admin_restore:moderation_restoration_started {"order_id":"f51883bb16ff43fa8463b05310b01cc7","stale_public_result_message_id":1003}
[0015] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0016] t=1797325200 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0017] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[],"text":"Голосование прошло: 2 за, 0 против. Действие выполнено. <b>Инициатор:</b> участник #7001. <b>Покупатель:</b> участник #7001. <b>Цель:</b> Лёха (#5005). <b>Действие:</b> Бессрочный бан. <b>Срок:</b> бессрочно. <b>Окончание:</b> срок окончания не установлен (бессрочно). <b>Голосование:</b> 2 за, 0 против."}
[0018] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1003 text='Уточнение по голосованию: решение о бане принято. Telegram показывает '
[0019] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер, поручить мне что-нибудь или предложить действие в отношении участника чата.\nВыбери услугу и опиши, чего хочешь. Перед запуском покажу условия и стоимость; если каких-то данных не хватает, уточню.\n\n⚡ <b>Сейчас активно</b>\n⚖️ <b>Модерация</b> — бан — Лёха\nПокупатель · чат: Тестовая\n"}
[0020] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1004,"name":"U7001","user_id":7001}
[0021] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1007 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Модерация</b> — бан — Лёха — действу'
[0022] t=1797325200 check:check moderation-restore-applied.cancelled_home_truthful: expected=True actual=True OK
[0023] t=1797325200 check:check moderation-restore-applied.cancelled_active_empty: expected=True actual=True OK
[0024] t=1797325200 check:check moderation-restore-applied.cancelled_purchases_truthful: expected=True actual=True OK
[0025] t=1797325200 check:check moderation-restore-applied.cancelled_status_truthful: expected=True actual=True OK
[0026] t=1797325200 check:check moderation-restore-applied.restored_applied_real: expected=True actual=True OK
[0027] t=1797325200 check:check moderation-restore-applied.no_second_ban_or_new_order: expected=True actual=True OK
[0028] t=1797325200 check:check moderation-restore-applied.stale_pending_message_edited_in_place_truthful: expected=True actual=True OK
[0029] t=1797325200 check:check moderation-restore-applied.restored_result_no_stale_waiting: expected=True actual=True OK
[0030] t=1797325200 check:check moderation-restore-applied.exactly_one_truthful_clarification: expected=True actual=True OK
[0031] t=1797325200 check:check moderation-restore-applied.guard_and_active_obligation_truthful: expected=True actual=True OK
[0032] t=1797325200 check:check moderation-restore-applied.clarification_no_tokens: expected=True actual=True OK
[0033] t=1797325200 check:check moderation-restore-applied.repeat_idempotent_no_duplicate: expected=True actual=True OK
[0034] t=1797325200 check:check moderation-restore-applied.active_after_restore_present_and_bound: expected=True actual=True OK
[0035] t=1797325200 check:verdict verdict=PASS
