# P0D-REPLY-DUPLICATION-QUALITY-01 — независимое visual/test evidence

Не-авторская проверка кандидата `1e22471bcded10ef789fd0f56f1729c352c66732`
(evidence HEAD `408da6c1a439b100b97cd347361ec304671195ad`, ветка
`evidence/p0d-reply-duplication-quality-visual`). Продуктовый код, тесты,
workflow и production не изменялись; workflow-задача не отмечалась.

Scope: Telegram direct-chat — аварийное сообщение при недоступности модели в
обычном диалоге (нейтральный in-character fallback, reply, один ответ,
восстановление). Вся визуализация — существующий локальный симулятор
населённого Telegram-чата, **не реальный Telegram**. Внешняя граница модели и
Telegram-сеть симулированы; обработчики, сервисы, Dispatcher, SmartCache и
виртуальный транспорт реальные.

## Быстрые результаты

- Тесты: P0D dedicated **4 passed**; scoped related **313 passed**; related
  clean subset **178 passed**. Единственные падения — 5 предсуществующих
  base-identical тестов в нетронутом `test_direct_fallback_recompose_asap32.py`
  (см. `checks/test_runs_summary.txt`).
- Сценарий 1 (`p0d-outage-two-participants-recovery`): **PASS, 34/34**.
  Два участника во время сбоя получили по одной нейтральной фразе из
  `CHAT_LLM_DOWN_PHRASES` (не агрессивный `CHAT_ERROR_PHRASES`), reply на своё
  текущее сообщение, без клавиатуры; активное голосование не изменилось;
  повторный update не дал дубля; события `direct_fallback_delivery` содержат
  `tg_message_id`, `phrase_digest`, `phrase_chars`, `fallback_kind` и
  `trace_id`, но не сырой текст; восстановление дало обычный ответ Writer.
- Сценарий 2 (`p0d-post-send-and-concurrent-dedup`): **PASS, 10/10**.
  Одновременный дубль update дал один ответ и один Writer-вызов; сбой после
  фактической отправки (unexpected и LLMError) не добавил второе аварийное
  сообщение.
- Рендер: Playwright (1280×900, 390×844, 320×640) и независимый Browser Use
  (1440×813, 390×844): overflow нет, бейдж «СИМУЛЯЦИЯ · не реальный Telegram»
  и баннер виртуального чата присутствуют, проверки все `ok`.

Полный разбор, замечания и границы: `findings/result.md`.

## Состав evidence

- `identity.json` — привязка к worktree/branch/base/candidate/tree, хеши
  продуктовых файлов, статус на момент фиксации.
- `findings/result.md` — findings, остаточные наблюдения, границы доказательства.
- `scripts/run_visual_scenarios.py` — воспроизводимый запуск обоих сценариев
  на виртуальном стенде (пишет только в эту evidence-папку и `/tmp/opencode`).
- `scripts/render_viewer.py` — сборка HTML существующим
  `tools.virtual_sim_viewer.render`.
- `scripts/shoot_playwright.py` — Playwright-скриншоты и метрики layout.
- `checks/` — сырые логи pytest, сводки проверок сценариев, ключевой лог
  продукта, сводка рендера, secret-scan.
- `json/` — результаты сценариев, события fallback, copy-audit, метрики
  Playwright и Browser Use, `run_manifest.json`.
- `raw/virtual-telegram-sim/` — два сохранённых прогона виртуального чата
  (`run.json`, `events.jsonl`, `summary.json`, `final_state.json`,
  `timeline.md`); сохранены, потому что на них ссылаются HTML и evidence.
- `render/` — статические страницы существующего viewer с явной маркировкой
  симуляции.
- `png/` — скриншоты Playwright и Browser Use (desktop/mobile/narrow).
- `SHA256SUMS` — контрольные суммы содержимого evidence.

## Воспроизведение

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/P0D-REPLY-DUPLICATION-QUALITY-VISUAL
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 \
  /scratch/oc-abvenv312/bin/python -m pytest -q -p no:cacheprovider -p no:randomly \
  tests/test_p0d_reply_duplication_quality.py
ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 \
  /scratch/oc-abvenv312/bin/python evidence/p0d-reply-duplication-quality-visual/scripts/run_visual_scenarios.py
/scratch/oc-abvenv312/bin/python evidence/p0d-reply-duplication-quality-visual/scripts/render_viewer.py
/scratch/oc-abvenv312/bin/python evidence/p0d-reply-duplication-quality-visual/scripts/shoot_playwright.py
```

Скрипт сценариев создаёт новые run-каталоги под `raw/virtual-telegram-sim/`;
для повторного прогона без накопления дублей достаточно запускать его на чистой
копии evidence-каталога. Секреты и приватная история не публикуются: в evidence
только синтетические участники/сообщения и локальные виртуальные ID; проверка
`checks/secret_scan.txt` — 0 совпадений.
