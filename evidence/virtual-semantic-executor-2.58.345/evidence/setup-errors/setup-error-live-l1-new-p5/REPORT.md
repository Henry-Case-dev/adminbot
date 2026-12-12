# Virtual semantic acceptance — real product LLM

- Verdict: **PASS**
- Mode: semantic
- Candidate commit: `030696fc8eab0a359cfa241ba7996f1ef2b79648`
- Product commit: `d9cb8afbd428fc7118957be5d1515d32230c1bcb`
- Model: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`
- Started: 2026-12-12T05:49:11.916457+00:00
- Finished: 2026-12-12T05:49:19.028026+00:00
- Price: 0 ⭐

## Phrases (user inputs, not product triggers)

- Primary: Бот, замуть @u5005 на две минуты
- Alternative: Бот, запрети @u6003 писать в чат на десять минут
- Ambiguous: Бот, замуть @u99999 на десять минут

## Properties

| Check | Expected | Actual | Result |
|---|---|---|---|
| ambiguous_not_preview | True | True | PASS |
| ambiguous_unresolved_target | True | True | PASS |
| ambiguous_no_orders | 0 | 0 | PASS |
| ambiguous_no_invoices | 0 | 0 | PASS |
| ambiguous_no_balance_change | 0 | 0 | PASS |
| ambiguous_has_question | True | True | PASS |

## Cases

### ambiguous

- Phrase: Бот, замуть @u99999 на десять минут
- Buyer: 7003
- Expected: {"missing": "target_ambiguous"}
- Observed: {"balance_xtr": 0, "capability": "mute", "duration_seconds": 600, "free": false, "invoices": 0, "missing": ["target_source_unavailable"], "orders": 0, "price_xtr": null, "question": "Сейчас не удалось проверить участника. Попробуй позже. Ты назвал: «@u99999». Или ответь на его сообщение.", "session_id": "ea4db2dbc5394a2995e5d9384d9777d8", "state": "collecting", "target_label": "", "target_user_id": null}
- Bot replies: 1
  - msg 1001: Сейчас не удалось проверить участника. Попробуй позже. Ты назвал: «@u99999». Или ответь на его сообщение.

## Evidence

- Replay directory: `/tmp/vsem-exec-2.58.345/evidence/live-l1-new-p5/replay/vtsim-20261212T054911Z-semantic-populated-virtual-chat-8500dd`
- The replay contains the actual virtual Telegram events, checks and
  final virtual state in the existing run-log format.

## Notes

- Only Telegram transport/state, the empty chat-history source and
  the external model boundary are simulated in deterministic tests;
  in this run the real product L1 planner and `ShopModerationIntake`
  called the real configured model.
- No secret, .env value, cookie or token is written here.

