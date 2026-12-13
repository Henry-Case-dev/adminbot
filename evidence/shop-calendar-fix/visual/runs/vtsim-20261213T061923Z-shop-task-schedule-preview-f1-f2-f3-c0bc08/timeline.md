# Virtual Telegram run vtsim-20261213T061923Z-shop-task-schedule-preview-f1-f2-f3-c0bc08

- Scenario: shop-task-schedule-preview-f1-f2-f3
- Verdict: PASS
- Seed: 0
- Commit: 2f81cb071cb5cc0ebe0f88a28d4c0886c35b2f06
- Checks: 11 (11 ok)

- Final virtual time: 1797143244

[0001] t=1797142763 virtual_participant:user_message {"name":"Покупатель","text":"Бот, напоминай каждые 2 минуты, 3 раза","user_id":7001}
[0002] t=1797142763 bot:message_sent chat=-1005778012842 msg=9101 reply_to=None text='📋 <b>Поручение</b>\nПоручение: Бот, напоминай каждые 2 минуты, 3 раза\nО'
[0003] check:check card_estimate_equals_runtime_count: expected=3 actual=3 OK
[0004] check:check card_shows_three_runs: expected=True actual=True OK
[0005] check:check card_shows_scale_three: expected=True actual=True OK
[0006] check:check card_shows_actual_end: expected=True actual=True OK
[0007] t=1797142884 virtual_participant:callback_pressed {"button_text":"Подтвердить","callback_data":"sp:c:8868298c:7:985ee3c44b5c","message_id":9101,"name":"Покупатель","result":"Условия поручения обновились. Проверьте новую карточку и подтвердите ещё раз. Звёзды не списаны.","user_id":7001}
[0008] check:check delayed_confirm_creates_no_order: expected=0 actual=0 OK
[0009] check:check delayed_confirm_sends_no_invoice: expected=0 actual=0 OK
[0010] t=1797142884 bot:message_edited {"message_id":9101,"reply_markup":[[{"data":"sp:c:8868298c:7:7a953d1d9d72","text":"Подтвердить и оплатить"}],[{"data":"sp:bk:8868298c","text":"← Назад"},{"data":"sp:e:8868298c","text":"Изменить"}],[{"data":"sp:x:8868298c","text":"Отмена"}]],"text":"📋 <b>Поручение</b>\nПоручение: Бот, напоминай каждые 2 минуты, 3 раза\nОбласть действия: эта беседа\nСрок: каждые 2 минуты, 3 раза, последний запуск 13.12 06:27 UTC\nМасштаб: ≈ 3 запуска по расписанию; точное число зависит от момента запуска\nСтоимость: 7 ⭐\n\nОплата звёздами Telegram. При ошибке или отмене звёзды не списываются."}
[0011] check:check rerendered_card_keeps_three_runs: expected=True actual=True OK
[0012] t=1797142884 virtual_participant:callback_pressed {"button_text":"Подтвердить","callback_data":"sp:c:8868298c:7:7a953d1d9d72","message_id":9101,"name":"Покупатель","result":"счёт выставлен","user_id":7001}
[0013] t=1797142884 bot:message_edited {"message_id":9101,"reply_markup":[[{"data":"sp:o:6e25e864540490acf1a62e70743817f1","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"📋 <b>Поручение</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0014] t=1797142884 shop:shop_order_created {"buyer":7001,"duration_seconds":0,"order_id":"6e25e864540490acf1a62e70743817f1","price":7,"product":"task","status":"awaiting_payment"}
[0015] check:check fresh_confirm_charges_the_shown_price: expected=7 actual=7 OK
[0016] t=1797143004 directive_runner:message_sent chat=-1005778012842 msg=9201 reply_to=None text='напоминание'
[0017] t=1797143124 directive_runner:message_sent chat=-1005778012842 msg=9202 reply_to=None text='напоминание'
[0018] t=1797143244 directive_runner:message_sent chat=-1005778012842 msg=9203 reply_to=None text='напоминание'
[0019] t=1797143244 shop:order_state {"order_id":"6e25e864540490acf1a62e70743817f1","status":"delivered"}
[0020] check:check runtime_delivers_three_runs: expected=3 actual=3 OK
[0021] check:check runtime_last_delivery_equals_shown_end: expected='13.12 06:27' actual='13.12 06:27' OK
[0022] check:check runtime_first_delivery_is_starts_at: expected=1797143004 actual=1797143004 OK
[0023] check:verdict verdict=PASS
