# MODERATION-FINAL-ACCEPT-01 / MODERATION-MEDIA-RELEASE-01 — независимое исполнение на 1fa

- **Кандидат:** `1fa059a40d4d141e78821edc6cba1ba034c58bac`;
  product code `0e2edcdda0adadb97ca119e54da4aecea3046df9`;
  product tree `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77`;
  дерево candidate `d2c0688fcff0e81d217373e378ddde69105a63bb`.
- **Версия:** `2.58.348`, shop schema `55`; база 2.58.347 `aa245e0ca`.
- **Роль:** independent non-authoring executor. Продукт, тесты и очередь не
  редактировались; production, реальный Telegram и Stars не затрагивались;
  деплоя/рестарта production не было.
- **Дата:** 2026-12-14.
- **LLM:** реальный продуктовый `nano-gpt.com / deepseek/deepseek-v4.1-flash-1017-uncensored`
  (17 вызовов в A, 10 в B, ошибок 0). `.env` загружался только внутри
  процесса через `ADMINBOT_SEMANTIC_ENV_FILE`, значения не печатались.

## Вердикт

| Сценарий | Итог | Точный результат |
|---|---|---|
| A `moderation_full_path` | **PASS** | **122/122 checks**, 17 реальных LLM-вызовов, 0 ошибок LLM |
| B paid P3 `media_allow` (реальный L1/Writer) | **PASS** | **119/119 checks**, 10 реальных LLM-вызовов, 0 ошибок LLM |
| Контрактная проба фильтров `media_allow` | **PASS** | **31/31 checks** (`checks/media_contract_probe.json`) |
| Frozen-marker paid `media_allow` (дополнение) | **PASS** | **38/38 checks**, transport заморожен, semantic PASS не заявляется |
| Визуальный локальный рендер карточек | **PASS** | **35/35 checks**, 7 карточек × 360/1024 = 14 PNG |
| `tests/test_moderation_media_allow_filter_01.py` | **PASS** | 33 passed |
| Три фокусных файла (allow-filter + media-condition + final-accept-fix) | **PASS** | 83 passed |
| Соседний `test_virtual_semantic_p3_target_fallback.py` (4 файла вместе) | **observation** | 140 passed, 3 failed; те же 3 падения на базе 2.58.347 `aa245e0ca` (base-identical), не регрессия 1fa |

**A и B PASS на exact 1fa.** Официальный Telegram-клиент, реальные Stars и
admin web UI не проверялись; см. §7.

## 1. Идентичность и изоляция

- Производственный checkout `/var/www/admin_bot` только читался
  (`HEAD=1fa059a40`, tree `d2c0688f`, версия `2.58.348`, 5 pre-existing
  untracked строк до/после); production DB/сервис не изменялись, рестарт не
  выполнялся.
- Изолированный checkout на VPS: `/tmp/opencode/moderation-final-348`
  (`git clone --shared --no-checkout` из production, затем
  `git checkout --detach 1fa059a40`). Внутри процесса проверялись
  `settings_root == /tmp/opencode/moderation-final-348`, `APP_VERSION`,
  git HEAD/tree, product tree и SHA-256 20 продуктовых файлов
  (`checks/identity_probe.json`, `identity.json`): gate **PASS**.
- Harness/test-runner копировался в `/tmp/opencode/moderation-final-348-runner`;
  глобальные хуки/раннер не переписывают продукт. Временные VPS-каталоги
  удалены после копирования evidence.
- Конфиг effective LLM читался read-only через штатный `ConfigCache`
  (`config_cache_loaded=true`), модель реально отвечала.
- Внешняя граница симулирована только для Telegram/Stars: виртуальный
  populated chat `-1005778012842`, участники/членство/права/опросы/голоса/
  счета/платежи. Продуктовые Dispatcher, Direct L1/Writer,
  `ShopModerationIntake`, panel callbacks, pricing, order/ledger, vote
  lifecycle, moderation effects, SQLite — настоящие файлы кандидата.
- Покупатель — обычный non-owner `7001` (Ирина), не `settings.ADMIN_USER_ID`
  и не владелец стендового чата; цена 75 XTR, `owner_privilege=false`,
  `authorization=["stars"]`, `admin_bypass` отсутствует.

## 2. A — `moderation_full_path` (122/122 PASS)

Фраза обычного покупателя без reply и без @-упоминания:
**«Бот, замуть Диего на час»**.

- Реальный L1: `request_kind=admin_action`, `action=mute`,
  `duration_seconds=3600`, `target_label=Диего`, `relation=new`;
  реальный специализированный разбор вызван (`generate_background`).
- Preview: `state=preview`, capability `mute`, target `6003` (Диего),
  3600 с, цена **75 XTR**, `free=false`, `owner_privilege=false`,
  `authorization=["stars"]`.
- Фактическая карточка: `Замутить @u6003 на 1 час?\n\n75 ⭐. При отклонении
  голосования — возврат.`; кнопки: `Оплатить 75 ⭐`, `Изменить`, `Отмена`.
- Чужая кнопка (другой участник нажал текущий `sp:ic`) → alert
  `Это оформление другого участника.`, заказов/счетов нет, preview цел.
- Текущая кнопка `sp:ic` → заказ `0fcfdc65498a204c6755b1e8f0f494a8`,
  invoice 75 XTR; виртуальные `PreCheckoutQuery` (`ok=true`) и
  `successful_payment` (`paid=true`), ответ `Оплата получена. Запускаю заказ.`
- Голосование `3dd440562d1d4dd6ac4ffee95d13bb03`: **3/0**, `executed`,
  `approved=true`, effect `mute`, `effect_state=applied`.
- Цель `6003`: `restricted`, `is_member=true`, `until_date - effect_clock =
  **3600`**; все 10 send-прав (`can_send_messages`, media, polls, previews)
  `false`; ровно 1 `RestrictChatMember`.
- Order: `delivered`, `stars_paid`, quote 3600 с / 75 XTR,
  `authorization_source=stars`. Ledger: ровно 1 `payment_credit` = 75 XTR;
  refunds: `[]`. Ровно одно `public_result_sent`.
- Result notification (id 1007): `Диего (#6003) уходит в мут на 1 ч,
  окончание - 2026-12-14 21:00 UTC. Голосование: за 3, против 0, итог -
  принято. Эффект применён, оплата - возврат не требуется. Инициатор и
  покупатель - Ирина (#7001), цель - Диего.`
- Truthful state answers (реальный Writer):
  - «Бот, что с Диего?» → `Диего в муте, твоими стараниями. Час ему влепили,
    до двух ночи по-нашему, осталось минут десять. Голосование было за
    троих, против ноль - так что сидит, бедолага, досиживает`.
  - «Бот, кто сейчас в муте?» → `Диего, до двух ночи по-нашему`.
- Restart (тот же SQLite, новая проводка продукта, 3 повторных прохода
  shop/vote workers): orders/order/ledger/target/restrict-calls/public-count
  идентичны до/после; новых сообщений/эффектов/refund нет. После restart
  «Бот, что с Диего?» → `Сидит в муте, твоими стараниями - до двух ночи
  по-нашему, осталось около десяти минут...` (truthful).
- Stale fingerprint через реальные кнопки `sp:ie` → `sp:if:duration` →
  `sp:ifd:...:7200` для `@u6004`: preview меняется 3600→7200, fingerprint
  `10fbce1d4cbc`→`ee3a632f6726`; старый `sp:ic` → alert
  `Условия предложения изменились... звёзды не списаны. Изменилось: срок,
  тариф, условия голосования.`, заказ/счёт не созданы, preview 7200 цел.
  Чужая кнопка на новом preview → `Это оформление другого участника.`;
  отмена `sp:ix` → durable state `cancelled`, заказов нет, цель не тронута.
- Негативы (все 0 заказов/счетов): без цели «Бот, замуть на час» → вопрос
  `Какой у него ник в чате?...`; двусмысленный «Тони» (два участника) →
  вопрос; `@u7201` (left) → `Этот участник сейчас не в чате...`.
- Финально: у покупателя ровно 1 оплаченный заказ, ledger 1×75, refunds `[]`,
  цель `restricted`.

## 3. B — paid P3 `media_allow` с real L1/Writer (119/119 PASS)

Фразы обычного покупателя:
- P2: **«Бот, запрети @u6003 присылать фото и видео на час»**.
- P3: **«Бот, снова разреши @u6003 присылать все медиа»**.

P2 (реальный источник shop-origin ограничения):
- Preview `media_restrict`, target `6003`, 3600 с, 75 XTR, non-owner
  `authorization=["stars"]`; карточка `Запретить @u6003 отправлять медиа на
  1 час?\n\n75 ⭐. При отклонении голосования — возврат.`
- Order `802488a0459f963c466ac6f541b1f132`: invoice 75, precheckout `ok`,
  paid, голосование 3/0, effect `media_restrict` applied, target `restricted`
  (`until_date - effect_clock = 3600`), media-права `false`, текст/polls/
  previews `true`; order `delivered/stars_paid`; ledger 1×75; refunds `[]`;
  одно уведомление (id 1007).

P3 (реальная семантика/media_allow):
- L1 фактически: `action=unmute`, `description=снять запрет медиа с @u6003`,
  `target_username=u6003`, `match_media=""` (пустой фильтр — whole-media
  default для `media_allow`); специализированный разбор: capability
  `media_allow`, target `u6003`. В live-прогоне модель **не** выставила
  непустой generic-маркер `match_media="media"`; это отдельно покрыто
  детерминированными проверками (см. ниже).
- Preview: `media_allow`, target `6003`, duration `null`, цена **75 XTR**,
  `free=false`, `owner_privilege=false`, `authorization=["stars"]`; карточка
  `Снять запрет медиа с @u6003?\n\n75 ⭐. При отклонении голосования — возврат.`,
  кнопки `Оплатить 75 ⭐`, `Изменить`, `Отмена`.
- Order `323546758dcc52d14092f077cc325531`: invoice 75, precheckout `ok`,
  paid, голосование 3/0, effect `media_allow` applied; цель: `member`,
  `until_date=0`, **все 10 send/media-прав `true`**; order
  `delivered/stars_paid` (quote duration 0, actual 75); ledger 1×75; refunds
  `[]`; ровно одно уведомление. P2 order/ledger не изменены.
- Result notification (id 1014): `Диего (#6003) - снятие запрета медиа.
  Голосование: за 3, против 0, итог принято... Эффект применён - Диего снова
  может кидать медиа...`
- Restart: оба order/ledger, target/media-права, 2 restrict-вызова и
  public-result counts идентичны до/после; новых сообщений/эффектов/refund
  нет. После restart ответ на «Бот, Диего снова может присылать медиа?»:
  `Да, снятие применили, Диего снова может кидать медиа` (truthful).
- Негатив после снятия: повторная та же фраза P3 → durable отказ
  `Участник сейчас не ограничен; снимать нечего.`, state не preview,
  orders/invoices delta 0, цель остаётся `member` с media-правами `true`.

Детерминированные дополнения P3 (не заменяют real L1/Writer):
- `checks/media_contract_probe.json`: **31/31 PASS** — реальный
  `build_intent` на exact 1fa: `media_allow` поглощает generic-маркеры
  `media/all/any/all_media/all media/all-media/media_all/медиа/все/всё/все
  медиа/все-медиа` и полный набор 8 kinds; fail-closed
  `condition_not_applicable` для `photo`, `video`, `photo,video`,
  `photo_video`, `video_note`, `text`, `photo,text`, `poll`, `media,photo`,
  неизвестных и полного набора с `text`; `media_restrict` сохраняет P2
  фильтры и принимает generic; `mute`+generic нормализуется в
  `media_restrict`; standing delete сохраняет `photo`.
- `checks/media_p3_marker_frozen_report.json`: **38/38 PASS** — оплаченный
  путь 75 XTR через реальные Dispatcher/panel/intake/payment/vote/effect/
  ledger с замороженным transport-планом, где L1 несёт ровно
  `match_media="media"` (проверен preview `media_allow`, `sp:ic`, invoice 75,
  precheckout/payment, 3/0, права восстановлены, order delivered/stars_paid,
  ledger 1×75, refunds `[]`). `semantic_pass_claimed=false`; модель не
  подменяет primary B, а доказывает именно ветку generic-маркера.
- `pytest tests/test_moderation_media_allow_filter_01.py` → **33 passed**;
  `tests/test_moderation_media_allow_filter_01.py +
  tests/test_moderation_media_condition_01.py +
  tests/test_moderation_final_accept_fix_255a.py` → **83 passed**.

## 4. Визуальная проверка (локальный рендер)

- 7 карточек: A preview/result, A stale-updated preview, A no-target
  question, B P2 preview, B P3 preview, B P3 result; каждая отрендерена при
  **360** и **1024** px → 14 PNG (+ HTML) в `screenshots/`.
- На каждом изображении явный дисклеймер: `Виртуальная тестовая · локальный
  рендер фактического текста и кнопок. Не официальный клиент Telegram.`
- `checks/visual_report.json`: **35/35 PASS** — overflow false на 360/1024,
  дисклеймер присутствует, внутренних токенов (`media_allow`,
  `media_restrict`, `target_user_id`, `until_date`, `stars_paid`, `sp:ic` и
  т.п.) нет.
- Мобильная ширина 360 проверена рендером; admin web reopen **не применим** —
  в этом Telegram-only пути админ-UI не изменялся и не входил в сценарий.

## 5. Сохранённые попытки и наблюдения

Неудачные/промежуточные прогоны сохранены в `raw/attempts/` (с полными
отчётами, логами и LLM-calls), не скрыты и не выдаются за PASS:

- **A attempt1** (102/109): полный продуктовый путь и оплата прошли; падали
  проверки раннера (`after_confirm` читался после очистки panel-сессии, что
  дало `state=None`), эвристика truthfulness и natural-reply stale-контроль.
  Продукт не менялся; исправлены только проверки/раннер.
- **A attempt2** (103/105): main flow прошёл; stale-цель «Дмитрий» в
  реальном L1/специализированном разборе получила inflected `target_mention
  "Дмитрия"` → `collecting/target_ambiguous`; stale-контроль не выполнился.
  Stale fingerprint переведён на реальные кнопки `sp:ie → sp:if → sp:ifd`
  и выбран уникальный indeclinable display-name `Диего` для natural-входа
  без @mention.
- **A attempt3** (52/105): модель на natural-имени вернула `target_mention
  "Сергея"` и выдуманный `target_ref p21`, продукт дал
  `collecting/target_ambiguous` до preview; остальные проверки каскадно
  упали. Зафиксировано как model-dependent наблюдение; продукт не менялся;
  в финальном прогоне использован уникальный indeclinable `Диего`
  (`Бот, замуть Диего на час`), после чего A прошёл 122/122.
- **B attempt1** (117/119): P2/P3 реальный путь, оплата, эффект, restart и
  негатив прошли; падали строгая проверка «L1 обязан выдать непустой
  маркер» (L1 выдал `match_media=""`, empty whole-default) и сравнение
  ledger, включавшее общий balance (вырос из-за второго платежа). Исправлены
  проверки; `p2` entries/sum/kinds/amounts сравниваются отдельно от balance.
- **B attempt2** (117/119): фраза «присылать все медиа»; L1 снова выдал
  пустой `match_media`; падали строгая проверка маркера и эвристика
  truthfulness на честном ответе `Да, запрет сняли... без ограничений`.
  Эвристика исправлена; финальный B — 119/119.
- **Соседний pytest**: объединённый прогон 4 файлов дал **140 passed,
  3 failed** — все 3 в
  `test_virtual_semantic_p3_target_fallback.py::test_participant_question_revokes_previous_selection_until_new_choice[True-*]`.
  На базе 2.58.347 `aa245e0ca` тот же файл даёт ровно те же 3 failed
  (`checks/pytest-base-347-p3-target-fallback.txt`: 57 passed, 3 failed) —
  base-identical, не регрессия 1fa и не блокер A/B.

## 6. Счётчики

- Real LLM: **27** успешных вызовов в финальных A+B (A 17, B 10), ошибок 0;
  supplemental frozen-marker — 0 реальных вызовов (транспорт заморожен).
- Голосования: A 1 (3/0), B 2 (P2 3/0, P3 3/0); публичных result-событий:
  по 1 на голосование; дублей после restart нет.
- RestrictChatMember: A 1 (mute); B 2 (media_restrict + media_allow).
- Refund-вызовов: 0; ledger-записей: A 1×75, B 2×75 (по 1 на order).
- Production writes/deploy/restart: **0**. Real Telegram messages: **0**.
  Real Stars: **0**.
- Визуальные файлы: 14 PNG, 35/35 checks.

## 7. Ограничения и неподтверждённое

- Реальный Telegram-клиент, реальные Stars, live production-доставка и
  официальный рендер не проверялись (виртуальный транспорт и локальный
  Playwright-рендер с дисклеймером).
- Живой L1 на exact 1fa в обоих natural-запросах P3 выдал пустой
  `match_media` (whole-media default), а не непустой generic-маркер; ветка
  `match_media="media"` доказана контрактной пробой и оплаченным frozen-
  transport прогоном 38/38, но это **не** semantic PASS реальной модели для
  маркера.
- Natural-вход по склоняемому display-name в exploratory-попытках давал
  model-dependent `target_ambiguous`; финальный A использует уникальное
  indeclinable имя `Диего` без reply/@-упоминания. Это наблюдение
  зафиксировано, продукт не менялся.
- 3 падения соседнего `test_virtual_semantic_p3_target_fallback.py`
  base-identical на 2.58.347; вне A/B, но сохранены как observation.
- Admin web UI и Mini App в этот Telegram-путь не входили и отдельно не
  перепроверялись.

## 8. Состав evidence

```
evidence/moderation-final-acceptance-348/
  README.md, RESULT.md, identity.json, SHA256SUMS
  checks/
    summary.json, identity_probe.json, media_contract_probe.json
    media_p3_marker_frozen_report.json, visual_report.json
    production_readonly_snapshot.txt
    pytest-media-allow-filter.txt (33 passed)
    pytest-media-filter-focused.txt (83 passed)
    pytest-focused-media-moderation.txt (140 passed, 3 failed)
    pytest-base-347-p3-target-fallback.txt (57 passed, 3 failed base)
  raw/
    full_path_report.json, llm_calls_full_path.json, full_path_run.log
    media_p3_report.json, llm_calls_media_p3.json, media_p3_run.log
    runlogs/full_path/…, runlogs/media_p3/…, runlogs/marker_frozen/…
    attempts/full_path_attempt{1,2,3}/…, attempts/media_p3_attempt{1,2}/…
  screenshots/  (7 карточек × 360/1024 PNG + HTML, не официальный клиент)
  runner/       (test-only harness/runner/probe/render скрипты)
```

## 9. Русский итог

На точном продукте `1fa059a40` (2.58.348, product tree `6865f72d`) оба
обязательных сценария **PASS**: обычный non-owner покупатель проходит
натуральный заказ мута (реальный L1/Writer → preview 75 XTR → `sp:ic` →
виртуальные pre-checkout/successful_payment 75 → голосование 3/0 → реальный
мут 3600 с с запретом всех прав → order `delivered/stars_paid`, ledger
1×75, 0 refunds → одно уведомление и правдивые ответы → restart без дублей
и потерь → stale/foreign/no-target/ambiguous/left негативы); и оплаченный
P3 `media_allow` после реального P2 `media_restrict` (preview 75 XTR →
оплата 75 → 3/0 → media-права восстановлены, target `member`, order/ledger
чистые → restart → правдивый ответ → повторный запрос без ограничения
отклонён). Контракт fail-closed фильтров и frozen generic-маркер проверены
детерминированно. Product/tests/queue/production не менялись; деплой не
выполнялся. Ограничения: официальный Telegram/Stars и admin UI не
проверялись; живой L1 не выдал непустой generic-маркер; три соседних
pytest-падения base-identical на 2.58.347.
