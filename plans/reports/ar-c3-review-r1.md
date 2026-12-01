# AR-C3 (MEDIA-PRODUCE-DELIVER) — независимое ревью r1

**Кандидат:** `d60ce1cc61e58e0425a87098f4daaae59c6af2c7` (tree `54317e3266b1eccc08e348a794d1130223156e27`)
**База:** `728bba786c06cd22ba1d2f53e1be87f769e9b688` (AR-C1)
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/ar-c3-media-produce-deliver-bece8990da79-15315161`, ветка `feat/ar-c3-media-produce-deliver`, дерево чистое, tree совпадает с кандидатом.
**Входы:** `plans/features/epic-living-personality/action-runtime-composition-plan.md` §2.2/§3 AR-C3/§5 COMP-02/03/04/13/14/17; `plans/owner_inputs/2026-11-30-action-runtime-composition.md`; AR-C2 review F1 (bind-dict не list-aware).
**Роль:** независимый read-only Reviewer. Деплой/push/SSH/product-правки не выполнялись.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION**

Контракт AR-C3 выполнен: артефакт существует до отправки, отправка ровно одна, receipt несёт реальный `tg_message_id` и `content_ref=artifact:<asset_id>`; список ссылок list-aware (включая bind-dict), чужие чаты и неподдерживаемые референсы отклоняются честно, сбой доставки сохраняет артефакт и не повторяет платный вызов, на логическое действие — один reserve и один commit/release, replay не создаёт нового списания/отправки. Блокирующих находок нет; ниже — неблокирующие замечания и честные пробелы.

## 1. Состав и ownership

`git diff --name-status 728bba786..d60ce1cc6` — ровно 7 путей, как заявлено:

- `services/image_generation.py` (+553) — `ImageArtifact`/`ArtifactProduction`, `make_artifact`, managed-файл + `mca_media_assets`, `produce_artifact`/`deliver_artifact`, `generate_and_send`-обёртка, retention `IMAGE_ARTIFACT_KEEP` (default 500).
- `services/tool_router.py` (+531) — только `_generate_image`/`_edit_image` и их helpers: `_tool_db`, `_edit_target_specs`, `_edit_bot_artifact_spec`, `_edit_reference_items`, `_edit_reference_specs`, `_prepare_edit_source`, `_edit_media_ref`, `_publish_media_outputs`.
- `services/tool_schemas.py` — только опциональное свойство `references` у `edit_image`; состав/порядок канона не менялись, `TOOL_CALLING_TOOLS` = 19 (`tool_schemas.py:1331`), `edit_image` остаётся 15-м.
- `services/telegram_send.py` — `media_message_id`/`send_photo_with_id` поверх существующего `send_photo` (единый egress), прежний `send_photo` не изменён.
- `services/bot_output_ledger.py` — аддитивный `content_ref` в `record_delivered_output` + `record_media_output` (`media_caption`, `artifact:<asset_id>`).
- `tests/test_action_runtime_media.py` (770 строк, 18 тестов) — новый.
- `tests/test_image_generation_round1023.py` — только два устаревших pin-набора.

Нет изменений в `direct_chat_service.py`, prompts/persona, других tools/schemas, провайдерах, зависимостях, DDL/миграциях. Второй реализации edit нет: единственный путь `adapter.submit_edit -> cover_style_edit.edit_image` (`tool_router.py:8635`). Новых provider/tool/dependency нет; добавлены только stdlib-импорты.

## 2. Produce/deliver контракт (код)

| Требование | Результат | Evidence |
|---|---|---|
| `ArtifactRef` существует ДО любой отправки | OK | `produce_artifact` пишет файл+строку и только потом `deliver` (`image_generation.py:2395-2485`, `:2321-2366`); edit — `persist_artifact` до `deliver_artifact` (`tool_router.py:8672-8685`). Тесты фиксируют состояние «на момент send» (`test_action_runtime_media.py:236-262, 733-748`). |
| Ровно одна Telegram-отправка | OK | единственный вызов `send_photo_with_id` в `deliver_artifact` (`image_generation.py:2532,2536`); edit использует тот же deliver. Тесты `len(sends)==1`; независимые probe — тоже. |
| Receipt с реальным `tg_message_id` и `content_ref=artifact:<asset_id>` | OK | `record_media_output` (`bot_output_ledger.py:200-221`), вызов после подтверждённой отправки (`image_generation.py:2554-2567`); тесты `:269-274, :749`. |
| reply-photo/альбом: оригинальные байты в base-путь `submit_edit` | OK | `_edit_target_specs` → `media_readiness.resolve_target_media` (`tool_router.py:8295-8323`), `_prepare_edit_source` (`:8412-8440`); тест `:257-258`; независимый probe с разными байтами по `file_id` подтвердил base=первый кадр, references=остальные в стабильном порядке. |
| Стабильные/упорядоченные references, без «первый файл побеждает» | OK | сортировка `(tg_message_id, asset_id)` (`:8317-8319`), все кадры альбома уходят провайдеру; тест `:300-306`; probe с разными байтами. |
| Ранее доставленное ботом медиа по `(chat_id,message_id)`, без чужого чата | OK | `_edit_bot_artifact_spec` через ledger этого чата (`:8325-8356`), `resolve_bot_output_by_tg` фильтрует chat; тест `:423-465`. |
| Провайдер без поддержки references → честный `references_unsupported`, без text-to-image | OK | `capabilities.references_available` (`max_input_images-1`) и отказ до вызова провайдера (`tool_router.py:8597-8621`); тест `:472-492`. |
| Сбой отправки: артефакт сохранён, `delivery_unknown`, второго вызова провайдера нет | OK | `image_generation.py:2538-2552`; тест edit `:499-521`, generate `:701-717`; probe — 1 провайдер-вызов. |
| Квота: `budget`/`shared_budget`/`freq_limit`, release без дебета | OK | deny до генерации (`:2404-2420`), freq-consume deny → release (`:2441-2452`); тесты `:567-626`. |
| Один reserve и один commit/release; replay без нового reserve/send | OK | `produce_artifact` — единственный reserve, `deliver_artifact` — единственный commit/release (`:2517,2545,2554`); `already` возвращается до deliver. Тесты `:633-697`. |
| MEME-IMAGE-ONLY / одиночная картинка как ответ | OK | `ctx.image_delivered` выставляется только при новой успешной отправке (`tool_router.py` generate-ветка; тест `:747`), replay это не делает. |

Дополнительно проверено: edit больше не берёт «первый asset сообщения» через `get_media_assets_for_message`, а использует канонический resolver; `media_target_message_id`/`reply_source_message_id` — ctx-trusted поля (AR-C1), модель их не задаёт.

## 3. F1: list-aware references

`_edit_reference_items` (`tool_router.py:8358-8386`) принимает реальный массив, `{"0":ref,"1":ref}` (bind-стиль AR-C2), одиночный MessageRef-dict; индексы обязаны быть плотными `0..N-1`, иначе честный `reference_missing` без доступа по `path[0]`. Покрыто тестом `:367-398`; независимый probe с разрывом `{"0":..,"2":..}` дал `reference_missing`, провайдер/отправка не вызваны. Кросс-чатовый reference даёт `ref_out_of_scope` до провайдера (probe + тест `:448-465`).

## 4. Retention/лимиты

`IMAGE_ARTIFACT_DIR` (default `var/image_artifacts`) и `IMAGE_ARTIFACT_KEEP` (default 500, минимум 1) — только хранение файлов (`image_generation.py:2229-2319`), не пользовательская квота и не продуктовый cap. `_prune_artifacts` удаляет только файлы своего каталога, сортировка по mtime, ошибки глушатся. Иных новых лимитов/капов в diff нет. Файлы/поведение старых путей сохранены (см. прогоны).

## 5. Test-pin обновления

Фактические старые pin-наборы в `test_image_generation_round1023.py` были **16 имён канона / 14 активных**, а не 17/14, как указано в handoff. На базе `TOOL_CALLING_TOOLS` уже содержал 19 инструментов (SELF-DIAG-01 `inspect_runtime`/`prompt_readback`, LP-12-B `search_social_sources`), т.е. старые assert были красными ещё до AR-C3. Кандидат заменяет их на точный упорядоченный список 19/17 (`:72-114, :288-294`) — это корректное обновление устаревших pin, не ослабление (порядок и имена проверяются строго). Skip/xfail/удалений тестов нет; единственная удалённая строка — `assert len(names) == 14` (заменена на 17). Новый файл дополнительно пинит `len(TOOL_CALLING_TOOLS) == 19` (`:769`).

## 6. Выполненные проверки (venv, worktree)

- `tests/test_action_runtime_media.py` — **18 passed** (6.46s).
- `test_image_generation_round1023 + test_unified_image_request_round1026 + test_asap5_image_admin + test_tool_schemas + test_mca11_tool_result_round1028 + test_action_runtime_contract` — **252 passed** (57.45s).
- `test_asap5_image_admin + test_asap5_cover_manifest_web + test_asap5_cover_prompt_manifest + test_mca22_core_round1027 + test_mca04a_provenance_round1027` — **187 passed** (16.27s).
- `test_image_daily_limit_round1026 + test_cfg02a_image_quota_ui + test_addtr_postgen + test_soul1_capability_fallbacks` — **106 passed** (10.02s).
- `python -m compileall` по изменённым модулям — exit 0.
- `git diff --check` — только CR-хвосты на добавленных строках теста; файл целиком CRLF (и в базе тоже), это существующая конвенция репозитория, не дефект диффа.
- Независимые adversarial probe (временный файл в worktree, удалён, `git status` чист): (P1) альбом с РАЗНЫМИ байтами — base/reference порядок точный, 1 отправка; (P2) bind-dict с разрывом индексов → `reference_missing`, 0 провайдер/0 send; (P3) чужой чат в reference → `ref_out_of_scope`, 0/0; (P4) unified-путь generate → receipt `artifact:<id>` с реальным message_id, 1 send, `image_delivered=True`. Все 4 passed.
- RED нового набора на базе подтверждён статически: в базе отсутствуют `produce_artifact`/`deliver_artifact`/`media_artifact`/`references`/`send_photo_with_id`, поэтому assert'ы `payload["artifact"]`, receipt и references невыполнимы.

## 7. Деплой-риск, миграции, откат

- Миграций/DDL нет: `services/database.py`/`pg_db.py` не менялись; используются существующие `mca_media_assets` (v32) и `mca_bot_outputs` (v22) + `image_reservation`. Новых таблиц/колонок нет.
- Postdeploy обязательно проверить: health/version; реальную генерацию и edit в «Тестовой» (одно фото-сообщение, reply-таргет, без дубля); строку ledger с `content_ref=artifact:<asset_id>` и реальным `tg_message_id`; существование/запись `var/image_artifacts` (или `IMAGE_ARTIFACT_DIR`), `disk audit` и `disk cleanup --apply` (keep не увеличивать без нужды); отсутствие всплеска ошибок `image_*`.
- Откат: вернуть предыдущий release-ref и перезапустить сервис; откатывать схему не нужно. Оставшиеся файлы/строки артефактов и receipt-строки безвредны (старый код их не читает как медиа сообщений). `image_reservation`-строки терминальны штатным commit/release; зависшие `reserved` — зона AR-C4.

## 8. Неблокирующие находки

**N1 — `bot_user_id` получает id пользователя, а не бота.** `generate_and_send(..., bot_user_id=user_id)` (`image_generation.py:2600`) и `_edit_image` (`tool_router.py:8688`) передают `ctx.user_id` в поле, которое остальные вызывающие ledger заполняют `bot.id`. Сейчас ни один потребитель не фильтрует по `bot_user_id`, поэтому влияние — качество данных ledger, не поведение. Рекомендация: передавать `getattr(bot, "id", None)`.

**N2 — commit после отправки.** В `deliver_artifact` commit успеха стоит после `send_photo_with_id` (`:2532 → :2554`); при падении процесса между send и commit строка остаётся `reserved` (в shared/day она учитывается, release не вызван), replay для того же ключа вернёт `already` без повторной отправки. Двойной отправки/списания нет; терминальная сверка reserved-without-commit — контракт AR-C4 (план §3). Не блокирует C3.

**N3 — vision-backfill подхватывает artifact-строки.** `mca_vision.backfill_sweep` (`mca_vision.py:4908`) выбирает все `mca_media_assets` без готового анализа, без фильтра `asset_kind`; artifact-строки имеют `file_id=NULL` и дадут терминальные failed-джобы `vision_missing_source` (bounded batch, пользовательски не видно). Рекомендация: ограничить выборку `asset_kind IN SUPPORTED_ASSET_KINDS` или исключить `size_variant='artifact'`. Стоит учесть и в postdeploy-наблюдении.

**N4 — regex `load_artifact_bytes` допускает `/` и `..`** (`image_generation.py:2372`). `asset_id` приходит только из внутреннего ledger `content_ref` (модель его не задаёт), поэтому это defense-in-depth, а не достижимая уязвимость; лучше ужесточить до `^art_[0-9a-f]{32}$`-подобного шаблона.

**N5 — fail-open записи артефакта.** Если каталог недоступен на запись, `persist_artifact` логирует и продолжает; отправка и receipt происходят, но файла нет, и повторный edit этого бот-медиа позже даст честный `no_source_image`. Требует проверки writability в postdeploy (см. §7), не блокер.

**N6 — album-тест не различает байты.** `test_edit_album_passes_base_and_all_references` использует одинаковые `ORIGINAL` для обоих кадров (`:304`), поэтому не поймал бы перепутанный base/reference. Независимый probe с разными байтами прошёл; стоит усилить committed-тест разными байтами.

**N7 — нет теста на ветку «freq-consume deny после reserve → release»** (`image_generation.py:2441-2452`). Код показывает ровно один release, но ветка не покрыта; не критично.

**N8 — расхождение в описании pin.** Handoff говорит «canon 17->19»; фактически 16->19 (active 14->17). На код не влияет, но запись должна быть точной.

## 9. Честные пробелы

Не выполнялись (вне read-only ревью и без деплоя): live E2E в Telegram «Тестовая», проверка production SQLite/PG и `image_reservation` на реальном сервере, прогон vision-backfill на production-данных. PG-путь reserve/commit проверен fixture-PG тестами, не production-PG. UI-изменений нет, поэтому Playwright/Browser Use не требовались.

## Итог

Кандидат `d60ce1cc6` соответствует AR-C3 и ownership, блокирующих дефектов не выявлено. **APPROVED_FOR_RELEASE_PREPARATION**; N1–N8 — неблокирующие follow-up/наблюдения, N3 желательно закрыть отдельной правкой vision-backfill до/сразу после релиза.
