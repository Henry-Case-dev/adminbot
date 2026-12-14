# EPIC-LP-RELEASE-01 — final release 2.58.347 assembly

Сборка финального кандидата 2.58.347 без deployment. Работа выполнена в чистом
worktree `EPIC-LP-RELEASE-01-final2`, ветка `release/2.58.347-final`; грязный
старый release worktree не изменялся. Влиты четыре уже одобренные ветки
настоящими merge-коммитами (без rebase/rewrite/force push).

| | |
|---|---|
| База ветки | `5c4d86729ddad27c97e064be6534ef2963542c40` (tree `82988a57d60faf7227315c468a7a7b78a4876949`) |
| Assembly HEAD (4 merges, до evidence-only коммита) | `4a30eb9109a57544039b0d432b391887aa581f7a` (tree `ba12ef8d5470e2552446e14c9194cb3933f13128`) |
| Ветка | `release/2.58.347-final` → push FF в `origin/release/2.58.347-lp-fixes` |
| APP_VERSION | `2.58.347` (без изменений) |
| Schema | global `PRAGMA user_version` 63, `SHOP_SCHEMA_VERSION` 55 — без изменений, нового DDL/миграции нет |
| Rollback | code-only на deployed 2.58.346 `70a34a62db228831c9209329a904a34441e6eb29` (release base `255a8d143cc13b577590b9c6b2e68048c35c23a0`); схема/данные те же |
| Deploy | не выполнялся; production/Telegram/Stars не затрагивались |

Evidence-only коммит этого пакета является вершиной ветки после `4a30eb910`;
его точный SHA — в `git log` ветки и в отчёте о сборке. Полная
identity/ancestry фиксация — `logs/identity-ancestry.log`, diff — 
`logs/product-diff.log`.

## 1. Влитые ветки и merge-коммиты

| # | Source branch / commit | Merge commit | Что вошло |
|---|---|---|---|
| 1 | `fix/moderation-unban-347` — `a01add4f3ed652844fdc0084c987d0fbaa274775` (product fix `e7c4d68b` / candidate `bf73c1be`) | `3b1dbda012cbdd2335d1d68f5a9280f288127a69` | 5 unban-файлов, тест, evidence `moderation-unban-fix-347` с `REVIEW.md` |
| 2 | `evidence/moderation-owner-ban-347-r2` — `e5299a0d4b736dbaf1061522060238ba9a27f004` | `242b99cc76fc85239b1e11105ca0c71fa564cfd9` | owner ban/unban acceptance r2: 109/109 primary, 48/48 unban, 125/125 neighbors, screenshots 360/1024, `REVIEW.md` |
| 3 | `evidence/shop-exact70-web-bu-347-r2` — `db3cadab8582d279301dd71f8e4fd86e5f07becd` | `41f2c1c8d34f1d957a5b1a5750e2c80769cd0367` | exact-70 shop re-run после Escape fix: PW+BU 320/360/390/1280, verdict 462/462, `REVIEW.md` |
| 4 | `docs/readme-humanize-2026-12-14` — `14a109f4e46e125cb74369249c1e6a00f8b7eb0d` | `4a30eb9109a57544039b0d432b391887aa581f7a` | только `README.md` |

Все четыре source-коммита — предки HEAD (проверено
`git merge-base --is-ancestor`). Merge-базы: ветки 1–2 — `bf73c1bec`
(общий предок с базой `0b9a2004`), ветки 3 и 4 — `5c4d8672`. Конфликтов при
merge не было.

## 2. Product diff относительно `5c4d8672`

Ровно 6 product-путей (без `evidence/`), удалений нет:

```
M	README.md
M	services/addressee_resolution.py
M	services/participant_directory.py
M	services/shop_moderation_intake.py
M	services/shop_moderation_intent.py
A	tests/test_moderation_unban_banned_target_347.py
```

- Пять unban-файлов побайтно равны `bf73c1bec` (blob hashes в
  `logs/identity-ancestry.log`).
- `README.md` побайтно равен `14a109f4e` (`64e674a0...`), diff только
  документация (341+/913-), продуктовая логика не меняется.
- Все остальные product-файлы побайтно равны `5c4d8672`: `git diff
  --name-only 5c4d8672 HEAD -- . ':(exclude)evidence'` даёт только 6 путей
  выше; `git diff --diff-filter=D` пуст; rename нет.
- Промпты, owner-настройки, CSS/HTML/JS, цены/ACL/платежи не изменялись.
- Event-context (`14d5d4229`) и limits-removal (`1cd61431c`) не являются
  предками HEAD и в product-diff отсутствуют.
- Evidence-каталоги source-веток merged intact:
  `moderation-unban-fix-347` (10 файлов), `moderation-owner-ban-347-r2`
  (47), `shop-exact70-web-bu-347-r2` (192); проверено `git diff --quiet
  <source-branch> HEAD -- evidence/<dir>`.

## 3. Версия, схема, rollback

Прочитано на merged candidate (`logs/version-schema.log`):

```
APP_VERSION 2.58.347
version_contract OK
global migration head 63
SHOP_SCHEMA_VERSION 55
```

DDL/миграции в этой сборке отсутствуют; `config/settings.py`,
`plans/docs/param-registry-round1025.meta.md`, `services/database.py`,
`services/shop_store.py` вне product-diff и равны `5c4d8672`. Rollback —
code-only на deployed 2.58.346 `70a34a62` (release base `255a8d14`), без
down-migration; данные/схема совместимы.

## 4. Целевые проверки на exact merged candidate

Команды из корня worktree; Python `/scratch/oc-abvenv312/bin/python` 3.12.16,
`PYTHONPATH=$PWD PYTHONDONTWRITEBYTECODE=1`, pytest `-q -p no:randomly`.

| Проверка | Результат | Лог |
|---|---|---|
| Unban regression: `tests/test_moderation_unban_banned_target_347.py` | **11 passed**, 2 warnings (2.43s) | `logs/pytest-unban-11.log` |
| Adjacent moderation: natural_target_resolution + shop_moderation_intake + shop_moderation_intent + moderation_342_regressions + addressee_resolution | **215 passed**, 2 warnings (9.85s) | `logs/pytest-adjacent-215.log` |
| Version/schema: `assert_version_contract` + version/schema read | **OK**, 2.58.347 / 63 / 55 | `logs/version-schema.log` |
| JS shop suite: `node tests/js/shop*.js` (6 файлов, включая `shop_checkout_escape_test.js`) | **6/6 exit 0** (SHOP-*-OK) | `logs/js-shop-suite.log` |
| Syntax: `node --check web/app.js` и все `tests/js/shop*.js` | **exit 0** | `logs/node-check.log` |
| `compileall -q bot.py config services handlers web tools tests` | **exit 0** | `logs/compileall.log` |
| `git diff --check 5c4d8672 HEAD -- . ':(exclude)evidence'` | **exit 0**, 0 замечаний | `logs/diff-check-product.log` |
| `git diff --check` по всему дереву | 58 warnings только в добавленных merged evidence-логах/HTML (`pytest-all-moderation-347.log`, `served-index.html`, `served-shop.html`, `served-app.css`, `served-app.js`); product-пути чистые | `logs/diff-check.log` |
| Identity/ancestry/component hashes | все проверки YES/OK | `logs/identity-ancestry.log` |

Прочие наборы 2.58.347 (moderation 567/5 base-identical, shortfall 264,
execution 149/2 base-identical, shop UI 121 + e2e 70, JS 5/5, web 212,
prompt integrity, version-contract callers 855/37 base-identical) уже
задокументированы на неизменённом product-дереве `5c4d8672` в
`evidence/epic-lp-release-347/README.md` и независимом combined-прогоне;
product-diff этой сборки — только 5 unban-файлов + docs-only README, поэтому
переиспользуются как применимые с оговоркой, что final combined review ещё
впереди.

## 5. Соответствие ранее одобренным материалам (без новых approvals)

Это карта существующих одобрений компонентов, а не новая независимая приёмка
финального assembled candidate. Финальный независимый Reviewer оценивает
сборку отдельно.

| Изменение / компонент | Одобрение / evidence ref | Статус и привязка |
|---|---|---|
| Unban fix 347 (5 файлов + тест) | `evidence/moderation-unban-fix-347/REVIEW.md` (sha256 `f8aa5f048f1b...`), `evidence/moderation-owner-ban-347-r2/REVIEW.md` (sha256 `01f0afd4cc98...`) | **APPROVED / READY_TO_SHIP** для candidate `bf73c1be` (tree `d0c8a05c`), product fix `e7c4d68b`; 11/215/567+5 base-identical; live semantic owner ban/unban r2 109/109, 48/48, 125/125; visual 360/1024 natural-unban card/result в `evidence/moderation-owner-ban-347-r2/screenshots/` |
| README humanize/runtime facts | Ветка `docs/readme-humanize-2026-12-14` commit `14a109f4e`, файл равен merged `README.md` | docs-only, одобрена в поручении; продуктовая логика не затронута |
| Escape fix checkout (`ec74be9db`) + exact-70 re-run | `457f5b167` (`evidence/shop-checkout-escape-fix-347-review/REVIEW.md`, READY_TO_SHIP/APPROVED для `5c4d8672`); `evidence/shop-exact70-web-bu-347-r2/REVIEW.md` (sha256 `7f49621714d6...`) | **APPROVED** на exact `5c4d8672`; Escape 16/16 PW+BU, 462/462 checks; этот product уже в базе `5c4d8672` и не изменён сборкой |
| Moderation cards visual (r3 `74fcbadc`) | `68584fa8b` — `evidence/release-2.58.347-tg-visual-review/REVIEW-R2.md` (ветка `feat/living-personality-2026-12-11`) | **READY_TO_SHIP**: preview/confirm/result 360/1024, подтверждён p2 `open_period=3600`/60 мин, 240/240 PW+BU; локальный Chromium, не официальный Telegram. В дерево release-ветки не входит, product r3 уже в базе |
| CSS 320 review (`8b55a0d1`, `web/static/app.css` +7) | `evidence/shop-ui-css-320-review/REVIEW-FINAL.md` (sha256 `ad40c7411c41...`, существует только в `/workspace/adminbot`, в fetched Git refs не закоммичен; ссылка в `evidence/epic-lp-release-347/PRODUCTION-LINEAGE.md`) | **APPROVED** для `8b55a0d1`: 320 clip устранён, 390/1280 OK, Playwright; BU на exact fixed CSS не было — раскрытый prior visual gap; product CSS уже в базе |
| Release validation bundle 2.58.347 | `ffb3c7307` — `evidence/epic-lp-release-347-validation/` (ветка `feat/living-personality-2026-12-11`); release-база `5c4d8672` содержит `evidence/epic-lp-release-347/` | combined candidate/base: candidate-only failures = 0, 45 общих base-identical node ID; 15 base-only падений починены; identity/scope/rollback/lineage проверены |
| Остальные компоненты базы 2.58.347 (`70a34a62..5c4d8672`) | `evidence/epic-lp-release-347/PRODUCTION-LINEAGE.md` + `evidence/epic-lp-release-347/README.md`, `evidence/epic-lp-final-release/` | Component-level approvals и известные gaps (personality corrections без dedicated review, 60235 merge-correctness, отсутствие BU на exact fixed 320 CSS, локальный Chromium moderation) уже перечислены в PRODUCTION-LINEAGE; сборка их не расширяет и не скрывает |

## 6. Честные границы и незакрытые проверки

- Реальный Telegram-клиент, официальный WebView/Mini App, реальные Stars,
  платежи/refunds, `/paysupport` и production delivery не проверялись.
- Visual evidence moderation/shop — локальный Chromium/PW+BU на изолированных
  стендах; moderation cards — локальный Chromium, не официальный Telegram.
- Отдельный независимый browser use на exact fixed `8b55a0d1` отсутствует
  (есть Playwright); это унаследованный gap из `PRODUCTION-LINEAGE.md`.
  Текущий exact-70 re-run `5c4d8672` покрывает итоговый web/shop PW+BU.
- `evidence/shop-ui-css-320-review/REVIEW-FINAL.md`, а также некоторые
  component review-пакеты, на которые ссылается `PRODUCTION-LINEAGE.md`
  (`moderation-fix-74fc-review`, `shop-task-shortfall-fix-95f-review` и др.),
  отсутствуют в fetched Git refs этой ветки; их пути сохранены как ссылки
  prior evidence, а не как новые доказательства. CSS-review хеш снят
  read-only с существующего workspace-файла.
- Известные pre-existing падения (moderation 5, mca01 2, media 1,
  prompt-audit 1, 37 webapp/version, 9 registry) воспроизведены на базе и
  не являются регрессией сборки; подробности — в
  `evidence/epic-lp-release-347/*`.
- Deploy/push product-ветки в production не выполнялись; этот пакет —
  release assembly и подготовка remote release ref, не продуктовая приёмка.
- Финальное независимое review/acceptance собранного кандидата — за Reviewer;
  здесь новые approvals не создавались.

## 7. Файлы пакета

- `README.md` — этот отчёт.
- `logs/identity-ancestry.log` — identity, source/merge commits, ancestry,
  проверка исключённых веток, blob hashes, intact evidence, review sha256.
- `logs/product-diff.log` — product/evidence diff summary vs `5c4d8672`.
- `logs/version-schema.log` — version contract, migration head, shop schema.
- `logs/pytest-unban-11.log`, `logs/pytest-adjacent-215.log` — raw pytest.
- `logs/js-shop-suite.log`, `logs/node-check.log`, `logs/compileall.log` —
  JS/static проверки.
- `logs/diff-check.log`, `logs/diff-check-product.log` — whitespace checks.
- `SHA256SUMS` — контрольные суммы файлов пакета.
