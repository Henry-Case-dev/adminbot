# Virtual semantic acceptance — real product LLM

- Verdict: **PASS**
- Mode: semantic
- Candidate commit: `4d7194319988296ae8f71a4c04677ad859ccb358`
- Product commit: `c8465e442149cbce4c296f84bbc2d05045f873b5`
- Model: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`
- Started: 2026-12-12T02:00:49.143389+00:00
- Finished: 2026-12-12T02:00:58.181222+00:00
- Price: 0 ⭐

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
| primary_price | 0 | 0 | PASS |
| primary_free | True | True | PASS |
| primary_card_confirm_button | True | True | PASS |
| primary_card_cancel_button | True | True | PASS |
| cancel_state | 'cancelled' | 'cancelled' | PASS |
| cancel_no_orders | 0 | 0 | PASS |
| cancel_no_invoices | 0 | 0 | PASS |
| cancel_no_charge | 0 | 0 | PASS |

## Cases

### primary

- Phrase: Бот, замуть @u5005 на две минуты
- Buyer: 7001
- Expected: {"duration_seconds": 120, "price_xtr": 0, "target_user_id": 5005}
- Observed: {"duration_seconds": 120, "free": true, "missing": [], "price_xtr": 0, "question": "", "session_id": "5dab55c7ed8d4656a8cc828903bc5378", "state": "preview", "target_label": "Лёха", "target_user_id": 5005}
- Bot replies: 1
  - msg 1001: Предложение на голосование Действие: ограничить отправку сообщений. Участник: Лёха. Срок действия: 2 мин. Стоимость: Бесплатно. Условия: оплата не списывалась; возврат Stars не тре

### cancel

- Phrase: <rendered cancel button>
- Buyer: 7001
- Expected: {"invoices": 0, "orders": 0, "state": "cancelled"}
- Observed: {"balance_xtr": 0, "before_state": "preview", "callback_data_prefix": ["sp", "ix"], "duration_seconds": 120, "free": true, "invoices": 0, "missing": [], "orders": 0, "panel_stage": "", "price_xtr": 0, "question": "", "session_id": "5dab55c7ed8d4656a8cc828903bc5378", "state": "cancelled", "target_label": "Лёха", "target_user_id": 5005}
- Bot replies: 0

## Evidence

- Replay directory: `replay/vtsim-20261212T020049Z-semantic-populated-virtual-chat-4ac3c8`
- The replay contains the actual virtual Telegram events, checks and
  final virtual state in the existing run-log format.

## Notes

- Only Telegram transport/state, the empty chat-history source and
  the external model boundary are simulated in deterministic tests;
  in this run the real product L1 planner and `ShopModerationIntake`
  called the real configured model.
- No secret, .env value, cookie or token is written here.

