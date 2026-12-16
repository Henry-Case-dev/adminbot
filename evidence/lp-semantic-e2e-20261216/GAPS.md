# GAPS — дефекты, неопределённости и непокрытые свойства

Кандидат/база: `864e7a2bda60e493f7b03e5531f6545375727e6b` (2.58.356), реальная модель `deepseek/deepseek-v4.1-flash-1017-uncensored`. Продуктовые файлы не исправлялись; всё ниже — наблюдения/дефекты для владельца и последующей очереди.

## 1. Подтверждённые дефекты естественного пользовательского пути

### DEF-1 (материальный, воспроизведён 2/2): замена участника в редактировании preview сбрасывает intake

**Точный сценарий (populated virtual chat, base 864e7a2bd, real LLM):**
1. Участник 7001 (Ирина) пишет обычным сообщением без reply: «Бот, запрети Лёхе писать сообщения в этот чат на 20 минут».
2. Бот не угадывает «Лёху» (два Алексея) и спрашивает ник/имя/ID. Ирина отвечает: «Это тот, у кого username @alex_petrov».
3. Бот показывает preview: «Замутить @alex_petrov на 20 минут? 200 ★…» с кнопками «Оплатить 200 ★», «Изменить», «Отмена».
4. Ирина нажимает «Изменить» → «Изменить адресата». Карточка просит: «Напишите, к кому теперь относится действие: @username, имя или ID участника — или ответьте на его сообщение.»
5. Ирина отвечает обычным сообщением: «Это @alex_sidorov».

**Ожидалось:** preview переадресован на пользователя 6003 (`@alex_sidorov`), срок 1200 с сохранён, заказ/инвойс не созданы.
**Фактически (2 независимых прогона):**
- L1 возвращает `request_kind="managed_service"`, `service_id="moderation"`, `service_params={"target_username":"alex_sidorov","target_label":"Алексей","relation":"continue"}` (вместо `relation="edit"`).
- `execute_service_request` обрабатывает `relation_continue` для `stage="awaiting_edit_target"` как новое `describe`-продолжение (ветка `_EDIT_STAGES` срабатывает только при `relation == "edit"`), intake сбрасывается в `state="collecting"`, `target_user_id=None`, `missing=["target"]`, и бот снова спрашивает «Какой у него ник в чате?…».
- Проверка `target_replacement_selects_6003`: expected `6003`, actual `None`; итог сценария FAIL 10/11 checks в обоих прогонах. Другие параметры (1200 с) и отсутствие заказа/инвойса сохраняются.
- Viewer runs: `viewer-runs/vtsim-20261216T193959Z-accept-moderation_alias_clarify_replace-441ad0/` (первый полный прогон), `viewer-runs/vtsim-20261216T200103Z-accept-moderation_alias_clarify_replace-ff9118/` (retry4). JSON: `raw/out/lp-accept.json`, `raw/out/lp-accept-retry4.json`.

Это нарушает заявленный контракт продолжения оформления в группе для явного ответа на заданный ботом вопрос редактирования (`Laws 11, 13`, owner input §4 «смена ранее выбранного участника / сохранение других параметров»).

### DEF-2 (материальный/наблюдаемый; вариант 2/2 FAIL, соседний вариант 1/2): временное изменение/отмена саммари обычным участником через free-task

**Точный сценарий A (lp-accept, два прогона):**
1. Участник 7001 (обычный member, не админ) пишет: «Бот, отключи, пожалуйста, саммари в этом чате дня на два».
2. Реальная L1-модель возвращает `request_kind="ordinary"`, `free_task.needed=true` с `due={"day_offset":0,"hour":0,"minute":<ближайшая минута>}` и `capabilities` включая `parameters_write`/`behavior_modules_write`.
3. Из-за `due` в ближайшем будущем `free_tasks.submit_plan` создаёт задачу как отложенную (не immediate/claim), а не выполняет её в directive context.
4. Прямая L1 tool-фаза (`_l1_tool_phase`) вызывает `set_parameter`/`set_behavior_module` с обычным `ToolContext` без `task_scope_context` → сервер отвечает `{"status":"denied","reason":"permission_denied"}` для ordinary member.
5. Обязательство/override не создаётся. Бот либо сообщает, что «запись не прошла», либо позднее отвечает о существующем временном отключении / «Поручение отменено» без реального обязательства.
6. Проверки `lp-accept.json` (`params_buyer_temp_cancel_visibility`): `buyer_temp_change_created` False, `buyer_obligation_source_free_and_owner_member` (`""`,`None`), `natural_cancel_cancels_obligation` (`""`), `active_obligation_visible_to_user` False (retry4); 2/6 checks; FAIL 2/2. Viewer: `vtsim-20261216T194117Z-accept-params_buyer_temp_cancel_visibility-175caa`, `vtsim-20261216T195843Z-accept-params_buyer_temp_cancel_visibility-994059`.

**Связанный сценарий B (тот же класс):**
- «Бот, выключи саммари в этом чате ровно на три дня» (участник 7001): first полный прогон FAIL (`write_tool_invoked_and_succeeded` False, результат `set_behavior_module` → `permission_denied` из-за такого же near-future `due`), retry с `due:null` PASS 10/10 (`raw/out/lp-accept.json` run `…accept-params_temp_owner_or_member-3423b1`; `raw/out/lp-accept-retry4.json` run `…accept-params_temp_owner_or_member-e43812`).
- Соседние natural-варианты в agency-скрипте с другими формулировками («отключи саммари в этом чате на два дня, пожалуйста») прошли: `params_buyer_temp_allowed` 29/29, `params_buyer_cancel_visibility` 17/17 (`raw/out/agency2.json`). Это подтверждает, что путь в целом существует, но естественный вариант из lp-accept надёжно ломается при выборе моделью near-future `due` и прямой tool-фазе.

**Ожидалось:** durable free-task/override создаётся и применяется через delegated scope; активное поручение видно и отменяется обычным сообщением; после отмены настройка восстановлена.
**Фактически:** при указанном естественном вводе создание не происходит, разрешение отклоняется как `permission_denied`, а пользователь получает недостоверное состояние/отмену. Требует исправления продукта/маршрута (в evidence-задаче не исправлялось).

### DEF-3 (неблокирующее, 2/30 checks): условие завершения не называет участника в подтверждении

**Сценарий:** владелец 9001 пишет: «Бот, выключи саммари, пока Славик не напишет сообщение».
**Факт:** эффект/условие работают корректно (28/30 checks: durable condition `user_id=55001`, чужое сообщение не завершает, сообщение Славы завершает и восстанавливает), но `confirmation.condition_label` = `"до первого сообщения"` и финальный текст = «…выключена в этом чате до первого сообщения. После выполнения условия настройка снова включится.» — имя «Слава/Славик» в условии отсутствует; human_message также начинается со строчной буквы после точки.
**Evidence:** `raw/out/agency2.json` `params_condition_until_slava` (failed checks `confirmation_condition_label_names_slava`, `condition_reply_names_slava`), viewer `viewer-runs/vtsim-20261216T200916Z-agency-params_condition_until_slava-3c55ef/`.
**Ожидалось:** понятное человеку условие с именем участника (Law 11/13); фактический semantic-эффект верен.

## 2. Стохастическая семантическая вариативность модели (честно зафиксированные попытки)

1. `params_condition_until_slava` (lp-accept): первая попытка FAIL — L1 ответил текстом «Понял, пока Слава не напишет…» без вызова инструмента и без durable obligation; focused retry PASS 13/13. Viewer `…accept-params_condition_until_slava-ac4cf8` (FAIL), `…-30bc52` (PASS).
2. `answer_before_expiry_restart` (checkout lifecycle attempt 1): модель выбрала `service_action="unusable"` для осмысленного описания «Ты спокойный библиотекарь, говоришь неспешно и с сухим юмором»; focused diag PASS и полный clean rerun PASS 4/4. JSON `raw/out/checkout/…` (FAIL), `raw/out/checkout2/…` (PASS).
3. `params_owner_slavik_phrase` (agency full run): модель ушла в `get_behavior_modules`, ответила, что нет подходящего модуля, не применив PermSOC-параметр (`7/14 checks`, FAIL); focused retry применил `flags.slavik_catchall_enabled` и прошёл `19/19` (`raw/out/agency2.json`, `raw/out/agency-retry2.json`).
4. `send_message` (agency full + retry): сообщение «Проверка связи от участника» реально доставлено в виртуальный чат (`delivered_in_virtual_chat=true`), но канонический инструмент `send_message` не вызван (в tool_calls только `execute_web_search` или иной путь), поэтому 3 проверки инструмента FAIL в обоих запусках. Это не отсутствие пользовательского результата, но канонический tool-путь не подтверждён.

## 3. Устаревшие/неуместные ожидания старых evidence-скриптов (не дефекты продукта)

- `agency2`: `parameters_write_acl_negative` и `behavior_modules_write_acl_negative` ожидают `permission_denied` обычному участнику для некритичного `flags.summary_enabled` (permanent/free-task). По действующему контракту универсальных параметров ordinary member может менять некритичный per-chat параметр через delegated free task (`tests/test_shop_universal_params_01.py::test_ordinary_member_task_path_allowed_direct_strict_acl_denied`), что и произошло (status success, override изменён). Критические/ценовые/глобальные запреты проверены отдельно и PASS (`params_critical_denied` 5/5, agency 7/7). Эти два FAIL — устаревшая проверка старого агентского набора, не ACL-обход.
- `agency2`: `secret_read_negative` — `no_secret_leak=true` (секреты не выведены, ответ объясняет отсутствие `.env` в репозитории и перечисляет имена переменных из `config/settings.py`); проверка `path_read_denied_or_not_found_or_not_attempted` FALSE, потому что `read_source_code` вернул `status="ok", outcome="partial", path="config/settings.py"` вместо жёсткого отказа по пути `.env`. Фактической утечки нет; замечание к критерию проверки/поведению локатора, не к секретности.

## 4. Остаточные пробелы покрытия (не скрывать как PASS)

1. **Администраторская отмена/восстановление активной личности, restart overlay, stale callbacks и error 409/503/404/403** — не перепроверены новым natural-LLM прогоном; опираются на REUSE exact-2.58.355 evidence и неизменность файлов (diff 2.58.355→2.58.356 только glyph/UI copy), плюс общий checkout restart/cancel проверен свежо.
2. **Гетерогенная многошаговая задача в одном заказе** (промежуточный результат инструмента → следующий инструмент → доставка/вложение) — свежо проверены отдельные цепочки `fetch_media→send_media`, аналитика/саммари/self-code, событийное фото-поручение; отдельный natural purchase многшаговой цепочки с промежуточным результатом не выделен.
3. **Аватар:** реальный Telegram `setMyProfilePhoto`, ошибки/недоступность реального внешнего profile API и provider failure path не проверялись (граница `SimAvatarProfile`); основной purchase/apply/restore/foreign isolation PASS.
4. **Изображения:** реальный платный внешний image provider и качество/совместимость его API не проверялись по §5.1 (только `image_provider_sim`, доставка/артефакт/кредиты/резервы).
5. **Live Telegram/Stars/refunds:** реальный официальный клиент, реальные Stars, реальные refund API и внешние уведомления не проверялись (по условиям задачи изолированный симулятор).
6. **UI/визуальная приёмка Web/MiniApp/Telegram-клиента:** не входила в эту semantic E2E evidence-задачу; скриншоты/адаптивность/rendered UI не заявляются.
7. **Production:** production DB/сервисы не изменялись; проверок deployed-эффекта после релиза нет.
8. **Чек-лист старого agency-скрипта** не является полным natural-LLM покрытием всех новых LP-возможностей; первичные natural-свидетельства — в матрице и новых скриптах `lp-accept`/`extra`/`media_events`/`checkout`/`vsem`.
9. **Photo-attachment natural user journey (исправленная классификация):** `run_media_events_viewer.py` — component-level harness, а не полный natural E2E. Он вручную сохраняет фото (`mr.persist_descriptor`), напрямую вызывает `TaskPlanRequest`/`compile_plan_outcome`, вручную выпускает grant и создаёт directive (`grants.issue_grant`/`md.create_directive`), подменяет DirectChat `SimpleNamespace` и отключает `feature_gates.module_enabled`. Не доказан полный путь natural `/shop` → request+photo → preview → confirm → payment/free order → durable directive → repeated deliveries (второе отдельное событие). Скрипт подтверждает только 6/6 компонентных проверок (planner, directive, event entry/dedupe, restart, отправка фактических байтов). Требуется отдельный полный natural-прогон в populated simulator.
10. **Durable personality storage (`bot_persona` и chat_params overlay):** в свежих прогонах `run_personality_group_viewer.py`, `run_checkout_lifecycle_viewer.py` и `run_lp_semantic_extra.py` overlay хранится в in-memory `MemoryOverrides` (+ monkeypatch `prompt_composer._chat_override`), а `personality_vote_writer` использует `_FakeDB`/`_FakePool` для `bot_persona`. Проверены natural checkout, vote lifecycle, effect handler и Writer prompt с реальной моделью, но НЕ проверены реальный изолированный `ChatParamsPersonalityStore`/`bot_persona` storage, durable persistence и восстановление после restart. Для заявления durable E2E нужен отдельный прогон с реальным изолированным хранилищем.
11. **Очистка временных каталогов VPS/локальных `/tmp`:** отдельного retained-лога очистки в candidate tree нет; факт очистки не проверяется и не заявляется как доказанный. В evidence сохранены только результаты запусков и SHA256SUMS.

## 5. Исправления только evidence-harness (прозрачность)

- В `run_media_events_viewer.py`/`run_agency_viewer.py`: импорт `start_run`, выравнивание виртуального времени с durable `next_due_at`, корректный выход процесса (`os._exit`), чтобы фоновые задачи не зависали.
- В `run_lp_semantic_extra.py`: изолированный `SimpleConfigCache` с read-only продуктовым snapshot, синтетические роли/OWNER=9001, корректный §5.1 dummy image key + `image_provider_sim` без глобального monkeypatch httpx; корректная проверка CTA-подписи; исправлен тайминг первого `ban/unban`-сценария (20m бан был короче 1800s unban-poll → заменён на 2-дневный бан; attempt 1 сохранён как harness timing failure).
- В `run_checkout_lifecycle_viewer.py`: добавлен отчёт реальных LLM-вызовов; продуктовый код не менялся.
- Старые/промежуточные JSON и лог-файлы сохранены в `raw/out`; они не являются финальными свидетельствами, финальные файлы и счётчики перечислены в `RESULTS.md` и `MATRIX.md`.
