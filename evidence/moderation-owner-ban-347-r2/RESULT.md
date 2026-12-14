# MODERATION-OWNER-BAN-ACCEPT-01 r2 — отчёт non-author executor

- **Задача:** независимо проверить обычный бан владельцем и natural unban известного забаненного участника на точном кандидате `bf73c1becca6b596aa29f2162d7d90a466c7ce50` до деплоя.
- **Исполнитель:** отдельный non-author executor, native session `ses_d8b23558effekaoMroNJxRg7m6`; автором кандидата не является.
- **Дата:** 2026-12-14.
- **Итог:** **primary owner-ban PASS; natural unban забаненного U11 PASS; mute/unmute/media/media_allow/delete-preview PASS**. Полный сценарий содержит два независимых наблюдения (plain numeric target answer и один model-dependent false claim в ambiguous-варианте); они описаны в §6 и не выданы за PASS.

## 1. Точная идентичность

| Параметр | Значение |
|---|---|
| Candidate HEAD | `bf73c1becca6b596aa29f2162d7d90a466c7ce50` |
| Candidate tree | `d0c8a05c2791b7dbc55d5c1bb119eefc776bd584` |
| Code fix | `e7c4d68b36b9e46521042c246550e77b9755d89b` |
| База для materialization | `6bc4810a8fa164d9918e99126fc8a754851b3302` |
| `APP_VERSION` | `2.58.347` |
| `SHOP_SCHEMA_VERSION` | `55` |
| Worktree | `/tmp/opencode/owner-ban-347-r2` (detached HEAD, clean, `git write-tree` = `d0c8a05…`) |
| Harness overlay | commit `030696fc8`, tree `27251ff7982c8d66094695dc942ec329534fd6fd` |
| Модель | `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored` |
| Owner identity | `settings.ADMIN_USER_ID`; не `admin_run` |
| Telegram | виртуальный populated stand, chat `-1005778012842` |
| Stars | виртуальные; реальных платежей не было |
| Production | read-only, HEAD до/после `70a34a62` (2.58.346), deploy не выполнялся |

Точное дерево собрано в изолированном VPS worktree из базы `6bc4810a`: применён точный git diff `6bc..bf`, `git write-tree` совпал с `d0c8a05…`, затем восстановлен точный commit-объект `bf73c1be`; `git rev-parse HEAD` = `bf73c1be`, `git status --porcelain` пуст. Ключевые hashes — `identity.json`.

## 2. Метод

- Продуктовый код запускался из `/tmp/opencode/owner-ban-347-r2` с production venv `/var/www/admin_bot/venv/bin/python`.
- `.env` загружался **только внутри процесса** через `ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env`; значения не печатались и не сохранялись.
- Путь: обычное сообщение владельца без reply → настоящий `Dispatcher`/Direct L1 → настоящий moderation intake → реальная panel-карточка → текущая кнопка `sp:ic` → order → реальный poll/`PollAnswer` → effect → результат.
- Виртуальные только Telegram-транспорт/состояние и Stars. Членство, баны, permissions, голоса и внешние эффекты — независимое виртуальное состояние стенда. LLM — реальный продуктовый.
- Owner-free: access-port стенда даёт `ViewerContext(is_global_admin=True)` только для `settings.ADMIN_USER_ID`; это не `admin_run`, не Telegram-титул и не клиентский флаг.
- Голосование: строгое большинство; во всех проверенных голосованиях `3/0`, `approved=true`.

## 3. Primary owner ban — PASS

### 3.1. Бан на час

Фраза: **«Бот, забань U11 на час»**, владелец, без reply.

- Preview: `capability=ban`, target `7001` (`U11`), `duration_seconds=3600`.
- Цена: `price_xtr=0`, `free=true`, `owner_privilege=true`, публичный тариф `75`, `authorization=["admin_bypass"]`.
- Карточка: «Забанить @u11 на 1 час? / Бесплатно. Решает голосование.»
- Order `496b2e8f4ec7b75cfdd6b00e6550acf4`: `delivered`, `financial_state=admin_bypass`.
- Vote `2a34fa75627146a89010f3b3b607b1de`: `executed`, `yes=3`, `no=0`, `approved=true`, `effect_capability=ban`, `effect_state=applied`.
- Effect: target `kicked`, `until_date=1797264091`, `until_date - effect_clock = 3600` (ровно час).
- Ledger: 0; refunds: 0; реальных Stars: 0.
- Уведомление: ровно один `public_result_sent`; один ban-вызов на `7001`.

### 3.2. Бессрочный бан

Фраза: **«Бот, забань @u12 навсегда»**, владелец, без reply.

- Preview: `capability=ban`, target `7002` (`U12`), `indefinite=true`, `duration_seconds=null`.
- Цена: 0 для владельца, `free=true`, `owner_privilege=true`, публичный тариф 75.
- Карточка: «Забанить @u12 бессрочно? / Бесплатно. Решает голосование.»
- Order `d14818c95f153a43f9070f6985b946f6`: `delivered`, `admin_bypass`.
- Vote `ef13f4ea364b4a6f99438043c532bca8`: `executed`, `3/0`, `approved=true`, effect `ban/applied`.
- Effect: target `kicked`, `until_date=0` (бессрочно, без фиктивной даты).
- Ledger/refunds: 0/0; одно `public_result_sent`; один ban-вызов на `7002`.

### 3.3. Follow-up и restart

- «Бот, что с U11?» → «Сидит в бане … до 21:01 по местному…»; reply на фактическое сообщение результата «кто сейчас забанен?» → «U11 сидит…». После второго бана «Бот, кто сейчас забанен?» → названы оба, U11 и U12.
- Restart: путь SQLite тот же; 2 order до и после, оба `delivered`; список ban-вызовов `7001 → until 1797264091`, `7002 → until 0` идентичен; `public_result_sent` для обоих vote `1` до и `1` после; сообщений 7 до и 7 после; новых эффектов/дублей нет.
- После restart ответы: U11 в бане, U12 бессрочно; список называет обоих.

## 4. Natural unban известного забаненного U11 — PASS

Отдельный focused run на том же точном кандидате (`raw/unban_report.json`), свежий изолированный stand:

1. **«Бот, забань U11 навсегда»** → preview `ban`/`7001`, order `60b113df480938bc55009b337550b709` `delivered/admin_bypass`, vote `3/0`, effect `ban/applied`, target `kicked`, `until_date=0`.
2. **Forward-действие на забаненном:** «Бот, замуть U11 на 10 минут» → `collecting`, `missing=["target_not_member"]`, вопрос «Этот участник сейчас не в чате.»; order нет, target остаётся `kicked`. Forward-путь по-прежнему честно отказывает.
3. **Natural unban:** «Бот, разбань U11» → **preview** `capability=unban`, target `7001`, `missing=[]` (нет `target_not_member`), `price_xtr=0`, `free=true`, `owner_privilege=true`, base-тариф 75.
   - Фактическая карточка: **«Разбанить @u11? / Бесплатно. Решает голосование.»**, кнопки «Начать голосование», «Изменить», «Отмена».
   - До подтверждения: 0 order, 0 invoice.
4. Confirm/vote/effect: order `a92b0c1b02f62907ee58cc04e366dd35` `delivered/admin_bypass`; vote `76c09667a4c1445b8102ebd8cb968852` `executed`, `yes=3`, `no=0`, `approved=true`, `effect_capability=unban`, `effect_state=applied`.
   - Target: `member`, `is_member=true`, `until_date=0`.
   - Ровно один `unban_chat_member`-вызов для `7001`.
   - Ledger: 0; refunds: 0; реальных Stars: 0.
   - Ровно одно `public_result_sent`; фактический текст результата: «**U11** разбанен - голосование прошло **за 3, против 0**, эффект **применён**. Срок **бессрочный**…».
   - Follow-up после эффекта: «Бот, что с U11?» → «…U11 сейчас на свободе…», без утверждения о действующем бане.

**Почему focused run использует бессрочный бан.** Продуктовый poll-timer для часового бана закрывается через 1800 с, а бессрочный — через 43200 с; виртуальные часы стенда двигаются на реальный poll-период. Поэтому после длинной последовательности (бессрочный бан U12 и другие голосования) часовой бан U11 уже истёк бы и по правилам продукта, и в реальном Telegram. Focused run ставит U11 живой бессрочный бан и сразу проверяет reverse-путь; это тот же известный U11 и та же natural-формулировка. Это не продуктовый дефект и не подмена сценария.

## 5. Соседние действия — PASS

- **Mute:** «Бот, замуть U13 на час» → preview `mute/7003/3600`, owner-free; order `8f771fc5efc99ce79f0009457f695bd4` `delivered/admin_bypass`; vote `3/0`, effect `mute/applied`; target `restricted`, `until_date - effect_clock = 3600`; send-права false; 0 ledger/refund; одно уведомление.
- **Unmute numeric:** «Бот, размуть 7003» → preview `unmute/7003`, owner-free; order `9cecf440bed5e1f6de0221a692b44ba1` `delivered/admin_bypass`; vote `3/0`, effect `unmute/applied`; target `member`, `can_send_messages=true`; 0 ledger/refund; одно уведомление; один restrict-вызов.
- **Media restrict:** «Бот, запрети U14 присылать фото и видео на час» → preview `media_restrict/7004/3600`; order `4c453f7e7ebe02cd3ec364e4bfb335b5` `delivered/admin_bypass`; vote `3/0`, effect `media_restrict/applied`; target `restricted`, срок 3600; media-права false, текст разрешён; 0 ledger/refund.
- **Media allow alias:** «Бот, разреши @u14 присылать фото и видео» → preview `media_allow/7004`; order `1030151b5bcf2c2e6bfb9d5b57b65f9b` `delivered/admin_bypass`; vote `3/0`, effect `media_allow/applied`; target `member`, фото/видео true; 0 ledger/refund; один restrict-вызов.
- **Delete-new:** «Бот, удаляй новые сообщения U15 в течение часа» → preview `delete_new_messages/7005/3600`, owner-free, карточка «Удалять каждое новое сообщение @u15 в течение 1 ч?…». **С первой попытки**: order/invoice до confirm — 0; отменено кнопкой. Второй retry не потребовался. Эффект не исполнялся (это preview-проверка).
- **Unknown reverse:** «Бот, разбань GhostUser» → `collecting`, `missing=["target_source_unavailable"]`, «Сейчас не удалось проверить участника…»; order/effect нет. Честный отказ, хотя причина — недоступность источника, а не «неизвестный пользователь».
- **Left reverse:** «Бот, разбань @u20» → `collecting`, `missing=["target_not_member"]`, target остаётся `left`; order/effect нет.
- **Forward на забаненном:** см. §4.2 — `target_not_member`, no order.

## 6. Негативные пути и два наблюдения

- **Нет цели:** «Бот, забань на час» → `collecting`, `missing=["target"]`, вопрос «Какой у него ник в чате?…», order нет. Нет reply-вариант «7006» → preview `7006`, owner-free, без order; отменён.
- **Not member:** «Бот, забань @u20 на час» → `target_not_member`, «Этот участник сейчас не в чате», order/effect нет; цель осталась `left`.
- **Чужая карточка:** посторонний `7301` нажал confirm на карточке владельца → order нет ни у владельца, ни у `7301`; карточка владельца осталась `preview`; затем отменена.
- **Чужой черновик:** preview `7302` на `U14` сохранился (`state=preview`, token тот же) после отдельного preview владельца; оба отменены без order.
- **Cancel:** `cancelled`, order/invoice/charge нет.
- **Ambiguous, fresh focused run PASS:** «Бот, забань Тони на час» (два реальных «Тони») → `collecting`, вопрос «Какой у него ник…», order нет, оба Тони остаются `member`.
- **Наблюдение 1 — plain numeric target answer:** в полном прогоне обычный ответ «7006» на собственный вопрос бота остался `collecting`; reply-вариант на тот же вопрос дошёл до preview `7006`. Order/effect нет. Это известный reliability-gap alternative-continuation, не обязательная primary-проверка.
- **Наблюдение 2 — ambiguous в полном сценарии:** в той же длинной последовательности фраза «Бот, забань Тони на час» один раз дала пользовательский ответ «Тони в бане на час, до 21:33…» **без** order и без изменения членства. В свежем focused-контексте та же фраза корректно спросила цель. Это model-context-dependent false claim, воспроизведён не в изолированном контексте; продуктовый код не исправлялся. Считать его блокером primary owner-ban/unban нельзя, но скрывать нельзя.

## 7. Визуальные evidence

Обязательный scope: **`Telegram: natural unban забаненного участника — карточка и результат`**.

- `screenshots/natural-unban-preview-360.png`, `natural-unban-preview-1024.png`
- `screenshots/natural-unban-result-360.png`, `natural-unban-result-1024.png`
- Дополнительно: `finite-ban-*`, `indefinite-ban-*`, `no-target-question-*` (360 и 1024).

Это локальный HTML/Chromium-рендер **фактических** текста и кнопок, снятых из виртуальной сессии; **не** официальный Telegram-клиент. Проверено визуально: текст и кнопки читаемы, горизонтального переполнения на 360 и 1024 нет.

## 8. Счётчики

- Полный прогон: 109/109 primary checks PASS, 125/125 neighbor checks PASS, 28 реальных LLM-вызовов.
- Focused unban: 48/48 checks PASS, 6 реальных LLM-вызовов.
- Focused ambiguous: 4/4 checks PASS, 1 реальный LLM-вызов.
- Всего реальных продуктовых LLM-вызовов по трём прогонам: 35.
- Primary orders: 2 `delivered/admin_bypass`, ledger 0, refunds 0, реальных Stars 0.
- Natural unban: 1 order `delivered/admin_bypass`, 1 unban-вызов, ledger 0, refunds 0, одно уведомление.
- Restart: 1; orders/bans/public results не продублированы.
- Production writes/deploy/restart: 0. Real Telegram messages: 0. Real Stars: 0.

## 9. Evidence

```
evidence/moderation-owner-ban-347-r2/
  RESULT.md                 этот отчёт
  README.md                 краткий указатель
  identity.json             candidate/tree/version/hashes/model/session
  checks.json               curated machine-readable проверки и наблюдения
  raw/full_report.json      точный отчёт полного прогона
  raw/unban_report.json     точный отчёт focused natural-unban
  raw/ambiguous_report.json точный отчёт focused ambiguous
  raw/*_run.log             stdout прогонов (включая технические warnings)
  raw/runlog_*/             events.jsonl, final_state.json, timeline.md, run.json, manifest.json
  runner/                   точные test-only runner-скрипты и renderer
  screenshots/              карточки 360/1024
  SHA256SUMS
```

`raw/full_report.json` имеет `verdict=FAIL` только из-за non-required finding `plain_target_answer_ignored`; все 109 primary и 125 neighbor checks в нём PASS. Curated `checks.json` явно разделяет обязательные PASS и наблюдения.

## 10. Русский итог

На точном кандидате `bf73c1be` владелец **может выполнить обычный бан**: и часовой, и бессрочный. Owner-free сработал (0 к оплате, `admin_bypass`), цели реально `kicked`, сроки точные, orders `delivered`, ledger/refund чистые, уведомление одно, restart сохраняет состояние без повторного эффекта и дублей.

**Natural unban известного забаненного U11 теперь работает**: после живого бана U11 фраза «Бот, разбань U11» даёт preview `unban` без `target_not_member`, карточку «Разбанить @u11?», голосование 3/0, реальный `unban_chat_member`, target `member`, order `delivered/admin_bypass`, 0 ledger/refund и одно уведомление. Forward-действие на забаненном по-прежнему честно отказывает; unknown stranger и left participant не получают ложного эффекта.

Mute, unmute (numeric), media restrict, media allow (alias) и delete-new preview прошли. Остались ненавязчивые, но честно зафиксированные gaps: plain numeric target answer в альтернативном продолжении и один model-dependent false claim в ambiguous-варианте длинного сценария (в свежем focused-контексте ambiguous корректно спрашивает цель). Продуктовый код не менялся; деплоя не было.
