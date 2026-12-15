# Rendered text / web evidence — candidate 6a361b5

## Web rendered check (Builder, unchanged web tree from rendered 39191a6c)

`visual/rendered-web-check.json` records 38/38 checks on an isolated local
real-app stand at 1280×900, 390×844, 320×640 (PERMsoc dynamic catchall card,
accessible empty-search status, admin active-actions human target/recurrence/
condition/timed end + schedule line, no overflow, cancel dialog and empty
state). `git diff 39191a6c..6a361b5 -- web` is empty; this follow-up changed
services/tests only, so the rendered web evidence remains applicable.
Representative actual snippets:
```
Славик: ответ «пошёл нахуй»

Изменение настройки · цель настройка «Модуль саммари включён»
Порядок: по условию · Окончание: до выполнения условия

Изменение настройки · цель настройка «Модуль саммари включён»
Порядок: однократно · Окончание: 17.12.2026 12:18 UTC
```

## Telegram text surfaces — actual final-candidate real-model output

Source: `real-model/final-batch1.json` (7/7 PASS), `final-batch2.json`
(5/5 PASS composed from exact-candidate runs per embedded composition_note) and
`final-tools-batch.json` (2/2 PASS); candidate 6a361b5/tree ae5bfbdd; all
recorded `file_sha256` entries match the evaluated worktree. No raw key/ID/
Unix timestamp/English internal term in user-facing replies.

1. Overlap truthfulness (`params_overlap_admin_change`, turns 1–3; BLOCK-1):
```
T1: Готово: настройка «Модуль саммари включён» выключена в этом чате до 17.12.2026, четверг, 18:06 (UTC+05:00). Срок: 2 дня — после окончания срока настройка снова включится автоматически.

T2: Готово: настройка «Модуль саммари включён» включена в этом чате до 15.12.2026, вторник, 19:07 (UTC+05:00). Срок: 1 час, после окончания срока настройка снова выключится.

T3: Готово: настройка «Модуль саммари включён» включена в этом чате — бессрочно.
```
T2 no longer promises «снова включится»: the canonical state after the 1h
holder ends is confirmed disabled (older 2-day holder still governs), and
confirmed enabled after the 2-day holder ends. Harness checks in the final run
verify:
`overlap_short_confirmation_restore_truthful`, `overlap_short_human_message_
restore_truthful`, `overlap_short_reply_restore_truthful`,
`overlap_long_confirmation_restore_truthful`,
`overlap_actual_after_short_expiry_disabled`,
`overlap_actual_after_long_expiry_enabled`, `admin_confirmation_no_restore_promise`.

2. 7-day summary (`params_owner_summary_7d`; truthful date/weekday/time and
   normal restore wording):
```
Готово: настройка «Модуль саммари включён» выключена в этом чате — сейчас она в состоянии «выключена», сроком на 7 дней, до 22.12.2026, вторник, 17:55 (UTC+05:00). После окончания срока настройка снова включится автоматически.
```
3. Initiative until Monday (`params_owner_initiative_monday`; structured
   calendar end resolved by server to Monday 21.12 00:00 local):
```
Готово: инициативные сообщения бота в этом чате выключены — настройка «Инициатива» сейчас в состоянии «выключена».
Это временно: до 21.12.2026, понедельник, 00:00 (UTC+05:00), то есть на 5 дней 6 часов 3 минуты. После окончания срока она автоматически включится снова.
```
4. Buyer visibility + cancel (`params_buyer_cancel_visibility`, turns 1–3):
```
T1: Готово: настройка «Модуль саммари включён» выключена в этом чате до 17.12.2026, четверг, 18:05 (UTC+05:00). Срок: 2 дня. После окончания срока настройка снова включится автоматически.
T2: Одно: отключённое саммари в этом чате, до 17.12 18:05 по нашему времени
T3: Готово: настройка «Модуль саммари включён» снова включена в этом чате.
```
5. Condition until Slava (`params_condition_until_slava`):
```
Готово: настройка «Модуль саммари включён» выключена в этом чате до первого сообщения от участника «Славик». После выполнения условия настройка снова включится.
```
6. Kostik participant (`params_kostik_participant`): human title, truthful
   stored-expiry date/time, restore after 2 days, no raw IDs.
7. NB-1 tool cases (`parameters_write`, `behavior_modules_write`): both PASS;
   confirmations human («Модуль саммари включён» выключена, no restore
   promise for permanent changes).

These are real outputs of the tested candidate, not a mock screenshot.
