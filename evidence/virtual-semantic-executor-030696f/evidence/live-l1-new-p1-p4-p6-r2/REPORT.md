# Virtual semantic acceptance — real product LLM

- Verdict: **PASS**
- Mode: semantic
- Candidate commit: `030696fc8eab0a359cfa241ba7996f1ef2b79648`
- Product commit: `c8465e442149cbce4c296f84bbc2d05045f873b5`
- Model: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`
- Started: 2026-12-12T03:01:49.238362+00:00
- Finished: 2026-12-12T03:02:02.247137+00:00
- Price: 0 ⭐

## Phrases (user inputs, not product triggers)

- Primary: Бот, ограничь @u5005 отправлять сообщения на полтора часа
- Alternative: Бот, запрети @u6003 писать в чат на десять минут
- Ambiguous: Бот, ограничь Тони в отправке сообщений на двадцать минут

## Properties

| Check | Expected | Actual | Result |
|---|---|---|---|
| primary_preview | 'preview' | 'preview' | PASS |
| primary_capability | 'mute' | 'mute' | PASS |
| primary_target | 5005 | 5005 | PASS |
| primary_duration | 5400 | 5400 | PASS |
| primary_price | 0 | 0 | PASS |
| primary_free | True | True | PASS |
| primary_card_confirm_button | True | True | PASS |
| primary_card_cancel_button | True | True | PASS |
| ambiguous_not_preview | True | True | PASS |
| ambiguous_clarification_missing | True | True | PASS |
| ambiguous_no_orders | 0 | 0 | PASS |
| ambiguous_has_question | True | True | PASS |
| cancel_current_token | 'e0d2fefe' | 'e0d2fefe' | PASS |
| cancel_state | 'cancelled' | 'cancelled' | PASS |
| cancel_no_orders | 0 | 0 | PASS |
| cancel_no_invoices | 0 | 0 | PASS |
| cancel_no_charge | 0 | 0 | PASS |

## Cases

### primary

- Phrase: Бот, ограничь @u5005 отправлять сообщения на полтора часа
- Buyer: 7001
- Expected: {"capability": "mute", "duration_seconds": 5400, "price_xtr": 0, "target_user_id": 5005}
- Observed: {"capability": "mute", "duration_seconds": 5400, "free": true, "missing": [], "price_xtr": 0, "question": "", "session_id": "48e104487c55445fbf442dc48cf91c3a", "state": "preview", "target_label": "Лёха", "target_user_id": 5005}
- Bot replies: 1
  - msg 1001: Предложение на голосование Действие: ограничить отправку сообщений. Участник: Лёха. Срок действия: 90 мин. Стоимость: Бесплатно. Условия: оплата не списывалась; возврат Stars не тр

### ambiguous

- Phrase: Бот, ограничь Тони в отправке сообщений на двадцать минут
- Buyer: 7003
- Expected: {"missing": "target_ambiguous"}
- Observed: {"capability": "mute", "duration_seconds": 1200, "free": false, "missing": ["target_ambiguous"], "price_xtr": null, "question": "Под это имя подходят несколько участников. Кого именно ты имеешь в виду? Ты назвал: «Тони». Или ответь на его сообщение.", "session_id": "0ce0d00f2b2c49f889427971a3d93c7b", "state": "collecting", "target_label": "", "target_user_id": null}
- Bot replies: 1
  - msg 1002: Под это имя подходят несколько участников. Кого именно ты имеешь в виду? Ты назвал: «Тони». Или ответь на его сообщение.

### cancel

- Phrase: <rendered cancel button>
- Buyer: 7001
- Expected: {"invoices": 0, "orders": 0, "state": "cancelled"}
- Observed: {"balance_xtr": 0, "before_state": "preview", "callback_data_prefix": ["sp", "ix"], "capability": "mute", "duration_seconds": 5400, "free": true, "invoices": 0, "missing": [], "orders": 0, "panel_stage": "", "price_xtr": 0, "question": "", "session_id": "48e104487c55445fbf442dc48cf91c3a", "state": "cancelled", "target_label": "Лёха", "target_user_id": 5005}
- Bot replies: 0

## Evidence

- Replay directory: `/tmp/vsem-exec-030696f/evidence/live-l1-new-p1-p4-p6-r2/replay/vtsim-20261212T030149Z-semantic-populated-virtual-chat-14fe65`
- The replay contains the actual virtual Telegram events, checks and
  final virtual state in the existing run-log format.

## Notes

- Only Telegram transport/state, the empty chat-history source and
  the external model boundary are simulated in deterministic tests;
  in this run the real product L1 planner and `ShopModerationIntake`
  called the real configured model.
- No secret, .env value, cookie or token is written here.

