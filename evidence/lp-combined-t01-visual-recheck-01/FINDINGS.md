# Findings — LP-COMBINED-T01-VISUAL-RECHECK-01

Проверялся точный продуктовый кандидат
`38c24c2a34261a70b55ff36ecbf2cd6e594fa805`
(tree `86e4b843c1049aea39a68f60932c246d73b6ad32`, версия `2.58.352`,
schema v65/shop56, factory set `1ade908a92cc`) на локальном изолированном
стенде Telegram-симулятора с существующим read-only viewer. Внешние границы
Telegram/Stars/LLM/reader/log-fetcher симулированы; это не официальный
Telegram и не production. Продуктовый/тестовый/версионный/workflow/production/
AGENTS код не изменялся; финального одобрения нет.

## T-01 [было Medium на d04d56a4; на 38c24c2a ПОДТВЕРЖДЕНО ИСПРАВЛЕНО]

**Где:** Telegram, приватная поверхность «Мои активные услуги» (`sp:active`),
открытое голосование в заказе модерации.

**Что проверено на кандидате:**
- `telegram-vote-active` (реальный Dispatcher/handlers/ShopVoteStore/SQLite):
  бесплатное `media_restrict` голосование 7 дней; реальная строка
  `shop_votes`: `state=open`, `created_at=1797325200` (2026-12-15T09:00:00Z),
  `closes_at=1797328800` (2026-12-15T10:00:00Z), то есть poll 3600 c, при
  `quote.duration_seconds=604800`; пояс `Asia/Yekaterinburg`.
- `/shop` home: `до 15.12 15:00 · осталось 1 ч`;
  `sp:active`: `Модерация — запрет медиа — Лёха — Идёт голосование · до
  15.12 15:00 · осталось 1 ч · чат: Тестовая`; прежний дефектный вывод
  `до 22.12 14:00 · осталось 7 дн` отсутствует. Проверки
  `active_vote_deadline_uses_closes_at`, `active_vote_exact_t01_copy`,
  `active_vote_cancel_callback_bound` PASS.
- `/shop`/«Мои покупки»: `Идёт голосование` без quote TTL; карточка статуса
  показывает `Идёт голосование`.
- `telegram-t01-active-refresh`: начальный `sp:active` при чатовом override
  `Europe/Moscow` показывает `до 15.12 13:00 · осталось 1 ч`; после снятия
  override (наследование global `Asia/Yekaterinburg`) и остановки
  доставленной личности in-place refresh показывает `до 15.12 15:00 ·
  осталось 1 ч`, сохраняет timed/indefinite строки, управляющие
  `sp:oc:<order_id>` и удаляет остановленную личность; после отмены
  исполняемого поручения и остановки бессрочной директивы `closes_at`
  голосования и остальные строки/кнопки сохраняются; один вызов эффекта на
  остановку.
- `telegram-t01-edge-votes`: отсутствующая строка, неизвестное состояние,
  `closes_at=0` — `Идёт голосование` без выдуманного срока/отсчёта и без
  `Выполнено`; `rejected` — `Голосование отклонено`; `cancelled` —
  `Отменено`; без дат/отсчёта; owner-confirmation open — `Ожидает
  подтверждения владельца · до 15.12 15:00 · осталось 1 ч`.

**Вывод:** T-01 на кандидате `38c24c2a` исправлен; регрессий в
представительных сценариях scope 2 не выявлено. Закрытие находки относится
к независимому ревью/приёмке, не к этому исполнителю.

## Прочие поверхности (новых дефектов не найдено)

- **Shop UX/lifecycle (Telegram):** `telegram_combined_simulator` 230/230 и
  `telegram_shop_lifecycle` 322/322 — главное меню/вложенные пояснения/
  примеры, цены/условия из конфигурации, скрытие disabled; content confirm →
  срок → preview; отмена; истечение 30s tariff deadline; 180s терминальное
  оформление с пустой клавиатурой и отклонением stale callbacks; fresh
  start; owner-free/member payable; participant/forum isolation; duplicate
  delivery; late result во время in-flight L1; активные услуги с
  привязанными `sp:oc:<order_id>`, двумя «Пиратами» в разных чатах,
  `мут — Лёха`, global scope, `UTC` fallback; «Мои покупки»/история с
  правдивыми статусами; пакет генераций (`Пакет: 5 генераций`, `750 ⭐`,
  заказ `image_generation`, без `target`/`prompt`).
- **Prompt inheritance/checkup:** 36/36 — реальный prompt registry/journal/
  `CheckupService` + `handlers.checkup`: chat override → inherit global →
  global edit → restore chat revision; system bytes provider начинаются с
  нужной версии; во всех 4 состояниях финальное Telegram-сообщение
  доставлено, без raw tool dump/JSON/enum; `prompt_readback` совпадает;
  factory prompt bytes (3462, sha256 `3140bb36…0052`) не изменены;
  `memory.health` diagnostics counts присутствуют в tool-результате.
- **Neutral fallback/dedup:** 44/44 — сбой провайдера → по одной нейтральной
  in-character фразе `CHAT_LLM_DOWN_PHRASES` (не агрессивный пул) каждому
  участнику, reply на своё сообщение, без клавиатуры; duplicate update не
  добавил сообщение; голосование не изменено; события без сырого текста;
  после восстановления обычный Writer-ответ. Технический сценарий:
  конкурентный дубль update и сбой после фактической отправки не создают
  вторую реплику.
- **Dream/diagnostics статусы:** реальные `memory_dream_log` строки
  `gate_disabled` и `budget_skip`; `memory_health_diagnostics` вернула
  точные counts (`dream_gate_disabled_skips=1`, `dream_budget_skipped=1`,
  `dream_legacy_gate_skips=0`); сообщение чекапа содержит человеческую
  сводку без внутренних enum/JSON.
- **Viewer (Playwright 650/650; независимый Browser Use 692/692):**
  21 rendered HTML × 2 viewport, `page_errors=0`, `console_errors=0`,
  overflow/clipping отсутствуют, simulation/verdict badges корректны,
  keyboard labels/titles/readable sizes проверены.

## Вне области / ограничения

- Прежний O-01 (web `workspace-tabs` 320px) относится к Web workspace, не к
  Telegram scope 2; не перепроверялся.
- Только локальная симуляция/локальный read-only viewer: официальный
  Telegram-клиент/WebView, реальные Telegram/Stars, live-LLM и production не
  проверялись.
- Модель/reader/log-fetcher/fallback — детерминированные внешние границы;
  качество live-LLM и официальная rich-разметка чекапа не проверялись;
  локальный транспорт не сохраняет `sendRichMessage`, сработал штатный
  plain fallback.
- В ходе работы правились только evidence-скрипты (`render_viewer.py`
  пробы новых сценариев, `telegram_shop_lifecycle.py` новые T-01 сценарии,
  `browseruse_viewer_checks.py` путь пакета и mobile-скриншоты новых сцен);
  продукт и тесты не менялись.
