# Virtual Telegram run vtsim-20261216T193717Z-lp-checkout-parallel_and_unusable-c69560

- Scenario: lp-checkout-parallel_and_unusable
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 14 (14 ok)

- Final virtual time: 1797450026

[0001] t=1797449836 virtual_participant:user_message {"message_id":201,"message_thread_id":null,"reply_to_message_id":null,"text":"/shop@adminbot","user_id":7001}
[0002] t=1797449836 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797449836 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797449836 virtual_participant:button_pressed {"data":"sp:per","message_id":1001,"user_id":7001}
[0005] t=1797449836 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='@u7001, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен ст'
[0006] t=1797449836 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797449836 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1001,"user_id":7001}
[0008] t=1797449936 virtual_participant:user_message {"message_id":202,"message_thread_id":null,"reply_to_message_id":null,"text":"/shop@adminbot","user_id":7002}
[0009] t=1797449936 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0010] t=1797449936 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0011] t=1797449936 virtual_participant:button_pressed {"data":"sp:per","message_id":1003,"user_id":7002}
[0012] t=1797449936 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1003 text='@u7002, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен ст'
[0013] t=1797449936 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0014] t=1797449936 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1003,"user_id":7002}
[0015] t=1797450026 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0016] t=1797450026 virtual_participant:user_message {"message_id":203,"message_thread_id":null,"reply_to_message_id":null,"text":"абракадабра","user_id":7002}
[0017] t=1797450026 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Не получилось использовать этот ответ. Напиши обычным сообщением, каки'
[0018] t=1797450026 virtual_participant:user_message {"message_id":204,"message_thread_id":null,"reply_to_message_id":null,"text":"фывапролдж","user_id":7002}
[0019] t=1797450026 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Пока не получается разобрать ответ. Напиши обычным сообщением, каким я'
[0020] t=1797450026 virtual_participant:user_message {"message_id":205,"message_thread_id":null,"reply_to_message_id":null,"text":"щщщ-000-бвгд","user_id":7002}
[0021] t=1797450026 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[],"text":"Не получилось продолжить оформление: ответы не помогли ответить на вопрос. Оформление отменено, ничего не списано и не запущено. Чтобы начать заново, откройте /shop."}
[0022] t=1797450026 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0023] t=1797450026 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=None text='Не получилось продолжить оформление: ответы не помогли ответить на воп'
[0024] t=1797450026 check:check parallel_and_unusable:two_parallel_drafts: expected=True actual=True OK
[0025] t=1797450026 check:check parallel_and_unusable:one_due_checkout_closes: expected='expired' actual='expired' OK
[0026] t=1797450026 check:check parallel_and_unusable:other_buyer_checkout_stays_open: expected=True actual=True OK
[0027] t=1797450026 check:check parallel_and_unusable:sweep_only_own_timeout: expected=1 actual=1 OK
[0028] t=1797450026 check:check parallel_and_unusable:unusable_turn_1_no_corruption: expected=True actual=True OK
[0029] t=1797450026 check:check parallel_and_unusable:unusable_turn_1_no_order_or_invoice: expected=[0, 0] actual=[0, 0] OK
[0030] t=1797450026 check:check parallel_and_unusable:unusable_turn_2_no_corruption: expected=True actual=True OK
[0031] t=1797450026 check:check parallel_and_unusable:unusable_turn_2_no_order_or_invoice: expected=[0, 0] actual=[0, 0] OK
[0032] t=1797450026 check:check parallel_and_unusable:unusable_turn_3_no_corruption: expected=True actual=True OK
[0033] t=1797450026 check:check parallel_and_unusable:unusable_turn_3_no_order_or_invoice: expected=[0, 0] actual=[0, 0] OK
[0034] t=1797450026 check:check parallel_and_unusable:model_semantically_recognizes_unusable: expected=True actual=True OK
[0035] t=1797450026 check:check parallel_and_unusable:guard_counts_non_decreasing: expected=True actual=True OK
[0036] t=1797450026 check:check parallel_and_unusable:three_unusable_answers_close_checkout: expected='cancelled' actual='cancelled' OK
[0037] t=1797450026 check:check parallel_and_unusable:unusable_no_order_or_invoice: expected=[0, 0] actual=[0, 0] OK
[0038] t=1797450026 check:verdict verdict=PASS
