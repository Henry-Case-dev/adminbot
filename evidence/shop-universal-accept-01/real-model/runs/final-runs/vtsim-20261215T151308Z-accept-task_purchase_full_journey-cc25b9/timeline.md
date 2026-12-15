# Virtual Telegram run vtsim-20261215T151308Z-accept-task_purchase_full_journey-cc25b9

- Scenario: accept-task_purchase_full_journey
- Verdict: PASS
- Seed: 17
- Commit: 0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f
- Checks: 16 (16 ok)

- Final virtual time: 1797347650

[0001] t=1797347588 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"/shop","user_id":7001}
[0002] t=1797347588 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nПокупки и поручения в этой беседе.\n\nСейчас'
[0003] t=1797347588 product_observation:assistant_turn {"bot_messages":["🛒 <b>Магазин</b> — Adminbot\nПокупки и поручения в этой беседе.\n\nСейчас нет активных услуг.\n"],"tools":[],"user_id":7001}
[0004] t=1797347588 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='📋 <b>Дать поручение</b>\nМогу выполнить разовое, продолжительное или от'
[0005] t=1797347588 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797347588 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1002 text='@irina_test, 📋 <b>Поручение</b>\nОпишите поручение: что сделать, когда '
[0007] t=1797347588 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0008] t=1797347588 virtual_participant:user_message {"message_id":5002,"reply_to_message_id":1003,"text":"Через минуту отправь в этот чат сообщение «Проверка поручения принята»","user_id":7001}
[0009] t=1797347588 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1002 text='📋 <b>Поручение</b>\nПоручение: Через минуту отправь в этот чат сообщени'
[0010] t=1797347588 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0011] t=1797347588 product_observation:assistant_turn {"bot_messages":[],"tools":[],"user_id":7001}
[0012] t=1797347588 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:o:68bbc687cec2335803e5abdbdca6d02b","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"📋 <b>Поручение</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0013] t=1797347650 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Проверка поручения принята'
[0014] t=1797347650 check:check task_purchase_full_journey:shop_panel_has_task_product_button: expected=True actual=True OK
[0015] t=1797347650 check:check task_purchase_full_journey:task_product_card_has_start_button: expected=True actual=True OK
[0016] t=1797347650 check:check task_purchase_full_journey:task_checkout_opens_description_prompt: expected='task' actual='task' OK
[0017] t=1797347650 check:check task_purchase_full_journey:natural_task_description_opens_task_preview: expected='task' actual='task' OK
[0018] t=1797347650 check:check task_purchase_full_journey:task_preview_compiled_plan_present: expected=True actual=True OK
[0019] t=1797347650 check:check task_purchase_full_journey:task_preview_no_order_or_invoice: expected=(0, 0) actual=(0, 0) OK
[0020] t=1797347650 check:check task_purchase_full_journey:preview_card_confirm_button: expected=True actual=True OK
[0021] t=1797347650 check:check task_purchase_full_journey:invoice_amount_matches_independent_price: expected=500 actual=500 OK
[0022] t=1797347650 check:check task_purchase_full_journey:task_confirm_creates_order_and_invoice: expected=(1, 1) actual=(1, 1) OK
[0023] t=1797347650 check:check task_purchase_full_journey:task_payment_ledger_credit_500: expected=500 actual=500 OK
[0024] t=1797347650 check:check task_purchase_full_journey:task_materialized_durable_directive: expected=1 actual=1 OK
[0025] t=1797347650 check:check task_purchase_full_journey:plan_creation_is_not_delivery: expected='executing' actual='executing' OK
[0026] t=1797347650 check:check task_purchase_full_journey:task_actual_chat_message_delivered: expected=True actual=True OK
[0027] t=1797347650 check:check task_purchase_full_journey:directive_executed_once: expected=1 actual=1 OK
[0028] t=1797347650 check:check task_purchase_full_journey:order_delivered_only_after_actual_delivery: expected='delivered' actual='delivered' OK
[0029] t=1797347650 check:check task_purchase_full_journey:task_no_duplicate_delivery_after_replay: expected=1 actual=1 OK
[0030] t=1797347650 check:verdict verdict=PASS
