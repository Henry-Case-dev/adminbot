# P0D-PERSONALITY-RESTORE-01 — восстановление авторских аварийных реплик и Law 14

Корректировка P0-D по распоряжению владельца 2026-12-16
(`master@3e7041f33`, `plans/owner_inputs/2026-12-16-p0d-personality-error-phrases-correction.md`).

| | |
|---|---|
| Base (до корректировки) | `07235661b729fe23d00f59b62b5f6c1907ed57d8` |
| Product/fix commit | **`18b39bb3bc867a93bc54ddee2a8629c8d4535547`** |
| AGENTS/Law 14 commit | **`2ba2cfbbd5f37cdfde35d9fdd6da391b02812b64`** (тот же текст, что `master@953c0689b`) |
| Branch | `fix/2.58.352-p0d-personality-restore` |
| Версия / схема | `2.58.352` / global `user_version 65` / shop schema `56` |
| Prompt identity | `FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`, audit `401/96/94/2/0` (не изменены) |
| Deploy / workflow | production не затрагивался, workflow-задача не отмечалась |

## Что сделано

1. В Direct Chat восстановлен прежний выбор аварийной реплики
   `random.choice(CHAT_ERROR_PHRASES)` в обеих error-ветках (`LLMError` и
   `Exception`). Авторский набор из `services/smartmodule_phrases.py` не
   менялся; фраза «мои мозги расплавились от твоего бреда» снова входит в
   рабочий fallback. Самовольная замена на нейтральный
   `CHAT_LLM_DOWN_PHRASES` удалена. Запретов на повторение фраз, фильтров,
   ротации и новых ограничений нет.
2. Все полезные технические исправления P0D сохранены: атомарный claim
   обновления (`claim_update_once` / `claim_update_marker`), фиксация
   реального `tg_message_id` и событие `direct_fallback_delivery`, привязка
   reply к текущему сообщению автора, подавление повторной отправки после
   успешной доставки (`_text_delivered`), корректная диагностика ошибок.
3. Тесты и активные критерии приемки исправлены: ожидания Direct Chat снова
   проверяют `CHAT_ERROR_PHRASES`, добавлены регрессии на дословный набор,
   `random.choice` и отсутствие запрета одинаковых независимых реплик.
   Актуальный `CHANGELOG.md` больше не заявляет нейтральный fallback как
   поведение кандидата 2.58.352.
4. В `AGENTS.md` ветки применён точный канонический текст владельца
   (Law 14 «Personality Sovereignty & Expressive Freedom» и согласованные
   правки Law 06/11/§3/§5/Enforcement) из `master@953c0689b`; собственных
   новых разделов/гейтов не добавлялось.
5. Проведён аудит остальных изменений P0D и объединённого кандидата 2.58.352
   относительно 2.58.350/owner inputs: других подтверждённых самовольных
   изменений личности/нейтрализации не найдено. Подробно — `AUDIT.md`.

## Состав evidence

- `FIX.md` — точное сопоставление pre-P0D → P0D → корректировка, сохранённые
  технические инварианты и изменения тестов/документации.
- `AUDIT.md` — проверенные области P0D/2.58.352 и выводы по Law 14.
- `TESTS.md` — команды, результаты, границы проверки.
- `identity.json` — SHA/хеши/контракты кандидата.
- `checks/` — сырые логи pytest, compileall, import/schema/factory smoke,
  diff-check.
- `patches/02-agents-law14.patch` — точный diff AGENTS.md (идентичен
  `master@953c0689b`; при применении к текущему master изменений уже нет).
- `SHA256SUMS` — контрольные суммы evidence.

## Быстрый итог проверок

- Focused P0D/Direct Chat/prompt/static: **417 passed, 0 failed**.
- Schema candidate checks: **2 passed**.
- `compileall`: exit 0; `git diff --check`: exit 0.
- Import/version/schema/factory smoke: `2.58.352`, migration max `65`,
  shop schema `56`, factory `1ade908a92cc`, `seal_integrity {}`,
  prompt audit `401/96/94/2/0`.
- Реальный Telegram/voice/LLM live не проверялись; изменение текста
  Telegram-сообщения проверено на населённом виртуальном чате и unit/contract
  тестами. JS/веб-макет не менялся.
