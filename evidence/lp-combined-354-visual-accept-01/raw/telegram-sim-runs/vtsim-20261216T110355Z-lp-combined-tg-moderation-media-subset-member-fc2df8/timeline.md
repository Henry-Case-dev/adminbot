# Virtual Telegram run vtsim-20261216T110355Z-lp-combined-tg-moderation-media-subset-member-fc2df8

- Scenario: lp-combined-tg-moderation-media-subset-member
- Verdict: PASS
- Seed: 350
- Commit: fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2
- Checks: 30 (30 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Покупатель","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":7001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"Покупатель","user_id":7001}
[0004] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Час · 1 час — 111 ⭐"},{"data":"sp:start:moderation:86400","text":"День · 1 день — 555 ⭐"}],[{"data":"sp:start:moderation:604800","text":"Неделя · 7 дней — 777 ⭐"},{"data":"sp:start:moderation:0:s4","text":"бессрочно — 3333 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• Час · 1 час — 111 ⭐\n• День · 1 день — 555 ⭐\n• Неделя · 7 дней — 777 ⭐\n• бессрочно — 3333 ⭐\nЦена: от 111 ⭐\n\n<b>Условия действий:</b>\n• Мут — Бесплатно до 1 дня, далее по тарифам\n• Бан — По тарифам\n• Запрет медиа — Бесплатно до 3 дней, далее по тарифам\n• Снятие мута — Бесплатно\n• Разбан — 321 ⭐\n• Кик — Бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0005] t=1797325200 virtual_participant:callback_pressed {"button_text":"Неделя · 7 дней — 777 ⭐","callback_data":"sp:start:moderation:604800","message_id":1001,"name":"Покупатель","user_id":7001}
[0006] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='⚖️ <b>Модерация</b>\nНазовите участника (@username или именем в чате) л'
[0007] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0008] t=1797325200 virtual_participant:user_message {"message_id":300,"name":"Покупатель","reply_to_message_id":77,"text":"запрети присылать фото и видео на неделю","thread_id":null,"user_id":7001}
[0009] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:ic:93a32327:2579099fa7e3","text":"Оплатить 777 ⭐"}],[{"data":"sp:ie:93a32327","text":"Изменить"}],[{"data":"sp:ix:93a32327","text":"Отмена"}]],"text":"Запретить @u5005 отправлять только фото и видео на 7 дней?\n\n777 ⭐. При отклонении голосования — возврат.\nОграничение продлится ещё на 7 сут. Общий оставшийся срок превысит бесплатные 3 сут."}
[0010] t=1797325200 virtual_participant:callback_pressed {"button_text":"Оплатить 777 ⭐","callback_data":"sp:ic:93a32327:2579099fa7e3","message_id":1002,"name":"Покупатель","user_id":7001}
[0011] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:st:643a3f19da1bc73736db9603504423c6","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0012] t=1797325200 check:check moderation-media-subset-member.disabled_vote_hidden: expected=True actual=True OK
[0013] t=1797325200 check:check moderation-media-subset-member.card_has_46035: expected=True actual=True OK
[0014] t=1797325200 check:check moderation-media-subset-member.card_has_70995: expected=True actual=True OK
[0015] t=1797325200 check:check moderation-media-subset-member.card_has_43860: expected=True actual=True OK
[0016] t=1797325200 check:check moderation-media-subset-member.card_has_90015: expected=True actual=True OK
[0017] t=1797325200 check:check moderation-media-subset-member.card_has_44091: expected=True actual=True OK
[0018] t=1797325200 check:check moderation-media-subset-member.card_has_92495: expected=True actual=True OK
[0019] t=1797325200 check:check moderation-media-subset-member.card_has_86294: expected=True actual=True OK
[0020] t=1797325200 check:check moderation-media-subset-member.card_has_57262: expected=True actual=True OK
[0021] t=1797325200 check:check moderation-media-subset-member.card_has_80144: expected=True actual=True OK
[0022] t=1797325200 check:check moderation-media-subset-member.card_has_45838: expected=True actual=True OK
[0023] t=1797325200 check:check moderation-media-subset-member.disabled_absent_24603: expected=True actual=True OK
[0024] t=1797325200 check:check moderation-media-subset-member.disabled_absent_95429: expected=True actual=True OK
[0025] t=1797325200 check:check moderation-media-subset-member.disabled_absent_91833: expected=True actual=True OK
[0026] t=1797325200 check:check moderation-media-subset-member.card_tariff_buttons: expected=True actual=True OK
[0027] t=1797325200 check:check moderation-media-subset-member.card_member_no_owner_label: expected=True actual=True OK
[0028] t=1797325200 check:check moderation-media-subset-member.card_no_tokens: expected=True actual=True OK
[0029] t=1797325200 check:check moderation-media-subset-member.prompt_scope: expected=True actual=True OK
[0030] t=1797325200 check:check moderation-media-subset-member.preview_stage: expected=True actual=True OK
[0031] t=1797325200 check:check moderation-media-subset-member.subset_scope_wording: expected=True actual=True OK
[0032] t=1797325200 check:check moderation-media-subset-member.price_777: expected=True actual=True OK
[0033] t=1797325200 check:check moderation-media-subset-member.member_no_owner_label: expected=True actual=True OK
[0034] t=1797325200 check:check moderation-media-subset-member.member_payable_copy: expected=True actual=True OK
[0035] t=1797325200 check:check moderation-media-subset-member.member_pay_cta: expected=True actual=True OK
[0036] t=1797325200 check:check moderation-media-subset-member.preview_no_tokens: expected=True actual=True OK
[0037] t=1797325200 check:check moderation-media-subset-member.preview_buttons: expected=True actual=True OK
[0038] t=1797325200 check:check moderation-media-subset-member.member_order_paid_pending: expected=True actual=True OK
[0039] t=1797325200 check:check moderation-media-subset-member.member_invoice_777: expected=True actual=True OK
[0040] t=1797325200 check:check moderation-media-subset-member.member_awaiting_payment_result: expected=True actual=True OK
[0041] t=1797325200 check:check moderation-media-subset-member.result_no_tokens: expected=True actual=True OK
[0042] t=1797325200 check:verdict verdict=PASS
