# Virtual Telegram run vtsim-20261216T190951Z-extra-image_credits_artifact-5262c1

- Scenario: extra-image_credits_artifact
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 7 (6 ok)

[0001] t=1797448191 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797448191 virtual_participant:user_message {"message_id":201,"text":"/shop@adminbot","user_id":7001}
[0003] t=1797448191 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:image_generation:0","text":"Оформить — 20 ★"}],[{"data":"sp:bal","text":"Мой баланс"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Сгенерировать изображение</b>\nЗдесь можно пополнять баланс генераций изображений: купленные генерации не сгорают, а бесплатные доступны по действующему дневному лимиту этого чата.\nНапример: пополнить баланс; посмотреть остаток; проверить бесплатные генерации. Это лишь примеры — можно описать своими словами.\n\nБаланс: куплено генераций — 0; бесплатных сегодня — 1 из 1.\n\n<b>Пакет:</b> 3 генерации\n\nЦена: 20 ★\n\nПромпт здесь не нужен: выбери пакет, и генерации добавятся к балансу. Баланс и бесплатный лимит показаны по фактическим данным сервера."}
[0004] t=1797448191 virtual_participant:button_pressed {"data":"sp:p:image_generation","message_id":1001,"user_id":7001}
[0005] t=1797448191 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🎨 <b>Генерации</b>\nПакет: 3 генерации\nОбласть действия: эта беседа\nСто'
[0006] t=1797448191 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797448191 virtual_participant:button_pressed {"data":"sp:start:image_generation:0","message_id":1001,"user_id":7001}
[0008] t=1797448191 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:o:6c0db072b9bdd007fcd16b432767a23b","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Генерации</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0009] t=1797448191 virtual_participant:button_pressed {"data":"sp:c:da5b2682:20:9624a2e29a99","message_id":1002,"user_id":7001}
[0010] t=1797448191 check:check image_credits_artifact:product_card_has_pack_start: expected=True actual=True OK
[0011] t=1797448191 check:check image_credits_artifact:pack_checkout_has_no_prompt_field: expected='preview' actual='preview' OK
[0012] t=1797448191 check:check image_credits_artifact:pack_order_created: expected=1 actual=1 OK
[0013] t=1797448191 check:check image_credits_artifact:pack_invoice_amount_20: expected=20 actual=20 OK
[0014] t=1797448191 check:check image_credits_artifact:pack_order_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual='DELIVERED' MISMATCH
[0015] t=1797448191 check:check image_credits_artifact:durable_pack_lot_quantity_3: expected=3 actual=3 OK
[0016] t=1797448191 check:check image_credits_artifact:paid_balance_3_after_purchase: expected=3 actual=3 OK
[0017] t=1797448191 check:verdict verdict=FAIL
[0018] t=1797448191 scenario:error FrozenInstanceError: cannot assign to field 'IMAGE_PROVIDER_SIMULATION_ENABLED'
[0019] t=1797448191 check:verdict verdict=FAIL
