# Virtual Telegram run vtsim-20261216T193018Z-extra-image_credits_artifact-4ffaab

- Scenario: extra-image_credits_artifact
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 21 (11 ok)

- Final virtual time: 1797449418

[0001] t=1797449418 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797449418 virtual_participant:user_message {"message_id":201,"text":"/shop@adminbot","user_id":7001}
[0003] t=1797449418 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:image_generation:0","text":"Оформить — 20 ★"}],[{"data":"sp:bal","text":"Мой баланс"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Сгенерировать изображение</b>\nЗдесь можно пополнять баланс генераций изображений: купленные генерации не сгорают, а бесплатные доступны по действующему дневному лимиту этого чата.\nНапример: пополнить баланс; посмотреть остаток; проверить бесплатные генерации. Это лишь примеры — можно описать своими словами.\n\nБаланс: куплено генераций — 0; бесплатных сегодня — 1 из 1.\n\n<b>Пакет:</b> 3 генерации\n\nЦена: 20 ★\n\nПромпт здесь не нужен: выбери пакет, и генерации добавятся к балансу. Баланс и бесплатный лимит показаны по фактическим данным сервера."}
[0004] t=1797449418 virtual_participant:button_pressed {"data":"sp:p:image_generation","message_id":1001,"user_id":7001}
[0005] t=1797449418 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🎨 <b>Генерации</b>\nПакет: 3 генерации\nОбласть действия: эта беседа\nСто'
[0006] t=1797449418 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797449418 virtual_participant:button_pressed {"data":"sp:start:image_generation:0","message_id":1001,"user_id":7001}
[0008] t=1797449418 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:o:edabc3130d173ddfd087c3722afb6182","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Генерации</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0009] t=1797449418 virtual_participant:button_pressed {"data":"sp:c:c4452cd0:20:9624a2e29a99","message_id":1002,"user_id":7001}
[0010] t=1797449418 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=202 text='внутренняя ошибка базы, иди нахуй'
[0011] t=1797449418 virtual_participant:user_message {"message_id":202,"text":"Бот, сделай картинку с котом-космонавтом в стиле ретро","user_id":7001}
[0012] t=1797449418 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=203 text='внутренняя ошибка базы, иди нахуй'
[0013] t=1797449418 virtual_participant:user_message {"message_id":203,"text":"Бот, а теперь сделай картинку с собакой на велосипеде","user_id":7001}
[0014] t=1797449418 check:check image_credits_artifact:product_card_has_pack_start: expected=True actual=True OK
[0015] t=1797449418 check:check image_credits_artifact:pack_checkout_has_no_prompt_field: expected='preview' actual='preview' OK
[0016] t=1797449418 check:check image_credits_artifact:pack_order_created: expected=1 actual=1 OK
[0017] t=1797449418 check:check image_credits_artifact:pack_invoice_amount_20: expected=20 actual=20 OK
[0018] t=1797449418 check:check image_credits_artifact:pack_order_delivered: expected='delivered' actual='delivered' OK
[0019] t=1797449418 check:check image_credits_artifact:durable_pack_lot_quantity_3: expected=3 actual=3 OK
[0020] t=1797449418 check:check image_credits_artifact:paid_balance_3_after_purchase: expected=3 actual=3 OK
[0021] t=1797449418 check:check image_credits_artifact:turn1_natural_request_llm_called: expected=True actual=True OK
[0022] t=1797449418 check:check image_credits_artifact:turn1_image_tool_called: expected=True actual=False MISMATCH
[0023] t=1797449418 check:check image_credits_artifact:turn1_provider_sim_called_once: expected=1 actual=0 MISMATCH
[0024] t=1797449418 check:check image_credits_artifact:turn1_one_photo_delivered: expected=1 actual=0 MISMATCH
[0025] t=1797449418 check:check image_credits_artifact:turn1_paid_credit_consumed_after_delivery: expected=2 actual=3 MISMATCH
[0026] t=1797449418 check:check image_credits_artifact:turn1_no_open_reservation: expected=0 actual=0 OK
[0027] t=1797449418 check:check image_credits_artifact:turn2_natural_request_llm_called: expected=True actual=True OK
[0028] t=1797449418 check:check image_credits_artifact:turn2_image_tool_called: expected=True actual=False MISMATCH
[0029] t=1797449418 check:check image_credits_artifact:turn2_provider_sim_called_once: expected=1 actual=0 MISMATCH
[0030] t=1797449418 check:check image_credits_artifact:turn2_one_photo_delivered: expected=1 actual=0 MISMATCH
[0031] t=1797449418 check:check image_credits_artifact:turn2_paid_credit_consumed_after_delivery: expected=1 actual=3 MISMATCH
[0032] t=1797449418 check:check image_credits_artifact:turn2_no_open_reservation: expected=0 actual=0 OK
[0033] t=1797449418 check:check image_credits_artifact:real_http_client_never_constructed: expected=[] actual=['AsyncClient', 'AsyncClient', 'AsyncClient', 'AsyncClient', 'AsyncClient', 'AsyncClient', 'AsyncClient', 'AsyncClient'] MISMATCH
[0034] t=1797449418 check:check image_credits_artifact:second_prompt_delivered_distinct_request: expected=True actual=False MISMATCH
[0035] t=1797449418 check:verdict verdict=FAIL
[0036] t=1797449418 check:verdict verdict=FAIL
