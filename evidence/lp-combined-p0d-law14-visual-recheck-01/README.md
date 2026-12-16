# LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01 — Law 14 authorial error fallback

Не-авторская визуальная проверка (evidence-only) точного объединённого
кандидата **`905eb294deb0429d3cd2e006e5295bd330484021`**
(tree `5b58214a23afcc859b9aff5f50c1f8960d8a4674`, merge
`aea7d367e0d56bfeabdf6a1c1b7c0bb2045020dd` в `release/2.58.352-lp`,
версия `2.58.352`, schema global migration max `65` / shop `56`,
factory set `1ade908a92cc`, `seal_integrity {}`, audit `401/96/94/2/0`).
Включает P0D restore `18b39bb3`, T01 `38c24c2a`, F01 `d04d56a4` и Law 14
`AGENTS.md`. Работа выполнена в
`/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01`
на ветке `evidence/lp-combined-p0d-law14-visual-recheck` (база = кандидат
`905eb294d`). Продуктовый код, тесты, версия, workflow, production и
`AGENTS.md` не изменялись; добавлен только пакет
`evidence/lp-combined-p0d-law14-visual-recheck-01/**`. Продуктовый diff vs
`905eb294d` вне пакета пуст. Финального одобрения и отметки workflow нет.

Основание: owner directive
`plans/owner_inputs/2026-12-16-p0d-personality-error-phrases-correction.md`
(в master-docs `MASTER-DOCS-INTEGRATION-20261214`) и канонический Law 14
`AGENTS.md`. Предыдущие материалы:
`evidence/p0d-personality-restore-01/REVIEW.md`,
`evidence/p0d-reply-duplication-quality-visual/`,
`/workspace/adminbot/.evidence-visual-telegram/evidence/lp-combined-telegram-visual-accept-01/`.
Рендер/скрипты переиспользованы из существующего стенда с адаптацией под
новый кандидат и критерий Law 14.

## Стенд и сценарий

Скрипт `scripts/law14_error_phrases_simulator.py` запускает реальные
`aiogram.Dispatcher` / `DirectChatService` / `ChatModel` boundary на
существующем населённом виртуальном Telegram-чате
(`tests/support/virtual_semantic.py`, `virtual_telegram_sim.py`,
`virtual_telegram_log.py`), реальные handlers/services/SQLite/SmartCache и
виртуальный транспорт. Симулируются только внешние границы: Telegram-сеть и
LLM-провайдер; ошибка генерации (LLM auth 403-подобный `LLMAuthError`)
возникает на внешней границе модели. Рендер — существующий локальный
read-only `tools/virtual_sim_viewer/render.py`; страницы явно маркированы
«СИМУЛЯЦИЯ · не реальный Telegram». Это не официальный клиент Telegram и не
production.

Три сценария:

1. `lp-combined-p0d-law14-outage-authorial-fallback` (41 проверка):
   активное голосование; два разных участника в сбое генерации получают
   авторскую аварийную реплику из `CHAT_ERROR_PHRASES` (не нейтральный
   `CHAT_LLM_DOWN_PHRASES`), reply на своё текущее сообщение/автора, без
   клавиатуры; повторная доставка update идемпотентна; голосование не
   меняется; Writer/delivery не помечены успехом; fallback-события
   `direct_fallback_delivery` несут реальные `tg_message_id`, digest/длину,
   `fallback_kind`, `trace_id` и не содержат raw-текст; после восстановления
   — обычный Writer-ответ.
2. `lp-combined-p0d-law14-equal-random-choice` (16 проверок): граница
   случайности `random.choice` контролируется так, чтобы два независимых
   хода выбрали одну и ту же дословную фразу
   «мои мозги расплавились от твоего бреда»; обе реплики доставлены
   (нет запрета повторов, фильтров, ротации или cooldown), reply привязан к
   своим сообщениям/авторам.
3. `lp-combined-p0d-law14-delivery-dedup` (10 проверок): технические фиксы
   P0D — одновременный дубль update даёт один ответ/один Writer-вызов и
   `DIRECT_UPDATE_DEDUP_HIT`; сбой после фактической отправки (unexpected и
   LLMError) не добавляет вторую аварийную реплику и не эмитит fallback.

## Результаты

См. `RESULTS.md`: **241 проверка, 241 PASS, 0 FAIL, 12 PNG**.
- Три сценария симулятора: 67/67 PASS.
- Playwright Chromium viewer (1280×900 + 360×1024): 84/84 PASS,
  `page_errors=0`, `console_errors=0`, 6 PNG.
- Независимый MCP Browser Use `browser_exec` (свой Chromium, 1440×900 +
  390×844): 90/90 PASS, `page_errors=0`, `console_errors=0`, 6 PNG.
- Source/identity/Law 14 audit: `CHAT_ERROR_PHRASES` дословно восстановлен и
  используется через `random.choice` в обеих error-ветках; нейтральный пул
  остаётся только в исходной CB OPEN ветке; запретов на повтор/фильтров/
  ротации нет; активные тесты и критерии не требуют нейтрального ответа;
  personality-файлы идентичны pre-P0D `960994a0`.
- P0D dedicated pytest: 4 passed; schema: 2 passed; `test_direct_chat.py`
  отдельно: 164 passed; timing-sensitive `TestChatLock` isolated: 1 passed.
  Общий 15-файловый focused прогон: 416 passed, 1 failed по
  `TestChatLock::test_lock_wait_timeout_sends_busy_phrase` при порядке после
  P0D-файла (тот же файл/хеш, что одобрен в `18b39bb3`; отдельно проходит) —
  см. `RESULTS.md`/`FINDINGS.md`, не Law 14 дефект.

## Law 14 аудит

Подробно — `LAW14_AUDIT.md` и `FINDINGS.md`. Активных противоречий Law 14 не
найдено; материальных продуктовых дефектов нет, `NEEDS_FIXES` не требуется.
Исторические evidence-пакеты старого кандидата `1e22471b` и исторические
строки CHANGELOG 2.58.351/комментария `APP_VERSION` всё ещё упоминают
нейтральный fallback, но не являются активным критерием/поведением и
перекрыты новым пакетом, `18b39bb3` и `905eb294`. Старые evidence-пакеты не
переписывались (сохранение истории); correction note — в этом пакете.

## Состав evidence

- `README.md`, `RESULTS.md`, `FINDINGS.md`, `LAW14_AUDIT.md`,
  `identity.json`, `SHA256SUMS`.
- `scripts/`: `law14_error_phrases_simulator.py`, `render_viewer.py`,
  `playwright_viewer_checks.py`, `browseruse_viewer_checks.py`,
  `identity_smoke.py`, `law14_audit.py` (evidence-скрипты, не продукт).
- `checks/`: сырые логи сценариев, рендера, Playwright/Browser Use, pytest,
  identity/source contract/Law 14 audit, git diff check.
- `json/`: сценарии (main/equal/technical/manifest), audit/identity,
  `rendered_runs.json`, viewer checks.
- `raw/telegram-sim-runs/`: три сохранённых прогона виртуального чата
  (`run.json`, `events.jsonl`, `summary.json`, `final_state.json`,
  `timeline.md`).
- `raw/render/`: три отрендеренных HTML страницы существующего viewer.
- `png/`: 12 скриншотов (3 сценария × desktop/mobile × 2 независимых
  драйвера).

## Воспроизведение

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01
export ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1
/scratch/oc-abvenv312/bin/python \
  evidence/lp-combined-p0d-law14-visual-recheck-01/scripts/law14_error_phrases_simulator.py
/scratch/oc-abvenv312/bin/python \
  evidence/lp-combined-p0d-law14-visual-recheck-01/scripts/render_viewer.py
/scratch/oc-abvenv312/bin/python \
  evidence/lp-combined-p0d-law14-visual-recheck-01/scripts/playwright_viewer_checks.py
# Browser Use: выполнить scripts/browseruse_viewer_checks.py внутри
# tools.browseruse.browser_exec (независимый Chromium)
/scratch/oc-abvenv312/bin/python \
  evidence/lp-combined-p0d-law14-visual-recheck-01/scripts/identity_smoke.py
/scratch/oc-abvenv312/bin/python \
  evidence/lp-combined-p0d-law14-visual-recheck-01/scripts/law14_audit.py
```

Скрипт сценариев пишет временные БД только в
`/tmp/opencode/lp-combined-p0d-law14-visual-recheck-01` и удаляет их по
завершении (`TemporaryDirectory`); в evidence сохранены только синтетические
участники/сообщения и локальные виртуальные ID. Секреты/приватные данные не
используются.
