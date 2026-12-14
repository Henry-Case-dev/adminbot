# Virtual Telegram run vtsim-20261214T224533Z-shop-price-349-telegram-telegram-member-main-6a2f54

- Scenario: shop-price-349-telegram-telegram-member-main
- Verdict: PASS
- Seed: 349
- Commit: 071510dd852c70e4b075abf439578a48887d5f23
- Checks: 0 (0 ok)

- Final virtual time: 1797238800

[0001] t=1797238800 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nПокупки и поручения в этой беседе.\n\nСейчас'
[0002] t=1797238800 virtual_participant:callback_pressed {"button_text":"📋 Поручения","callback_data":"sp:p:task","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797238800 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:task:0","text":"Оформить — 500 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"📋 <b>Дать поручение</b>\nМогу выполнить разовое, продолжительное или отложенное поручение.\n\n<b>Тарифы:</b>\n• разово — 500 ⭐\n\n<b>Что нужно:</b> Опишите поручение обычным сообщением: что сделать, когда и до какого момента."}
[0004] t=1797238800 virtual_participant:callback_pressed {"button_text":"Оформить — 500 ⭐","callback_data":"sp:start:task:0","message_id":1001,"name":"U7001","user_id":7001}
[0005] t=1797238800 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='📋 <b>Поручение</b>\nОпишите поручение: что сделать, когда и до какого м'
[0006] t=1797238800 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797238800 virtual_participant:user_message {"name":"U7001","text":"Напомни полить цветы","user_id":7001}
[0008] t=1797238800 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:c:8bbc44ec:500:628513addf3c","text":"Подтвердить и оплатить"}],[{"data":"sp:bk:8bbc44ec","text":"← Назад"},{"data":"sp:e:8bbc44ec","text":"Изменить"}],[{"data":"sp:x:8bbc44ec","text":"Отмена"}]],"text":"📋 <b>Поручение</b>\nПоручение: Напомни полить цветы\nОбласть действия: эта беседа\nСрок: разово\nСтоимость: 500 ⭐\n\nОплата звёздами Telegram. Звёзды спишутся при оплате счёта. Если оплата не пройдёт или вы отмените оформление до неё, списания не будет. Если поручение выполнится не полностью, напишите /paysupport. Оплату проверим."}
[0009] t=1797238800 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nПокупки и поручения в этой беседе.\n\nСейчас'
[0010] t=1797238800 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1003,"name":"U7001","user_id":7001}
[0011] t=1797238800 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Час · 1 час — 111 ⭐"},{"data":"sp:start:moderation:86400","text":"День · 1 день — 555 ⭐"}],[{"data":"sp:start:moderation:604800","text":"Неделя · 7 дней — 777 ⭐"},{"data":"sp:start:moderation:0:s4","text":"бессрочно — 3333 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи административное действие в отношении участника. Конфа проголосует, выполнять его или нет.\n\n<b>Тарифы:</b>\n• Час · 1 час — 111 ⭐\n• День · 1 день — 555 ⭐\n• Неделя · 7 дней — 777 ⭐\n• бессрочно — 3333 ⭐\nЦена: от 111 ⭐\n\n<b>Условия действий:</b>\n• Мут — Бесплатно до 1 дня, далее по тарифам\n• Бан — По тарифам\n• Запрет медиа — Бесплатно до 3 дней, далее по тарифам\n• Снятие мута — Бесплатно\n• Разбан — 321 ⭐\n• Кик — Бесплатно\n\n<b>Что нужно:</b> Назовите участника (@username или именем в чате) либо ответьте на его сообщение и опишите действие своими словами — я уточню детали.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0012] t=1797238800 check:verdict verdict=PASS
