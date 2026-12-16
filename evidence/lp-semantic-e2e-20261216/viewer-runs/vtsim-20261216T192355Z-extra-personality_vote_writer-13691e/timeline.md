# Virtual Telegram run vtsim-20261216T192355Z-extra-personality_vote_writer-13691e

- Scenario: extra-personality_vote_writer
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 18 (15 ok)

- Final virtual time: 1797453237

[0001] t=1797449035 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797449035 virtual_participant:user_message {"message_id":201,"text":"/shop@adminbot","user_id":9001}
[0003] t=1797449035 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797449035 virtual_participant:button_pressed {"data":"sp:per","message_id":1001,"user_id":9001}
[0005] t=1797449035 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='@owner, 🗳 <b>Личность через голосование</b>\nОпишите предлагаемую лично'
[0006] t=1797449035 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797449035 virtual_participant:button_pressed {"data":"sp:start:personality_vote:0","message_id":1001,"user_id":9001}
[0008] t=1797449035 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:af75fb8e","text":"Да"}],[{"data":"sp:ce:af75fb8e","text":"Изменить"},{"data":"sp:cx:af75fb8e","text":"Отмена"}]],"text":"Предлагаем эту личность?\nЛичность для Виртуальная тестовая\nзагадочный астроном: говорит о звёздах и загадывает короткие загадки\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0009] t=1797449035 virtual_participant:user_message {"message_id":202,"text":"Ты загадочный астроном: говори о звёздах и загадывай короткие загадки.","user_id":9001}
[0010] t=1797449035 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:af75fb8e:86400","text":"1 день — 150 ★"}],[{"data":"sp:bk:af75fb8e","text":"← Назад"},{"data":"sp:x:af75fb8e","text":"Отмена"}]],"text":"🗳 <b>Личность через голосование</b>\nВыбери срок:\nВыбери тариф до 17.12 00:24\n\nСуть: загадочный астроном: говорит о звёздах и загадывает короткие загадки\n"}
[0011] t=1797449035 virtual_participant:button_pressed {"data":"sp:cc:af75fb8e","message_id":1002,"user_id":9001}
[0012] t=1797449035 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:ic:af75fb8e:2457384f5be2","text":"Начать голосование"}],[{"data":"sp:ie:af75fb8e","text":"Изменить"}],[{"data":"sp:ix:af75fb8e","text":"Отмена"}]],"text":"Предложение новой личности\nЛичность: загадочный астроном: говорит о звёздах и загадывает короткие загадки\nОбласть: этот чат.\nСрок роли: 1 сут.\nСтоимость: 150 ★.\nДля вас бесплатно · 0 ★.\nУсловия: изменение вступит в силу по результату голосования.\nРешение: «За» больше «Против» — предложение одобрено; при равенстве голосов или при отсутствии голосов — отклонено. Один голос «За» при отсутствии «Против» достаточен. Длительность голосования 10 мин.\n\nВыбери тариф до 17.12 00:24"}
[0013] t=1797449035 virtual_participant:button_pressed {"data":"sp:nd:af75fb8e:86400","message_id":1002,"user_id":9001}
[0014] t=1797449035 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:st:d6c763a9757fb88aba256619f1bf3984","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Запускаю голосование."}
[0015] t=1797449035 virtual_participant:button_pressed {"data":"sp:ic:af75fb8e:2457384f5be2","message_id":1002,"user_id":9001}
[0016] t=1797449035 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=600 closes_at=1797449635
[0017] t=1797449035 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0018] t=1797449035 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Предложение новой личности для этого чата. Полный текст ниже — неизмен'
[0019] t=1797449035 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0020] t=1797449035 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0021] t=1797449035 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0022] t=1797449636 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797449635 total=3
[0023] t=1797449636 virtual_telegram:poll_stopped {"closed_at":1797449636,"message_id":1003,"poll_id":"poll-1","total":3}
[0024] t=1797449636 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0025] t=1797449636 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1003}
[0026] t=1797449636 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=1003 text='<b>Принято: 3 за, 0 против.</b> Цель - <b>загадочный астроном</b>: гов'
[0027] t=1797449636 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Загадочный астроном, ёпта. Смотрю на звёзды, загадываю загадки, по неб'
[0028] t=1797449636 virtual_participant:user_message {"message_id":203,"text":"Бот, ты кто такой?","user_id":7001}
[0029] t=1797453237 check:check personality_vote_writer:personality_choice_offers_vote: expected=True actual=True OK
[0030] t=1797453237 check:check personality_vote_writer:vote_checkout_awaits_description: expected='awaiting_description' actual='awaiting_description' OK
[0031] t=1797453237 check:check personality_vote_writer:natural_description_reaches_content_confirm: expected='awaiting_content_confirm' actual='awaiting_content_confirm' OK
[0032] t=1797453237 check:check personality_vote_writer:description_saved: expected=True actual=True OK
[0033] t=1797453237 check:check personality_vote_writer:no_writer_during_checkout_answer: expected=0 actual=0 OK
[0034] t=1797453237 check:check personality_vote_writer:content_confirm_card_for_vote: expected=True actual=True OK
[0035] t=1797453237 check:check personality_vote_writer:owner_free_order_created: expected=1 actual=1 OK
[0036] t=1797453237 check:check personality_vote_writer:no_invoice_for_owner_free: expected=0 actual=0 OK
[0037] t=1797453237 check:check personality_vote_writer:native_poll_published: expected=1 actual=1 OK
[0038] t=1797453237 check:check personality_vote_writer:poll_question_contains_proposal: expected=True actual=False MISMATCH
[0039] t=1797453237 check:check personality_vote_writer:vote_executed: expected='executed' actual='executed' OK
[0040] t=1797453237 check:check personality_vote_writer:order_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0041] t=1797453237 check:check personality_vote_writer:bot_persona_has_voted_character: expected=True actual=True OK
[0042] t=1797453237 check:check personality_vote_writer:writer_persona_block_has_character: expected=True actual=True OK
[0043] t=1797453237 check:check personality_vote_writer:writer_called_after_vote: expected=True actual=True OK
[0044] t=1797453237 check:check personality_vote_writer:writer_system_includes_voted_persona: expected=True actual=True OK
[0045] t=1797453237 check:check personality_vote_writer:vote_expired_after_term: expected='expired' actual='executed' MISMATCH
[0046] t=1797453237 check:check personality_vote_writer:baseline_persona_restored_after_expiry: expected='исходная личность' actual='загадочный астроном: говорит о звёздах и загадывает короткие загадки' MISMATCH
[0047] t=1797453237 check:verdict verdict=FAIL
[0048] t=1797453237 check:verdict verdict=FAIL
