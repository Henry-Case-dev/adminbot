# Virtual Telegram run vtsim-20261216T122103Z-lp-combined-tg-moderation-media-subset-owner-b34601

- Scenario: lp-combined-tg-moderation-media-subset-owner
- Verdict: PASS
- Seed: 350
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 29 (29 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Владелец","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":5885953495}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"Владелец","user_id":5885953495}
[0004] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Час · 1 час — 111 ⭐"},{"data":"sp:start:moderation:86400","text":"День · 1 день — 555 ⭐"}],[{"data":"sp:start:moderation:604800","text":"Неделя · 7 дней — 777 ⭐"},{"data":"sp:start:moderation:0:s4","text":"бессрочно — 3333 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• Час · 1 час — 111 ⭐\n• День · 1 день — 555 ⭐\n• Неделя · 7 дней — 777 ⭐\n• бессрочно — 3333 ⭐\nЦена: от 111 ⭐\n\n<b>Условия действий:</b>\n• Мут — Бесплатно до 1 дня, далее по тарифам\n• Бан — По тарифам\n• Запрет медиа — Бесплатно до 3 дней, далее по тарифам\n• Снятие мута — Бесплатно\n• Разбан — 321 ⭐\n• Кик — Бесплатно\n\nДля вас бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0005] t=1797325200 virtual_participant:callback_pressed {"button_text":"Неделя · 7 дней — 777 ⭐","callback_data":"sp:start:moderation:604800","message_id":1001,"name":"Владелец","user_id":5885953495}
[0006] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='⚖️ <b>Модерация</b>\nНазовите участника (@username или именем в чате) л'
[0007] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0008] t=1797325200 virtual_participant:user_message {"message_id":300,"name":"Владелец","reply_to_message_id":77,"text":"запрети присылать фото и видео на неделю","thread_id":null,"user_id":5885953495}
[0009] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:ic:eed05dc1:50558a1ac0cd","text":"Начать голосование"}],[{"data":"sp:ie:eed05dc1","text":"Изменить"}],[{"data":"sp:ix:eed05dc1","text":"Отмена"}]],"text":"Запретить @u5005 отправлять только фото и видео на 7 дней?\n\nСтоимость: 777 ⭐. Для вас бесплатно · 0 ⭐. Решает голосование.\nОграничение продлится ещё на 7 сут. Общий оставшийся срок превысит бесплатные 3 сут."}
[0010] t=1797325200 virtual_participant:callback_pressed {"button_text":"Начать голосование","callback_data":"sp:ic:eed05dc1:50558a1ac0cd","message_id":1002,"name":"Владелец","user_id":5885953495}
[0011] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:st:2b5075bffdf0bc23f1c0318a43ed4329","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Запускаю голосование."}
[0012] t=1797325200 check:check moderation-media-subset-owner.disabled_vote_hidden: expected=True actual=True OK
[0013] t=1797325200 check:check moderation-media-subset-owner.card_has_60410: expected=True actual=True OK
[0014] t=1797325200 check:check moderation-media-subset-owner.card_has_1356: expected=True actual=True OK
[0015] t=1797325200 check:check moderation-media-subset-owner.card_has_15671: expected=True actual=True OK
[0016] t=1797325200 check:check moderation-media-subset-owner.card_has_41544: expected=True actual=True OK
[0017] t=1797325200 check:check moderation-media-subset-owner.card_has_23824: expected=True actual=True OK
[0018] t=1797325200 check:check moderation-media-subset-owner.card_has_19240: expected=True actual=True OK
[0019] t=1797325200 check:check moderation-media-subset-owner.card_has_29172: expected=True actual=True OK
[0020] t=1797325200 check:check moderation-media-subset-owner.card_has_26166: expected=True actual=True OK
[0021] t=1797325200 check:check moderation-media-subset-owner.card_has_76455: expected=True actual=True OK
[0022] t=1797325200 check:check moderation-media-subset-owner.card_has_47726: expected=True actual=True OK
[0023] t=1797325200 check:check moderation-media-subset-owner.disabled_absent_16423: expected=True actual=True OK
[0024] t=1797325200 check:check moderation-media-subset-owner.disabled_absent_15756: expected=True actual=True OK
[0025] t=1797325200 check:check moderation-media-subset-owner.disabled_absent_14130: expected=True actual=True OK
[0026] t=1797325200 check:check moderation-media-subset-owner.card_tariff_buttons: expected=True actual=True OK
[0027] t=1797325200 check:check moderation-media-subset-owner.card_owner_privilege_once: expected=True actual=True OK
[0028] t=1797325200 check:check moderation-media-subset-owner.card_no_tokens: expected=True actual=True OK
[0029] t=1797325200 check:check moderation-media-subset-owner.prompt_scope: expected=True actual=True OK
[0030] t=1797325200 check:check moderation-media-subset-owner.preview_stage: expected=True actual=True OK
[0031] t=1797325200 check:check moderation-media-subset-owner.subset_scope_wording: expected=True actual=True OK
[0032] t=1797325200 check:check moderation-media-subset-owner.price_777: expected=True actual=True OK
[0033] t=1797325200 check:check moderation-media-subset-owner.owner_privilege_once: expected=True actual=True OK
[0034] t=1797325200 check:check moderation-media-subset-owner.owner_vote_cta: expected=True actual=True OK
[0035] t=1797325200 check:check moderation-media-subset-owner.preview_no_tokens: expected=True actual=True OK
[0036] t=1797325200 check:check moderation-media-subset-owner.preview_buttons: expected=True actual=True OK
[0037] t=1797325200 check:check moderation-media-subset-owner.owner_order_free: expected=True actual=True OK
[0038] t=1797325200 check:check moderation-media-subset-owner.owner_no_invoice: expected=True actual=True OK
[0039] t=1797325200 check:check moderation-media-subset-owner.vote_started_result: expected=True actual=True OK
[0040] t=1797325200 check:check moderation-media-subset-owner.result_no_tokens: expected=True actual=True OK
[0041] t=1797325200 check:verdict verdict=PASS
