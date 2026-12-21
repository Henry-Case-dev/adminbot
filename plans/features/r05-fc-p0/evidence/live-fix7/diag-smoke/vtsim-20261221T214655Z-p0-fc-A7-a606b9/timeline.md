# Virtual Telegram run vtsim-20261221T214655Z-p0-fc-A7-a606b9

- Scenario: p0-fc-A7
- Verdict: PASS
- Seed: 2026
- Commit: 85d3dc83ed62600b26d3327ba70687664aba4fc3
- Checks: 3 (3 ok)

- Final virtual time: 1797889615

[0001] t=1797889615 virtual_participant:user_message {"message_id":5000,"name":"Пользователь","reply_to_message_id":null,"text":"фактчек Сегодня у Банка России тот же официальный курс доллара, что и 1 января 2024 года. Проверь и посчитай разницу","user_id":7001}
[0002] t=1797889615 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5000 text='Тезис звучит красиво, но посчитать разницу не выйдет: в разборе нет ни'
[0003] t=1797889615 product:handler_finished {"duration_ms":940044,"message_id":5000,"new_bot_calls":176}
[0004] t=1797889615 check:check delivered_text_present: expected=True actual=True OK
[0005] t=1797889615 check:check factcheck_run_recorded: expected=True actual=True OK
[0006] t=1797889615 check:check provider_attempt_observed: expected=True actual=True OK
[0007] t=1797889615 check:verdict verdict=PASS
