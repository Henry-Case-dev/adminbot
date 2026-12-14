# MODERATION-OWNER-BAN-ACCEPT-01 — отчёт non-author executor

- **Задача:** фактически проверить обычный бан участника владельцем на точном кандидате `6bc4810a8fa164d9918e99126fc8a754851b3302` до деплоя.
- **Исполнитель:** отдельный non-author executor. Продукт, тесты, очередь, release worktree, production DB/сервис и Git не менялись. Деплоя не было.
- **Дата:** 2026-12-14.
- **Итог:** **primary owner-ban — PASS**. Соседние проверки — **PARTIAL**: mute/media полностью PASS, natural unban — известный gap, delete preview не проверен из-за внешнего LLM-таймаута. Полного PASS по всем соседним путям нет.

## 1. Точная идентичность

| Параметр | Значение |
|---|---|
| Candidate HEAD | `6bc4810a8fa164d9918e99126fc8a754851b3302` |
| Candidate tree | `56cd7ecb35c98f3dc3435561d2e9572242d0a715` |
| Code candidate | `7a0694942b888d6afa876ab0eab13f7244017632` |
| Code tree | `4534099541956190bd58813ab6a6f5c97fc91a04` |
| Ветка | `release/2.58.347-lp-fixes` |
| `APP_VERSION` | `2.58.347` |
| `SHOP_SCHEMA_VERSION` | `55` |
| Worktree | `/tmp/opencode/owner-ban-347` (clean, exact commit) |
| Harness overlay | commit `030696fc8`, tree `27251ff7982c8d66094695dc942ec329534fd6fd` |
| `services/shop_moderation_intent.py` | `90e26246021170d5a40669f69baa9fa249868f43961555e2a8d7c579e54e286c` |
| `services/shop_moderation_intake.py` | `1a0e163626020685b5246273bdbcfabac2374768b54162249ed2392ca682c508` |
| `handlers/shop_panel.py` | `5baf699284dc1956b2128ccd89913367b2560f584fb359dd1260f3788c78b559` |
| Модель | `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored` |
| Owner identity | `settings.ADMIN_USER_ID` (не `admin_run`; sha256 в `identity.json`) |
| Telegram | виртуальный populated stand, chat `-1005778012842` |
| Stars | виртуальные; реальных платежей не было |
| Production | read-only; HEAD до/после `70a34a62` (2.58.346), deploy не было |

Полные хэши и команды — `identity.json`.

## 2. Метод

- Изолированный worktree на VPS от точного `6bc4810a`; `HEAD`, `tree`, `APP_VERSION` проверены.
- Продуктовый код запускался из `/tmp/opencode/owner-ban-347` с production venv `/var/www/admin_bot/venv/bin/python`.
- `.env` загружался **только внутри процесса** через `ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env`; значения не печатались.
- Реальный путь: обычное сообщение владельца без reply → настоящий `Dispatcher`/Direct L1 → настоящий moderation intake → реальная panel-карточка → текущая кнопка `sp:ic` → order → реальный poll/`PollAnswer` → effect. LLM — реальный продуктовый.
- Виртуальные только Telegram-транспорт/состояние и Stars. `Telegram`-членство, баны, permissions и голоса — независимое виртуальное состояние стенда.
- Owner-free: access-port стенда даёт `ViewerContext(is_global_admin=True)` **только** для `settings.ADMIN_USER_ID`; это не `admin_run`, не Telegram-титул и не клиентский флаг.
- Каталог стенда: публичная цена 75 XTR, тарифы 10/30/40 мин, 1 ч, 2 ч и бессрочно; для владельца payable 0, `financial_state=admin_bypass`.
- Голосование: `VotePolicy(poll_seconds=60, quorum=0)`, строгое большинство; голоса 3 «За», 0 «Против».

## 3. Результаты по шагам

### 3.1. Обычный бан на час — PASS

Фраза: **«Бот, забань U11 на час»**, владелец, без reply.

- Preview: `state=preview`, `capability=ban`, target `7001` (`U11`), `duration_seconds=3600`.
- Цена: `price_xtr=0`, `free=true`, `owner_privilege=true`, `effective_price_xtr=75`, `authorization=["admin_bypass"]`.
- Карточка: «Забанить @u11 на 1 час? / Бесплатно. Решает голосование.»; кнопка «Начать голосование».
- Confirm: реальная текущая `sp:ic`-кнопка; order `899c4fa411ed32f2a5dbdfd8dd46b018`.
- Голосование: vote `596e1d99aca148c49907ad3b439bb10e`, `executed`, `yes=3`, `no=0`, `approved=true`, `effect_capability=ban`, `effect_state=applied`.
- Effect: цель `kicked`, `is_member=false`, `until_date=1797257678`; `until_date - effect_clock = 3600` (effect clock `1797254078`).
- Order: `delivered`, `financial_state=admin_bypass`.
- Ledger: 0 записей; refunds: 0; реальных Stars: 0.
- Уведомление: ровно один `public_result_sent`; видимое сообщение `1004`.
- Ban-вызов: ровно один для `7001`.

### 3.2. Бессрочный бан — PASS

Фраза: **«Бот, забань @u12 навсегда»**, владелец, без reply.

- Preview: `state=preview`, `capability=ban`, target `7002` (`U12`), `duration_seconds=null`, `indefinite=true`.
- Цена: 0 для владельца, `free=true`, `owner_privilege=true`, публичный тариф 75.
- Карточка: «Забанить @u12 бессрочно? / Бесплатно. Решает голосование.»
- Order `ae9770a815a4a96d68c4d9a05d4eefb9`, `delivered`, `admin_bypass`.
- Vote `e375855b173d4cada6e22c230cc26929`, `executed`, `yes=3`, `no=0`, `approved=true`, `effect_state=applied`.
- Effect: цель `kicked`, `until_date=0` (бессрочно, без фиктивной даты).
- Ledger/refunds: 0/0; одно `public_result_sent`; один ban-вызов для `7002`.

### 3.3. Последующие вопросы — PASS

- «Бот, что с U11?» → «Сидит в бане до 19:14 по местному, осталось около часа».
- Reply на фактическое сообщение результата: «кто сейчас забанен?» → «U11, до 19:14 по местному».
- После бессрочного бана: «Бот, кто сейчас забанен?» → «По журналу сейчас двое: U11 сидит на час до 19:14 по местному, а U12 улетел бессрочно…».
- После restart: «Бот, что с U11?» → «U11 в бане на час…»; «Бот, что с U12?» → «U12 улетел в бессрочный бан…»; «Бот, кто сейчас забанен?» → «U11 сидит на час…, а U12 улетел бессрочно».
- Ответы не содержат ложного снятия/окончания бана; оба состояния совпадают с независимым виртуальным состоянием.

### 3.4. Restart — PASS

- Путь SQLite тот же; 2 order до и после; оба `delivered`.
- Список ban-вызовов до/после идентичен: `7001 → until 1797257678`, `7002 → until 0`.
- `public_result_sent` для обоих vote: `1` до и `1` после; новых сообщений/эффектов нет (7 сообщений до и после).
- Повторные проходы shop/vote workers не создали второй бан и не продублировали результат.
- `u11` и `u12` остаются `kicked` с прежними `until_date`.

### 3.5. Негативные/альтернативные пути — PASS

- **Нет цели:** «Бот, забань на час» → `collecting`, `missing=["target"]`, вопрос «Какой у него ник…», order нет.
- **ID:** ответ на собственный вопрос бота «7006» → `preview`, target `7006`, owner-free, order нет до подтверждения; затем отмена. Плюс reply-вариант «7006» тоже дал preview. (См. раздел 4 о вариативности plain-ответа.)
- **Ambiguous:** «Бот, забань Тони на час» (два реальных «Тони») → `collecting`, `missing=["target"]`, order нет; сессия отменена.
- **Not member:** «Бот, забань @u20 на час» → `missing=["target_not_member"]`, «Этот участник сейчас не в чате», order/effect нет; цель осталась `left`.
- **Чужая карточка:** посторонний `7301` нажал confirm на карточке владельца → order нет ни у владельца, ни у `7301`; карточка владельца осталась `preview`; затем владелец отменил.
- **Чужой черновик:** preview `7302` на `U14` сохранился (`state=preview`, token тот же) после запуска отдельного preview владельца на `U13`; оба отменены без order.
- **Cancel:** состояние `cancelled`, order/invoice/charge нет.

### 3.6. Соседние действия — PARTIAL

- **Mute:** «Бот, замуть U13 на 10 минут» → preview `mute/600`, owner-free; order `17cd1cdf1528e245bd270cca07a848cd` `delivered/admin_bypass`; vote `executed` 3/0; effect `mute` `applied`; target `restricted`, `until_date - effect_clock = 600`; все send-права false; 0 ledger/refund; одно уведомление; один restrict-вызов. **PASS.**
- **Media:** «Бот, запрети U14 присылать фото и видео на час» → preview `media_restrict/3600`, owner-free; order `f465f4b0c3eb37a2ef2040fdb60941ad` `delivered/admin_bypass`; vote `executed` 3/0; effect `media_restrict` `applied`; target `restricted`, `until_date - effect_clock = 3600`; media-права false, текст разрешён; 0 ledger/refund; одно уведомление. **PASS.**
- **Unban:** «Бот, разбань U11» → `collecting`, `missing=["target_not_member"]`, «Этот участник сейчас не в чате»; preview/vote/effect нет. Это воспроизводимый gap natural-unban (цель в `kicked` не проходит target resolution). **NEIGHBOR FAIL/GAP, не owner-ban blocker.**
- **Delete-new:** «Бот, удаляй новые сообщения U15 в течение часа» → внешний LLM-таймаут после 3 попыток (`LLMTimeoutError`, `nano-gpt.com/.../chat/completions`), intake вернул `missing=["llm_unavailable"]`; order/effect нет. **UNVERIFIED из-за внешней модели, не продуктовый отказ.**

## 4. Наблюдения и ограничения

1. **Plain target answer — вариативность.** В одной из итераций того же runner обычный ответ «7006» на вопрос бота остался в `collecting` без ответа; в финальном прогоне тот же plain «7006» продвинул сессию в `preview` (target 7006), карточка была отредактирована in place. Reply-на-вопрос путь детерминирован. Это reliability-gap target clarification, не блокер primary owner-ban; в `checks.json` finding помечен `ok=true` для финального прогона, текст `impact` исправлен в curated-файле.
2. **Natural unban** genuinely banned target упирается в `target_not_member`; это уже было зафиксировано ранее. В текущем кандидате не исправлено; primary owner-ban не затронут.
3. **Delete-new** не проверен из-за внешнего таймаута модели; это не product decision и не ложный успех. Повторять/чинить в этом прогоне не стал.
4. Официальный Telegram-клиент не использовался. Скриншоты карточек — локальный рендер **фактических** текста/кнопок, снятых из виртуальной сессии, при 360 и 1024 px; это не рендер официального клиента.
5. Реальные Stars/Telegram/внешние эффекты не использовались; production read-only.

## 5. Что фактически применилось

| Цель | Действие | Состояние | Срок |
|---|---|---|---|
| `7001` U11 | ban | `kicked` | `until_date=1797257678`; ровно +3600 от effect clock |
| `7002` U12 | ban | `kicked` | `until_date=0` (бессрочно) |
| `7003` U13 | mute (neighbor) | `restricted` | +600; все send-права false |
| `7004` U14 | media_restrict (neighbor) | `restricted` | +3600; media false, текст разрешён |
| `7201` U20 | — | `left` | не тронут |
| `7001` U11 | unban (neighbor) | — | не применён: `target_not_member` |

Primary orders/ledger: 2 order `delivered/admin_bypass`, 0 ledger entries, 0 refunds. Neighbor orders: mute/media `delivered/admin_bypass`, 0 ledger/refunds. Реальных Stars: 0.

## 6. Счётчики

- Реальных LLM-вызовов: **22** (product L1/Writer; model identity в `identity.json`).
- Primary vote: **2** (`3/0`, `approved`), result notification: **1** на vote.
- Primary ban calls: **2** (`7001`, `7002`); один вызов на цель.
- Restart: **1**; orders/bans/public results не продублированы.
- Production writes/deploy/restart: **0**. Real Telegram messages: **0**. Real Stars: **0**.

## 7. Evidence

```
evidence/moderation-owner-ban-347/
  RESULT.md                 этот отчёт
  README.md                 краткий указатель
  identity.json             candidate/tree/version/hashes/model/owner hash
  checks.json               curated machine-readable checks (из raw)
  restart.json              before/after restart snapshot
  raw/executor_report.json  точный executor report без изменений
  raw/llm_calls.json        22 реальных LLM-вызова (raw output, без секретов)
  raw/run.log               stdout прогона, включая LLM timeout
  raw/restart.log           process_restart/verdict events
  raw/runlog/               events.jsonl, final_state.json, timeline.md, run.json, summary.json, manifest.json
  runner/                   точные runner-скрипты (test-only, не product)
  screenshots/              finite/indefinite/no-target cards, 360 и 1024 px
  SHA256SUMS
```

`checks.json` — curated-копия; точный report сохранён в `raw/executor_report.json`; значения checks не менялись, исправлен только текст impact finding. В `raw/runlog/manifest.json` и `timeline.md` счётчик `checks` равен 0: это сырой virtual-Telegram run log, executor-проверки лежат отдельно в `checks.json`.

## 8. Русский итог

Владелец на точном кандидате `6bc4810a` **может выполнить обычный бан**: и часовой, и бессрочный. Owner-free сработал (0 к оплате, `admin_bypass`), цель реально `kicked`, срок точный, order `delivered`, ledger/refund чистые, уведомление одно, после restart состояние и ответы сохраняются, повторного эффекта нет. Негативные пути не дают ложного бана/заказа; чужая карточка и чужой черновик не ломаются.

Соседние `mute` и `media_restrict` также прошли полностью. `natural unban` бана реально упирается в `target_not_member` — это gap, не primary owner-ban. `delete-new` остался непроверенным из-за внешнего LLM-таймаута после трёх попыток. Plain-ответ на target question в финальном прогоне сработал, но в предыдущей итерации не сработал — есть model-dependent reliability gap; reply-путь детерминирован.

**Primary owner-ban: PASS. Neighbor: PARTIAL. Полного PASS по всем соседним путям нет; деплой этим отчётом не подтверждается.**
