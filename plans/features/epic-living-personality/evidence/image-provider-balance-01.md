# Image provider balance — IMG-PROVIDER-BALANCE-01 (production read-only diagnosis)

- **Дата:** 2026-12-05 (UTC).
- **Production identity:** commit `8fcc95279c769c00c178419557255c1d13d8dc97`,
  `version=2.58.307`, `systemctl is-active admin_bot` = `active`
  (тот же checkout, на котором снята приёмка
  `shop-acceptance-2.58.307.md`).
- **Режим:** только чтение. Настройки, ключи, флаги, чеки и балансы **не
  изменялись**. Ключи/секреты не выводились и не логировались; баланс-пробы —
  read-only (`POST /api/check-balance`, `GET /api/v1/credits`,
  `GET /api/v1/images/models`).
- **Цель:** установить, почему генерация изображений отдаёт HTTP 402
  `insufficient_balance`, есть ли настроенный оплаченный провайдер и
  сохраняется ли fail-closed возврат кредита.

## 1. Фактическая конфигурация image-провайдера

| Источник | Ключ | Значение |
|---|---|---|
| PG `bot_settings` | `models.image_base_url` | `https://nano-gpt.com/api/v1` |
| PG `bot_settings` | `models.image_model` | `qwen-image-3-pro` |
| PG `bot_settings` | `models.image_get_mode` | `false` (POST-режим) |
| PG `bot_settings` | `keys.image_api_key` | SET (secret; значение не выводилось) |
| PG `bot_settings` | `flags.image_generation_module_enabled` | `true` |
| PG `bot_settings` | `models.image_style_base_url` / `_model` | пусто |
| `.env` | `IMAGE_*` (`IMAGE_BASE_URL`/`IMAGE_MODEL`/`IMAGE_GET_MODE`) | **не заданы** |
| `.env` | `IMAGE_FALLBACK_BASE_URL` / `IMAGE_FALLBACK_MODEL` | **не заданы** |

- Per-chat override нет: в `chat_keys` нет строк `%image%`; image-ключ —
  глобальный (`services/chat_keys.py::GLOBAL_SECRET_KEYS`), image base/model
  резолвятся из глобальных `bot_settings` (`services/image_generation.py:80-84`).
- **Цепочка провайдеров — ровно одна.** Штатный image-fallback (`§31`,
  `IMAGE_FALLBACK_BASE_URL`/`IMAGE_FALLBACK_MODEL`) реализован только через
  ENV (`config/settings.py:837-839`, `services/media_execution.py:814-874`) и
  **не сконфигурирован**. Второго настроенного image-провайдера/ключа нет.

## 2. Кто выбирается фактически и балансы (read-only)

- **Фактический провайдер:** `nano-gpt.com`, `qwen-image-3-pro`, POST
  `/images/generations`.
- `POST https://nano-gpt.com/api/check-balance` (ключ `keys.image_api_key`):
  `usd_balance = 0.00012367`, `usd_spendable_balance = 0.00012367`.
- Тот же аккаунт у LLM-ключа: `POST /api/check-balance` для
  `keys.llm_api_key` вернул **тот же** `usd_balance = 0.00012367` и тот же
  `nanoDepositAddress` → image- и LLM-ключи относятся к **одному** аккаунту
  nano-gpt.
- Требуется для одного изображения: `requiredBalance = 0.04 USD`
  (`shop-acceptance-2.58.307.md` §4), т.е. доступно ≈ 0,3 % нужного →
  HTTP 402 `insufficient_balance`.
- Журнал 04.12 (2.58.307) подтверждает ту же причину и для текстового LLM:
  повторные `LLM HTTP 402 | url=nano-gpt.com/api/v1/chat/completions |
  Insufficient USD balance`; текст продолжает работать **через отдельный
  LLM-fallback** `models.llm_fallback_base_url = https://apinet.cloud/v1`
  (`keys.llm_fallback_api_key` SET). У генерации изображений такого fallback
  нет.

### Доступный оплаченный провайдер вне image-слота

- `keys.openrouter_api_key` — SET (конфигурирован для текста/vision/фоллбэка).
- `GET https://openrouter.ai/api/v1/credits` → `total_credits = 31.27`,
  `total_usage = 20.06` → остаток ≈ **11.21 USD**.
- `GET https://openrouter.ai/api/v1/images/models` → `HTTP 200`, **67**
  image-моделей.
- `POST https://openrouter.ai/api/v1/images/generations` с невалидной моделью
  → `HTTP 404 {"error":"No model found ..."}` (маршрут существует, идёт
  валидация модели; списания не было).

## 3. Корневая причина

Внешний баланс единственного настроенного image-провайдера (`nano-gpt.com`)
исчерпан: `0.00012 USD` против `0.04 USD` на изображение. Маршрутизация,
резервирование и вызов доходят до провайдера корректно (это уже подтверждено
`shop-acceptance-2.58.307.md` §4); 402 — внешний, не кодовый отказ.

## 4. Как выглядит отказ пользователю (классификация неточна)

- `_reason_from_status(402)` → `payment_required`
  (`services/image_generation.py:806-816`).
- `services/capability_registry.py:830` маппит `payment_required` →
  `not_configured`; шаблон `message.image_failure.not_configured`
  (`services/chat_prompts.py:1057-1059`):
  «Картинку бы изобразил, но генератор не подключён - доступа к провайдеру
  нет…».
- Диагностика MCA: `image_generate outcome=failed reason_code=provider_unavailable`
  (`services/image_generation.py:2030-2035`).
- **Неточность подтверждена:** провайдер подключён и отвечает, пуст его счёт;
  сообщение «генератор не подключён / доступа к провайдеру нет» вводит в
  заблуждение. Это дефект классификации сообщений; **в этой задаче не
  исправлялся** (правка продуктового кода — отдельная задача).

## 5. Fail-closed и отсутствие скрытого списания (подтверждено)

Read-only состояние SQLite на production:

- `image_credit_reservations`: единственная строка — `idem_key =
  -1005778012842:325:direct`, `source=paid`, `status=released`,
  `error_code=payment_required`; `committed = 0`.
- `image_credit_lots`: оба лота (`c85afd70…`, `0db79590…`) — `quantity=3`,
  `consumed=0`, `reserved=0`, `revoked=0`.
- `shop_ledger` = 0 строк; `image_free_usage` = 0 строк.

Итог: при 402 резерв освобождён, кредит не списан, лот не израсходован,
звёзды/ledger не тронуты. **Fail-closed сохранён, скрытого списания нет.**

## 6. Решение по восстановлению

В этой задаче **production-настройки не менялись**. Причина: оплаченного
**image**-провайдера в штатном слоте нет — единственный настроенный image-
провайдер (`nano-gpt.com`) пуст, image-fallback не сконфигурирован. OpenRouter
оплачен (~11.21 USD), и его image-маршрут технически существует, но это не
«уже настроенный image-провайдер», а провайдер текста/vision:

1. переключение image-слота на OpenRouter перенаправило бы оплату генерации
   (включая обложки и style-edit, использующие тот же `keys.image_api_key`/
   `models.image_base_url`) на другой аккаунт — это материальное
   биллинг/провайдер-решение владельца;
2. маршрут OpenRouter-image в коде помечен как `route_unverified`
   (`services/media_execution.py:478-483`) — §16 запрещает выдавать
   непроверенный маршрут за готовый без отдельной верификации.

Поэтому выбран безопасный путь из постановки (п.3): точное действие владельца,
без пополнения/карт со стороны агента.

## 7. Точное действие владельца

1. Открыть панель **nano-gpt.com** → раздел баланса/пополнения счёта
   (Balance / Add funds; способ оплаты — тот, который использует владелец).
2. Пополнить счёт минимум на **0.04 USD на одно изображение**; рекомендуется
   небольшой буфер, например **5 USD** (≈125 изображений `qwen-image-3-pro`).
   Точный объём — на усмотрение владельца.
3. Рестарт не требуется: баланс читается провайдером на каждый вызов.
4. Проверка после пополнения (выполняют агенты, не владелец): реальная
   генерация в «Тестовой» (`TEST_CHAT_ID = -1005778012842`) через штатный путь
   и E2E-gateway → должно прийти реальное изображение, резерв перейти в
   `committed`, `image_credit_lots.consumed` вырасти; `shop_ledger` меняется
   только при оплате Stars (в текущем сценарии — нет).

## 8. Альтернатива (только с явной авторизацией, не применена)

Если владелец предпочтёт не пополнять nano-gpt, а задействовать уже
имеющиеся кредиты OpenRouter (~11.21 USD):

- штатной настройкой (UI «Провайдеры»/API, без правки кода) задать
  `models.image_base_url = https://openrouter.ai/api/v1`,
  `models.image_model = <image-модель из GET /api/v1/images/models>`,
  `keys.image_api_key = <существующий keys.openrouter_api_key>`;
- затем обязательная контролируемая проверка: одна реальная генерация,
  обложка и style-edit; при любом расхождении — откат прежних значений
  (`nano-gpt.com` / `qwen-image-3-pro` / прежний image-ключ).

Это меняет платёжный аккаунт для всех image-потоков и использует маршрут,
помеченный в коде `route_unverified`, поэтому требует отдельного решения
владельца/координатора, а не молчаливого переключения.

## 9. Raw evidence (без секретов)

```
# identity
git rev-parse HEAD = 8fcc95279c769c00c178419557255c1d13d8dc97
systemctl is-active admin_bot = active

# effective image config (bot_settings, value-секреты скрыты)
models.image_base_url = "https://nano-gpt.com/api/v1"
models.image_model    = "qwen-image-3-pro"
models.image_get_mode = false
keys.image_api_key    = SET
flags.image_generation_module_enabled = true
IMAGE_FALLBACK_BASE_URL/MODEL (env) = unset

# balances (read-only)
POST nano-gpt.com/api/check-balance [image key] -> usd_balance=0.00012367
POST nano-gpt.com/api/check-balance [llm key]   -> usd_balance=0.00012367 (same nanoDepositAddress)
GET  openrouter.ai/api/v1/credits               -> total_credits=31.27 total_usage=20.06
GET  openrouter.ai/api/v1/images/models         -> HTTP 200, 67 models
POST openrouter.ai/api/v1/images/generations    -> HTTP 404 No model found (invalid-model probe; route exists)

# journal (2026-12-04, 2.58.307)
LLM HTTP 402 | url=nano-gpt.com/api/v1/chat/completions | Insufficient USD balance ...
IMAGE_GENERATION_FAILED reason_class=http_402; image_generate reason_code=provider_unavailable

# SQLite (read-only)
image_credit_reservations: 1 row = released / payment_required; committed=0
image_credit_lots: consumed=0, reserved=0 (both lots)
shop_ledger: 0 rows; image_free_usage: 0 rows
```

## 10. Cleanup

Серверных временных артефактов не создавалось (только read-only пробы,
временный `/tmp/ormods.json` удалён в том же сеансе). Локальные служебные
скрипты проб удалены. Продуктовый код и настройки не изменялись.
