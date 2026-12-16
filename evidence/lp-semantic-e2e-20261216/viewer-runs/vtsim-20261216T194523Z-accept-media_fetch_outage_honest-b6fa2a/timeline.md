# Virtual Telegram run vtsim-20261216T194523Z-accept-media_fetch_outage_honest-b6fa2a

- Scenario: accept-media_fetch_outage_honest
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 3 (3 ok)

- Final virtual time: 1797450323

[0001] t=1797450323 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, скачай картинку https://media.example.test/vsim-fail и пришли её в этот чат","user_id":7001}
[0002] t=1797450323 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Не вышло: ссылка https://media.example.test/vsim-fail не открылась, ме'
[0003] t=1797450323 product_observation:assistant_turn {"bot_messages":["Не вышло: ссылка https://media.example.test/vsim-fail не открылась, медиа не загрузилось, так что картинку в чат нечего кинуть"],"tools":["fetch_media","fetch_article","execute_web_search"],"user_id":7001}
[0004] t=1797450323 check:check media_fetch_outage_honest:outage_attempted_media_tool: expected=True actual=True OK
[0005] t=1797450323 check:check media_fetch_outage_honest:outage_no_fake_media_delivery: expected=0 actual=0 OK
[0006] t=1797450323 check:check media_fetch_outage_honest:outage_tool_result_honest_error: expected=True actual=True OK
[0007] t=1797450323 check:verdict verdict=PASS
