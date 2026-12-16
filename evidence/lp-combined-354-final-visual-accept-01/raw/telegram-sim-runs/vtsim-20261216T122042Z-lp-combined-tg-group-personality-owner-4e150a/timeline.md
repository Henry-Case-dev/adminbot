# Virtual Telegram run vtsim-20261216T122042Z-lp-combined-tg-group-personality-owner-4e150a

- Scenario: lp-combined-tg-group-personality-owner
- Verdict: PASS
- Seed: 350
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 25 (25 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Владелец","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":5885953495}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"Владелец","user_id":5885953495}
[0004] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\nЛич'
[0005] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797325200 virtual_participant:user_message {"message_id":151,"name":"Другой","reply_to_message_id":null,"text":"Всем привет, что нового?","thread_id":null,"user_id":7002}
[0007] t=1797325200 virtual_participant:user_message {"message_id":200,"name":"Владелец","reply_to_message_id":null,"text":"Ты жизнерадостная молодая учительница музыки: говори легко, шути, мягко подкалывай собеседников и проявляй инициативу в разговоре.","thread_id":null,"user_id":5885953495}
[0008] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:1b04176d","text":"Да"}],[{"data":"sp:ce:1b04176d","text":"Изменить"},{"data":"sp:cx:1b04176d","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Тестовая\nТы жизнерадостная молодая учительница музыки: говори легко, шути, мягко подкалывай собеседников и проявляй инициативу в разговоре.\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0009] t=1797325200 virtual_participant:callback_pressed {"button_text":"Да","callback_data":"sp:cc:1b04176d","message_id":1002,"name":"Владелец","user_id":5885953495}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:1b04176d:3600:p1","text":"1 час — 200 ⭐"},{"data":"sp:nd:1b04176d:86400:p2","text":"1 день — 500 ⭐"}],[{"data":"sp:bk:1b04176d","text":"← Назад"},{"data":"sp:x:1b04176d","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 16.12 17:21\n\nСуть: Ты жизнерадостная молодая учительница музыки: говори легко, шути, мягко подкалывай собеседников и проявляй инициативу в разговоре.\n\nДля вас бесплатно\n"}
[0011] t=1797325200 virtual_participant:callback_pressed {"button_text":"1 день — 500 ⭐","callback_data":"sp:nd:1b04176d:86400:p2","message_id":1002,"name":"Владелец","user_id":5885953495}
[0012] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:c:1b04176d:0:61243c67adb5","text":"Получить бесплатно"}],[{"data":"sp:e:1b04176d","text":"Изменить"},{"data":"sp:x:1b04176d","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nХарактер: Ты жизнерадостная молодая учительница музыки: говори легко, шути, мягко подкалывай собеседников и проявляй инициативу в разговоре.\nЛичность для Тестовая\nОбласть действия: эта беседа\nСрок: Сутки · 1 день\nСтоимость: 500 ⭐\nДля вас бесплатно · 0 ⭐\n\nПосле нажатия кнопки ниже личность изменится."}
[0013] t=1797325200 virtual_participant:callback_pressed {"button_text":"Получить бесплатно","callback_data":"sp:c:1b04176d:0:61243c67adb5","message_id":1002,"name":"Владелец","user_id":5885953495}
[0014] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:o:a75aad71d104ac9683e58b3c4885d2a4","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nЗапущено"}
[0015] t=1797325200 check:check group-personality-owner.home_no_disabled_vote: expected=True actual=True OK
[0016] t=1797325200 check:check group-personality-owner.prompt_canonical_question: expected=True actual=True OK
[0017] t=1797325200 check:check group-personality-owner.prompt_buttons: expected=True actual=True OK
[0018] t=1797325200 check:check group-personality-owner.prompt_no_tokens: expected=True actual=True OK
[0019] t=1797325200 check:check group-personality-owner.other_participant_draft_untouched: expected=True actual=True OK
[0020] t=1797325200 check:check group-personality-owner.same_draft_continued: expected=True actual=True OK
[0021] t=1797325200 check:check group-personality-owner.l1_called_once: expected=True actual=True OK
[0022] t=1797325200 check:check group-personality-owner.no_order_or_invoice_before_confirm: expected=True actual=True OK
[0023] t=1797325200 check:check group-personality-owner.l1_context_canonical: expected=True actual=True OK
[0024] t=1797325200 check:check group-personality-owner.content_confirm_text: expected=True actual=True OK
[0025] t=1797325200 check:check group-personality-owner.content_confirm_buttons: expected=True actual=True OK
[0026] t=1797325200 check:check group-personality-owner.content_confirm_callbacks: expected=True actual=True OK
[0027] t=1797325200 check:check group-personality-owner.content_confirm_no_tokens: expected=True actual=True OK
[0028] t=1797325200 check:check group-personality-owner.duration_tariff_grid: expected=True actual=True OK
[0029] t=1797325200 check:check group-personality-owner.duration_no_duplicate_privilege: expected=True actual=True OK
[0030] t=1797325200 check:check group-personality-owner.duration_no_tokens: expected=True actual=True OK
[0031] t=1797325200 check:check group-personality-owner.preview_real_tariff_500: expected=True actual=True OK
[0032] t=1797325200 check:check group-personality-owner.preview_owner_privilege_once: expected=True actual=True OK
[0033] t=1797325200 check:check group-personality-owner.preview_terms: expected=True actual=True OK
[0034] t=1797325200 check:check group-personality-owner.preview_free_cta: expected=True actual=True OK
[0035] t=1797325200 check:check group-personality-owner.preview_no_tokens: expected=True actual=True OK
[0036] t=1797325200 check:check group-personality-owner.owner_order_created: expected=True actual=True OK
[0037] t=1797325200 check:check group-personality-owner.owner_no_invoice: expected=True actual=True OK
[0038] t=1797325200 check:check group-personality-owner.result_shown: expected=True actual=True OK
[0039] t=1797325200 check:check group-personality-owner.result_no_tokens: expected=True actual=True OK
[0040] t=1797325200 check:verdict verdict=PASS
