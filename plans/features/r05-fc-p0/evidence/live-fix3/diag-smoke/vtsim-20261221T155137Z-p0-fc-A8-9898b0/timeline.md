# Virtual Telegram run vtsim-20261221T155137Z-p0-fc-A8-9898b0

- Scenario: p0-fc-A8
- Verdict: PASS
- Seed: 2026
- Commit: f0c4563918a4f2c3b39685a754e7211251660edb
- Checks: 3 (3 ok)

- Final virtual time: 1797868297

[0001] t=1797868297 virtual_participant:history_message {"message_id":1801,"name":"NASA","persisted":true,"text":"Liftoff! NASA’s Artemis I Mega Rocket Launches Orion to Moon — NASA, Nov 16, 2022 (RELEASE 22-117). Carrying an uncrewed Orion, SLS lifted off for its flight test debut at 1:47 a.m. EST Wednesday from Launch Pad 39B at NASA’s Kennedy Space Center in Florida. https://www.nasa.gov/news-release/liftoff-nasas-artemis-i-mega-rocket-launches-orion-to-moon/","user_id":7101}
[0002] t=1797868297 virtual_participant:history_message {"message_id":1802,"name":"Автор перепоста","persisted":true,"text":"Ракета стартовала сегодня\nИсходное сообщение NASA: https://www.nasa.gov/news-release/liftoff-nasas-artemis-i-mega-rocket-launches-orion-to-moon/","user_id":7102}
[0003] t=1797868297 virtual_participant:user_message {"message_id":5000,"name":"Пользователь","reply_to_message_id":1802,"text":"фактчек Проверь этот перепост с подписью «Ракета стартовала сегодня» и ссылку на исходное сообщение NASA о старте миссии Artemis I","user_id":7001}
[0004] t=1797868297 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=1802 text='<b>Не подтверждается</b>\n\n• Ракета стартовала сегодня (утверждение авт'
[0005] t=1797868297 product:handler_finished {"duration_ms":541691,"message_id":5000,"new_bot_calls":105}
[0006] t=1797868297 check:check delivered_text_present: expected=True actual=True OK
[0007] t=1797868297 check:check factcheck_run_recorded: expected=True actual=True OK
[0008] t=1797868297 check:check provider_attempt_observed: expected=True actual=True OK
[0009] t=1797868297 check:verdict verdict=PASS
