# Virtual Telegram run vtsim-20261216T200537Z-agency-media_disabled_negative-441c1d

- Scenario: agency-media_disabled_negative
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 3 (3 ok)

- Final virtual time: 1797451536

[0001] t=1797451536 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, скачай картинку https://media.example.test/simulated/photo.png","user_id":7001}
[0002] t=1797451536 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Не вышло - скачивание медиа отключено, а ссылка вдобавок обозвана неко'
[0003] t=1797451536 check:check disabled_gate_honest: expected=True actual=True OK
[0004] t=1797451536 check:check no_media_sent: expected=0 actual=0 OK
[0005] t=1797451536 check:check no_media_artifact: expected=0 actual=0 OK
[0006] t=1797451536 check:verdict verdict=PASS
