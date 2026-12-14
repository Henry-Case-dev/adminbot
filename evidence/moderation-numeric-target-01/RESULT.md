# MODERATION-NUMERIC-TARGET-01 — numeric target answer

## Итог

Дефект подтверждён и исправлен в рабочем дереве:
обычный bare numeric Telegram ID от того же покупателя в том же чате/теме,
пока durable moderation checkout ждёт участника, теперь продолжает этот же
checkout до preview/validation **до L1**, без reply и mention, ровно один раз.
Реальный продуктовый LLM в изолированном контейнере недоступен: natural
semantic check честно **UNVERIFIED**, синтетические проверки маршрутизации,
идентичности и состояния — PASS.

## Причина

В `evidence/moderation-owner-ban-347-r2/raw/full_report.json` (наблюдение
`plain_target_answer_ignored`) сообщение `7006` без reply прошло через Direct
L1, но checkout остался `collecting`. В активном коде было две причины:

1. `handlers/shop_panel.py::_pending_session_accepts_text` принимал pre-L1
   только reply на живую карточку, reply участнику или фото. Обычный bare
   numeric id оставался на L1-пути, поэтому продолжение зависело от выбора
   модели (`relation=continue`) и от её `description`.
2. `services/shop_moderation_intake.py::_describe_moderation` в ветке явного
   numeric ID проверял `raw_body = body` — текст описания/перефраза L1, а не
   сырые слова пользователя. Если L1 перефразировал `7006` (или описание было
   пустым/иным), серверный resolver не видел число и модель могла снова задать
   вопрос, что давало no-progress (`collecting`). Reply-путь работал, потому
   что там `body` был самим `7006`.

## Исправление

- `services/shop_moderation_intake.py`:
  - добавлен `numeric_user_id_token`: строгий формальный bare numeric id
    (ASCII-цифры, положительное значение, платформенная граница `<= 2**52`);
  - numeric-ветка `_describe_moderation` при ожидании цели использует
    `current_text` (сырой пользовательский текст, с fallback на body для
    reply/edit-вызовов), а не L1-перефраз.
- `handlers/shop_panel.py`:
  - `_pending_session_accepts_text` принимает bare numeric id только когда:
    moderation draft в стадии `awaiting_description`, есть durable
    `intake_session_id`, `_session_expects_target(session)` подтверждает
    ожидание участника, и текст — один формальный numeric id;
  - тот же предикат используют оба входа: Direct pre-L1 hook и
    `shop_panel_router` pending-input handler.
- Естественный текст, reply-путь, L1 semantic flow, source_unavailable /
  ambiguous, owner-free, pricing, vote, order и effect не менялись.

## RED / GREEN

Тесты: `tests/test_moderation_numeric_target_plain_2026_12_14.py` (8 тестов,
настоящие `Dispatcher`/`Update`/`Message`, реальные pending/panel/intake;
модель — детерминированная фикстура только как граница L1).

- База `817b4d8bf`: **4 failed, 4 passed**.
  Падают: обычный numeric ответ; post-L1 raw user words; валидация
  неизвестного id; panel-handler fallback.
- Кандидат `47c75fefd`: **8 passed**.
- Targeted moderation/panel/direct/pending набор (12 файлов, 267 тестов):
  - база: **6 failed, 261 passed**;
  - кандидат: **2 failed, 265 passed**;
  - 2 base-identical падения (воспроизводятся и на базе, и на кандидате,
    не связаны с изменением):
    `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`,
    `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`.
- Дополнительно `tests/test_shop_panel.py`: **53 passed**.

## Проверенные контроли

- Другой пользователь с числом не захватывает чужую сессию.
- Набор цифр (`5005 7006`) и явный новый запрос не захватываются.
- Число без сессии или в task-черновике не захватывается pre-L1.
- Неизвестный numeric id не даёт preview/order: проходит каноническую
  проверку directory.
- Reply на живую карточку по-прежнему идёт pre-L1 без L1-вызова.
- Panel-handler вход даёт тот же результат, если Direct не потребил сообщение.
- Повторная доставка update не создаёт второй переход/заказ.

## Gaps

- Реальный продуктовый LLM-вызов не выполнялся: в контейнере нет `.env` и
  `has_product_llm() == False` (api_key не задан). Live semantic-прогон —
  **UNVERIFIED**; см. `raw/llm_env_check.txt`.
- Два давних падения в `test_moderation_interaction_live_01/220`
  base-identical; не исправлялись (вне области задачи).

## Evidence

```
evidence/moderation-numeric-target-01/
  RESULT.md
  identity.json
  checks.json
  raw/base_new_tests.log.txt
  raw/candidate_new_tests.log.txt
  raw/base_targeted.log.txt
  raw/candidate_targeted.log.txt
  raw/candidate_shop_panel.log.txt
  raw/llm_env_check.txt
```
