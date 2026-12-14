# RESULT.md — MODERATION-REVERSE-RENDER-EXEC-01

- **Задача:** независимо проверить на точном продукте `aa245e0ca` (2.58.347) закрытие бывшего дефекта `awaiting_edit_action` reply и смежные контракты обратного действия.
- **Исполнитель:** authorized non-authoring executor, не автор кандидата и не self-approver.
- **Дата:** 2026-12-14.
- **Итог:** **PASS** — 10 сценариев, 198/198 проверок, 0 failed, 46 реальных продуктовых LLM-вызовов. Продуктовый код, тесты, исходники, очередь workflow, production и deploy не изменялись.

## 1. Точная идентичность

| Параметр | Значение |
|---|---|
| Candidate HEAD | `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` |
| Candidate tree | `3c1c32238f2a9aa9236cb82422c66f37996cbc26` |
| `APP_VERSION` | `2.58.347` |
| `SHOP_SCHEMA_VERSION` | `55` |
| Изолированный product root на VPS | `/tmp/opencode/reverse-render-347` |
| Materialization | `git clone --shared --no-checkout /var/www/admin_bot /tmp/opencode/reverse-render-347` → `git checkout --detach aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`; `HEAD` = `aa245e0ca…`, `HEAD^{tree}` = `3c1c3223…`, tracked dirty = 0 |
| Production VPS (read-only) | `vps159032-gqg` `192.255.209.205`, `/var/www/admin_bot`: HEAD `aa245e0ca…`, tree `3c1c3223…`, tracked dirty 0, `admin_bot` active; deploy/restart/запись не выполнялись |
| Модель | `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`; реальные вызовы, `.env` загружен только в процесс runner, значения не печатались |
| Telegram | населённый виртуальный симулятор; настоящие Telegram-сообщения, Stars, invoice и production-эффекты не использовались |
| Цена в сценариях | `price_xtr = 0` (`free`) |
| Runner | `runner/run_reverse_347.py`, SHA-256 `8f64a4035d53fdcc8bbdc352eb0ae7a136792dbc4bbb1030d04aabc5315e241f` |
| Renderer | `render_evidence.py`, SHA-256 `283ac3a984eb4efceb2436c2b5c4189f632ec0c1386890f7866b5eacb2ab0ce0` |

Ключевые SHA-256 продуктовых файлов (совпали в рабочем дереве кандидата и production VPS):

```
8e2dbf2c50abd0d117c7a8b24c36e2a0aeb6c1003572335f3d353f44c15a8f9c  services/shop_moderation_intake.py
5baf699284dc1956b2128ccd89913367b2560f584fb359dd1260f3788c78b559  handlers/shop_panel.py
646d788ac26a34de8a0f27d58a768d6af9fcafc9cb2f8a9179e00e10f597cbe6  services/shop_moderation_intent.py
a0778664f71d20a5ce2fbe90290e6beebc03c1ed459e502c7a2254f9966c0417  tests/test_moderation_reverse_independent_01.py
1641045a192f55759e205e4ad1cdb537216b667b6a07fb3ed51ec63028677cd1  tests/test_moderation_reverse_edit_bypass_01.py
```

Runner записывал в каждый отчёт `commit`, `tree`, `product_root=/tmp/opencode/reverse-render-347`, `dirty=false`; временный клон git имел ровно тот же `HEAD`/tree и чистый tracked worktree. Секреты не выводились; `raw/secret-scan.txt` — PASS, совпадений значений паролей нет.

## 2. Метод

Использованы настоящие продуктовые `Dispatcher`, панель магазина, `PanelSession`, `ShopModerationIntake`, `ShopExecution`/order/vote/effect, SQLite ledger, реальный L1 и реальный `parse_edit_intent`/`parse_intent` на настроенной продуктовой модели. Виртуальны только Telegram-транспорт/состояние/часы и синтетические участники; цены 0.

- Для сценариев с настоящей целью ограничения сначала исполнялся реальный заказ `media_restrict` через order → голосование 3/0 → vote lifecycle → moderation effect; цель становилась `restricted` (`can_send_photos=false`, `can_send_videos=false`), после чего открывался новый checkout.
- Для `action_editor_reply_refusal` состояние панели `awaiting_edit_action` было явно подготовлено после отрисовки реального редактора действия (см. §6, честное ограничение), а зарегистрированный pre-L1 message-handler `shop_panel_pending_input` вызывался с настоящим Telegram-подобным `Message`-reply на live-карточку. Это точная точка входа бывшего дефекта: `shop_panel_pending_input → _shop_panel_pending_input → _handle_intake_edit_text → ShopModerationIntake.edit_field`.
- Дополнительно отдельный сценарий `dispatcher_reply_to_card_safe` прогоняет тот же reply через полный виртуальный Dispatcher (где reply на бота сначала попадает в Direct Chat/L1); оба наблюдаемых безопасных исхода (точный отказ либо новая независимая сессия `media_allow`) принимаются, а изменение старой durable-строки запрещено.

## 3. Сценарии и результаты

Все 10 финальных прогонов — **PASS**. Сырые JSON — `raw/reports/`; полные run-каталоги — `raw/runlogs/`.

| # | Сценарий | Проверок | Run id | Ключевой результат |
|---|---|---:|---|---|
| 1 | `render_action_editor` | 25/25 | `vtsim-20261214T154624Z-moderation-reverse-render-347-render_action_edit-7ffbf9` | Клавиатура без reverse-действий; sibling-значения, точные ключи/callback data; 0 заказов/invoice/precheckout |
| 2 | `stale_callback` | 35/35 | `vtsim-20261214T154649Z-moderation-reverse-render-347-stale_callback-0e0ffb` | 3 stale callback → точный alert; durable-строка/fingerprint/revision/updated_at и карточка неизменны; alias `media_unrestrict` распознан |
| 3 | `action_editor_reply_refusal` | 45/45 | `vtsim-20261214T154707Z-moderation-reverse-render-347-action_editor_repl-a13a1a` | **Бывший дефект закрыт:** restricted target; reply на live-карточку → точный отказ pre-L1; 0 SQL writes; durable row byte-equal; sibling forward edit работает |
| 4 | `dispatcher_reply_to_card_safe` | 12/12 | `vtsim-20261214T154736Z-moderation-reverse-render-347-dispatcher_reply_t-8ba42f` | Полный Dispatcher reply-path: новая независимая `media_allow`-сессия, старая durable-строка не изменена, 0 лишних заказов/invoice/precheckout |
| 5 | `natural_target_editor` | 29/29 | `vtsim-20261214T154843Z-moderation-reverse-render-347-natural_target_edi-315639` | Обычное сообщение из редактора участника → независимый `media_allow`, старое окно удалено, старый checkout не изменён, новый заказ исполнен |
| 6 | `natural_action_editor` | 18/18 | `vtsim-20261214T154939Z-moderation-reverse-render-347-natural_action_edi-426ba7` | Обычное сообщение из редактора действия (`mute`) → независимый `unmute`, старое окно удалено, исполнен `unmute:6004` 3/0 |
| 7 | `siblings` | 15/15 | `vtsim-20261214T154812Z-moderation-reverse-render-347-siblings-339a03` | Контроли: смена цели, смена срока на 1 час, sibling `mute` через callback — та же сессия |
| 8 | `wrong_target` | 6/6 | `vtsim-20261214T155025Z-moderation-reverse-render-347-wrong_target-b9053a` | Обратный ход на другую цель создаёт отдельную сессию `media_allow` (уточнение цели), старый заказ и финансовые объекты не меняются |
| 9 | `foreign_callback` | 5/5 | `vtsim-20261214T155056Z-moderation-reverse-render-347-foreign_callback-ce858d` | Чужой пользователь получает «Это оформление другого участника.»; состояние владельца и чужие заказы не меняются |
| 10 | `restart` | 8/8 | `vtsim-20261214T155112Z-moderation-reverse-render-347-restart-e556ea` | После process restart durable preview сохранён; старый callback → «Кнопка устарела…»; заказов/invoice/precheckout нет, строка не изменена |

Итого: **198/198 checks PASS**, 46 реальных LLM-вызовов, 10 изолированных виртуальных stand-прогонов.

## 4. Проверка контрактов

### 4.1. Редактор действия для открытого `media_restrict`

Открыт реальный preview (`Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.`), затем `Изменить` → `Изменить действие`. Фактическая клавиатура:

```
Мут                      => sp:ifa:0f0bbd6b:mute
Кик                      => sp:ifa:0f0bbd6b:kick
Бан                      => sp:ifa:0f0bbd6b:ban
Удалить одно сообщение   => sp:ifa:0f0bbd6b:delete_message
Удалять новые сообщения  => sp:ifa:0f0bbd6b:delete_new_messages
Запрет медиа             => sp:ifa:0f0bbd6b:media_restrict
Разбанить                => sp:ifa:0f0bbd6b:unban
← Назад                  => sp:ie:0f0bbd6b
Отмена                   => sp:ix:0f0bbd6b
```

- `unmute`, `media_allow`, `media_unrestrict` отсутствуют (`action_editor_excludes_*`).
- Соседние значения `mute`, `kick`, `ban`, `delete_message`, `delete_new_messages`, `media_restrict`, `unban` присутствуют; все capability callback имеют точный префикс `sp:ifa:<token>:`, уникальны; `Назад`/`Отмена` имеют точные `sp:ie:<token>` / `sp:ix:<token>`; подписи непустые.
- Состояние: 0 orders, 0 invoices, 0 precheckout.

### 4.2. Stale reverse callbacks и alias

Открытая сессия `b208df7c8e364e45adcc48851a087921`, `media_restrict`, target 6003, `fingerprint=82cc923d4196`, `revision=1`, `updated_at=1797263221`. Поочерёдно нажаты на live action editor:

```
sp:ifa:<token>:unmute
sp:ifa:<token>:media_allow
sp:ifa:<token>:media_unrestrict
```

Каждый вызов вернул точный alert:

> `Противоположное действие оформляется отдельным заказом. Это оформление не изменено. Опишите новое действие сообщением.`

После каждого нажатия: вся durable-строка (intent/pending, capability, fingerprint, revision, updated_at, preview, state) байт-в-байт неизменна; panel draft и карточка не изменены; 0 order/invoice/precheckout.

Alias-контракт: `_canonical_checkout_action("media_unrestrict") == "media_allow"`; `_is_reverse_action("media_restrict","media_unrestrict") == True`; `_is_reverse_action("media_allow","media_unrestrict") == False`; `media_unrestrict` входит в `_reverse_actions_for("media_restrict")`.

### 4.3. Бывший дефект (review F1) закрыт — restricted target

Предусловие: реальный заказ `media_restrict` исполнен (order → vote 3/0 → effect applied), цель 6003 имеет `status=restricted`, `can_send_photos=false`, `can_send_videos=false`. Затем открыт новый `media_restrict` preview (session `9d6ea3992cbc40cd901d36e5cb275482`, `fingerprint=82cc923d4196`, `revision=1`, `updated_at=1797263244`) и реальный редактор действия.

После подготовки durable stage `awaiting_edit_action` (live-карточка осталась фактической карточкой редактора действия) отправлен настоящий reply на live-карточку:

> пользователь: `Бот, снова разреши @u6003 отправлять медиа` (reply на сообщение бота)

Зарегистрированный pre-L1 handler `shop_panel_pending_input` ответил ровно один раз:

> `Противоположное действие оформляется отдельным заказом. Это оформление не изменено. Опишите новое действие сообщением.`

Проверено:

- durable-строка до/после reply полностью равна: session `9d6ea399…`, `state=preview`, `capability=media_restrict`, `fingerprint=82cc923d4196`, `revision=1`, `updated_at=1797263244`, intent/pending/params/preview не изменены;
- SQLite trace на write-соединении за ход: **0 statements, 0 writes** (`sql_trace_count=0`, `sql_write_statements=[]`) — записи pending/capability/fingerprint/revision не было; чтение шло через отдельное read-соединение;
- карточка не редактировалась (`edited_messages` не выросло; card byte-equal), panel session stage/token/reply_target не изменились;
- новых orders/invoices/precheckout нет (остаётся 1 предусловный order);
- callback-путь `sp:ifa:<token>:media_allow` на ту же карточку даёт тот же точный текст alert, durable row/card/panel не меняются, новых финансовых объектов нет — pre-L1 и callback согласованы.

### 4.4. Соседний forward edit через тот же reply path

Сразу после отказа, без пересоздания сессии, через тот же зарегистрированный pre-L1 handler отправлен reply на live-карточку:

> `Бот, лучше просто замуть @u6003 на двое суток`

Результат: та же сессия `9d6ea399…`, `state=preview`, `capability=mute`, `fingerprint` изменился на `3f79503252f5`, `revision` вырос `1 → 2`, panel stage `intake_preview`, карточка обновлена на `Замутить @u6003 на 2 дня?\n\nБесплатно. Решает голосование.`; новых orders/invoice/precheckout нет. Отказ от reverse не сломал обычное редактирование.

### 4.5. Natural reverse из открытого редактора участника и вывод окна

Предусловие: применённый `media_restrict`, цель `restricted`. Открыт новый `media_restrict` preview (session `95ed220108a6451c8d2caf11dbb949f8`, `fingerprint=82cc923d4196`, `revision=1`, message 1005), затем `Изменить` → `Изменить адресата` (`awaiting_edit_target`). Обычное сообщение без reply:

> `Бот, снова разреши @u6003 отправлять медиа`

Результат: новая независимая сессия `e4aec5adf77f42fea8b85678cd4eab3c`, `capability=media_allow`, target `6003`, `price_xtr=0`, `duration_seconds=null`, новый message 1006; старой durable-строке ничего не записано (полный снимок равен до исполнения; после исполнения сохраняются capability/fingerprint/revision, state меняется только штатным expiry по виртуальным часам); старое окно выведено из активного интерфейса: message 1005 удалён (`deleted=[1003, 1005, 1008]`), нового choice-кнопок нет. Stale callback на старую карточку получает сохранённое-уведомление «Оформление сохранено. Нажмите «Продолжить».», не меняя старую строку и не создавая заказ. Новый заказ `6cca583249a6de937a2eeb53d34f169f` исполнен: `delivered`, vote 3/0, `effect=media_allow`, `effect_ref=media-allow:6003`, `effect_state=applied`, цель снова `member`; order id отличается от предусловного.

Аналогичный контроль `natural_action_editor` (применённый `mute`, открыт `unmute` из редактора действия): новая сессия `db9871188f2d4c3ebfb3152a086d07d9`, `unmute`, target 6004, price 0; старое окно 1005 удалено; заказ `b46e5da268ac1eb9abe5c0b28faa7212` — `delivered`, 3/0, `unmute:6004`, `applied`, цель `member`.

### 4.6. Контроли

- **Target:** `siblings` — reply на сообщение другого участника меняет цель на `7002` в той же сессии `media_restrict`.
- **Duration:** `siblings` — естественная правка срока `Бот, измени срок на один час` через pre-L1 handler меняет `duration_seconds` на `3600` в той же сессии, capability остаётся `media_restrict`, fingerprint меняется (каталожный звонок в виртуальной конфигурации имеет только текущий тариф, поэтому использована естественная текстовая правка).
- **Sibling action:** `siblings` — callback `sp:ifa:<token>:mute` меняет действие в той же сессии без reverse-отказа.
- **Wrong target:** `wrong_target` — обратный ход на `@u6005` создаёт отдельную сессию `media_allow` (в прогоне модель запросила уточнение из-за несовпадения имени/username: «Возможны несколько участников…»), старая durable-строка не изменена, заказов нет.
- **Foreign callback:** `foreign_callback` — чужой пользователь получает «Это оформление другого участника.», состояние владельца и чужие заказы не меняются.
- **Stale after new:** `natural_target_editor` — stale callback старой карточки не меняет старую строку и активный новый checkout, лишнего заказа нет.
- **Restart:** `restart` — после `restart()` продуктовая durable-строка остаётся `preview`/`media_restrict`, старая карточка отвечает «Кнопка устарела. Откройте /shop заново.», заказов/invoice/precheckout нет.
- **Полный Dispatcher reply-path:** `dispatcher_reply_to_card_safe` — reply на live-карточку при `awaiting_edit_action` через настоящий Dispatcher даёт безопасный исход: в финальном прогоне создана отдельная `media_allow`-сессия/карточка, старая durable-строка байт-в-байт не изменена, старый message 1005 удалён, лишних orders/invoices/precheckout нет; оба допустимых исхода (точный отказ либо новая независимая сессия) явно принимаются проверками.

## 5. Визуальные evidence (`unslop-ui` / `visual-quality`)

**Scope:** карточки и inline-клавиатуры Telegram-модерации (редактор действия, stale alert, restricted-target reply-refusal, sibling forward preview, natural independent checkout, контроли), влияющие пользовательские поверхности в виртуальном Telegram.

- `screenshots/html/01..06-*.html` — реконструкция фактически захваченных текстов/кнопок/callback data.
- `screenshots/png/` — 16 PNG: desktop `1024×900`, mobile `360×800` (для страниц с overlay alert дополнительно viewport-снимок и full без overlay).
- `screenshots/index.json` — candidate/tree, viewport, `overflow_x`, scroll/inner width, SHA-256 каждого PNG.
- **Проверка:** у всех 16 снимков `overflow_x=false`; заголовки/кнопки/alert-текст переносятся, не обрезаются; alert показан как модальное окно с единственной `OK`-кнопкой; карточки читаются как чат (автор, bubble, inline-клавиатура), без декоративного chrome и фиктивных виджетов. Это локальная HTML/Chromium-реконструкция, **не официальный Telegram-клиент**; страница явно это подписывает. Официальная вёрстка Telegram не проверялась.
- **Copy judgement:** alert и отказ точны и человеко-понятны («Противоположное действие оформляется отдельным заказом. Это оформление не изменено. Опишите новое действие сообщением.»), называют следствие и следующее действие; кнопки конкретны (`Мут`, `Кик`, `Запрет медиа`, `Начать голосование`, `Изменить`, `Отмена`), не показывают capability id; preview показывает цель, срок, цену и правило голосования. Продуктовый код и тексты не менялись. Старые необязательные copy-наблюдения (§6) не блокируют evidence.

## 6. Честные пробелы, наблюдения и сохранённые попытки

1. **Официальный клиент:** скриншоты — honest HTML-реконструкция захваченных payload, не Telegram; доказывают текст/клавиатуру/alert и отсутствие переполнения, а не пиксельную вёрстку официального клиента.
2. **`show_alert`:** `FakeTelegramSession.AnswerCallbackQuery` хранит только текст ответа, не флаг `show_alert`; точный текст alert проверен, `alert=True` подтверждается исходником `handlers/shop_panel.py` (`_answer(..., alert=True)` в `_handle_intake_edit_action`), но флаг не захвачен симулятором.
3. **Подготовка stage `awaiting_edit_action`:** при нажатии `sp:if:<token>:action` текущий handler рисует action editor, но оставляет stage `intake_fields` (нет отдельного UI-перехода в `awaiting_edit_action`; этот stage выставляется `_apply_intake_edit` при соответствующем clarification). Для проверки контракта бывшего дефекта durable-стадия панели была явно переведена в `awaiting_edit_action` после отрисовки реальной карточки редактора действия — как в регрессии Builder; live-карточка осталась фактической. Это ограничение способа входа в состояние, а не обход проверяемого handler/intake.
4. **Pre-L1 handler напрямую:** в полном виртуальном Dispatcher reply на бота сначала попадает в Direct Chat/L1 (порядок роутеров), поэтому для точной проверки зарегистрированного pre-L1 обработчика бывшего дефекта он вызван напрямую с настоящим Telegram-подобным `Message`-reply. Дополнительно полный путь через Dispatcher проверен отдельным сценарием `dispatcher_reply_to_card_safe` (12/12 PASS): он создал независимый `media_allow` checkout, а старая durable-строка осталась неизменной. Ни один путь не записал reverse capability в открытый заказ.
5. **Вариативность реальной модели:** в промежуточных попытках модель иногда переспрашивала цель или выбирала другую формулировку; финальный runner отвечает на естественное уточнение (reply на сообщение участника) и принимает только безопасные исходы полного Dispatcher-пути. Промежуточные отчёты сохранены в `raw/retained-attempts/`; это harness/model-adaptation попытки, а не продуктовые дефекты.
6. **Виртуальная экономика:** `price_xtr=0`, виртуальные Stars/голоса; реальные Telegram/Stars не использовались; коммерческая цена не является предметом этой проверки.
7. **Старые необязательные copy-наблюдения:** уведомление «сохранённой» карточки содержит em dash, а `Удалить одно сообщение` / `Удалять новые сообщения` различаются аспектом; продуктовые тексты в этой evidence-задаче не редактировались.

## 7. Воспроизведение

Полные команды — `COMMANDS.md`. Кратко:

```bash
# на VPS, read-only исходники и /tmp-клон
git clone --shared --no-checkout /var/www/admin_bot /tmp/opencode/reverse-render-347
git -C /tmp/opencode/reverse-render-347 checkout --detach aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a

# запуск сценария (по одному; .env загружается только в процесс)
ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
PYTHONPATH=/tmp/opencode/reverse-render-347 \
/var/www/admin_bot/venv/bin/python /tmp/opencode/run_reverse_347.py \
  --scenario action_editor_reply_refusal \
  --out /tmp/opencode/rr347-final2-reports/action_editor_reply_refusal.json \
  --run-root /tmp/opencode/rr347-final2-runlogs --seed 11

# локальный рендер 360/1024
/home/node/.venvs/adminbot/bin/python render_evidence.py

# проверка целостности
sha256sum -c SHA256SUMS
```

## 8. Русский итог

На точном продукте `aa245e0ca` (2.58.347) все 10 сценариев и 198 проверок прошли. Редактор действия не предлагает обратное направление, сохраняет соседние действия и точные callback keys; stale reverse callback даёт точный alert и не меняет durable-строку/карточку/финансовые объекты; alias `media_unrestrict` распознан. Бывший дефект закрыт: при `awaiting_edit_action` reply на live-карточку с обратной просьбой при реально ограниченной цели отклоняется до записи, durable-строка байт-в-байт не изменена (SQL trace 0 writes), карточка не переписана, callback согласован, а соседний forward edit `mute` через тот же путь работает. Natural reverse из открытого редактора участника создаёт новый независимый заказ `media_allow`, удаляет старое окно и исполняется 3/0 с `media-allow:6003`. Контроли target/duration/sibling/wrong-target/foreign/stale/restart и полный Dispatcher reply-path проходят. Визуальные карточки/клавиатуры/alerts отрендерены локально на 360 и 1024 без горизонтального переполнения, с честной пометкой, что это не официальный Telegram. Продуктовый код, тесты, очередь, production и deploy не изменялись.
