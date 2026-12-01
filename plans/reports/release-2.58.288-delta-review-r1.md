# Release 2.58.288 — независимое дельта-ревью r1 (AR-C3 MEDIA-PRODUCE-DELIVER)

**Кандидат (product tip):** `36c3cc82b2e8f08a4709b38c4574272ebf3d9c29` (tree `459d5a2d5f917656313a8f19d0bdd464c2a9eebb`)
**Evidence/final HEAD:** `e10582249745b68bb218c40dbb0fe3cd067a977d` (tree `f5d41fb8f39550e96758e8260c8f3e74f2088ecb`)
**База / production:** `3eb6a86d00307c8480b5414d2be1fff2db2ca1fe` (2.58.287, tree `0ae036ffe06c934ceefac4e74ab798ea87ca1d03`)
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-288-arc3-d11d01b10f9f-21dc35ab`, ветка `release/2.58.288`, дерево чистое.
**Роль:** независимый read-only Reviewer. Деплой/SSH/push/product-правки не выполнялись; вердикт AR-C3 не пересматривался.
**Входы:** `plans/reports/ar-c3-review-r1.md` @ `2ddbbcbe2`; AR-C3 `d60ce1cc61e58e0425a87098f4daaae59c6af2c7`; план `action-runtime-composition-plan.md` §2.2/§3/§5; `2026-11-30-action-runtime-composition.md`.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.**

Блокирующих дефектов продукта не найдено. Сборка — ровно одобренный AR-C3 (7/7 blob-ов побайтово равны источнику; патч байт-идентичен) + version-only bump (5 файлов / 9 вхождений, обратная замена даёт base) + отчёт; внешних поверхностей (direct_chat_service, prompts, провайдеры, зависимости, DDL, `web/`) нет. Deploy разрешён, но **завершение релиза требует обязательного реального Telegram E2E в «Тестовой»** (ниже §6): локально живой Telegram не доказуем. Если E2E не проходит — code-only откат на `3eb6a86d0`.

Замечания F1–F10 — неблокирующие (два из них — точность evidence-хешей, остальные — наблюдения и унаследованные N1–N7), кроме F4, который является обязательным preflight-условием деплоя (иначе функция деградирует молча).

## 1. Состав (измерено)

`git diff --name-status 3eb6a86d0 e10582249` — ровно **13 путей** (7 AR-C3 + 5 version + 1 отчёт); удалённых путей 0; `requirements*`/`pyproject`/lock — 0; `web/` — 0; `prompts/` — 0; `media/` — 0; `migrations/` — 0.

| Тип | Путь | Источник |
|---|---|---|
| M | `services/bot_output_ledger.py` | AR-C3 |
| M | `services/image_generation.py` | AR-C3 |
| M | `services/telegram_send.py` | AR-C3 |
| M | `services/tool_router.py` | AR-C3 |
| M | `services/tool_schemas.py` | AR-C3 |
| A | `tests/test_action_runtime_media.py` | AR-C3 |
| M | `tests/test_image_generation_round1023.py` | AR-C3 (pin) |
| M | `config/settings.py` | version-only |
| M | `plans/docs/param-registry-round1025.meta.md` | version-only |
| M | `tests/test_q07_field_stats.py` | version-only |
| M | `tools/ui_mod_acl_m4b2_status_e2e.py` | version-only |
| M | `tools/ui_mod_acl_m4b3_status_e2e.py` | version-only |
| A | `plans/reports/release-2.58.288-assembly.md` | отчёт сборки |

`git diff --stat 3eb6a86d0 e10582249`: 13 файлов, +1852/−250; `+1739/−241` — AR-C3, `9/9` — версия, остальное — отчёт. `git diff --check 3eb6a86d0 e10582249` — **EXIT 0**. Ничего вне перечисленных поверхностей не изменено.

## 2. Идентичность переноса (измерено)

- Все 7 blob-ов кандидата **равны** blob-ам `d60ce1cc6`:
  `bot_output_ledger 59199dbee96c28044cbf8692cde148c848dc0f12`, `image_generation f81d39c48dc167d4db45a000cf9756b158d6e030`, `telegram_send 445d1472bd5d48d973fe5fc5eabd8c6721f2663e`, `tool_router 6d9a39f39759817d95136a47deba0d7141f7fcd6`, `tool_schemas a441c69e5a674384a2c7b200fb2d2e2e1abdfca6`, `test_action_runtime_media 898b079c8aa6b941e98d0b30966c6210d2e94c49`, `test_image_generation_round1023 dd0c2f0d168ed57e897c12238caf4851b048b0a2`.
- Base-blob-ы 6 изменённых файлов **равны** blob-ам родителя источника `728bba786`; новый тест в базе отсутствует. Дрейфа контекста нет.
- Патч продукта **байт-идентичен**: `git diff 3eb6a86d0 76480f441 -- <7 путей>` == `git diff 728bba786 d60ce1cc6 -- <те же 7>` — `True`, 115 829 B; git-blob `0445ad1a64a1e5cf7ea05d4e70c5bb9e752d86fc`.
  **Сырой** SHA-256 этого диффа — `33e3272ec642ad8bc421f4cb804d6fb72b892dfc3d45c77e69463264ee99441d`. Заявленный в отчёте сборки `9bf6dac0…` и blob `48667655…` моими стандартными вызовами (`git diff`, `--binary`, `--full-index`) **не воспроизводятся** (F2); сам факт byte-identity подтверждён напрямую и сильнее — равенством 7/7 blob-ов и прямым `p1 == p2`.
- Cherry-pick `76480f441` сохранил автора/дату источника (`Henry <henry.case.202@gmail.com>`, `2026-12-01 17:28:15 +1200`); над базой ровно 2 коммита (`76480f441` → `36c3cc82b`), merge-base с base есть.

## 3. Версия

- 5 файлов / **9 вхождений** (1+1+3+3+1), только литерал `2.58.287 → 2.58.288`; обратная замена `2.58.288 → 2.58.287` в каждом файле даёт blob, **побайтово равный base** (проверено чтением сырых байтов).
- BOM `config/settings.py` сохранён (`EF BB BF` до и после), длина файла не изменилась; `APP_VERSION = "2.58.288"` — `config/settings.py:3618`.
- Runtime: `import config.settings` → **`2.58.288`**.
- `HEAD (short)` в `.meta.md` намеренно не менялся — как в предыдущих bump-коммитах.

## 4. Тесты (мой прогон, venv проекта, из worktree кандидата)

| Набор | Результат |
|---|---|
| `pytest -q tests/test_action_runtime_media.py` | **18 passed** (3.41 s) |
| `pytest -q tests/test_asap5_image_admin.py tests/test_unified_image_request_round1026.py tests/test_image_generation_round1023.py` | **125 passed** (12.01 s), pytest EXIT 0; единственный warning — `closed 1 leaked aiosqlite connection(s)` |
| `pytest -q tests/test_action_runtime_contract.py tests/test_action_runtime_plan.py` | **86 passed** (3.75 s) |
| `python -m compileall -q` (11 Python-путей переноса/bump) | **EXIT 0** |
| `python -m tests.routes_contract --check` | `CHECK OK … соответствует web/api/routes.py`, **EXIT 0** |
| `git diff --check 3eb6a86d0 e10582249` | **EXIT 0** |

- В новом файле `skip`/`xfail` нет; удалённых тестов нет; единственная «ослабленная» строка base-теста заменена на **более строгий** упорядоченный pin: `tests/test_image_generation_round1023.py:72-114` — 19 имён канона, `:288-294` — 17 активных. Прежние 14/16 были **устаревшими уже на базе** (канон 19 существовал до AR-C3 — SELF-DIAG-01/LP-12-B), это pre-existing red, а не регрессия; исправление корректно (F10).
- Оракул независим: `_CaptureAdapter` читает реальные байты по путям (`test_action_runtime_media.py:126-135`), `_fake_send` считает фактические отправки (`:190-203`), receipt проверяется по строке БД (`:269-274`, `:749`). Неверная реализация (второй send, неверный target, отсутствие `content_ref`, двойной reserve/commit) падает.
- Полный `pytest tests` не прогонялся (как и в предыдущих механических сборках).

## 5. Продукт (код + независимый probe)

| Инвариант | Результат | Evidence |
|---|---|---|
| Артефакт существует ДО отправки | OK | `image_generation.py:2395-2484` (produce), `:2321-2366` (persist), `tool_router.py:8665-8672` (edit persist до deliver) |
| Ровно одна Telegram-отправка | OK | единственный egress `image_generation.py:2530-2537`; `telegram_send.py:169-199` (`send_photo` не изменён) |
| Receipt `content_ref=artifact:<asset_id>` + реальный `tg_message_id` | OK | `bot_output_ledger.py:200-221`, запись после send `image_generation.py:2554-2564`; `output_kind` остаётся `media_caption` (входит в `BOT_OUTPUT_KINDS`) |
| Reply/альбом: оригинальные байты в base | OK | `tool_router.py:8295-8323` (resolver), `:8416-8444` (byte-exact temp file), `:8633-8638` (base = paths[0]) |
| List-aware references, bind-dict, без «первого файла» | OK | `tool_router.py:8358-8386` (плотные индексы), `:8388-8414` (dedupe, тот же чат) |
| Ранее доставленное ботом медиа — только ledger этого чата | OK | `tool_router.py:8325-8355` + `bot_output_ledger.py:223-229`, `load_artifact_bytes` `image_generation.py:2369-2392` |
| Provider без references → честный `references_unsupported` | OK | `tool_router.py:8596-8620`, до вызова провайдера |
| Сбой send: артефакт жив, `delivery_unknown`, без повторного платного вызова | OK | `image_generation.py:2538-2552`; тесты `:499-521`, `:701-717` |
| Один reserve и ровно один commit/release; replay без send | OK | `image_generation.py:2423-2465`, `:2517/2545/2554`, `:2578-2600`; тесты `:633-697` |
| MEME-IMAGE-ONLY / image-only ход | OK | `tool_router.py:8183-8190` (`image_delivered` только при новой доставке); replay не ставит |
| Канон 19, `edit_image` 15-й, `references` опциональны | OK | `tool_schemas.py:969`, `:1331`; runtime `len(TOOL_CALLING_TOOLS)=19`, `names.index("edit_image")+1=15`, `required={prompt}` |
| Артефакт-каталог и retention | OK | `image_generation.py:2229-2234` default `<repo>/var/image_artifacts`, `:2293-2318` keep=500, `:2321-2366` fail-open |

**Независимый probe** (временный скрипт в `%TEMP%`, удалён; monkeypatch провайдера/reserve/commit, реальный `generate_and_send`/`deliver_artifact`/`persist_artifact`/`_prune_artifacts`):

```
send_count 1 opens 2
reply_target 77 sent_bytes_equal True
r1 True  555 r2 True already None
receipts 1 artifact:art_da5db072110f7487e7213ac5ba8ae7be 555 media_caption
commits [('idem-1', False)] releases []
upserts 1 generated artifact None
artifact_exists_before_prune True bytes_equal True
prune 1 -> 500
PROBE_OK
```

То есть: один send на действие, правильный reply-target, точные байты, replay без второго send, один commit с `delivery_failed=False`, 0 release, receipt с реальным id и `artifact:<asset_id>`, файл с тем же sha256, retention ограничен 500 (удаляются самые старые — это ожидаемая семантика bound, см. F3/F7).

## 6. Deploy и обязательный E2E (шаги DevOps)

> E2E — **gate завершения релиза**, а не «пожелание». Проверки и очистку выполняют агенты; отправка входа не является приёмкой.

### 6.1 Preflight (до restart)

1. SSH по правилам fail2ban (один recon-коннект, без перебора/параллельных сессий). `cd /var/www/admin_bot`; `git rev-parse HEAD` = `3eb6a86d0`; tree = `0ae036ffe…`; health = 200/`2.58.287`.
2. Получить **точный** ref `release/2.58.288` = `e10582249`; проверить ancestor `3eb6a86d0`; fast-forward; после — `HEAD=e10582249`, tree `f5d41fb8f39550e96758e8260c8f3e74f2088ecb`, `git status` — только известные untracked.
3. **Каталог артефактов (F4):** `install -d -o adminbot -g adminbot -m 0750 /var/www/admin_bot/var/image_artifacts` (или `sudo -u adminbot test -w /var/www/admin_bot/var` + `var/image_artifacts`). Проверить, что `IMAGE_ARTIFACT_DIR` не задан или указывает ровно сюда, а `IMAGE_ARTIFACT_KEEP` не задан или задан осознанно (default 500). **Не** направлять `IMAGE_ARTIFACT_DIR` в общий каталог: prune удалит всё сверх keep.
4. `systemctl restart admin_bot`; `/healthz` локально и публично = 200/`2.58.288` дважды (≥60 c); runtime `APP_VERSION=2.58.288`; unit active/`NRestarts=0`; journal — 0 новых traceback/ERROR/ImportError; `PRAGMA user_version` без изменений (миграций нет); `MCA_BOT_OUTPUT_LEDGER_ENABLED` effective **True** (иначе receipt не пишется и edit бот-медиа честно не найдёт источник); канон 19.
5. `python manage.py disk audit` + `disk cleanup --apply` (deploy-пул keep=2); свободное место в норме.

### 6.2 E2E в «Тестовой» (`chat.id = -1005778012842`, supergroup; единственный реестр — `config/test_environment.py`)

**Sender prerequisite (честно):** бот не получает собственные сообщения, а пользовательской MTProto-сессии в репозитории нет. Настоящий inbound-E2E требует члена чата: либо уже существующей авторизованной сессии/драйвера на хосте (проверить и указать), либо **двух сообщений от владельца** — это технический ввод, не QA; все проверки/очистку делают агенты. Без этого inbound-путь не воспроизводим (остаётся только in-process вызов, который не проверяет `media_target_message_id` — код DirectChat не менялся этим релизом).

**Шаги (минимум 2 платных вызова провайдера):**

1. **Direct generate.** В «Тестовой» отправить «Бот, нарисуй простой пейзаж» (прямая команда). Дождаться ответа.
2. **Reply-to-photo edit.** Ответом (Reply) на полученное фото отправить «измени: добавь закат». Это одновременно проверяет новую цепочку ledger→`artifact:<id>`→файл→`submit_edit` (`tool_router.py:8325-8355`). Альтернативно — Reply на обычное фото пользователя (проверяет `_edit_target_specs`, ранее существовавший resolver); для минимума достаточно одного варианта, предпочтителен бот-артефакт.
3. **Никаких повторов.** Внутренние attempts провайдера — baseline; дополнительных ручных повторов не делать. При технической ошибке инфраструктуры — фиксировать и решать; при продуктовом дефекте — откат.

**Pass criteria (все обязательны):**

- **(a)** Ровно **одно новое фото-сообщение** бота на generate, `reply_to_message_id` = сообщение команды; второго фото нет. Текстовое подтверждение допустимо (MEME-IMAGE-ONLY гарантирует image-only для generate, но не является критерием отказа, если фото одно).
- **(b)** Ровно **одно новое фото** на edit, reply-target = сообщение с командой редактирования; провайдер вызван один раз (один результат), дубля фото нет.
- **(c)** Ledger: `SELECT output_id, tg_message_id, output_kind, content_ref, source_feature FROM mca_bot_outputs WHERE chat_id=-1005778012842 ORDER BY output_id DESC LIMIT 4;` — по одной строке на доставку, `content_ref='artifact:<asset_id>'`, `tg_message_id` = реальный id сообщения, `output_kind='media_caption'`, `source_feature` = `image_generation`/`image_edit`; лишних строк на тот же message нет.
- **(d)** `ls -l /var/www/admin_bot/var/image_artifacts`; `sha256sum` файлов = `mca_media_assets.content_hash` для тех же `asset_id`; строки `size_variant='artifact'`, `asset_kind` ∈ {generated, edited}, `file_id IS NULL`; число файлов ≤ `IMAGE_ARTIFACT_KEEP`; `disk audit` без аномального роста.
- **(e)** `image_reservations`: на generate ровно одна новая строка, status `committed`, `delivery_failed=false`, счётчики +1; на edit новых строк нет (baseline: edit не резервирует); дублей/`reserved` по тому же ключу нет. Replay того же generate (если воспроизводим) — `already`, без send/резерва.
- **(f)** Health/version/schema/journal — как §6.1 п.4; нет всплеска `image_*` ошибок; нет роста `vision_missing_source`, привязанного к artifact-строкам (F3 — наблюдение).

**Очистка:** удалить сообщения этого E2E (оба фото и текстовые ответы бота; триггерные сообщения — если бот-админ имеет право, иначе оставить и пометить) через Bot API `deleteMessage`; удалить временные скрипты; полных копий БД не создавать. Не трогать остальную историю чата.

**Rollback:** code-only `git reset --hard 3eb6a86d0` + `systemctl restart admin_bot`; схему/данные не откатывать. Оставшиеся artifact-файлы и receipt-строки безвредны (старый код читает их только как ledger-строки, не как медиа). Проверить health/`2.58.287`/schema.

## 7. Находки

**F1 — evidence-хеш AR-C3 review не совпадает (неблокирующая, evidence).**
Ожидалось (registry/prompt): `plans/reports/ar-c3-review-r1.md#sha256=620d2ecd826d…`. Факт: blob `2ddbbcbe2` и файл в master — `a5e53a2b1b9f28d8eb4cc7388413209702a7b1ebdd871d9426e2123e31ff3dbc`, 17 807 B (raw/CRLF/CR и `git show`-патч также не дают `620d2ecd`). Содержимое отчёта цело и явно одобряет `d60ce1cc6`; продуктовый вердикт не затронут. **Действие:** Orchestrator/DevOps при записи delivery пересчитать SHA-256 на месте (как в 2.58.287) и не тиражировать `620d2ecd`.

**F2 — хеши/размеры диффа в отчёте сборки не воспроизводятся (неблокирующая, evidence).**
Ожидалось по отчёту: C3-патч `9bf6dac0…`/blob `48667655…`; полный 12-путей diff 280 879 B / `d0ecbdb6…`. Факт (сырые байты): C3-патч 115 829 B / SHA-256 `33e3272e…` / blob `0445ad1a…`; полный 12-путей 278 554 B / SHA-256 `c51a24ca…`. Вероятная причина — перекодирование пайплайна захвата (PowerShell), о чём уже предупреждало ревью 2.58.287. **Существенная identity-претензия независимо подтверждена** (7/7 blob-ов + `p1==p2`). **Действие:** пересчитать сырые хеши для delivery-записи.

**F3 — vision-backfill подхватывает artifact-строки (неблокирующая, наблюдение/ops).**
`mca_vision.backfill_sweep` выбирает все `mca_media_assets` без фильтра kind (`services/mca_vision.py:4906-4911`); artifact-строки имеют `file_id=NULL` → терминальные failed-джобы `vision_missing_source` и failed-события (`:4953-4959`). Bounded batch, без платного вызова, пользовательски не видно. **Действие:** postdeploy-наблюдение; отдельная правка — фильтр `asset_kind`/`size_variant != 'artifact'`.

**F4 — writability артефакт-каталога (обязательный preflight; иначе молчаливая деградация).**
`artifact_dir()` = `<repo>/var/image_artifacts` (`image_generation.py:2234`), запись fail-open (`:2338-2340`). Unit работает `User=adminbot`; если `var/` не writable, генерация и отправка пройдут, но файл/строка не создадутся, и последующий edit бот-фото даст `no_source_image`. Выполнить §6.1 п.3; при невозможности — не выдавать E2E (b) за пройденный.

**F5 — `bot_user_id` получает id пользователя (неблокирующая, унаследованная N1).**
`generate_and_send(..., bot_user_id=user_id)` (`image_generation.py:2600`), `_edit_image(..., bot_user_id=ctx.user_id)` (`tool_router.py:8688`). Потребители передают реальный `bot_user_id` как `speaker_uid`; влияние — только fallback-подпись/качество ledger-данных. **Действие:** передавать `getattr(bot, "id", None)` в отдельной правке.

**F6 — commit после send: crash-окно `reserved` (неблокирующая, AR-C4).**
`image_generation.py:2530-2555`: падение процесса между send и commit оставляет строку `reserved`; replay → `already` (без дубля). Двойного send/списания нет; терминальная сверка — контракт AR-C4.

**F7 — artifact write fail-open (неблокирующая, N5).** См. F4: сбой записи не отменяет производство/доставку; повторный edit позднее даст честный `no_source_image`.

**F8 — regex `load_artifact_bytes` допускает `/` и `..` (неблокирующая, N4).**
`image_generation.py:2373`; `asset_id` приходит только из внутреннего ledger (`content_ref`), модель его не задаёт; defense-in-depth, не достижимая пользователем уязвимость. Ужесточить до `^art_[0-9a-f]{32}$` в отдельной правке.

**F9 — тестовые пробелы (неблокирующие, N6/N7).** `test_edit_album...` использует одинаковые `ORIGINAL` для кадров (`tests/test_action_runtime_media.py:304`) — не поймал бы перепутанный base/reference (независимый probe с разными байтами прошёл); нет committed-теста ветки «freq-consume deny после reserve → release» (`image_generation.py:2440-2453`). Код корректен, покрытие неполное.

**F10 — base pin-тест был красным до AR-C3 (неблокирующая, гигиена).** Прежние 14/16 в `tests/test_image_generation_round1023.py` не соответствовали канону 19; кандидат исправляет на 19/17 строгим упорядоченным списком, без skip/удаления. Это не ослабление, но историческая краснота базы зафиксирована.

## 8. Честные пробелы

- Живой Telegram E2E на момент ревью не выполнялся (нет деплоя) — он обязателен на деплое (§6.2); inbound-E2E требует члена чата, см. prerequisite.
- Production `var/`/`IMAGE_ARTIFACT_DIR`/`IMAGE_ARTIFACT_KEEP` и `MCA_BOT_OUTPUT_LEDGER_ENABLED` не проверялись (нет SSH по роли) — обязательный preflight §6.1.
- Реальный PG production и `image_reservations` на нём не проверялись; reserve/commit покрыт fixture-PG тестами (fake pool, не реальный PG).
- Полный `pytest tests` не прогонялся; прогнаны назначенные наборы §4.
- `web/**` не изменялся → Playwright/Browser Use неприменимы (UI-дельты нет); пользовательский путь проверяется Telegram E2E.
- `vision_backfill` на production-данных не запускался (F3).

## 9. Итог

Сборка 2.58.288 — ровно одобренный AR-C3 (`d60ce1cc6`) + version-only bump + отчёт; скрытых изменений нет, тесты и независимый probe подтверждают produce/deliver, один send, receipt с реальным `tg_message_id`/`artifact:<asset_id>`, отсутствие двойного reserve/commit и честную квоту. Блокирующих дефектов нет. **APPROVED_FOR_RELEASE_PREPARATION**; деплой — с обязательным E2E §6.2 и code-only откатом на `3eb6a86d0` при провале. F1/F2 требуют пересчёта evidence-хешей в delivery-записи; F4 — обязательный preflight; F3 — postdeploy-наблюдение.