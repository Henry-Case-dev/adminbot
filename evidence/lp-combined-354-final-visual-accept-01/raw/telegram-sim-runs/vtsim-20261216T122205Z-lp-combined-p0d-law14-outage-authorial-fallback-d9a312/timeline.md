# Virtual Telegram run vtsim-20261216T122205Z-lp-combined-p0d-law14-outage-authorial-fallback-d9a312

- Scenario: lp-combined-p0d-law14-outage-authorial-fallback
- Verdict: PASS
- Seed: 7
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 41 (41 ok)

- Final virtual time: 1797423725

[0001] t=1797423725 check:check Пул CHAT_ERROR_PHRASES дословно совпадает с авторским: expected=('мои мозги расплавились от твоего бреда', 'внутренняя ошибка базы, иди нахуй', 'я подавился токенами, попробуй позже') actual=('мои мозги расплавились от твоего бреда', 'внутренняя ошибка базы, иди нахуй', 'я подавился токенами, попробуй позже') OK
[0002] t=1797423725 check:check Пул CHAT_LLM_DOWN_PHRASES не пересекается с авторским: expected=True actual=True OK
[0003] t=1797423725 virtual_participant:user_message {"message_id":5000,"name":"Покупатель","text":"замуть u11 на 300 секунд","user_id":7001}
[0004] t=1797423725 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797424325
[0005] t=1797423725 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797423725 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0007] t=1797423725 product_db:shop_execution {"order_id":"b79df43aab375b99ce0474d301df4789","ref":"","status":"completed"}
[0008] t=1797423725 check:check Голосование открыто до сбоя: expected=True actual=True OK
[0009] t=1797423725 scenario_check:vote_state_snapshot {"is_closed":false,"poll_id":"poll-1","state":"open"}
[0010] t=1797423725 virtual_participant:user_message {"message_id":5101,"name":"Оля","text":"Бот, что там с планом на вечер?","user_id":11}
[0011] t=1797423725 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=5101 text='внутренняя ошибка базы, иди нахуй'
[0012] t=1797423725 check:check Оля: ровно один ответ на сообщение: expected=1 actual=1 OK
[0013] t=1797423725 check:check Оля: ответ адресован её текущему сообщению: expected=5101 actual=5101 OK
[0014] t=1797423725 check:check Оля: авторская фраза CHAT_ERROR_PHRASES: expected=True actual=True OK
[0015] t=1797423725 check:check Оля: не нейтральная CHAT_LLM_DOWN_PHRASES: expected=True actual=True OK
[0016] t=1797423725 check:check Оля: текст авторской аварийной реплики: expected='фраза из оригинального CHAT_ERROR_PHRASES' actual='внутренняя ошибка базы, иди нахуй' OK
[0017] t=1797423725 check:check Оля: ответ без клавиатуры: expected=True actual=True OK
[0018] t=1797423725 check:check Оля: правильный чат-получатель: expected=-1005778012842 actual=-1005778012842 OK
[0019] t=1797423725 virtual_participant:user_message {"message_id":5102,"name":"Лиля","reply_to_message_id":1003,"text":"Спасибо. А ты сам как, держишься?","user_id":12}
[0020] t=1797423725 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=5102 text='мои мозги расплавились от твоего бреда'
[0021] t=1797423725 check:check Лиля: ровно один ответ на сообщение: expected=1 actual=1 OK
[0022] t=1797423725 check:check Лиля: ответ адресован её текущему сообщению: expected=5102 actual=5102 OK
[0023] t=1797423725 check:check Лиля: авторская фраза CHAT_ERROR_PHRASES: expected=True actual=True OK
[0024] t=1797423725 check:check Лиля: не нейтральная CHAT_LLM_DOWN_PHRASES: expected=True actual=True OK
[0025] t=1797423725 check:check Лиля: текст авторской аварийной реплики: expected='фраза из оригинального CHAT_ERROR_PHRASES' actual='мои мозги расплавились от твоего бреда' OK
[0026] t=1797423725 check:check Лиля: ответ без клавиатуры: expected=True actual=True OK
[0027] t=1797423725 check:check Лиля: правильный чат-получатель: expected=-1005778012842 actual=-1005778012842 OK
[0028] t=1797423725 check:check Ответ Оли привязан к её сообщению и автору в трассе: expected={'source_message_id': 5101, 'source_author_id': 11} actual={'source_message_id': 5101, 'source_author_id': 11} OK
[0029] t=1797423725 check:check Ответ Лили привязан к её сообщению и автору в трассе: expected={'source_message_id': 5102, 'source_author_id': 12, 'reply_to_message_id': 1003, 'reply_to_author_id': 42} actual={'source_message_id': 5102, 'source_author_id': 12, 'reply_to_message_id': 1003, 'reply_to_author_id': 42} OK
[0030] t=1797423725 check:check random.choice вызывался с CHAT_ERROR_PHRASES дважды: expected=2 actual=2 OK
[0031] t=1797423725 check:check random.choice не вызывался с CHAT_LLM_DOWN_PHRASES: expected=0 actual=0 OK
[0032] t=1797423725 check:check Обе выбранные реплики принадлежат оригинальному пулу: expected=True actual=True OK
[0033] t=1797423725 check:check Повторная доставка того же update не добавила ответ: expected=0 actual=0 OK
[0034] t=1797423725 check:check Повторная доставка не добавила fallback-событие: expected=2 actual=2 OK
[0035] t=1797423725 check:check Голосование не изменилось во время сбоя: expected=True actual=True OK
[0036] t=1797423725 check:check Writer не отмечен успешным на аварийных ходах: expected=True actual=True OK
[0037] t=1797423725 check:check Генеративная доставка не отмечена успешной: expected=True actual=True OK
[0038] t=1797423725 check:check Аварийные фразы не записаны как ответ модели: expected=True actual=True OK
[0039] t=1797423725 check:check direct_fallback_delivery: два события: expected=2 actual=2 OK
[0040] t=1797423725 check:check direct_fallback_delivery: оба success: expected=True actual=True OK
[0041] t=1797423725 check:check direct_fallback_delivery: tg_message_id фактических сообщений: expected=[1003, 1004] actual=[1003, 1004] OK
[0042] t=1797423725 check:check direct_fallback_delivery: digest/длина/reason/trace: expected=True actual=True OK
[0043] t=1797423725 check:check direct_fallback_delivery: нет raw-текста: expected=True actual=True OK
[0044] t=1797423725 check:check direct_fallback_delivery: trace не пустой и различается: expected=True actual=True OK
[0045] t=1797423725 virtual_participant:user_message {"message_id":5103,"name":"Оля","text":"Бот, ты снова на связи? Расскажи про утренний чай.","user_id":11}
[0046] t=1797423725 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Да, снова на связи, всё в порядке.'
[0047] t=1797423725 check:check Восстановление: ровно один обычный ответ: expected=1 actual=1 OK
[0048] t=1797423725 check:check Восстановление: ответ относится к текущему сообщению: expected=True actual=True OK
[0049] t=1797423725 check:check Восстановление: обычный ответ Writer, не аварийная фраза: expected=True actual=True OK
[0050] t=1797423725 check:check Восстановление: Writer вызван для нового хода: expected=3 actual=3 OK
[0051] t=1797423725 check:check Восстановление: Writer-запрос содержит текущий вопрос: expected=True actual=True OK
[0052] t=1797423725 check:check Восстановление: ответ Writer в ledger: expected=True actual=True OK
[0053] t=1797423725 check:check Голосование остаётся открытым после восстановления: expected=True actual=True OK
[0054] t=1797423725 scenario_check:vote_state_snapshot {"is_closed":false,"poll_id":"poll-1","state":"open"}
[0055] t=1797423725 check:verdict verdict=PASS
