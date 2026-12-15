# EPIC-LP-RELEASE-350-01 — release candidate 2.58.350

Собран в `/scratch/worktrees/b09e23f3a1543f6e/RELEASE-2.58.350-20261215`
на ветке `release/2.58.350-lp-fixes` на базе deployed master `8f7427c38`
(линия 2.58.349). Production deploy/restart, push в `master` и изменения
workflow DB/AGENTS не выполнялись.

| | |
|---|---|
| Base deployed master (2.58.349 lineage) | `8f7427c3800de72deb5bdffb41bd34d82ac287a3` (tree `cd993a03…`) |
| Deployed 2.58.349 / rollback target | `f7d736db28d86c7819b1df214b92addfd7b709f7` (tree `154e945c…`) |
| Personality branch / product | `628fadec8` / `b1fc8d6971a0d41e58214611109a1facfe32abd3` |
| Price branch / product | `e9bc66633` / `a48715b03cea9eceaf89a5d4393fcff6b9f81076` |
| Merges | `9f3727178` (personality), `ac196d0ff` (price) |
| Runtime product + version bump | `dd6005197` (tree `c321b5eb…`) |
| **Code candidate (+ prompt-audit pin)** | **`8046e01ad2fad570649790e4c6afbca259930318`** (tree `4fb3ff72…`) |
| Release candidate (+ evidence) | branch HEAD после evidence-коммита (SHA в handoff/remote ref) |
| APP_VERSION | `2.58.350` |
| Schema | global `PRAGMA user_version` **64** (без изменений), shop schema **55** |
| Rollback | code-only на `f7d736db` (2.58.349) после CLEAN STOP; новых DDL нет |

Идентичность/refs — `IDENTITY.md`; merges и shared-file разбор —
`MERGES.md`; product diff — `PRODUCT-DIFF.md`; версия/схема/откат —
`VERSION-SCHEMA.md`; тесты/команды/логи — `TESTS.md` + `checks/*.txt`;
визуальный анализ — `VISUAL.md`; план деплоя/post-deploy — `DEPLOY.md`;
контрольные суммы пакета — `SHA256SUMS`, ключевые хеши визуальных
пакетов — `visual-evidence.sha256`.

## Что входит в 2.58.350

1. **Групповой checkout личности** (`b1fc8d697`, APPROVED review в
   `evidence/shop-natural-purchase-01/REVIEW.md`): обычное сообщение или
   reply в населённом групповом чате продолжает открытое оформление через
   L1 `managed_service relation=continue/edit`; non-forum
   `message_thread_id` reply-цепочки больше не принимается за тему форума;
   pre-L1 продолжение выполняется после update marker под per-chat слотом
   (exact-once); канонические вопросы/область для всех продуктов; посторонние
   реплики и сообщения других участников остаются обычным диалогом; без
   ключевых слов/словарей/спец-обработчиков.
2. **Цены и тарифный контракт магазина** (`35c847d4a` + `b9e6360e8` +
   `a48715b03`, APPROVED review в
   `evidence/shop-price-display-349-visual/REVIEW.md`): единая проекция
   `shop_commercial_display` показывает настроенную/действующую публичную
   цену с компактным «Для вас бесплатно» и payable 0; условия действий
   модерации и отключённые товары — из живой серверной конфигурации;
   публичный/базовый тариф входит в fingerprint подтверждения (устаревшее
   согласие отклоняется); история хранит замороженный снимок покупки;
   unbuyable free moderation action исключён; сохранение image_generation в
   области чата не отправляет глобальный `resume_pending`.
3. **Сохранены все исправления deployed 2.58.349**: granular media-scope,
   numeric-target continuation, avatar tier first-confirm, ops retention
   (`pre_migration_*.db` в canonical `backups/`, keep=2, sidecars); prompt
   seals `intent-10`/`edit-06`, `FACTORY_SET_SHA256_12 487057e586e7`.
4. **Version bump** `2.58.349 → 2.58.350` в `config/settings.py`, meta,
   `README.md`, `CHANGELOG.md`; тест/док prompt-audit pin 391→392 для нового
   `services/shop_commercial_display.py` (без prompt-констант).

## Проверки (candidate `8046e01ad`)

| Набор | Результат | Примечание |
|---|---|---|
| Version contract / identity / import / compileall | **OK** | `2.58.350`, schema 64/55, `487057e586e7` |
| Prompt seals + prompt audit | **13 passed** | counts 392/95/93/2/0 |
| New personality regression | **14 passed** | `checks/new-personality-group.txt` |
| New price regression | **7 passed** | `checks/new-price-display.txt` |
| Admin chat-save tests + 8 JS shop/moderation suites | **2 passed / 8 OK** | `checks/admin-chat-save.txt`, `checks/js-shop-tests.txt` |
| Combined targeted seams (30 files) | **889 passed, 1 failed** | env `sqlite3` installed, base-identical |
| Direct chat suite | **416 passed** | `checks/direct-chat-suite.txt` |
| Avatar/generation/web seam | **411 passed, 15 failed** | same 15 on base `8f7427c38` |
| Disk retention extra | **115 passed, 1 failed** | same env test, base-identical |
| Broad shop/moderation/commercial/owner-free | **2671 passed, 5 failed** | same 5 node IDs on base |
| Version/registry/callers + gen check | **85 passed, 9 failed** | same 9 + same gen diff on base |
| Soul1 registry completeness | **11 passed, 1 failed** | same on base |

Candidate-only падений нет. Детали и логи — `TESTS.md` / `checks/`.

## Визуальное evidence и честные пробелы

- Оба approved визуальных пакета присутствуют в дереве и проверены
  `sha256sum -c`: personality 19/19, price visual 179/179 (восстановлен
  отсутствовавший из-за `*.log` в git `raw/telegram-run.log`, совпадающий с
  approved SHA256SUMS), price 349-01 logs 37/37, 2.58.349 package 205/205.
- **Source-equivalence:** combined tree не byte-идентичен ни одному из двух
  approved визуальных кандидатов (подробно в `VISUAL.md`). Частичное
  совпадение: `handlers/shop_panel.py` и `services/direct_chat_service.py`
  идентичны `b1fc8d697`; `web/app.js`/`index.html`/`app.css` и
  `services/shop_commercial_display.py` идентичны `a48715b`; но общий server
  UI объединяет обе ветки + media-scope 2.58.349. **Нужна целевая
  non-author визуальная проверка combined candidate** (Playwright + Browser
  Use, desktop/mobile + Telegram simulator); release Reviewer решает.
- Честные пробелы: живая проверка личности в реальном тестовом
  Telegram-аккаунте/группе «Тестовая» отложена/недоступна; реальные
  Telegram/Stars/официальный клиент и живые модельные проверки для цен не
  выполнялись. Production не затрагивался.

## Деплой / откат

Новых DDL/миграций нет (global 64, shop 55). План: pre-deploy recon,
свежий `VACUUM INTO` backup с read-back в `backups/pre_deploy_2.58.350_*`
(автоматический migration guard не сработает), checkout точного reviewed
ref, manifest `.deploy/release.json`, restart, проверки health/version
`2.58.350`/schema/web/SQLite/PG/disk audit+cleanup/obligations/backup set.
Rollback — code-only на deployed `f7d736db` (2.58.349) после CLEAN STOP без
down-migration.
