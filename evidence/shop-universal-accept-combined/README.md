# SHOP-UNIVERSAL-ACCEPT-COMBINED — независимая функциональная приёмка combined candidate

- **Задача:** SHOP-UNIVERSAL-ACCEPT-COMBINED (финальный combined release
  `2.58.352`; integration `239d43f8` + deployed P0 `2.58.351` + shop checkout
  UX lifecycle + prompt library inheritance/checkup + universal slices).
- **Роль:** независимый non-author acceptance executor. Продуктовый код,
  тесты, версия, `AGENTS.md`, `plans/workflow.db`, production не изменялись;
  workflow-задача не отмечалась.
- **Точный продуктовый кандидат:** `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`
  (tree `9d50edf66abdd96ae37e10f91f348de6c2400a32`), версия **2.58.352**,
  schema user_version **65**, shop schema **56**, factory set
  `1ade908a92cc`. `git diff ddf0d602..HEAD -- . ':!evidence'` пуст —
  добавлено только `evidence/shop-universal-accept-combined/**`.
- **Ветка evidence:** `evidence/shop-universal-accept-combined`, база
  `f1d0d07d0df9f3d9406e91385a1535d82d8003dc`; evidence commit — HEAD ветки
  (SHA и remote — в handoff).

| Слой | Результат |
|---|---|
| Независимый combined harness (`scripts/run_combined_seams.py`, `checks/combined-seams.json`) | **93/93 PASS** в 5 секциях |
| Независимый reused combined-seams harness (`scripts/run_deterministic_acceptance.py`, `checks/deterministic-acceptance.json`) | **150/150 PASS** в 4 секциях |
| Существующие pytest-наборы на точном кандидате | `universal`: **322 passed**; `shop+p0`: **352 passed**; `alias+moderation+source`: **367 passed**; `prompt+checkup`: **251 passed, 4 failed** (все 4 base-identical); `prompt audit/migrations`: **52 passed** |
| Дополнительные named-логи | P0AB **37 passed**; P0C **26 passed**; prompt inheritance **8 passed**; checkout lifecycle **23 passed**; media+self-code **73 passed**; residual+backup **44 passed** |
| Live Telegram | **UNAVAILABLE_PLATFORM_BLOCKER**: `gateway_cli --mode local status` → `network_unavailable`/`runner_unreachable` (exit 5), live-действия не выполнялись |
| Реальная модель/провайдер | **UNAVAILABLE_PLATFORM_BLOCKER**: нет `.env`/credentials в контейнере, одиночная SSH-разведка VPS не прошла auth; платные вызовы не выполнялись; LLM-граница — детерминированная фикстура (LLM-догма) |
| Материальные продуктовые дефекты | **не обнаружены** в выполненном объёме; `SCENARIOS.md`/`GAPS.md` фиксируют фактический охват и пробелы |
| Итог | **PASS по выполненным проверкам; не финальное одобрение** (live/semantic provider + combined rendered visual остаются вне доказанного объёма) |

## Что проверено

- **Алиасы/идентичность:** реальный alias config (global+chat overrides,
  несколько алиасов, дубликаты, неоднозначность, per-chat, переименованный
  username, numeric ID), потребители — задачи (event author), модерация
  (алиас/неоднозначность/уточнения/правка цели/refuse unresolved/numeric),
  `ToolRouter.resolve_participants`; без таблиц «фраза → действие».
- **Универсальные поручения:** one-shot/delayed/periodic/indefinite, события/
  контент, последовательные tool-цепочки, ответы, медиа/вложения/событийное
  медиа, все виды медиа (photo/video/voice/video_note/audio/document),
  search/download/send, self-code read, параметры permanent/temp/overlap/
  cancel/restore/scope revocation/restart/реальные эффекты модулей;
  отдельный пример «7 дней отправляешь эту фотографию в ответ на каждое
  сообщение указанного участника» от вложенного фото до повторных доставок
  в виртуальном Telegram с restart/истечением срока и проверкой отсутствия
  специального обработчика.
- **Модерация/голосование/оплата:** durable vote/order/grant/effect stack,
  бессрочный бан, рестарты/crash/failpoints, reconcile, duplicate callbacks,
  граница срока, owner-free/платный/повтор оплаты, poll UI cleanup, LLM-down.
- **Checkout lifecycle:** 180с/default, истечение/sweep, stale callbacks,
  late results, participant isolation, unusable guard, active/status/timezone,
  generations package без prompt.
- **Prompt library/чекап:** HTTP/API inherit/restore/history/conflict 409/
  reopen-restart/изоляция чатов, все поддерживаемые chat prompt keys,
  checkup saved prompt → global/chat resolution → system → tool-loop →
  финальный текст модели без программной подмены/дампа tool JSON.
- **P0:** capability-aware routing, embedding-only APINet не получает chat
  (zero HTTP), классификация 402/403/429/auth, circuits/cooldown/recovery,
  semantic durable retry, 4608 contract; **residual limits** (длинная цель,
  capability list, 30 полезных шагов, progress-based cycle policy);
  **backup single-copy** только изолированной SQLite-логикой; **self-code**
  natural query/точный символ/denylist.

## Доказательства и ограничения

- Сценарии/естественные входы/наблюдаемые состояния/оракулы:
  `SCENARIOS.md` и `scenarios.json`; структурированная привязка:
  `checks/scenarios-binding.json`; сырые проверки:
  `checks/combined-seams.json`, `checks/deterministic-acceptance.json`,
  `checks/*.log`.
- Честные падения/попытки: `SCENARIOS.md` §I; 4 падения prompt-checkup
  сохранены в `checks/pytest-prompt-checkup.log` и подтверждены на базе
  `checks/prompt-failures-base.log`; кандидат-специфичных падений нет.
- Симулятор: `tests/support/virtual_telegram_sim.py` (внешняя граница
  Telegram/Stars/HTTP/PG; проверяемые обработчики/Dispatcher/сервисы/БД
  реальные); наблюдаемые детали доставок/tool-результатов — в
  `checks/combined-seams.json`.
- Пробелы/блокеры: `GAPS.md`; live-статус и чек-лист:
  `live/telegram-gateway-status.json`; доступность модели:
  `checks/model-availability.json`.
- Команды: `commands.txt`; контрольные суммы пакета: `SHA256SUMS`.
- Переиспользование прежних evidence и их границы:
  `reuse/prior-evidence-notes.md`.
- Production, реальные Stars, deploy/restart, version/AGENTS/workflow не
  затрагивались. Финальное одобрение/приёмка и отметка workflow-задачи — не
  выполнены этим исполнителем.
