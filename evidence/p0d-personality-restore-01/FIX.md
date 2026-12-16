# FIX — точное восстановление pre-P0D поведения

## Карта pre-P0D → P0D → корректировка

| Элемент | Pre-P0D (`960994a0` / base `4e3eee74f`) | P0D (`1e22471b`) | Корректировка (`18b39bb3b`) |
|---|---|---|---|
| Импорт пула | `CHAT_ERROR_PHRASES` | импорт удалён | `CHAT_ERROR_PHRASES` восстановлен |
| Выбор фразы в `except LLMError` (кроме `decision_llm_pending`) | `random.choice(CHAT_ERROR_PHRASES)` | `CHAT_LLM_DOWN_PHRASES` внутри `_deliver_error_fallback` | `random.choice(CHAT_ERROR_PHRASES)` внутри `_deliver_error_fallback` |
| Выбор фразы в `except Exception` | `random.choice(CHAT_ERROR_PHRASES)` | `CHAT_LLM_DOWN_PHRASES` | `random.choice(CHAT_ERROR_PHRASES)` |
| Условие отправки | нет `image_delivered_this_turn` → отправить | плюс `_text_delivered` guard | сохранены оба условия (технический фикс) |
| Отправка | best-effort `_reply(..., message.message_id)` | `_send_once`, захват `message_id`, событие/лог | сохранён `_deliver_error_fallback` с `_send_once`, id, событием и логом |
| Набор фраз | `services/smartmodule_phrases.py` `CHAT_ERROR_PHRASES` (3 фразы) | файл не менялся | файл не менялся; hash совпадает с 2.58.350 |
| `CHAT_LLM_DOWN_PHRASES` | использовался только CB OPEN веткой | подменён для error-веток | снова только исходная CB OPEN ветка (`_reply` при `STATE_OPEN`) |

### Дословный авторский набор

`services/smartmodule_phrases.py` не изменялся:

```python
CHAT_ERROR_PHRASES = (
    "мои мозги расплавились от твоего бреда",
    "внутренняя ошибка базы, иди нахуй",
    "я подавился токенами, попробуй позже",
)
```

`CHAT_ERROR_PHRASES` содержит 3 фразы, механизм выбора — обычный
`random.choice(CHAT_ERROR_PHRASES)`, без предфильтров, банов повторов,
ротации и cooldown.

## Сохранённые технические исправления P0D

- `services/smart_cache.py`: `claim_update_marker`/`_claim_once` — атомарный
  SQLite UPSERT с TTL и sweep; fail-open для недоступного кеша.
- `services/response_freshness.py`: `claim_update_once` — атомарный claim с
  совместимостью для старых тест-двойников.
- `services/direct_chat_service.py`: вызов `claim_update_once` вместо пары
  check+mark; `_text_delivered` предотвращает второй аварийный ответ после
  фактической доставки; `_deliver_error_fallback` фиксирует реальный
  `tg_message_id`, пишет `direct_fallback_delivery` с digest/длиной/kind/trace
  без raw-текста, не записывает fallback в `mca_bot_outputs` и не маскирует
  Writer/delivery успехом; reply адресован текущему `message.message_id`.

## Изменения тестов и активных критериев

- `tests/test_direct_chat.py`: ожидания error-веток и CB-прогонов снова
  проверяют `CHAT_ERROR_PHRASES` (CB OPEN по-прежнему `CHAT_LLM_DOWN_PHRASES`);
  добавлены тесты:
  - `test_error_fallback_preserves_author_pool_and_random_choice` — сверяет
    переданный в `random.choice` кортеж с `CHAT_ERROR_PHRASES`, точный текст
    «мои мозги расплавились от твоего бреда», reply target;
  - `test_identical_error_phrase_is_not_suppressed` — две независимые ошибки с
    одинаково выбранной фразой доставляют оба сообщения (запрета повторов нет).
- `tests/test_rlr_no_second_author.py`: возвращена проверка `CHAT_ERROR_PHRASES`.
- `tests/test_p0d_reply_duplication_quality.py`: E2E-сценарий населённого
  виртуального Telegram-чата проверяет fallback в `CHAT_ERROR_PHRASES`, а не в
  `CHAT_LLM_DOWN_PHRASES`; docstring отражает, что совпадение двух независимых
  случайных реплик — не дефект; все технические регрессии P0D сохранены.
- `CHANGELOG.md`: строка 2.58.352 исправлена с «нейтральный fallback» на
  авторские аварийные реплики/дедупликацию; добавлена запись о корректировке
  P0D. Исторические evidence-пакеты P0D не переписаны — они относятся к
  старому кандидату `1e22471b` и перекрываются этим пакетом.
