# Visual evidence completion — release 2.58.349

## Approved candidate-bound package

Пакет `evidence/moderation-release-integration-349/` (commit `15edcd8ef`)
проверен независимым Reviewer на кандидате `574df719d` (tree
`43074a2a32bef6640a337727af7642261c121f6e`):
`evidence/moderation-release-integration-349/REVIEW.md` (commit `2fecfc8a9`,
sha256 `1bf0b6b8400274fd9fc79bcc1799238688a863f743716dbb54bda9318433fb9c`)
→ **APPROVED / READY_TO_SHIP**.

Все три обязательных scope присутствуют в REVIEW и одобрены:

1. `Telegram: оформление модерации, цель бана и ограничения медиа`
2. `Магазин и Mini App: расписание, недостижимый срок и оформление аватара`
3. `Telegram: подтверждение и отмена оформления аватара и поручения`

Блокеры закрыты на `574df719d`:

- **B1 — tier-priced avatar first confirm: FIXED.** Первый клик участника
  создаёт один счёт 15★ и один `awaiting_payment` заказ с resolved `tier_id`;
  владелец — 0 счетов, `authorized_unpaid`/`admin_bypass`, очередь; stale
  price/tier/term отклоняются с 0 заказов/счетов; отмена ничего не создаёт;
  путь поручения исправен.
- **B2 — independent Browser Use on web/Mini App refusal: CLOSED.**
  Независимый Browser Use (не Playwright): main 1280×900, main 390×844,
  compact 390×844 — 3/3 PASS по 25/25 проверок; canonical notice совпадает с
  HTTP 200 `offer_unavailable`/`schedule_unreachable`, modal открыт, confirm
  активен, zero overflow/clipped buttons/internal tokens/hex IDs, заказ
  `quoted`, payment null, 0 invoices, пустой ledger, balance 0; отдельные
  run/order IDs/скриншоты.

Scope 1: 18 PNG модерации (9 карточек × 2 ширины, 18/18 PASS) + 8 PNG
ban/unban (8/8 PASS). Scope 3: 13 карточек панели × 2 ширины = 26 PNG,
26/26 render PASS, 35/35 state assertions PASS. Детали и ограничения — в
`RESULT.md`, `REVIEW.md`, `checks/`, `source_equivalence.json` пакета.

## Source equivalence for release tree (`a25d9d65b`)

Visual package привязан к `574df719d`; release candidate `a25d9d65b`
отличается от него только:

- `config/settings.py` — одна строка `APP_VERSION = "2.58.348"` →
  `"2.58.349"` (тот же runtime-код);
- `plans/docs/param-registry-round1025.meta.md` — APP_VERSION pin;
- `README.md`, `CHANGELOG.md` — версия/история;
- `evidence/**` — package + этот отчёт.

Все 12 runtime-файлов, затронутых срезами (`handlers/shop_panel.py`,
`services/direct_l1.py`, `services/disk_retention.py`,
`services/managed_directives.py`, `services/memory_backup.py`,
`services/prompt_registry.py`, `services/shop_moderation_intake.py`,
`services/shop_moderation_intent.py`, `services/shop_panel.py`,
`services/shop_vote_effects.py`, `services/shop_vote_lifecycle.py`,
`web/api/shop.py`), byte-идентичны `574df719d` (blob равенство и sha256 —
`logs/source-equivalence.log`). UI-шаблоны/копирайт/рендереры/callback-коды
не менялись, поэтому новые визуальные скриншоты не требуются: evidence
остаётся валидным для release tree.

## Integrity

- `(cd evidence/moderation-release-integration-349 && sha256sum -c SHA256SUMS)`
  → exit 0, **205 files OK** (`logs/visual-evidence-checksums.log`).
- Контрольные хеши ключевых файлов пакета — `visual-evidence.sha256`
  (REVIEW, RESULT, identity, source_equivalence, SHA256SUMS, Browser Use/
  web results, moderation/panel cards/checks).
- Полный пакет (~5.1 MB) не дублируется в этом evidence-каталоге.
- Честное ограничение: визуальные доказательства — локальные Chromium
  реконструкции/Playwright + независимый Browser Use и виртуальный
  Telegram-транспорт, не официальный клиент Telegram и не реальный Telegram/
  Stars/LLM.
