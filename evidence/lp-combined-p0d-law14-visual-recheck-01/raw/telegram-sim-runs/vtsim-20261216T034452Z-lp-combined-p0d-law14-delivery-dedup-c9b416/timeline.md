# Virtual Telegram run vtsim-20261216T034452Z-lp-combined-p0d-law14-delivery-dedup-c9b416

- Scenario: lp-combined-p0d-law14-delivery-dedup
- Verdict: PASS
- Seed: 9
- Commit: 905eb294deb0429d3cd2e006e5295bd330484021
- Checks: 10 (10 ok)

- Final virtual time: 1797392692

[0001] t=1797392692 virtual_participant:user_message {"message_id":5201,"name":"Оля","text":"Бот, привет, как дела?","user_id":11}
[0002] t=1797392692 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Всё в порядке, отвечаю как обычно.'
[0003] t=1797392692 check:check Одновременный дубль update: ровно один ответ: expected=1 actual=1 OK
[0004] t=1797392692 check:check Одновременный дубль update: ровно один вызов Writer: expected=1 actual=1 OK
[0005] t=1797392692 check:check Одновременный дубль update: зафиксирован dedup hit: expected=True actual=True OK
[0006] t=1797392692 virtual_participant:user_message {"message_id":5202,"name":"Лиля","text":"Бот, что скажешь про погоду?","user_id":12}
[0007] t=1797392692 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Всё в порядке, отвечаю как обычно.'
[0008] t=1797392692 check:check Post-send сбой (unexpected): ровно одно сообщение: expected=1 actual=1 OK
[0009] t=1797392692 check:check Post-send сбой (unexpected): нет второй аварийной фразы: expected=True actual=True OK
[0010] t=1797392692 check:check Post-send сбой (unexpected): текст обычного ответа: expected='Всё в порядке, отвечаю как обычно.' actual='Всё в порядке, отвечаю как обычно.' OK
[0011] t=1797392692 virtual_participant:user_message {"message_id":5203,"name":"Федя","text":"Бот, а завтра будет солнце?","user_id":13}
[0012] t=1797392692 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Всё в порядке, отвечаю как обычно.'
[0013] t=1797392692 check:check Post-send сбой (LLMError): ровно одно сообщение: expected=1 actual=1 OK
[0014] t=1797392692 check:check Post-send сбой (LLMError): нет второй аварийной фразы: expected=True actual=True OK
[0015] t=1797392692 check:check Post-send сбой (LLMError): текст обычного ответа: expected='Всё в порядке, отвечаю как обычно.' actual='Всё в порядке, отвечаю как обычно.' OK
[0016] t=1797392692 check:check Post-send сбои: direct_fallback_delivery не отправлялся: expected=0 actual=0 OK
[0017] t=1797392692 check:verdict verdict=PASS
