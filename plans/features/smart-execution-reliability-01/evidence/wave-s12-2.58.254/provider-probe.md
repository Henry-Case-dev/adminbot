# Provider probe и состояние провайдера на 2.58.254

> **Статус (2026-11-27): исторический артефакт, вывод НЕ является состоянием
> прода.** `401 invalid_api_key` получен потому, что probe-процесс не поднимал
> `ConfigCache`, и клиент взял ключ из `.env` (51 символ) вместо
> `bot_settings.keys.llm_api_key` (44 символа). Разбор —
> `provider-triage-2026-11-27.md`; исправленные прогоны с hot-config-ключом
> вернули HTTP 200 (`provider-followup-2026-11-27.md`). Ниже — исходная запись
> probe без изменений.


- **Роль:** DevOps, read-only/one bounded call. Секретов в артефакте нет.
- **Когда:** 2026-11-26T22:10:25Z (один вызов, в том же сеансе, что recon).
- **Как:** `cd /var/www/admin_bot && venv/bin/python` — production `services.llm_client.LLMClient`,
  подкласс с отключёнными sink'ами (`_record_global_usage`, `_record_analytics`,
  `_record_embedding_analytics`, `_record_sent_call`, `_record_sent_attempts` → `None`),
  `generate_with_metadata([{"role":"user","content":"Reply with the single word OK"}], chat_id=None, max_output_tokens=16)`.
  `chat_id=None` → глобальный ключ, без PG-резолва BYOK. Без записи usage/trace.
- **Кэп:** ровно один вызов; повторов не было.

## Фактический результат

```
LLM HTTP 401 | url=https://nano-gpt.com/api/v1/chat/completions | body_auth='{"error":{"message":"Invalid session","type":"invalid_api_key","code":"invalid_api_key","status":401}}'
LLM fallback attempt | primary_error=LLM auth failed (401) | provider=api.deepseek.com
LLM fallback failed | error=status=401 | provider=api.deepseek.com | model=deepseek-v4-flash | attempts=3
PROBE_JSON {"status": "error", "exc_type": "LLMAuthError", "http_status_in_msg": ["401"],
            "insufficient_balance_marker": false}
```

- `status`: **error**, класс `LLMAuthError`, HTTP **401**, тело —
  `invalid_api_key` / `Invalid session`.
- Fallback-канал (`api.deepseek.com`) вернул тот же **401**.
- Это **не** 402/insufficient_balance: ключ/сессия недействительны.

## 7-дневный журнал (для контекста блокера)

```
llm401=0 llm402=229 llm400=11 insufficient_balance=115 invalid_key=0 deadline_exceeded=2 knn_partial=1
```

- В журнале за 7 дней нет строк `LLM HTTP 401` (мой probe — свежий отказ, в
  журнал юнита не попадает: он не процесс бота), но есть **402 × 229** и
  `insufficient_balance` × 115 — то есть баланс провайдера также был проблемой
  в окне.
- `LLM HTTP 400` × 11 — класс `truncated_reasoning`, исторически известный.

## Что это гейтит

Запаркованы ровно генеративные под-проверки (см. `index.md` §1 `parked`):

1. `SXR-L1-01` — `control_loop_off_provider` (реальная модель).
2. `SXR-L4-01` — answer-use (реальный Writer-ответ).
3. `SFC-14-03` — сквозной smoke на двух новых формулировках + обычная проверка.
4. `SFC-12-07` — **только** real-run части A/B (контролируемые A–J выполнены).

Точный разблокирующий факт: один provider-вызов, возвращающий HTTP 200
(валидный ключ/баланс). Повторных probe-вызовов волна не делает.
