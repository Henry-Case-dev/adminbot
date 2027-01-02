# Независимое ревью P0-ADMIN-RELEASE-2027-01-02 (2.58.392)

**Вердикт: APPROVED / READY_TO_SHIP** — подтверждённых блокирующих продуктовых дефектов нет.
Независимые Reviewer-раунды и независимая исполнительная проверка выполнены на итоговом коде.

- Ветка: `release/2.58.392-p0`
- Product/test candidate: `bb6ea993003ed7889c8e61131331c97a3129890e`
  (коммиты `687a5903c` + `bb6ea9930` поверх интегрированного `92b46f6f6`)
- База production / откат: `018e960c1f704eab7ce4de885788242086e2b8ab`
  (production 2.58.391 boot+media)
- Release-коммит с обновлённым вердиктом (metadata-only поверх `bb6ea9930`):
  HEAD ветки `release/2.58.392-p0`, содержащий этот файл; product/test tree
  совпадает с `bb6ea9930` (diff только evidence)
- Дата: 2026-01-02

## История ревью

1. `92b46f6f6` (merge `80ec9d4fc`: P0-1 `b17f6162e` + P0-3 `a135bba28`):
   независимый Reviewer вернул NEEDS_FIXES по двум подтверждённым регрессиям:
   - BYOK test double `_no_own_key` без `base_url`; `_resolve_api_key_and_source`
     широким `except Exception` гасил `TypeError` и возвращал глобальный ключ вместо
     `NoApiKeyForChat('forbidden'/'budget')`;
   - `tests/test_webapp_round1011_ui.py` и `tests/test_webapp_round1020_ui.py`
     ассертили удалённый `secret-field__mask`.
2. `687a5903c`: сужение fail-open до `(OSError, asyncio.TimeoutError)`, обновление
   test double и 2 регрессионных теста (ConnectionError → global, stale signature →
   `TypeError`), обновление UI-ассертов на `secret-field__input` /
   `secret-field__reveal` / `:value="displayValue"`. Независимый Reviewer:
   APPROVED / READY_TO_SHIP по `687a5903c`.
3. `bb6ea9930`: расширение fail-open на `AccessStorageUnavailable`,
   `ConfigCacheUnavailableError`, `asyncpg.PostgresError/InterfaceError/InternalClientError`
   (`_byok_infrastructure_error_types`), +2 регрессионных теста; синхронизация старого
   `test_embeddings_read_path_hot` с фактическим общим hot-резолвером
   `services/provider_routing.py` (`STATUS` → `PROVIDER_ROUTING`) без ослабления смысла.
   Независимое delta-ревью `687a5903c..bb6ea9930`: APPROVED / READY_TO_SHIP по
   `bb6ea993003ed7889c8e61131331c97a3129890e`.

## Что подтверждено независимо

- **Identity/clean:** HEAD = `origin/release/2.58.392-p0` = `bb6ea9930`, worktree clean;
  diff `92b46f6f6..bb6ea9930` — 5 файлов, `web/` не изменён; `APP_VERSION = 2.58.392`;
  release metadata и `REVIEW_VERDICT.md` вне delta; secret-field разметка/поведение и
  BYOK forbidden/budget не ослаблены.
- **BYOK:** контрактная ошибка (`TypeError`/stale signature) пробрасывается и не выдаёт
  глобальный ключ; реальные инфраструктурные недоступности (OSError/timeout/asyncpg/
  storage/cache) остаются fail-open; ACL `allow_global=false` и бюджет не ослаблены.
  Проверки не подгонялись.
- **UI:** новые ассерты соответствуют фактической разметке `web/index.html`/`web/app.js`;
  `secret-field__mask` в `tests/web/services` отсутствует; display-индикатор и отсутствие
  сырого секрета в value сохранены.
- **Независимый не-авторский executor на чистом `bb6ea9930`:**
  - `pytest -q tests/test_budget_global_toggle_round1024.py::TestLlmClient tests/test_chat_keys.py`
    → 25 passed, exit 0;
  - `pytest -q tests/test_webapp_round1011_ui.py::TestProviderKeyHint tests/test_webapp_round1020_ui.py::TestCriticalBugMarkers tests/test_webapp_round1011_ui.py::TestEmbeddingsAndVideo::test_embeddings_read_path_hot`
    → 7 passed, exit 0;
  - импорты infra-классов подтверждены; worktree clean после прогонов
    (`checks/independent-delta-bb6ea.txt`).
- **Scopes:**
  - `models-runtime` — подтверждён проверками BYOK/резолвера;
  - `secret-forms` — P0-3 unified secret field, save/probe/revoke и UI-контракты
    сохранены, `web/` не изменён;
  - `boot-preserved` — boot/media 2.58.391 (`018e960c1`) не затронуты, прежние
    boot-проверки (12 passed) применимы;
  - `visual-quality` для `admin-models-ui` и `admin-secret-forms` — визуальная
    поверхность байт-в-байт как в `92b46f6f6`, прежние независимые Playwright/UI
    прогоны (P0-3: 8/8 сценариев × 11 флагов; P0-1: 14/0 кейсов; desktop 1440/1280,
    mobile 390/320; скриншоты/метрики в evidence) применимы;
  - `production-verification` выполняется отдельно после deploy (точная версия/health/
    админка/ключи/секреты/логи/rollback).

## Ограничения

- Внешние провайдеры, реальный Telegram/Stars/Mini App, YouTube/search/STT/QRNG не
  вызывались; проверка — локальная симуляция/моки и синтетические ключи.
- Полный несвязанный suite не перезапускался; pre-existing baseline падения вне scope
  отделены (`018e960c1`/`92b46f6f6`).
- Evidence-only metadata-коммит, содержащий этот вердикт, не меняет product/test tree
  `bb6ea9930`.
