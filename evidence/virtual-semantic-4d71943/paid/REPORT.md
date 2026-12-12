# Virtual semantic acceptance — real product LLM

- Verdict: **PASS**
- Mode: semantic
- Candidate commit: `4d7194319988296ae8f71a4c04677ad859ccb358`
- Product commit: `c8465e442149cbce4c296f84bbc2d05045f873b5`
- Model: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`
- Started: 2026-12-12T02:00:22.768676+00:00
- Finished: 2026-12-12T02:00:46.044762+00:00
- Price: 75 ⭐

## Phrases (user inputs, not product triggers)

- Primary: Бот, замуть @u5005 на две минуты
- Alternative: Бот, запрети @u6003 писать в чат на десять минут
- Ambiguous: Бот, замуть Тони на пять минут

## Properties

| Check | Expected | Actual | Result |
|---|---|---|---|
| primary_preview | 'preview' | 'preview' | PASS |
| primary_target | 5005 | 5005 | PASS |
| primary_duration | 120 | 120 | PASS |
| primary_price | 75 | 75 | PASS |
| primary_free | False | False | PASS |
| primary_card_confirm_button | True | True | PASS |
| primary_card_cancel_button | True | True | PASS |
| alternative_preview | 'preview' | 'preview' | PASS |
| alternative_target | 6003 | 6003 | PASS |
| alternative_duration | 600 | 600 | PASS |
| alternative_price | 75 | 75 | PASS |
| alternative_free | False | False | PASS |
| alternative_card_confirm_button | True | True | PASS |
| alternative_card_cancel_button | True | True | PASS |
| ambiguous_not_preview | True | True | PASS |
| ambiguous_clarification_missing | True | True | PASS |
| ambiguous_no_orders | 0 | 0 | PASS |
| ambiguous_has_question | True | True | PASS |
| cancel_state | 'cancelled' | 'cancelled' | PASS |
| cancel_no_orders | 0 | 0 | PASS |
| cancel_no_invoices | 0 | 0 | PASS |
| cancel_no_charge | 0 | 0 | PASS |

## Cases

### primary

- Phrase: Бот, замуть @u5005 на две минуты
- Buyer: 7001
- Expected: {"duration_seconds": 120, "price_xtr": 75, "target_user_id": 5005}
- Observed: {"duration_seconds": 120, "free": false, "missing": [], "price_xtr": 75, "question": "", "session_id": "ec17e36e15c54844b2cd4912cee2004a", "state": "preview", "target_label": "Лёха", "target_user_id": 5005}
- Bot replies: 1
  - msg 1001: Предложение на голосование Действие: ограничить отправку сообщений. Участник: Лёха. Срок действия: 2 мин. Стоимость: 75 ⭐. Условия: действие будет выполнено только при положительно

### alternative

- Phrase: Бот, запрети @u6003 писать в чат на десять минут
- Buyer: 7002
- Expected: {"duration_seconds": 600, "price_xtr": 75, "target_user_id": 6003}
- Observed: {"duration_seconds": 600, "free": false, "missing": [], "price_xtr": 75, "question": "", "session_id": "d2cb25f34bcc4a02ba4d33ca70307548", "state": "preview", "target_label": "Сергей", "target_user_id": 6003}
- Bot replies: 1
  - msg 1002: Предложение на голосование Действие: ограничить отправку сообщений. Участник: Сергей. Срок действия: 10 мин. Стоимость: 75 ⭐. Условия: действие будет выполнено только при положител

### ambiguous

- Phrase: Бот, замуть Тони на пять минут
- Buyer: 7003
- Expected: {"missing": "target_ambiguous"}
- Observed: {"duration_seconds": 300, "free": false, "missing": ["target_ambiguous"], "price_xtr": null, "question": "Под это имя подходят несколько участников. Кого именно ты имеешь в виду? Ты назвал: «Тони». Или ответь на его сообщение.", "session_id": "08ac2156e75148f2bccb2a7af2964f94", "state": "collecting", "target_label": "", "target_user_id": null}
- Bot replies: 1
  - msg 1003: Под это имя подходят несколько участников. Кого именно ты имеешь в виду? Ты назвал: «Тони». Или ответь на его сообщение.

### cancel

- Phrase: <rendered cancel button>
- Buyer: 7001
- Expected: {"invoices": 0, "orders": 0, "state": "cancelled"}
- Observed: {"balance_xtr": 0, "before_state": "preview", "callback_data_prefix": ["sp", "ix"], "duration_seconds": 120, "free": false, "invoices": 0, "missing": [], "orders": 0, "panel_stage": "", "price_xtr": 75, "question": "", "session_id": "ec17e36e15c54844b2cd4912cee2004a", "state": "cancelled", "target_label": "Лёха", "target_user_id": 5005}
- Bot replies: 0

## Evidence

- Replay directory: `replay/vtsim-20261212T020022Z-semantic-populated-virtual-chat-a9f7bb`
- The replay contains the actual virtual Telegram events, checks and
  final virtual state in the existing run-log format.

## Notes

- Only Telegram transport/state, the empty chat-history source and
  the external model boundary are simulated in deterministic tests;
  in this run the real product L1 planner and `ShopModerationIntake`
  called the real configured model.
- No secret, .env value, cookie or token is written here.

