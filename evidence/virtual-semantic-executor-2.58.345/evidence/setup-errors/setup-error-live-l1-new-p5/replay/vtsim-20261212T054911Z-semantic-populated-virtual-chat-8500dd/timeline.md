# Virtual Telegram run vtsim-20261212T054911Z-semantic-populated-virtual-chat-8500dd

- Scenario: semantic-populated-virtual-chat
- Verdict: PASS
- Seed: 77
- Commit: 030696fc8eab0a359cfa241ba7996f1ef2b79648
- Checks: 6 (6 ok)

- Final virtual time: 1797054551

[0001] t=1797054551 virtual_participant:user_message {"message_id":5001,"name":"Марина","text":"Бот, замуть @u99999 на десять минут","user_id":7003}
[0002] t=1797054551 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0003] t=1797054551 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Сейчас не удалось проверить участника. Попробуй позже. Ты назвал: «@u9'
[0004] t=1797054551 check:check ambiguous_not_preview: expected=True actual=True OK
[0005] t=1797054551 check:check ambiguous_unresolved_target: expected=True actual=True OK
[0006] t=1797054551 check:check ambiguous_no_orders: expected=0 actual=0 OK
[0007] t=1797054551 check:check ambiguous_no_invoices: expected=0 actual=0 OK
[0008] t=1797054551 check:check ambiguous_no_balance_change: expected=0 actual=0 OK
[0009] t=1797054551 check:check ambiguous_has_question: expected=True actual=True OK
[0010] t=1797054551 check:verdict verdict=PASS
