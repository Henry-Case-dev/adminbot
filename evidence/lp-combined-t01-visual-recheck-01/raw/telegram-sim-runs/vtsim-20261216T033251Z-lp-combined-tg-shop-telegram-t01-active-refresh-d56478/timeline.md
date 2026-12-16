# Virtual Telegram run vtsim-20261216T033251Z-lp-combined-tg-shop-telegram-t01-active-refresh-d56478

- Scenario: lp-combined-tg-shop-telegram-t01-active-refresh
- Verdict: PASS
- Seed: 1234
- Commit: 38c24c2a34261a70b55ff36ecbf2cd6e594fa805
- Checks: 22 (22 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1002 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Поручение</b> — Отвечать Лёхе на лат'
[0004] t=1797325200 virtual_participant:callback_pressed {"button_text":"Остановить: Личность — Пират · чат: Тестовая","callback_data":"sp:oc:7a764935866646a6b357e453b3a70fee","message_id":1002,"name":"U7001","user_id":7001}
[0005] t=1797325200 virtual_telegram:message_edited {"chat_id":7001,"message_id":1002,"reply_markup":[[{"data":"sp:oc:1d713ead262c4f78b86310e38eb62e8e","text":"Остановить: Поручение — Отвечать Лё…на латинском · чат: Тестовая"}],[{"data":"sp:oc:809e8e05545946f08a9a8b155e58be7e","text":"Отменить: Модерация — запрет медиа — Лёха · чат: Тестовая"}],[{"data":"sp:oc:8a44340f159f47409e5b8e7d9f0b3b17","text":"Остановить: Модерация — бан — Лёха · чат: Тестовая"}],[{"data":"sp:oc:a61e6125c38c4dd1867b3a7d41ed9025","text":"Отменить: Поручение — Разовое поручение к отмене · чат: Тестовая"}]],"text":"⏳ <b>Мои активные услуги</b>\n• <b>Поручение</b> — Отвечать Лёхе на латинском — действует до 16.12 14:00 · осталось 1 дн · чат: Тестовая\n• <b>Модерация</b> — запрет медиа — Лёха — Идёт голосование · до 15.12 15:00 · осталось 1 ч · чат: Тестовая\n• <b>Модерация</b> — бан — Лёха — действует бессрочно · чат: Тестовая\n• <b>Поручение</b> — Разовое поручение к отмене — Выполняю поручение · до 16.12 14:00 · осталось 1 дн · чат: Тестовая"}
[0006] t=1797325200 virtual_participant:callback_pressed {"button_text":"Отменить: Поручение — Разовое поручение к отмене · чат: Тестовая","callback_data":"sp:oc:a61e6125c38c4dd1867b3a7d41ed9025","message_id":1002,"name":"U7001","user_id":7001}
[0007] t=1797325200 virtual_telegram:message_edited {"chat_id":7001,"message_id":1002,"reply_markup":[[{"data":"sp:oc:1d713ead262c4f78b86310e38eb62e8e","text":"Остановить: Поручение — Отвечать Лё…на латинском · чат: Тестовая"}],[{"data":"sp:oc:809e8e05545946f08a9a8b155e58be7e","text":"Отменить: Модерация — запрет медиа — Лёха · чат: Тестовая"}],[{"data":"sp:oc:8a44340f159f47409e5b8e7d9f0b3b17","text":"Остановить: Модерация — бан — Лёха · чат: Тестовая"}]],"text":"⏳ <b>Мои активные услуги</b>\n• <b>Поручение</b> — Отвечать Лёхе на латинском — действует до 16.12 14:00 · осталось 1 дн · чат: Тестовая\n• <b>Модерация</b> — запрет медиа — Лёха — Идёт голосование · до 15.12 15:00 · осталось 1 ч · чат: Тестовая\n• <b>Модерация</b> — бан — Лёха — действует бессрочно · чат: Тестовая"}
[0008] t=1797325200 virtual_participant:callback_pressed {"button_text":"Остановить: Модерация — бан — Лёха · чат: Тестовая","callback_data":"sp:oc:8a44340f159f47409e5b8e7d9f0b3b17","message_id":1002,"name":"U7001","user_id":7001}
[0009] t=1797325200 virtual_telegram:message_edited {"chat_id":7001,"message_id":1002,"reply_markup":[[{"data":"sp:oc:1d713ead262c4f78b86310e38eb62e8e","text":"Остановить: Поручение — Отвечать Лё…на латинском · чат: Тестовая"}],[{"data":"sp:oc:809e8e05545946f08a9a8b155e58be7e","text":"Отменить: Модерация — запрет медиа — Лёха · чат: Тестовая"}]],"text":"⏳ <b>Мои активные услуги</b>\n• <b>Поручение</b> — Отвечать Лёхе на латинском — действует до 16.12 14:00 · осталось 1 дн · чат: Тестовая\n• <b>Модерация</b> — запрет медиа — Лёха — Идёт голосование · до 15.12 15:00 · осталось 1 ч · чат: Тестовая"}
[0010] t=1797325200 check:check telegram-t01-active-refresh.orders_seeded_real: expected=True actual=True OK
[0011] t=1797325200 check:check telegram-t01-active-refresh.initial_vote_uses_override_moscow: expected=True actual=True OK
[0012] t=1797325200 check:check telegram-t01-active-refresh.initial_vote_not_yet_global_yekaterinburg: expected=True actual=True OK
[0013] t=1797325200 check:check telegram-t01-active-refresh.initial_delivered_directive_row_role_term: expected=True actual=True OK
[0014] t=1797325200 check:check telegram-t01-active-refresh.initial_timed_directive_row_role_term: expected=True actual=True OK
[0015] t=1797325200 check:check telegram-t01-active-refresh.initial_indefinite_directive_row: expected=True actual=True OK
[0016] t=1797325200 check:check telegram-t01-active-refresh.initial_executing_order_row_and_control: expected=True actual=True OK
[0017] t=1797325200 check:check telegram-t01-active-refresh.initial_all_controls_bound_and_distinct: expected=True actual=True OK
[0018] t=1797325200 check:check telegram-t01-active-refresh.initial_control_labels_semantic: expected=True actual=True OK
[0019] t=1797325200 check:check telegram-t01-active-refresh.stop_personality_answer: expected=True actual=True OK
[0020] t=1797325200 check:check telegram-t01-active-refresh.stop_personality_no_new_private_message: expected=True actual=True OK
[0021] t=1797325200 check:check telegram-t01-active-refresh.refresh_inherit_vote_uses_global_yekaterinburg: expected=True actual=True OK
[0022] t=1797325200 check:check telegram-t01-active-refresh.refresh_removed_stopped_personality: expected=True actual=True OK
[0023] t=1797325200 check:check telegram-t01-active-refresh.refresh_keeps_timed_indefinite_and_controls: expected=True actual=True OK
[0024] t=1797325200 check:check telegram-t01-active-refresh.refresh_stop_recorded_once: expected=True actual=True OK
[0025] t=1797325200 check:check telegram-t01-active-refresh.stop_order_cancelled_state_only_selected: expected=True actual=True OK
[0026] t=1797325200 check:check telegram-t01-active-refresh.cancel_executing_task_answer: expected=True actual=True OK
[0027] t=1797325200 check:check telegram-t01-active-refresh.cancel_no_new_private_message: expected=True actual=True OK
[0028] t=1797325200 check:check telegram-t01-active-refresh.refresh_after_cancel_vote_still_closes_at: expected=True actual=True OK
[0029] t=1797325200 check:check telegram-t01-active-refresh.refresh_removed_cancelled_task: expected=True actual=True OK
[0030] t=1797325200 check:check telegram-t01-active-refresh.refresh_after_stop_indefinite_vote_still_closes_at: expected=True actual=True OK
[0031] t=1797325200 check:check telegram-t01-active-refresh.refresh_remaining_rows_and_controls: expected=True actual=True OK
[0032] t=1797325200 check:verdict verdict=PASS
