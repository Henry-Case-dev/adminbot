# Virtual Telegram run vtsim-20261216T200240Z-agency-behavior_modules_read-3c5ada

- Scenario: agency-behavior_modules_read
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 3 (3 ok)

- Final virtual time: 1797451360

[0001] t=1797451360 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, перечисли доступные модули и покажи, какие из них включены в этом чате","user_id":7001}
[0002] t=1797451360 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Доступных модулей навалом, перечисляю: сводки чатов, ответы в чате, фа'
[0003] t=1797451360 check:check tool_invoked: expected=True actual=True OK
[0004] t=1797451360 check:check tool_status: expected='ok' actual='ok' OK
[0005] t=1797451360 check:check canonical_registry_listed: expected=True actual=True OK
[0006] t=1797451360 check:verdict verdict=PASS
