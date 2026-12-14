# EPIC-LP-RELEASE-348-01 — release candidate 2.58.348

Собран в `/scratch/worktrees/b09e23f3a1543f6e/RELEASE-2.58.348-20261214`
на ветке `release/2.58.348-lp-fixes` из `master` `3bafd1bc6` (deployed
2.58.347 `aa245e0ca` + принятые docs/CI/cleanup) и четырёх одобренных
веток. Deploy/push/production не выполнялись; изменены только release worktree
и этот evidence-каталог.

| | |
|---|---|
| Master base start | `3bafd1bc6b4eb68c16d2e6ce5db5a8402888c5a2` (tree `65b0deec`) |
| Deployed 2.58.347 product | `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` (tree `3c1c3223`) |
| **Code candidate** | **`0e2edcdda0adadb97ca119e54da4aecea3046df9`** (tree `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77`) |
| Release candidate (+ evidence) | `HEAD` этого worktree после evidence-коммита |
| Branch | `release/2.58.348-lp-fixes` |
| APP_VERSION | `2.58.348` |
| Schema | global `PRAGMA user_version` **64** (v64 additive `action_directive_events.content_json`); shop schema **55** |
| Rollback | code-only на `aa245e0ca` (2.58.347) после quiesce; аддитивная колонка остаётся неиспользуемой (проверено probe) |

Идентичность, ancestry и review refs — `IDENTITY.md`; merge-и и разрешение
конфликтов — `MERGES.md`; diff — `PRODUCT-DIFF.md`; версия/схема/откат —
`VERSION-SCHEMA.md`; тесты — `TESTS.md`; визуальные доказательства —
`VISUAL.md`; контрольные суммы выбранных визуальных артефактов —
`visual-evidence.sha256`. Raw-логи этой сборки — в `logs/`.

## Что входит в 2.58.348

Четыре одобренных среза влиты merge-коммитами с сохранением истории:

1. **MODERATION-PRICING-01 r6** `b3d9cfe13` (product `532b4c25d`) —
   target-scoped очистка уточнений в describe/intake/panel; reply на свою
   карточку отделён от установленной цели; typed source-unavailable ожидание
   сохраняется; UI/callback/templates/лимиты не менялись. REVIEW
   `4b81d724…` (APPROVED).
2. **SHOP-TASK-EVENT-CONTEXT-01** `41b98a132` (product `10067a255`) —
   содержимое сработавшего события (`text/kind/media_kind/has_media/
   reply_to_bot`) сохраняется в `action_directive_events.content_json` и
   проецируется исполнителю/LLM; аддитивная guarded migration v64
   (63→64); старые строки `{}` дают только ids. REVIEW `3271dad0…`
   (APPROVED).
3. **OWNER-LIMITS-REMOVAL-01** `025dbe38c` (product `1cd61431c`) — сняты
   искусственные потолки шагов/токенов/вызовов адаптивной цепочки, локальные
   output/call/repair-потолки L1 и request-budget как дедлайн истории;
   исправления/repair останавливаются по отсутствию прогресса; interval без
   `repeat` становится durable indefinite; обновлена admin L1 copy; операторские
   политики/ACL/оплата/идемпотентность сохранены. Independent PW+BU executor
   `00d169a97`; REVIEW-R3 `84245fd7…` (APPROVED).
4. **ARCH extraction** `4980d28f9` — чистые tier-wait/preview предикаты
   перенесены из `handlers/shop_panel.py` в `services/shop_panel.py` с
   handler-алиасами; поведение не менялось. В ветке нет отдельного REVIEW-файла
   (см. Known gaps); merge выполнен по поручению, проверен тестами.

Поверх них — release bump `0e2edcdda` (`APP_VERSION` 2.58.348, meta pin,
README current version, CHANGELOG entry). Новых релизных DDL сверх
одобренного v64 нет.

## Проверки (merged candidate `0e2edcdda`)

| Набор | Результат | Примечание |
|---|---|---|
| Pricing r6 focused | **24 passed** | `logs/pricing-r6-24.log` |
| Pricing targeted (12 files: target/edit/intake/panel/natural/tier) | **424 passed** | `logs/pricing-r6-target-edit-intake-panel-natural.log` |
| Event-context focused | **12 passed** | `logs/event-context-12-only.log` |
| Event-context + claims/window pins | **59 passed** | `logs/event-context-12-claims-window.log` |
| Event-context 21 suites | **796 passed** (204.03s) | `logs/event-context-21-suites.log` |
| Limits affected/targeted | **252 passed / 6 failed** | все 6 падений совпадают 1:1 с base `3bafd1bc6`: `logs/limits-affected-targeted.log`, `logs/base-limits-6.log` |
| Arch targeted (tier/preview/panel) | **54 + 53 = 107 passed** | `logs/arch-tier-preview-targeted.log`, `logs/arch-shop-panel-53.log`, `logs/arch-tier-wait-consent-9.log` |
| Version/schema callers | **99 passed** | `logs/version-contract-callers.log` |
| Release manifest + registry pins | **40 passed / 9 failed** | те же 9 node ID падают на base: `logs/version-registry-pins.log`, `logs/base-registry.log` |
| Version contract | **OK** (`2.58.348`) | `logs/identity-version-schema.log` |
| Static: compileall, `node --check`, JS shop suite | **все OK** | `logs/static-js.log` |
| `docker compose config` | **не выполнен** | `docker` не установлен в контейнере; зафиксировано честно |
| Rollback probe old 2.58.347 on v64 | **ROLLBACK_PROBE_OK** | `logs/rollback-old-347-on-v64.log` |

Candidate-only падений нет. Source-only `git diff --check` — exit 0;
полный diff имеет trailing-whitespace только в унаследованных логах/diff
одобренных веток. Секреты/приватные данные/DB в diff не найдены
(`logs/secret-artifact-scan.log`, `logs/own-evidence-scan.log`).

## Known gaps / limitations

- Реальная семантическая проверка события S3 с внешней моделью остаётся
  **UNVERIFIED** из-за внешних блокеров провайдера (apinet 403 quota,
  nano-gpt 401 invalid_api_key); детерминированный fixture и реальные
  обработчики/хранилище проверены на merged candidate.
- Официальный клиент Telegram не отрисовывался; визуальное доказательство
  события — подписанный локальный Telegram-style fixture 360/1024 из
  одобренной ветки.
- В ветке `refactor/arch-extract-2026-12-14` нет отдельного
  REVIEW-артефакта; merge проверен diff-инвариантом (только перенос
  функций/алиасов) и тестами. Указать это как evidence-пробел ветки, не
  скрывая.
- Docker Compose validation не запускалась (docker отсутствует).
- Production deployment и независимая приёмка этой сборки не выполнялись;
  наличие версии в ветке не означает развёртывание.
