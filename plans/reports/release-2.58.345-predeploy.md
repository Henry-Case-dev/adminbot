# Release 2.58.345 — predeploy evidence (moderation media-condition fix)

**Дата:** 2026-12-12 (UTC) · **Роль:** Builder (release assembly)
**Workflow task:** MODERATION-MEDIA-RELEASE-01 (parent MODERATION-COMPLETE-01 /
EPIC-LIVING-PERSONALITY), assignment token `ae36d977-b883-488d-87d8-14d4ee2ec3e0`, rev 2.
**Статус:** release candidate собран и инженерно проверен. Не запушен, не задеплоен,
live-приёмка не заявлена. Независимое ревью и DevOps-деплой — следующие шаги.

## 1. Идентичность кандидата

| Роль | Значение |
|---|---|
| Ветка | `release/2.58.345-combined` |
| Worktree | `/home/node/.local/share/opencode/worktree/76e8b5/release-2-58-345` |
| **Candidate product commit** | `d9cb8afbd428fc7118957be5d1515d32230c1bcb` (tree `a1193eb28290ae7597562d2572fb0d90699128d3`) |
| База линии / rollback | `c8465e442149cbce4c296f84bbc2d05045f873b5` (2.58.344, production) |
| Cherry-pick 1 (product fix) | `42cdb6decb2e4964a8d447c66d3c7fc38f9fc330` (parent `65eb4982a025ccb50d9a4ee2a30b68a3c75c1515`; `-x`) |
| Cherry-pick 2 (evidence) | `7bbb63b6fdf833e1e60847bfd8e1faf2ae0c4b98` (parent `42cdb6dec`; `-x`) |
| Docs-only tip | этот отчёт (коммит поверх кандидата; продуктовый код не меняет) |
| APP_VERSION | `2.58.345` |
| DDL | нет новых: global `PRAGMA user_version` = **63** (`_SCHEMA_VERSION_OBLIGATION_EFFECTS`), shop schema revision = **54**, миграций/DDL-файлов нет |
| Rollback | code-only на `c8465e442` (2.58.344); схема и данные не меняются |

База `c8465e442` — прямой предок кандидата (`git merge-base --is-ancestor` OK), дерево
на старте сборки чистое (`git status --porcelain` пуст), HEAD точно равен
`c8465e442149cbce4c296f84bbc2d05045f873b5`.

Оба cherry-pick применились без конфликтов. Патчи побайтно совпадают с ветвью
`moderation-media-condition` (`diff` пуст для обоих коммитов), т.е. перенесено ровно
одобренное изменение, без харнесс/driver-файлов (`tools/`, `virtual_sim_viewer`,
`telegram_e2e` отсутствуют в diff).

## 2. Что меняется

Единственное продуктовое изменение — одобренный фикс `42cdb6dec` в
`services/shop_moderation_intent.py` (`build_intent`), плюс детерминированный
регрессионный тест и компактное evidence.

**Дефект.** Запрос «Бот, запрети @u6003 присылать фото и видео на двое суток»: L1-план
даёт `action=mute` + `match_media="photo,video"`, специализированный intake независимо
даёт `capability=media_restrict`. `media_restrict` не имеет поля по-типового фильтра
(его смысл — весь медиа-набор, текст остаётся разрешён), поэтому `build_intent`
отклонял перенесённый фильтр `condition_not_applicable`, и оформление упиралось в
тупик (`state=collecting`, no `sp:ic`, price `null`, без заказа/эффекта).

**Исправление (граница решения `build_intent`).**
- `media_restrict` + фильтр, все токены которого — медиа-типы → фильтр поглощается
  (`match_media=""`): whole-media эффект уже блокирует каждый названный тип.
- `mute` + конечный срок + медиа-фильтр (без расписания) → capability нормализуется в
  `media_restrict`, фильтр поглощается: обычный mute заблокировал бы ещё и текст, а
  отбрасывание фильтра молча расширило бы запрос.
- Фильтр с `text` или неизвестным токеном по-прежнему завершает ход
  `condition_not_applicable`; `delete_new_messages` сохраняет формальный
  `match_media`; plain mute без фильтра не изменён.
- Сплиттер токенов — формальная нормализация enum по разделителям, не таблица фраз.
- Промпты/личность/стиль/фабрика не тронуты (`FACTORY_SET_SHA256_12` без изменений,
  ни одного prompt-файла в diff).

## 3. Точный список изменённых файлов

```
M  config/settings.py                                    (+1 −1: APP_VERSION 2.58.345 + release note)
M  plans/docs/param-registry-round1025.meta.md           (+1 −1: version pin 2.58.345)
M  services/shop_moderation_intent.py                    (+60 −3: media-filter applicability)
A  tests/test_moderation_media_condition_01.py           (+296: 6 детерминированных тестов)
A  evidence/moderation-media-condition-01/README.md      (+79)
A  evidence/moderation-media-condition-01/candidate.txt  (+12)
A  evidence/moderation-media-condition-01/pytest-before-fix.txt                 (+61)
A  evidence/moderation-media-condition-01/pytest-after-fix.txt                  (+13)
A  evidence/moderation-media-condition-01/pytest-focused-11-plus-regression.txt (+17)
A  evidence/moderation-media-condition-01/pytest-moderation-shop.txt            (+80)
A  evidence/release-2.58.345/pre-existing-failure-on-base.txt                   (+47)
```

`git diff --shortstat c8465e442 d9cb8afbd` = **11 files changed, 664 insertions(+), 5 deletions(-)**.
Никаких иных продуктовых правок: остальные файлы — тест и evidence, плюс version bump.

## 4. Версионный контракт

- Источник истины один: `config/settings.py:APP_VERSION = "2.58.345"`. В теле release-note
  добавлен блок 2.58.345, предыдущая запись 2.58.344 сохранена как `Prior (...)`.
- Пин каталога: `plans/docs/param-registry-round1025.meta.md` → `APP_VERSION: 2.58.345`
  (исторические evidence/отчёты с номером 2.58.344 не переписывались: `git grep 2\.58\.344`
  после bump даёт только release-note-историю в `config/settings.py` (`Prior ... 2.58.344`),
  `evidence/moderation-media-condition-01/README.md` (product base 2.58.344) и
  `evidence/release-2.58.345/pre-existing-failure-on-base.txt` (база проверки) — это
  исторические пометки, не действующий контракт версии).
- Тесты версии согласованностные (`tests/version_contract.py`): литерал == runtime,
  формат `MAJOR.MINOR.PATCH`, meta-пин == runtime, `web/index.html` использует
  runtime-подстановку `__APP_VERSION__`. Литерала «текущей версии» в тестах нет, поэтому
  bump не требует правок тестов. Прямая проверка: `VERSION_CONTRACT_OK 2.58.345`.
- `tests/test_release_manifest.py` / `test_deploy_identity*.py` импортируют `APP_VERSION`,
  а не пинят число.

## 5. Инженерная проверка

Python: `/home/node/.venvs/adminbot/bin/python` (3.12.16). Все прогоны на кандидате
`d9cb8afbd` (version bump не влияет на поведение, кроме контракта версии).

| Прогон | Собрано | Результат |
|---|---|---|
| `pytest -q tests/test_moderation_media_condition_01.py` | 6 | **6 passed** |
| `pytest -q tests/test_moderation_*.py tests/test_shop_*.py` | 1890 | **1889 passed, 1 failed** (pre-existing, §5.1) |
| `pytest -q tests/test_release_manifest.py tests/test_round1025_f8_registry.py tests/test_deploy_identity.py tests/test_deploy_identity_d4c.py tests/test_soul1_core_version_propagation.py tests/test_prompt_versioning_enforcement.py` | 142 | **133 passed, 9 failed** (pre-existing, §5.1) |
| `pytest -q tests/test_hotfix_round1025_cachebust.py tests/test_summary_deploy_round1026.py tests/test_scope_selector_round1025.py` | 52 | **51 passed, 1 failed** (pre-existing, §5.1) |
| `pytest -q tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window` | 1 | **1 failed** (pre-existing, §5.1) |
| `compileall services/shop_moderation_intent.py tests/test_moderation_media_condition_01.py config/settings.py` | — | exit 0 |
| `git diff --check c8465e442 HEAD` | — | clean для кода/тестов/доков; замечания trailing whitespace только внутри `evidence/moderation-media-condition-01/*.txt` (дословный захват вывода pytest из одобренного fix-коммита, байты не переписывались) |
| `git diff --shortstat` | — | 11 файлов, +664 −5 |

Дополнительно (не коммитилось, разовый прямой вызов `build_intent` с входами вне
закреплённого теста): 7/7 PASS — `media_restrict` + `sticker` → фильтр поглощён;
`media_restrict` + `"photo video"` (пробел) → поглощён; `media_restrict` + `text` →
`condition_not_applicable`; `media_restrict` + неизвестный `gif` → `condition_not_applicable`;
`mute` 1 сутки + `photo,video` → `media_restrict`; `mute` 1 сутки без фильтра → plain mute;
`mute` 1 сутки + `text` → `condition_not_applicable` (без молчаливой блокировки текста).

### 5.1 Pre-existing failures — доказано на нетронутой базе

Все падения воспроизведены на чистом `c8465e442` (отдельный worktree, без изменений
релиза); подробности — `evidence/release-2.58.345/pre-existing-failure-on-base.txt`.

1. `tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
   — `AttributeError: '_Bot' object has no attribute 'get_chat_member'` (тестовый стаб
   старше чтения moderation state). На базе: `1 failed`. Не связан с `build_intent`.
2. 9 падений `tests/test_round1025_f8_registry.py` + 1 падение
   `tests/test_summary_deploy_round1026.py::TestBounds::test_catalog_delta_zero` — устаревшие
   пины размера каталога (`assert 761 == 703`): зафиксированный снимок round1025/round1026
   ожидает REGISTRY 703, реальный каталог вырос до 761. На базе: те же `9 failed` и
   `1 failed`. Каталог в релизе не менялся.

Итог: релиз не добавляет ни одного нового падения; оба набора идентичны базе.
Тесты не ослаблялись, skip не добавлялись.

## 6. План деплоя (DevOps)

1. **Передача кандидата**: пуш non-force ветки `release/2.58.345-combined` (tip —
   docs-only отчёт) либо thin bundle `git bundle create 2.58.345.bundle c8465e442..d9cb8afbd`
   с проверкой `git bundle verify`.
2. **Хост** `192.255.209.205:/var/www/admin_bot`: `git fetch` → `git checkout -B release/2.58.345 d9cb8afbd428fc7118957be5d1515d32230c1bcb`
   (ff-only от `c8465e442`, кандидат — прямой потомок) → `git rev-parse HEAD` должен
   совпасть побайтно; `git rev-parse HEAD^{tree}` = `a1193eb28290ae7597562d2572fb0d90699128d3`.
   Если деплоится docs-tip, продуктовое дерево должно совпадать с `a1193eb28` (разница —
   только `plans/reports/release-2.58.345-predeploy.md`).
3. **Манифест до рестарта**: `venv/bin/python tools/release_manifest.py` →
   `.deploy/release.json`: `deployed_sha=d9cb8afbd…`, `version=2.58.345`,
   `previous_sha=c8465e442…`, `effect=deploy`, `dirty_tracked=false`.
4. **Рестарт**: один `systemctl restart admin_bot`.
5. **Проверка**: unit active/running, `NRestarts=0`, `ExecMainStatus=0`; локальный и
   публичный `/healthz` → 200 `{"status":"ok","version":"2.58.345"}`; `/api/status`
   (подписанный initData) → `bot.version=2.58.345`, `state=polling`; `PRAGMA user_version`
   остался 63, shop schema 54; `manage.py disk audit` + `disk cleanup --apply`.
6. **Rollback** (code-only): `git checkout -B release/2.58.345 c8465e442149cbce4c296f84bbc2d05045f873b5`
   + `release_manifest.py` + один рестарт. Схема/данные не затрагиваются: DDL нет,
   `user_version` 63, shop schema 54, пользовательские настройки и chat-override не сбрасываются.

## 7. Остаточный live-гейт (после деплоя)

Не заявлено как принятое: независимый executor обязан повторно прогнать P2/P3 на
развёрнутом кандидате с реальной настроенной LLM.

- **P2:** «Бот, запрети @u6003 присылать фото и видео на двое суток» → preview
  `media_restrict`, target `6003`, duration `172800`, price `75`, актуальный `sp:ic`,
  без `condition_not_applicable`; далее заказ/счёт/голос/эффект/ledger.
- **P3:** `media_allow` для того же участника после P2.
- Дефект-исходник: `evidence/virtual-semantic-executor-030696f` (commit `a00e2fed2`),
  P2/P3. Реальный Telegram/Stars в этой сборке не использовались; секреты не читались
  и не печатались.

## 8. Что НЕ проверено здесь

- Live-приёмка P2/P3 на production (исполнитель после деплоя).
- Независимое release-ревью кандидата (следующий шаг).
- Отсутствие всех будущих ошибок не заявляется; проверены затронутые контракты и
  существенные соседние ветви `build_intent`.
