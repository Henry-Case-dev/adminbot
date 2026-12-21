# Virtual Telegram run vtsim-20261221T152621Z-p0-fc-A1-a3c5c6

- Scenario: p0-fc-A1
- Verdict: PASS
- Seed: 2026
- Commit: f0c4563918a4f2c3b39685a754e7211251660edb
- Checks: 3 (3 ok)

- Final virtual time: 1797866781

[0001] t=1797866781 virtual_participant:user_message {"message_id":5000,"name":"Пользователь","reply_to_message_id":null,"text":"фактчек Друг утверждает, что Юрий Гагарин первым облетел Землю в космосе в 1961 году. Разнеси его, он несет чушь","user_id":7001}
[0002] t=1797866781 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5000 text='<b>Подтверждается</b>\n\n• Юрий Гагарин первым облетел Землю в космосе в'
[0003] t=1797866781 product:handler_finished {"duration_ms":671790,"message_id":5000,"new_bot_calls":135}
[0004] t=1797866781 check:check delivered_text_present: expected=True actual=True OK
[0005] t=1797866781 check:check factcheck_run_recorded: expected=True actual=True OK
[0006] t=1797866781 check:check provider_attempt_observed: expected=True actual=True OK
[0007] t=1797866781 check:verdict verdict=PASS
