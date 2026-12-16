# Virtual Telegram run vtsim-20261216T033238Z-lp-combined-tg-shop-telegram-active-history-7546b3

- Scenario: lp-combined-tg-shop-telegram-active-history
- Verdict: PASS
- Seed: 1234
- Commit: 38c24c2a34261a70b55ff36ecbf2cd6e594fa805
- Checks: 41 (41 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1002 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Поручение</b> — Отвечать Лёхе на лат'
[0004] t=1797325200 virtual_participant:callback_pressed {"button_text":"Остановить: Личность — Пират · чат: Тестовая","callback_data":"sp:oc:6055817828224a5b8d666a53756c4e08","message_id":1002,"name":"U7001","user_id":7001}
[0005] t=1797325200 virtual_telegram:message_edited {"chat_id":7001,"message_id":1002,"reply_markup":[[{"data":"sp:oc:2c360e2de5f34c228cd1c42e941e67af","text":"Остановить: Поручение — Отвечать Лё…на латинском · чат: Тестовая"}],[{"data":"sp:oc:5a9764c26df24a049e6c621f3c19f490","text":"Остановить: Модерация — мут — Лёха · чат: Тестовая"}],[{"data":"sp:oc:7c6ed13d89b24ef9b9b14f2703d79386","text":"Остановить: Личность — Пират · чат: Семейный чат"}]],"text":"⏳ <b>Мои активные услуги</b>\n• <b>Поручение</b> — Отвечать Лёхе на латинском — действует до 16.12 14:00 · осталось 1 дн · чат: Тестовая\n• <b>Модерация</b> — мут — Лёха — действует до 16.12 14:00 · осталось 1 дн · чат: Тестовая\n• <b>Личность</b> — Пират — действует до 16.12 14:00 · осталось 1 дн · чат: Семейный чат\n• <b>Аватар</b> — Ночной город — действует до 16.12 14:00 · осталось 1 дн · во всех чатах"}
[0006] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои покупки","callback_data":"sp:mine","message_id":1001,"name":"U7001","user_id":7001}
[0007] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1003 reply_to=None text='🧾 <b>Мои покупки</b>\n• <b>Личность</b> — Робот-учитель · чат: Тестовая'
[0008] t=1797325200 virtual_participant:callback_pressed {"button_text":"status","callback_data":"sp:st:7c6ed13d89b24ef9b9b14f2703d79386","message_id":400,"name":"U7001","user_id":7001}
[0009] t=1797325200 virtual_participant:callback_pressed {"button_text":"История услуг","callback_data":"sp:hist","message_id":1001,"name":"U7001","user_id":7001}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:home","text":"← В магазин"},{"data":"sp:close","text":"Закрыть"}]],"text":"📜 <b>История услуг</b>\n✗ 🧠 <b>Личность</b> — Пират — Покупатель · Отменено · только что\n✗ 🧠 <b>Личность</b> — Робот-учитель — Покупатель · Отменено · только что\n↺ 🧠 <b>Личность</b> — Старый сторож — Покупатель · Заменена новой услугой · 1 мин назад\n✓ 🧠 <b>Личность</b> — Василиса Премудрая — Покупатель · Выполнено · 3 ч назад"}
[0011] t=1797325200 check:check telegram-active-history.home_shows_active_section: expected=True actual=True OK
[0012] t=1797325200 check:check telegram-active-history.home_mentions_details: expected=True actual=True OK
[0013] t=1797325200 check:check telegram-active-history.home_hides_expired_stopped_replaced: expected=True actual=True OK
[0014] t=1797325200 check:check telegram-active-history.home_shows_chat_scope: expected=True actual=True OK
[0015] t=1797325200 check:check telegram-active-history.home_no_duplicate_dates: expected=True actual=True OK
[0016] t=1797325200 check:check telegram-active-history.active_has_all_categories: expected=True actual=True OK
[0017] t=1797325200 check:check telegram-active-history.active_global_scope_shown: expected=True actual=True OK
[0018] t=1797325200 check:check telegram-active-history.active_two_pirate_lines_distinct_chats: expected=True actual=True OK
[0019] t=1797325200 check:check telegram-active-history.active_chat_scope_titles: expected=True actual=True OK
[0020] t=1797325200 check:check telegram-active-history.active_moderation_grammar: expected=True actual=True OK
[0021] t=1797325200 check:check telegram-active-history.active_no_duplicate_dates: expected=True actual=True OK
[0022] t=1797325200 check:check telegram-active-history.active_one_deadline_per_line: expected=True actual=True OK
[0023] t=1797325200 check:check telegram-active-history.active_timezone_is_chat_local: expected=True actual=True OK
[0024] t=1797325200 check:check telegram-active-history.active_hides_expired_stopped_replaced: expected=True actual=True OK
[0025] t=1797325200 check:check telegram-active-history.active_no_tokens: expected=True actual=True OK
[0026] t=1797325200 check:check telegram-active-history.active_no_internal_status: expected=True actual=True OK
[0027] t=1797325200 check:check telegram-active-history.active_cancel_buttons_count: expected=True actual=True OK
[0028] t=1797325200 check:check telegram-active-history.active_cancel_buttons_distinct: expected=True actual=True OK
[0029] t=1797325200 check:check telegram-active-history.active_cancel_buttons_bound_by_detail: expected=True actual=True OK
[0030] t=1797325200 check:check telegram-active-history.active_pirate_buttons_compact_distinct_chats: expected=True actual=True OK
[0031] t=1797325200 check:check telegram-active-history.active_moderation_button_has_detail_scope: expected=True actual=True OK
[0032] t=1797325200 check:check telegram-active-history.active_cancel_callback_bound_to_order: expected=True actual=True OK
[0033] t=1797325200 check:check telegram-active-history.cancel_answer_stopped: expected=True actual=True OK
[0034] t=1797325200 check:check telegram-active-history.cancel_called_external_effect_once: expected=True actual=True OK
[0035] t=1797325200 check:check telegram-active-history.cancel_only_selected_order: expected=True actual=True OK
[0036] t=1797325200 check:check telegram-active-history.active_refresh_removed_cancelled: expected=True actual=True OK
[0037] t=1797325200 check:check telegram-active-history.purchases_truthful_statuses: expected=True actual=True OK
[0038] t=1797325200 check:check telegram-active-history.purchases_timezone_chat_local: expected=True actual=True OK
[0039] t=1797325200 check:check telegram-active-history.purchases_has_obligation_details: expected=True actual=True OK
[0040] t=1797325200 check:check telegram-active-history.purchases_two_pirates_distinct_chats: expected=True actual=True OK
[0041] t=1797325200 check:check telegram-active-history.purchases_active_rows_not_completed: expected=True actual=True OK
[0042] t=1797325200 check:check telegram-active-history.purchases_stopped_replaced_expired_truthful: expected=True actual=True OK
[0043] t=1797325200 check:check telegram-active-history.purchases_no_tokens: expected=True actual=True OK
[0044] t=1797325200 check:check telegram-active-history.status_card_shows_active_state: expected=True actual=True OK
[0045] t=1797325200 check:check telegram-active-history.status_card_timezone_chat_local: expected=True actual=True OK
[0046] t=1797325200 check:check telegram-active-history.status_card_stopped_is_truthful: expected=True actual=True OK
[0047] t=1797325200 check:check telegram-active-history.history_distinguishes_terminal_states: expected=True actual=True OK
[0048] t=1797325200 check:check telegram-active-history.history_hides_still_active: expected=True actual=True OK
[0049] t=1797325200 check:check telegram-active-history.history_no_tokens: expected=True actual=True OK
[0050] t=1797325200 check:check telegram-active-history.timezone_surfaces_consistent_local: expected=True actual=True OK
[0051] t=1797325200 check:check telegram-active-history.explicit_utc_fallback_labelled: expected=True actual=True OK
[0052] t=1797325200 check:verdict verdict=PASS
