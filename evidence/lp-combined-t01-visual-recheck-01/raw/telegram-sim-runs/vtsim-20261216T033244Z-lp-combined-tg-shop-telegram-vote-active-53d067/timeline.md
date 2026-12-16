# Virtual Telegram run vtsim-20261216T033244Z-lp-combined-tg-shop-telegram-vote-active-53d067

- Scenario: lp-combined-tg-shop-telegram-vote-active
- Verdict: PASS
- Seed: 1234
- Commit: 38c24c2a34261a70b55ff36ecbf2cd6e594fa805
- Checks: 18 (18 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Час · 1 час — Бесплатно"},{"data":"sp:start:moderation:86400","text":"День · 1 день — Бесплатно"}],[{"data":"sp:start:moderation:604800","text":"Неделя · 7 дней — Бесплатно"},{"data":"sp:start:moderation:0:s4","text":"бессрочно — Бесплатно"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• Час · 1 час — Бесплатно\n• День · 1 день — Бесплатно\n• Неделя · 7 дней — Бесплатно\n• бессрочно — Бесплатно\n\n<b>Условия действий:</b>\n• Мут — Бесплатно до 1 дня, далее по тарифам\n• Бан — Бесплатно\n• Запрет медиа — Бесплатно до 3 дней, далее по тарифам\n• Снятие мута — Бесплатно\n• Разбан — Бесплатно\n• Кик — Бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0004] t=1797325200 virtual_participant:callback_pressed {"button_text":"Час · 1 час — Бесплатно","callback_data":"sp:start:moderation:3600","message_id":1001,"name":"U7001","user_id":7001}
[0005] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='⚖️ <b>Модерация</b>\nНазовите участника (@username или именем в чате) л'
[0006] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797325200 virtual_participant:user_message {"message_id":710,"name":"Покупатель","reply_to_message_id":77,"text":"запрети присылать фото и видео на неделю","user_id":7001}
[0008] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:ic:893d1ed9:0b3c4a4f2a8c","text":"Начать голосование"}],[{"data":"sp:ie:893d1ed9","text":"Изменить"}],[{"data":"sp:ix:893d1ed9","text":"Отмена"}]],"text":"Запретить @u5005 отправлять только фото и видео на 7 дней?\n\nБесплатно. Решает голосование."}
[0009] t=1797325200 virtual_participant:callback_pressed {"button_text":"Начать голосование","callback_data":"sp:ic:893d1ed9:0b3c4a4f2a8c","message_id":1002,"name":"U7001","user_id":7001}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:st:c14689043778299469121280deedf308","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Запускаю голосование."}
[0011] t=1797325200 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=3600 closes_at=1797328800
[0012] t=1797325200 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0013] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0014] t=1797325200 product_db:shop_execution {"order_id":"c14689043778299469121280deedf308","ref":"","status":"completed"}
[0015] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0016] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1005,"name":"U7001","user_id":7001}
[0017] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1006 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Модерация</b> — запрет медиа — Лёха '
[0018] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои покупки","callback_data":"sp:mine","message_id":1005,"name":"U7001","user_id":7001}
[0019] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1007 reply_to=None text='🧾 <b>Мои покупки</b>\n• <b>Модерация</b> — запрет медиа — Лёха · чат: Т'
[0020] t=1797325200 virtual_participant:callback_pressed {"button_text":"status","callback_data":"sp:st:c14689043778299469121280deedf308","message_id":750,"name":"U7001","user_id":7001}
[0021] t=1797325200 check:check telegram-vote-active.moderation_start_callback: expected=True actual=True OK
[0022] t=1797325200 check:check telegram-vote-active.preview_stage: expected=True actual=True OK
[0023] t=1797325200 check:check telegram-vote-active.preview_subset_scope: expected=True actual=True OK
[0024] t=1797325200 check:check telegram-vote-active.preview_free_vote: expected=True actual=True OK
[0025] t=1797325200 check:check telegram-vote-active.preview_start_vote_cta: expected=True actual=True OK
[0026] t=1797325200 check:check telegram-vote-active.preview_confirm_callback: expected=True actual=True OK
[0027] t=1797325200 check:check telegram-vote-active.confirm_starts_vote: expected=True actual=True OK
[0028] t=1797325200 check:check telegram-vote-active.moderation_order_created: expected=True actual=True OK
[0029] t=1797325200 check:check telegram-vote-active.real_vote_open_record: expected=True actual=True OK
[0030] t=1797325200 check:check telegram-vote-active.home_shows_open_vote_closes_at: expected=True actual=True OK
[0031] t=1797325200 check:check telegram-vote-active.home_vote_countdown_not_role_ttl: expected=True actual=True OK
[0032] t=1797325200 check:check telegram-vote-active.active_shows_open_vote: expected=True actual=True OK
[0033] t=1797325200 check:check telegram-vote-active.active_vote_deadline_uses_closes_at: expected=True actual=True OK
[0034] t=1797325200 check:check telegram-vote-active.active_vote_exact_t01_copy: expected=True actual=True OK
[0035] t=1797325200 check:check telegram-vote-active.active_vote_cancel_callback_bound: expected=True actual=True OK
[0036] t=1797325200 check:check telegram-vote-active.purchases_vote_truthful_open_status: expected=True actual=True OK
[0037] t=1797325200 check:check telegram-vote-active.purchases_vote_no_quote_ttl: expected=True actual=True OK
[0038] t=1797325200 check:check telegram-vote-active.status_card_vote_truthful: expected=True actual=True OK
[0039] t=1797325200 check:verdict verdict=PASS
