# Сборка 2.58.307 — запись кандидата

**Дата:** 2026-12-04
**База:** `599fe77eb` (2.58.306, production, `release-2-58-306`)
**Кандидат:** `dece05919` (ветка `release-2-58-307`)
**Worktree:** `...WorkspaceData/worktrees/c742e4de9e92c489/RELEASE-2-58-307-d78c383a9cd6-f67a8f44`
**Деплой:** не выполнялся.

## Состав кандидата

Слияния поверх `599fe77eb` (в порядке истории):

| # | Изменение | Кандидат | Одобрение |
| --- | --- | --- | --- |
| 1 | Интервальное поручение: срок покрывает последний слот | `75c6c69d3` | review-interval-term |
| 2 | Полная доставка последовательностей без усечения | `a6d286637` | review-delivery-full-sequence (b369c306f) |
| 3 | Default-deny и паритет гранта `managed_behavior` | `5ecca8998` | review-policy-default-deny |
| 4 | Списание купленных генераций + image-путь для @mention | `478c9b913` | review-shop-credits-mention |
| 5 | Обоснованные сроки магазина, минимум модерации 60 с | `a4f8a2dfb` | review-shop-duration-limits |
| 6 | Детерминированные тесты грантов (только тесты) | `7d0789e98` | LP-TESTS-CLOCK-01 |
| 7 | Устойчивое перепланирование с repair/clarify/refund | `ff9988199` | review-replan-recovery |
| 8 | Универсальный адресат, отказ от выдуманных ссылок | `9fa5d1583` | review-addressee-resolution |
| 9 | Редактируемое предоформление с CAS и перепроверкой | `9598e5aa` | review-editable-preview r2 (bf6ce6a38) |
| — | Бам versions | `92ff4192f` | 2.58.306 → 2.58.307 |

`172ef4c44` (PROD-EXEC-FOLLOWUP-01) отдельного слияния не требует — он уже предок `75c6c69d3` и вошёл в 2.58.306 (`e9f64b9cc`).

`a79bf9f25` (форма доставки из плана) и остаточное удаление лексики (`ec0adb85d`) в 2.58.307 **не входят**: они собираются следующим релизом вместе.

## Измеренные технические факты (на кандидате)

- Версия `2.58.307` — 5 файлов / 9 вхождений (`config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`).
- `services/database.py` байт-идентичен базе `599fe77eb` (сравнение SHA-256 файлов — совпало). Схема не менялась: `ACTION_GRANTS_SCHEMA_VERSION = 52`, `_SCHEMA_VERSION_MANAGED_DIRECTIVES = 54`, `_SCHEMA_VERSION_SHOP_CLAIMS = 59`, DDL нет.
- Печати промптов пересчитаны из фактического объединённого реестра: `factory_set_fingerprint() = e7526810f638 = FACTORY_SET_SHA256_12`; `seal_integrity() = {}` (пусто).
- `tests/test_prompt_field_audit.py`: **14 passed / 1 failed** — падение только известное преждесуществующее `test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer`), не связано с кандидатом.
- Целевые файлы объединённых изменений: `test_exec_interval_grant`, `test_interval_term`, `test_managed_directives_full_sequence`, `test_policy_default_deny`, `test_prod_exec_followup`, `test_shop_editable_preview`, `test_shop_replan_recovery` — **127 passed**.
- Адресат/сроки/кредиты: `test_addressee_resolution`, `test_shop_duration_limits`, `test_shop_image_credits` — **81 passed** (одно предупреждение о закрытой aiosqlite-сессии, без падений).

## Что ещё не измерено в этой записи

- Широкий срез `-k "shop or vote or grant or managed_directive or schedule_calendar or delivery"` против чистой базы `599fe77eb` — делегирован независимому ревьюеру вместе с проверкой совпадения падений с базой.
- `compileall`, `git diff --check`, контракт версии — делегированы ревьюеру.
- Независимое ревью релиза и деплой — не выполнены.

## Деплой (план)

1. Предусловие (из ревью default-deny): дренаж обработчика магазина — завершить или отменить оплаченные/авторизованные заказы без `execution_ref` и заказы в `EXECUTING` с поведенческим шагом. Грант, выданный до деплоя, после него не сопоставится (fail-closed, без двойного списания).
2. `git fetch`, checkout `dece05919`, запись `.deploy/release.json` с `previous_sha=599fe77eb` **до** единственного `systemctl restart admin_bot`.
3. Проверить: HEAD = freeze, runtime/manifest совпадают, health локально и публично, схема v59 без pending, настройки не изменились, журнал без ERROR/CRITICAL, свободное место, отсутствие новых строк магазина/поручений в окне.
4. Сразу после выката — контролируемая живая проверка клавиатуры предоформления (предпросмотр, каждая кнопка поля, естественная правка, подтверждение старой карточки, отказ от правки опубликованного, сырые id).
5. Откат: только код, к `599fe77eb` (2.58.306). Схема и данные не меняются.
