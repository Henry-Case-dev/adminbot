# Rendered text evidence — candidate 054a33e

No browser screenshot applies because no web/Mini App template, CSS or markup
changed. Actual rendered text on affected surfaces:

1. Canonical `get_current_state` tool output for an active temporary parameter
   obligation (from `real-model/final-batch2.json`,
   `params_buyer_cancel_visibility`, turn 2; real ToolRouter/current_state):
```json
"target": "настройка «Модуль саммари включён»",
"recurrence": "однократно",
"end_label": "до 17.12 10:38 UTC"
```
No internal `parameter_override` label leaks to the user.

2. Condition-bound human labels are asserted by the passing deterministic test
   `test_obligation_admin_and_current_state_human_labels`:
   `target_label` contains `настройка` + `Модуль саммари` (not
   `parameter_override`), `recurrence_label == "по условию"`,
   `end_label == "до выполнения условия"` in obligations data and
   `current_state.render_block(...)`, and the rendered block contains
   `до выполнения условия`.

3. Actual Telegram virtual-chat confirmation for the condition scenario
   (`real-model/final-batch2.json`, `params_condition_until_slava`):
```
Готово: модуль автосводки (`flags.summary_enabled`) выключен в этом чате — временно.

- Снимется автоматически, как только Славик (id 55001) напишет первое сообщение, — после этого сводки снова включатся.
- Ограничения по времени нет: если Славик не напишет, выключение будет действовать до ручного в...
```

4. Actual Telegram virtual-chat visibility and cancel replies
   (`real-model/final-batch2.json`, `params_buyer_cancel_visibility`, turns 2–3):
```
Одно: отключить саммари в чате на два дня - висит до 17 декабря, 15:38 по местному
Поручение отменено. Больше не придёт.
```

These are real outputs of the tested candidate, not a mock screenshot.
