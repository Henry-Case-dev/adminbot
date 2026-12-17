# P0D-REPLY-DUPLICATION-QUALITY-01 — независимая visual и тестовая проверка

Независимая не-авторская проверка (визуал + тесты). Это evidence-исполнитель,
не финальное одобрение; workflow-задача не изменялась.

## Привязка

| | |
|---|---|
| Worktree | `/scratch/worktrees/b09e23f3a1543f6e/P0D-REPLY-DUPLICATION-QUALITY-VISUAL` |
| Branch | `evidence/p0d-reply-duplication-quality-visual` @ `408da6c1a439b100b97cd347361ec304671195ad` |
| Base | `4e3eee74f12f699126854d752602b107262f3a1d` (tree `a0a26268…`) |
| Code candidate | `1e22471bcded10ef789fd0f56f1729c352c66732` (tree `4f174313…`) |
| Product/test/workflow diff vs candidate | нет (`candidate_vs_head_changed_paths` только 3 файла `evidence/p0d-reply-duplication-quality-01/*`) |
| Production / live Telegram / workflow DB | не использовались и не изменялись |

Детали хешей и статусов: `identity.json`.

## Тесты на точном checkout

| Набор | Команда | Результат |
|---|---|---|
| P0D dedicated | `pytest -q -p no:cacheprovider -p no:randomly tests/test_p0d_reply_duplication_quality.py` | **4 passed**, 1 warning, 8.90s |
| Scoped related (direct chat, smart cache, RLR, outage, virtual stand) | 11 файлов из `evidence/p0d-reply-duplication-quality-01/commands.txt` | **313 passed**, 1 warning, 46.54s |
| Additional related clean subset | `test_direct_chat_concurrency`, `test_smartmodule_phrases`, `test_rlr_proof_restart`, `test_ur_11_writer_fallback`, `test_direct_chat_semantic_p0`, `test_direct_chat_semantic_stand` | **178 passed**, 1 warning, 9.61s |
| Additional related с `test_direct_fallback_recompose_asap32.py` | тот же набор + файл | **5 failed, 181 passed**, 11.95s |

5 падений относятся только к `tests/test_direct_fallback_recompose_asap32.py`:
тестовые заглушки `fb_retries(payload)` не принимают новый keyword `sent=`,
который передаёт `services/llm_client.py`. Оба файла побайтно совпадают с base
(`sha256` и пустой diff base↔candidate зафиксированы в
`checks/test_runs_summary.txt`), то есть это не регрессия кандидата. Тестовые
файлы не правились.

Полные логи: `checks/pytest_*.txt`, сводка: `checks/test_runs_summary.txt`.

## Сквозные сценарии в населённом виртуальном чате

Проверка выполнена существующим стендом `tests.support.virtual_telegram_sim` +
`tests.support.virtual_semantic` (реальные aiogram Dispatcher,
DirectChatService, L1/Writer-швы, SmartCache, виртуальный Telegram-транспорт и
часы). Симулируются только внешняя граница модели и сеть Telegram; production
и live Telegram не задействованы. Флаги изоляции соответствуют
`tests/conftest.py` для обычных (не system2/asap) наборов; это зафиксировано в
`run.json` каждого прогона. Скрипт: `scripts/run_visual_scenarios.py`.

### 1. `p0d-outage-two-participants-recovery` — PASS, 34/34 проверок

`raw/virtual-telegram-sim/vtsim-20261215T215314Z-p0d-outage-two-participants-recovery-1ea221/`

- До сбоя открыто реальное голосование модерации (`poll-1`), состояние
  `open`; после сбоя и восстановления poll snapshot и состояние голосования
  не изменились.
- Сбой провайдера (`LLMAuthError` 403 `insufficient_user_quota`, как в
  production-окне) для двух разных участников:
  - Оля (`5101`, обычное обращение «Бот, …»): ровно один ответ, reply на
    `5101`, чат `-1005778012842`, без клавиатуры; текст
    «я сейчас не в ресурсе, подожди немного и попробуй снова» (55 символов),
    входит в `CHAT_LLM_DOWN_PHRASES`, не входит в `CHAT_ERROR_PHRASES`.
  - Лиля (`5102`, reply на сообщение бота): ровно один ответ, reply на
    `5102`, без клавиатуры; текст
    «мозги временно ушли на профилактику, скоро вернутся» (51 символ), входит
    в `CHAT_LLM_DOWN_PHRASES`, не входит в `CHAT_ERROR_PHRASES`.
- Повторная последовательная доставка update `5102`: 0 новых сообщений,
  число `direct_fallback_delivery` не изменилось (2), зафиксирован dedup hit.
- Ложного успеха нет: `direct_turn_writer` и `direct_turn_delivery` на
  аварийных ходах имеют `outcome=skipped`; fallback-сообщения `1003`/`1004`
  отсутствуют в `mca_bot_outputs`.
- События `direct_fallback_delivery` (2 шт.): `outcome=success`, `level=INFO`,
  `component=direct_chat`, `stage=fallback`, `chat_id`, непустой уникальный
  `trace_id` на ход; `usage_json` содержит
  `fallback_kind="llm_error"` (причина), `tg_message_id=1003/1004`,
  `phrase_digest` (совпадает с `turn_trace.text_digest` фактической фразы),
  `phrase_chars=55/51`. Сырой текст фразы отсутствует и в сыром вызове, и в
  собранном событии `mca_events`.
- Восстановление провайдера: обычный ответ Writer
  «Да, снова на связи, всё в порядке.», один ответ, не аварийная фраза;
  Writer-вызов содержит текущий вопрос («утренний чай»); доставленный ответ
  записан в ledger; голосование остаётся `open`.

### 2. `p0d-post-send-and-concurrent-dedup` — PASS, 10/10 проверок

`raw/virtual-telegram-sim/vtsim-20261215T215320Z-p0d-post-send-and-concurrent-dedup-6d4bc6/`

- Одновременная доставка двух копий одного update `5201` (`asyncio.gather`):
  ровно 1 сообщение бота, ровно 1 вызов Writer, событие
  `DIRECT_UPDATE_DEDUP_HIT`.
- Инъекция сбоя пост-фазы после фактической отправки текста
  (`remember_bot_reply` бросил `RuntimeError`, затем `LLMError`):
  - в обоих случаях ровно 1 исходное сообщение с обычным ответом;
  - второй аварийной фразы нет, `direct_fallback_delivery` не эмитился (0).
- Наблюдение (неблокирующее, только для инъекции `LLMError` после успешной
  отправки): лог содержит `[direct] LLM failed`, хотя текст уже доставлен и
  второго сообщения нет; пользовательского эффекта нет, но лог в этом
  искусственном случае менее точен.

Подробности проверок и событий: `json/main_scenario.json`,
`json/technical_scenario.json`, `json/fallback_events.json`,
`checks/visual_scenarios_summary.txt`, `checks/visual_scenarios_key_log.txt`.

## Копирайт и визуальная проверка (unslop-ui + visual-quality)

- Фактические пользовательские фразы — существующие канонические
  `CHAT_LLM_DOWN_PHRASES`, новые тексты не вводились: короткие, нейтральные,
  in-character, одним абзацем; без URL, цифр/внутренних ID, технического
  жаргона, грубости и ложного успеха. Нарушений применимых правил unslop-ui
  в отрендеренных сообщениях не выявлено; пул сохранён verbatim.
- Сообщения не добавляют клавиатуру (`reply_markup=None`), активное
  голосование и закрепление не затронуты.
- Рендер выполнен существующим локальным `tools.virtual_sim_viewer` HTML
  (страницы `render/main-*.html`, `render/technical-*.html`). Страницы явно
  маркированы «СИМУЛЯЦИЯ · не реальный Telegram» и баннером виртуального чата.
- Playwright Chromium (`scripts/shoot_playwright.py`): размеры 1280×900,
  390×844, 320×640; горизонтального overflow нет, `page_errors=[]`, все
  проверки `ok`, клавиатура fallback-сообщений отсутствует. Скриншоты:
  `png/main-*`, `png/technical-*`; метрики: `json/playwright-render-check.json`.
- Независимый Browser Use (`browser_exec`, собственный Chromium): 1440×813 и
  390×844; overflow нет, бейдж симуляции и баннер присутствуют, транскрипт
  читается, проверки 34/34 и 10/10 ok. Скриншоты: `png/bu-*.png`; метрики:
  `json/browseruse-render-check.json`.
- Наблюдения по существующему viewer/контейнеру (не дефекты P0D-поверхности):
  фиксированная панель воспроизведения перекрывает часть длинного транскрипта
  в статичном/полностраничном снимке; неизвестные имена проверок показываются
  как «Проверка сценария» с сырым именем в свёрнутых техдеталях; emoji в
  headless-контейнере могут рисоваться как tofu из-за отсутствия шрифта.
  Тексты сообщений при этом полностью присутствуют в DOM и читаемы.

## Остаточные замечания и границы

- `direct_fallback_delivery` передаёт причину как `usage_json.fallback_kind`
  (`llm_error`), а не через поле `reason_code`; по колонке `reason_code` это
  событие не отфильтруется. Для проверяемого контракта причина присутствует,
  но это стоит учитывать при запросах наблюдаемости.
- Активное голосование в сценарии открыто существующим helper стенда
  (`intake.describe/confirm` + `publish_via_worker`), как в P0D-тесте; это
  проверяет сохранность активного poll/голоса, а не пользовательскую точку
  входа создания голосования.
- Отказ провайдера и Writer-ответ детерминированно смоделированы на внешней
  границе; реальный LLM-провайдер, реальный Telegram-клиент и live-доставка не
  проверялись. Это доказательство контракта fallback/дедупликации/восстановления
  в симуляции, а не live-приёмка.
- Сбой пост-фазы инъецирован подключением метода `remember_bot_reply`
  (тот же приём, что в существующем P0D unit-тесте), а не реальным отказом БД.
- 5 падений в `test_direct_fallback_recompose_asap32.py` — предсуществующие и
  base-identical, вне области P0D.

**Итог:** в зарегистрированной области `visual_scope` и проверенном контракте
P0D на кандидате `1e22471b…` блокирующих дефектов не выявлено; замечания выше
носят характер границ доказательства/наблюдаемости и не являются финальным
одобрением.
