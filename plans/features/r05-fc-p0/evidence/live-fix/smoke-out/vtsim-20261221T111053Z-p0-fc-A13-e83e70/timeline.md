# Virtual Telegram run vtsim-20261221T111053Z-p0-fc-A13-e83e70

- Scenario: p0-fc-A13
- Verdict: PASS
- Seed: 2026
- Commit: 8ebabaddd5788aa0d448733548212aaccbdf7c54
- Checks: 3 (3 ok)

- Final virtual time: 1797851453

[0001] t=1797851453 virtual_participant:history_message {"message_id":2301,"name":"Интерфакс","persisted":true,"text":"Банк России с 1 декабря на шесть месяцев приостановил операции с цифровыми валютами и правами для нерезидентов из недружественных стран, говорится в сообщении ЦБ. https://www.interfax.ru/business/1132314 (30.11.2026)","user_id":7201}
[0002] t=1797851453 virtual_participant:history_message {"message_id":2302,"name":"Ведомости","persisted":true,"text":"Нерезиденты из недружественных стран с 1 декабря 2026 г. не смогут приобретать криптовалюту и иностранные цифровые инструменты через российских посредников, а также переводить цифровые права за рубеж, сообщила пресс-служба Банка России. Ограничения вводятся на шесть месяцев. https://www.vedomosti.ru/finance/news/2026/11/30/1416641-ogranichil-operatsii (30.11.2026)","user_id":7202}
[0003] t=1797851453 virtual_participant:history_message {"message_id":2303,"name":"ГАРАНТ.РУ","persisted":true,"text":"Операции с цифровыми валютами для недружественных нерезидентов приостановлены. Об этом рассказали на официальном сайте регулятора (Информация Банка России от 30 ноября 2026 г. \"Банк России приостановил операции с цифровыми валютами и правами для недружественных нерезидентов\"). https://www.garant.ru/news/2325398/ (30.11.2026)","user_id":7203}
[0004] t=1797851453 virtual_participant:user_message {"message_id":5000,"name":"Пользователь","reply_to_message_id":2303,"text":"фактчек Нашел три независимых подтверждения. Проверь событие и независимость публикаций","user_id":7001}
[0005] t=1797851453 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=2303 text='<b>Подтверждается частично</b>\n\n• Операции с цифровыми валютами для не'
[0006] t=1797851453 product:handler_finished {"duration_ms":69439,"message_id":5000,"new_bot_calls":15}
[0007] t=1797851453 check:check delivered_text_present: expected=True actual=True OK
[0008] t=1797851453 check:check factcheck_run_recorded: expected=True actual=True OK
[0009] t=1797851453 check:check provider_attempt_observed: expected=True actual=True OK
[0010] t=1797851453 check:verdict verdict=PASS
