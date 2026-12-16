# Virtual Telegram run vtsim-20261216T122129Z-lp-combined-tg-shop-telegram-image-pack-36b355

- Scenario: lp-combined-tg-shop-telegram-image-pack
- Verdict: PASS
- Seed: 1234
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 18 (18 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"🎨 Генерации","callback_data":"sp:p:image_generation","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:image_generation:0","text":"Оформить — 750 ⭐"}],[{"data":"sp:bal","text":"Мой баланс"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Сгенерировать изображение</b>\nЗдесь можно пополнять баланс генераций изображений: купленные генерации не сгорают, а бесплатные доступны по действующему дневному лимиту этого чата.\nНапример: пополнить баланс; посмотреть остаток; проверить бесплатные генерации. Это лишь примеры — можно описать своими словами.\n\nБаланс: куплено генераций — 0; бесплатных сегодня — 2 из 2.\n\n<b>Пакет:</b> 5 генераций\n\nЦена: 750 ⭐\n\nПромпт здесь не нужен: выбери пакет, и генерации добавятся к балансу. Баланс и бесплатный лимит показаны по фактическим данным сервера."}
[0004] t=1797325200 virtual_participant:callback_pressed {"button_text":"Оформить — 750 ⭐","callback_data":"sp:start:image_generation:0","message_id":1001,"name":"U7001","user_id":7001}
[0005] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🎨 <b>Генерации</b>\nПакет: 5 генераций\nОбласть действия: эта беседа\nСто'
[0006] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797325200 virtual_participant:callback_pressed {"button_text":"Подтвердить и оплатить","callback_data":"sp:c:b15c660f:750:3d28b43cdf39","message_id":1002,"name":"U7001","user_id":7001}
[0008] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:o:5749e008083a86953cafc4deba29a4ff","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Генерации</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0009] t=1797325200 check:check telegram-image-pack.card_explains_no_prompt: expected=True actual=True OK
[0010] t=1797325200 check:check telegram-image-pack.card_pack_5: expected=True actual=True OK
[0011] t=1797325200 check:check telegram-image-pack.card_price_750: expected=True actual=True OK
[0012] t=1797325200 check:check telegram-image-pack.card_no_prompt_input: expected=True actual=True OK
[0013] t=1797325200 check:check telegram-image-pack.card_no_tokens: expected=True actual=True OK
[0014] t=1797325200 check:check telegram-image-pack.card_has_pack_cta: expected=True actual=True OK
[0015] t=1797325200 check:check telegram-image-pack.preview_pack_and_price: expected=True actual=True OK
[0016] t=1797325200 check:check telegram-image-pack.preview_explains_balance: expected=True actual=True OK
[0017] t=1797325200 check:check telegram-image-pack.preview_no_prompt_request: expected=True actual=True OK
[0018] t=1797325200 check:check telegram-image-pack.preview_confirm_cta: expected=True actual=True OK
[0019] t=1797325200 check:check telegram-image-pack.preview_no_tokens: expected=True actual=True OK
[0020] t=1797325200 check:check telegram-image-pack.preview_has_confirm_callback: expected=True actual=True OK
[0021] t=1797325200 check:check telegram-image-pack.order_created_awaiting_payment: expected=True actual=True OK
[0022] t=1797325200 check:check telegram-image-pack.invoice_750: expected=True actual=True OK
[0023] t=1797325200 check:check telegram-image-pack.quote_pack_5_no_prompt: expected=True actual=True OK
[0024] t=1797325200 check:check telegram-image-pack.result_awaiting_payment_copy: expected=True actual=True OK
[0025] t=1797325200 check:check telegram-image-pack.no_prompt_request_in_transcript: expected=True actual=True OK
[0026] t=1797325200 check:check telegram-image-pack.result_no_tokens: expected=True actual=True OK
[0027] t=1797325200 check:verdict verdict=PASS
