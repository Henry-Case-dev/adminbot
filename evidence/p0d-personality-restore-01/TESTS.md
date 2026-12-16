# TESTS — P0D-PERSONALITY-RESTORE-01

Кандидат: `18b39bb3bc867a93bc54ddee2a8629c8d4535547` (ветка
`fix/2.58.352-p0d-personality-restore`). Python 3.12.16,
`/scratch/oc-abvenv312/bin/python`. Все команды из корня worktree с
`ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1`.

| Проверка | Команда/объём | Результат | Лог |
|---|---|---|---|
| Focused P0D / Direct Chat / prompt / static | `pytest -q -p no:cacheprovider -p no:randomly tests/test_p0d_reply_duplication_quality.py tests/test_direct_chat.py tests/test_rlr_no_second_author.py tests/test_smart_cache.py tests/test_evol031_smart_cache_retirement.py tests/test_p0_meme_image_only.py tests/test_rlr_observability.py tests/test_direct_chat_prompts.py tests/test_p0_trigger_force_l1.py tests/test_p0t_reply_target.py tests/test_virtual_semantic_stand.py tests/test_smartmodule_phrases.py tests/test_evol018_prompt_audit.py tests/test_expression_isolation_followup.py tests/test_p0_prompts_core.py` | **417 passed, 0 failed** (1 warning) | `checks/pytest_focused.txt` |
| Schema candidate invariants | `pytest -q tests/test_lp_combined_integration_01.py` | **2 passed** | `checks/pytest_schema.txt` |
| Compileall | `python -m compileall -q services handlers config web tools scripts tests` | **exit 0** | `checks/compileall.txt` |
| Import/version/schema/factory/prompt audit smoke | импорт `config.settings`, `services.database`, `services.shop_store`, `services.prompt_registry`, `smartmodule_phrases`; `assert_version_contract()`; audit | **2.58.352 / migration_max 65 / shop_schema 56 / factory_set 1ade908a92cc / seal_integrity {} / audit 401/96/94/2/0 / IMPORT_OK** | `checks/identity_smoke.txt` |
| Diff hygiene | `git diff --check` | **exit 0** | `checks/diff_check.txt` |

## Что именно доказывают тесты

- `test_error_fallback_preserves_author_pool_and_random_choice`: error-ветка
  передаёт в `random.choice` именно `CHAT_ERROR_PHRASES`, отправляет точную
  фразу «мои мозги расплавились от твоего бреда» и сохраняет reply target.
- `test_identical_error_phrase_is_not_suppressed`: две независимые ошибки с
  выбранной той же фразой дают два сообщения — запрет повторов/ротация не
  добавлены.
- `test_llm_error_uses_error_pool`, `test_unexpected_error_uses_error_pool`,
  CB/error/tools-тесты: error-ветки используют `CHAT_ERROR_PHRASES`, а
  CB-OPEN — `CHAT_LLM_DOWN_PHRASES` (как до P0D).
- `tests/test_p0d_reply_duplication_quality.py`: населённый виртуальный
  Telegram-чат (реальные Dispatcher/DirectChatService/SmartCache/транспорт,
  симулированы только внешняя модель и Telegram-сеть) проверяет: fallback из
  `CHAT_ERROR_PHRASES` (и не из нейтрального пула), reply текущему автору,
  duplicate update идемпотентен, событие `direct_fallback_delivery` содержит
  реальный `tg_message_id`, активное голосование не меняется, recovery даёт
  обычный Writer-ответ, concurrent update даёт один ответ/один Writer-вызов,
  429 retry доставляет один раз, post-send сбой не добавляет второй ответ.
- `tests/test_evol018_prompt_audit.py`, `test_expression_isolation_followup.py`,
  `test_p0_prompts_core.py`: промпты не изменены, fingerprint
  `1ade908a92cc`, seal integrity пуст.
- `tests/test_lp_combined_integration_01.py`: версия/схема 65/56 не сдвинуты.

## Base-identical

Падений нет; base-identical сверка не потребовалась (0 failed). Содержательные
проверки P0D не ослаблялись, добавлены новые регрессии.

## Границы

- Реальный Telegram, реальные LLM/провайдеры и живой production не
  проверялись; production/deploy/workflow не изменялись.
- Веб/JS-макет и вёрстка не менялись, поэтому JS/Playwright-проверки к этому
  изменению неприменимы; Telegram-сообщение проверено на существующем
  населённом виртуальном стенде. Исторические P0D visual-evidence относятся к
  старому кандидату `1e22471b` и не перезаписывались.
- Независимое ревью кандидата — за пределами работы Builder.
