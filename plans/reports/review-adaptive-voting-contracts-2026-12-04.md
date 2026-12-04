# Независимое review: Adaptive Voting Engine — контракты
> **r5 (кандидат `9e7884a601e3aab8769a402984a43540263c4fe4`) — итоговый вердикт: APPROVED (0 блокеров; non-blocking ниже).** R4-01/R4-02 закрыты: `BEFORE UPDATE` victim-guard и `poll_id` immutable проверены на точной схеме v55 + r5-триггерах при `recursive_triggers=OFF/ON`; прежние эксплойты и legacy-vs-legacy `UPDATE OR REPLACE` аварийны, обе строки целы; легитимные `create`/`mark_published`/`transition`/`finalize` не сломаны. Residual `INSERT OR REPLACE`/`DELETE` legacy — осознанный и ограниченный §0.3. Матрица и non-blocking — в разделе «r5 verification» в конце; r3/r4-вердикты сохранены.
> **r4 (кандидат `3a9e08a6f8035e0998f000048e2ec356d2075e58`) — итоговый вердикт: NEEDS_FIXES.** R3-01/R3-02 закрыты на проверенных INSERT/DELETE/UPDATE-путях, но остаются два воспроизводимых обхода: `UPDATE OR REPLACE` из legacy-строки (R4-01) и незащищённый `poll_id` (R4-02) удаляют v60-строку при `PRAGMA recursive_triggers=OFF`. Подробности и матрица реальных SQLite-прогонов — в разделе «r4 verification» в конце файла; r3-вердикт сохранён ниже.

> **r3 (кандидат `69cf3f4691340b85e13d2f589fa556d24c9d3d52`) — итоговый вердикт: NEEDS_FIXES.** R2-01/02/03/05/06 закрыты; **R2-04 не закрыт**: два воспроизводимых обхода DB-гарантии (R3-01/R3-02). Подробности — в разделе «r3 verification» в конце файла; предыдущие разделы — история r1/r2.

Дата: 2026-12-04. Вердикт: **NEEDS_FIXES**.
Кандидат: `plans/reports/adaptive-voting-contracts-2026-12-04.md` @ `0ce531001` (main checkout, docs-only).
Owner source: `plans/owner_inputs/2026-12-04-adaptive-voting-engine.md` (полный текст).
Grounding: `release-2-58-307` @ `0290fe3fe`; фактическая линия prepay: `feat/shop-prepay-clarify-2026-12-04` @ `2614b366e`.
Продукт, тесты и shared-планы не редактировались; коммит не создавался; runtime не запускался (review дизайна, статические утверждения сверены по коду).

## Что проверено по реальному коду

- `services/action_grants.py::_param_matches` и `_scope_reason` требуют, чтобы **каждый** ключ `scope.params` совпал с аргументами действия; `shop_grants.issue_for_order` копирует в `scope["params"]` только `quote.terms["params"]`. Вывод дизайна верен: policy ref нельзя класть в `params`; отдельный `terms["vote_policy_snapshot"]` не ломает `managed_action_gate`.
- `services/shop_votes.py::ShopVoteStore.record_ballot` делает UPSERT внутри своей транзакции, но **не проверяет `state`**; проверка `state == open` находится в `ShopVoteLifecycle.record_ballot` до вызова store. `_finish_finalizing` читает бюллетени **после** `stop_poll`; `_stop_poll` при self-close возвращает `native_total=None`. Это важно для §4.2.
- `shop_votes.intent_json` — обычная колонка (`SHOP_VOTES_DDL`), не входит в trigger неизменяемости; исполнение идёт из `vote.intent` (`_apply_moderation` -> `validate_frozen_intent`/`execute_capability`), а не из `policy_json.effect`.
- `shop_vote_lifecycle._tally` сейчас читает глобальный `vote_policy()` и `resolve_quorum`; `_finalize` — CAS `open -> finalizing`; `recover_stale` — восстановление. Для v60-строк это должно быть заменено, но старый код после rollback продолжит считать по глобальной политике.
- `shop_moderation_intent.count_eligible_voters` = `get_chat_member_count() - 1` (все участники, включая неизвестных людей/ботов), а `ChatParticipationProfile.eligible_voters` в дизайне определён как «подтверждённые люди». Это разные числа; на них одновременно опираются V2 и early completion.
- `verify_target` допускает `status=restricted` при `is_member=True`; отдельной проверки «уже под соответствующим ограничением» нет.
- `services/shop_catalog.py::build_quote` уже пишет `terms["vote_policy"]` (refund-политика) и `terms["params"]`; `OfferContext` — frozen dataclass; `build_quote` вызывается для всех товаров. Добавление `OfferContext.vote_policy` и `terms["vote_policy_snapshot"]` аддитивно возможно.
- `services/shop_moderation_intake.confirm` сейчас вызывает `start_purchase(...)` без policy; `_preview` и `preview_fingerprint` — точки расширения. `INTAKE_PRODUCTS` включает и `MODERATION`, и `PERSONALITY_VOTE`, то есть planner можно повесить на оба продукта через intake.
- `services/shop_orders.RefundScenario` не содержит `PROPOSAL_EXPIRED`; `RefundReason` тоже. Добавление сценария потребует явной ветки `decide_refund` и reason-кода.
- Текущий head миграций — v59 (`_SCHEMA_VERSION_SHOP_CLAIMS = 59`), `SHOP_VOTES_SCHEMA_VERSION = 55`. v60-план по версии корректен.
- `services/prompt_registry.py::declare_prompt` строг к метаданным; `FACTORY_SET_SHA256_12` существует. `TEXT_TASKS` — кортеж из 7 полей; предложенные записи по форме совместимы, но для `shop.vote_policy` не заданы family/scope/speech/consumers/composition_point/owner_lane/migration.
- Фактическая ветка prepay: merge-base с 307 — `ff9988199` (линия 2.58.305), сверху только два prepay-коммита (`38a0e8f1c`, `2614b366e`). `git diff release-2-58-307..feat/shop-prepay-clarify` показывает ~7918 удалений (307-функции отсутствуют в ветке). 307 уже содержит shape/lex-работы (`editable pre-confirmation`, `addressee resolution`, `replan recovery`), а не 308.

## Блокирующие находки

### AVC-01. Классы последствий занижают серьёзные действия owner §5.3

**Ожидаемо (owner §5.2, §5.3, §6, §17.2):** длительное ограничение, исключение участника, массовое удаление сообщений и бессрочный бан требуют более широкого участия, повышенного кворума/порога и достаточного времени. Серверная граница должна проверять соответствие условий характеру действия.

**Фактически (дизайн §2.3 `CAPABILITY_CONSEQUENCES`):**
- `mute > short_effect_seconds` -> `material` (кворум 3, 1/2, опрос 600–21600 с, min_open 120 с);
- `kick` -> `material`;
- `delete_new_messages` -> `material`;
- `ban` с конечным сроком -> `material`;
- `severe_irreversible` только бессрочный `ban` и «массовое удаление истории (если появится)».

То есть 24-часовой мут, исключение участника и периодическое удаление будущих сообщений могут быть приняты 3 голосами и простым большинством за 10 минут. Это прямо противоречит §5.3 и делает §17.4-кейс «выдать серьёзное действие за незначительное» частично проходимым на уровне серверной таблицы классов, а не только семантики.

**Влияние:** небольшая группа присутствующих принимает серьёзные решения; §18 «серьёзные действия требуют достаточной представленности» не выполняется.

**Требуемое исправление:** ввести зависимость класса от `capability + duration_class/effect` (banded severity или четвёртый класс); отнести `kick`, длительные мут/бан, `delete_new_messages` и массовое удаление к serious/severe; задать для них согласованные кворум/порог/время; покрыть §17.2.

### AVC-02. Нет детерминированного минимума представленности от размера чата; модель может выбрать 5 голосов для бессрочного бана в большом чате

**Ожидаемо (owner §5.3, §5.5, §6, §12, §17.4):** сервер не должен позволять небольшой группе принимать серьёзные решения; учитывать общее число участников, включая пассивных; кворум должен быть технически достижим, но не произвольно мал; при неполной статистике — консервативно.

**Фактически (дизайн §2.3 V1–V2, §2.6 `class_defaults`):** V1 требует только `quorum >= class.quorum_floor`; V2 — `quorum <= eligible_voters`, а при неизвестном `eligible` — `quorum <= class.quorum_floor` и **публикация разрешена**. `class_defaults` для `severe_irreversible` — кворум 5. Модель может предложить 5 для чата на 5000 человек; сервер примет. Для `material` — 3.

**Влияние:** бессрочный бан в большом чате может быть принят пятью голосами; при неизвестном составе — тем более. Это правило зависит от «честности» модели, а не от серверной границы; §6 «техническая достижимость» не проверяется по существу.

**Требуемое исправление:** задать owner-editable минимальную долю участия (например, от `eligible`/`participant_count`) для `material`/`severe`, а не только абсолютный floor; для `severe` при неизвестном/неполном составе — fail-closed (не публиковать), а не «floor». Явно определить, какой источник (`count_eligible_voters` или подтверждённый ростер) используется для V2, early completion и отображения. Добавить сценарии 50/5000, неполный ростер, много ботов (§17.1).

### AVC-03. Досрочное завершение недоказуемо: неизвестные/новые избиратели, изменение/отзыв голосов, гонка снимка и CAS, отсутствие проверки полноты

**Ожидаемо (owner §11.2, §10, §17.4):** закрывать досрочно только если результат действительно не может быть изменён оставшимися допустимыми голосами, с учётом изменения и отзыва ранее поданных; если окончательность не доказана — ждать штатного закрытия; не заявлять математическую необратимость.

**Фактически (дизайн §4.2):**
1. `eligible` — «зафиксированное при публикации число подтверждённых участников»; `U = max(0, eligible - V)`. Но право голоса даёт подтверждённое **членство** на момент tally, а не нахождение в «подтверждённом» ростере. Неизвестные люди и новые участники могут голосовать, но не входят в `U`. Утверждение «вход/уход делает оценку консервативнее» неверно для входа: новый участник может изменить результат.
2. Формулы «одобрение необратимо»/«отклонение необратимо» учитывают только будущих не-голосовавших, но не изменение/отзыв уже поданных голосов. Дизайн сам признаёт, что по уже поданным голосам необратимость не заявляется, однако затем закрывает опрос по этим формулам.
3. Снимок читается до CAS `open -> finalizing`; `record_ballot` проверяет `state` вне транзакции store. Голос, прошедший проверку `state=open` до CAS, может записаться после снимка; `_finish_finalizing` затем перечитывает бюллетени после `stop_poll` и включает его. «CAS — точка линеаризации» не обеспечена.
4. Перед досрочным закрытием нет проверки `native_total`/полноты; при self-close `native_total=None`, и `_finish_finalizing` пропускает проверку. Пропущенный `poll_answer` (рестарт/сеть) делает снимок неполным.

**Влияние:** возможен ранний захват результата временным перевесом; неверное закрытие при позднем/изменённом/пропущенном голосе; нарушение §11.2 и §17.4 «досрочно завершить при временном перевесе». Это блокирующий дефект контракта, а не только тестовый пробел.

**Требуемое исправление:** определить закрытый электорат либо верхнюю границу всех возможных голосующих (включая новых/неизвестных) и учитывать её; вычислять инвариант по финальному набору бюллетеней в одной транзакции с CAS, сериализованной с записью бюллетеней; перепроверять инвариант после `stop_poll`; при `native_total` неизвестном/несовпавшем — не закрывать досрочно; не заявлять необратимость, пока она не доказана; добавить RED/GREEN-тесты на change/retract, late event, new member, missed event, self-close.

### AVC-04. Неизменяемость не покрывает `intent_json` и привязку эффекта; policy можно менять в окне `publishing`

**Ожидаемо (owner §9, §17.4):** после публикации неизменяемы точный эффект, цель, кворум, порог, сроки; замена 5-минутного мута бессрочным баном после голосования запрещена.

**Фактически (дизайн §5.1 trigger, §6 таблица):** trigger `shop_votes_policy_immutable` покрывает `policy_json`, `policy_hash`, `policy_schema_version`, `opens_at`, `valid_until`, `closes_at`, `early_completion`, `min_open_seconds`. Но:
- `intent_json` — источник исполнения (`_apply_moderation` -> `validate_frozen_intent(vote.intent)`), в trigger не входит;
- `order_id`, `grant_id`, `scope_key`, `buyer_user_id`, `revision` также не защищены;
- trigger явно разрешает изменения policy-колонок при `OLD.state = 'publishing'`; `mark_published` не сверяет `policy_id`/`policy_hash` с подтверждённой policy;
- чтение policy не проверяет hash (дизайн говорит «проверенная по policy_id», но не фиксирует точку проверки).

**Влияние:** приложение/восстановление/дефект могут заменить эффект после голосования, не нарушив trigger; §9 и §17.4 «заменить тип действия» не закрыты БД-гарантией.

**Требуемое исправление:** исполнять эффект из `policy_json.effect` (или включить `intent_json` и привязку order/target в immutable trigger); разделить trigger на «policy всегда после публикации» и «временные поля только в publishing»; проверять `policy_id` при `mark_published` и при чтении; тест с прямым UPDATE под `open`/`finalizing`.

### AVC-05. Rollback небезопасен для уже открытых adaptive-опросов

**Ожидаемо (owner §9, §14):** условия опубликованного голосования неизменяемы; откат не должен менять правила подсчёта.

**Фактически (дизайн §5.3):** «откат кода на 2.58.307/308: новые колонки игнорируются... поведенческий откат безопасен». Старый `_tally` использует глобальные `vote_policy()`, `resolve_quorum`, `yes > no`; новые строки имеют непустой `policy_hash`, но старый код его не читает. Открытый adaptive-опрос с кворумом 5 и порогом 2/3 после отката будет считаться по глобальным 3 и простому большинству.

**Влияние:** откат может утвердить решение, которое по зафиксированной политике не прошло бы; нарушение §9; финансовые/административные последствия.

**Требуемое исправление:** либо перед откатом drained/expire все v60-опросы с refund, либо сохранить совместимый reader/tally для v60, либо разрешать rollback только при отсутствии открытых v60-опросов. Добавить тест «rollback при open v60».

### AVC-06. Малые беседы: существующая microgroup-политика объявлена legacy-only, а серьёзные действия в 4+ малых чатах становятся непубликуемыми

**Ожидаемо (owner §12, §15):** сохранить ранее утверждённую адаптивную механику малых бесед; не требовать заведомо недостижимого кворума; владелец сохраняет прямое действие/подтверждение; не распространять bypass на обычных пользователей; в админке есть «правила малых бесед».

**Фактически (дизайн §2.6, §2.3, §6):**
- `shop.votes.microgroup_owner_confirmation`, `adaptive_quorum`, `poll_seconds`, `quorum` объявлены «сохраняются и читаются только как legacy/`fixed_legacy`; новые опросы используют policy»;
- при этом §2.3/§6 ссылаются на «ранее утверждённый owner-confirmation» для микрогруппы;
- `class_defaults` для `severe` имеет floor 5; в чате из 4 участников (owner + бот + 2 человека; `is_microgroup` по `participant_count <= 3` — false, eligible=3) серьёзное действие `quorum_floor > eligible` -> `unpublishable`; владелец-инициатор тоже не получает direct-путь;
- отдельного ключа «правила малых бесед» в §2.6 нет.

**Влияние:** adaptive-режим молча отключает существующую microgroup-политику; в малых, но не ≤3 чатах владелец не может провести серьёзное действие; нарушение §12/§15.

**Требуемое исправление:** сделать `decision_mode=microgroup/owner_confirmation` частью v60-policy и серверного решения (не legacy), сохранить owner-настройку и добавить её в §2.6; определить поведение для 3/4+ и `eligible < class floor` (owner direct/confirmation либо достижимые условия); тесты §12.

### AVC-07. Нет минимальной стратегии уведомления для серьёзных решений; CAS `notified_at` до отправки теряет уведомление при сбое

**Ожидаемо (owner §7.3, §7.5):** для исключения/бессрочного бана — более широкий охват, уведомление известных, адресата; уведомления идемпотентны, восстанавливаются после рестарта, не теряются.

**Фактически (дизайн §2.5, V10):** V10 проверяет только доступность стратегии/прав; модель может выбрать `none` или `recently_active` для `severe_irreversible`, и сервер примет. Нет классового минимума `known_members`/`broad_chat`/`pin`/`reminder`. `notified_at`/`reminded_at` выставляются CAS-ом **до** отправки; падение после CAS оставляет `notified_at` non-null, а «незавершённая отправка (`notified_at IS NULL`) повторяется» уже не срабатывает.

**Влияние:** бессрочный бан может быть опубликован без широкого уведомления; уведомление/напоминание теряется при сбое; §7.3/§7.5.

**Требуемое исправление:** детерминированный минимум стратегии по классу (с учётом прав/настроек); outbox/claim-состояние (`pending/sent/failed`) с retry и идемпотентным ключом, `notified_at` — только после успешной отправки; тесты crash-between-claim-and-send, restart, cancel-before-reminder.

### AVC-08. Нет матрицы приёмки §17.1–§17.5; ACCEPT-01 не доказывает обязательные сценарии

**Ожидаемо (owner §17, §19):** обязательные сценарии активности, тяжести, уведомлений, манипуляций и жизненного цикла; существующая симуляция/управляемое время/PollAnswer; живые проверки в «Тестовой»; Reviewer независимо проверяет.

**Фактически (дизайн §7.1):** ACCEPT-01 описан как «расширяет `tests/support/vote_simulation.py` (planner-seam + профиль), не создаёт второй harness; живые проверки — gateway». Нет перечня §17.1 (50/5, 50/25, низкая активность, пассивные, ночь/день, новая беседа, неполный ростер, много ботов, малая), §17.2 (5 мин/час/сутки, удаление, периодическое удаление, длительное ограничение, kick, бессрочный бан, личность), §17.3, §17.4 (все 10 манипуляций), §17.5 (18 исходов). Нет oracle для AVC-01–AVC-04.

**Влияние:** builders не имеют контракта проверки; обязательные owner-сценарии могут быть не покрыты; green pytest не будет доказательством.

**Требуемое исправление:** приложить к контракту test matrix: сценарий §17.x -> слой (unit/integration/simulation/controlled clock/live Test chat) -> точный ожидаемый результат/refund/side effect; включить контрпримеры AVC-01–AVC-04; для UI — Playwright + Browser Use.

## Обязательные, но не самостоятельные release-блокеры

### AVC-09. В профиле/входе нет «текущих активных голосований» (owner §3)

Дизайн §2.1 не содержит поля active votes; §2.2 input содержит `active_services`, но не активные голосования. V12 проверяет конфликт только после планирования. Нужно добавить в профиль/вход `active_votes` (vote_id, target/scope, opens/closes) из существующего `ShopVoteStore.open_for_scope`; иначе модель не может выбрать условия с учётом идущих голосований, а §3 не выполнен.

### AVC-10. Нет явной матрицы §14; часть исходов не имеет контракта

Дизайн §5.5/§6 упоминает refund/cancel, но не даёт матрицу 14 исходов owner §14. В частности, `verify_target` разрешает `restricted`+`is_member` и `execute_capability` может продлить ограничение; «конфликт с другим действием» закрыт V12 только для второго голосования по той же цели, а не для активного ограничения/директива; `PROPOSAL_EXPIRED` добавлен как `RefundScenario`, но без `RefundReason`. Нужна таблица: исход -> обработчик -> refund scenario/reason -> состояние order/vote -> тест.

### AVC-11. §16 «текущее количество действительных голосов» подменено счётчиком бюллетеней

Дизайн §2.7: live — «только счётчик durable-бюллетеней»; это не «действительные голоса» (без membership/валидности). Нужно admin-only on-demand подсчёт с проверкой членства либо явное разделение `recorded`/`valid` и отображение valid; иначе обязательное поле §16 отсутствует.

### AVC-12. Последовательность: фактическая ветка 2.58.308 не базируется на 307; конфликтная карта неверна

Фактически `feat/shop-prepay-clarify-2026-12-04` @ `2614b366e` имеет merge-base `ff9988199` (2.58.305) и только два prepay-коммита; 307 уже содержит shape/lex (`editable pre-confirmation`, `addressee resolution`, `replan recovery`), а diff 307..prepay показывает ~7918 удалений. Дизайн §7.2 называет 308 «shape+lex+prepay» и §7.3 приписывает 308 изменения `prompt_registry.py`/prompt-тестов (это изменения 307), при этом не перечисляет затронутые prepay-файлы: `services/shop_panel.py`, `services/shop_panel_store.py`, `services/shop_task_plan.py`, `bot.py`, `handlers/shop.py`, `handlers/shop_panel.py`. Вывод: сериализовать voting за 308 — правильно, но сначала 308 должен быть rebased/merged на 307; иначе деплой/мерж откатит 307. Исправить базовую линию, конфликтную таблицу и порядок: 307 -> rebase prepay на 307 (или merge 307 в 308) -> 308 -> children.

### AVC-13. Для `shop.vote_policy` не заданы обязательные метаданные `declare_prompt`; consumer `shop.vote_proposal` не в карте

`declare_prompt` требует `family`, `scope`, `speech`, `consumers`, `composition_point`, `owner_lane`, `migration`; для `shop.vote_policy` дизайн называет только id. Для `shop.vote_proposal` указан consumer `services.shop_vote_present.py:compose`, но файл не входит в reuse map/список изменяемых файлов. Нужно зафиксировать обе декларации, `FACTORY_SET_SHA256_12`/`FACTORY_REVISION_SEALS`, ожидания `tests/test_evol018_prompt_audit.py`.

### AVC-14. Для `severe_irreversible` не зафиксирован default `early_completion_allowed=false`

Таблица §2.3 говорит «только по инварианту», глобальный `early_completion.enabled=true`; `class_bounds.severe.early_completion_allowed` не задан. Для §11.2 (серьёзные — достаточное время) default должен быть `false`; включать только явной owner-настройкой. Иначе бессрочный бан может закрыться досрочно при выполнении инварианта, который сам по себе недоказан (AVC-03).

## Что дизайн закрывает корректно

- `_param_matches`/`issue_for_order`: policy в отдельном `terms["vote_policy_snapshot"]` не ломает `managed_action_gate`; это подтверждено кодом.
- `ApprovalThreshold.holds`: целочисленное сравнение `yes*den > num*valid`; 50% при `strictly_greater` не проходит; кворум и порог независимы; `num==den` при strict отвергается. §10 в этой части корректен.
- Аддитивная v60-схема (14 ALTER + 2 индекса + 2 триггера, 0 таблиц) по составу правдоподобна и минимальна; legacy-строки с `policy_hash=''` остаются на старом пути; forward-деплой in-flight legacy-опросов не пересчитывает.
- §17.4-кейсы `quorum=1`, «бессрочный бан за секунды», смена кворума/продление, подмена цели, обход через Action Router: в 307 нет второго model-callable moderation-пути (`restrict_chat_member`/`ban_chat_member` вызывает только `shop_moderation_intent.execute_capability`; `AUTH_MODERATION` не назначен tool-классу), поэтому заявление дизайна статически согласуется с кодом; тест на bypass всё равно обязателен.
- Нет второго store/LLM-клиента/симуляции/планировщика; профиль — read-only агрегатор; активность не меняет вес голоса; оплата не даёт голосов; личность не меняет числа.
- §15 default adaptive ON, §16 admin-only detail, §17.6 Test chat, Playwright + Browser Use — в дизайне заявлены; §19 не перекладывает тестирование на владельца.

## Неблокирующие замечания (исправить в ходе реализации)

1. `typical_first_vote_seconds`/`typical_turnout`: legacy-бюллетени получают `first_cast_at=0`; нужно исключать 0 и определить N последних голосований/знаменатель eligible на момент каждого прошлого опроса.
2. `PROPOSAL_EXPIRED` — только `RefundScenario`; нужен `RefundReason` (или явное отображение на `SERVICE_NOT_DELIVERED`) для ledger/наблюдаемости.
3. `_apply_personality` берёт `now` до `persona.read/write` для `role_until`; owner §13 требует отсчёт от фактического применения — обновить `now` после записи (для moderation уже есть `send_now`).
4. `shop_vote_events.detail` обрезается до 500 символов; «сырой текст — в events» не гарантирует полный raw output; если он нужен, хранить в `policy_json`/отдельном поле.
5. `ALTER TABLE ... ADD COLUMN` без `IF NOT EXISTS`; «идемпотентность» обеспечивается только guard/миграционным шагом — зафиксировать это в контракте, чтобы повторный прогон DDL не падал.
6. `policy_schema_version` дублирует версию в JSON; оставить только если нужен для миграции/диагностики; иначе убрать из минимального набора.
7. `preview_fingerprint` с `policy_id` должен быть обновлён во всех вызовах (`_preview`, `confirm`, `refresh_preview`, `edit_field`), иначе старая карточка может подтвердить невидимую policy.

## Итог

Контракт в текущем виде **не готов к запуску builders**: severity-модель не соответствует owner §5.3, серверная граница представленности зависит от модели, early completion недоказуем, immutable-эффект не защищён, rollback меняет условия открытых опросов, малые беседы и уведомления имеют функциональные пробелы, а приёмка §17 не оформлена. Исправить AVC-01–AVC-14 (AVC-09–14 — до старта builders; AVC-01–08, 12 — блокирующие) и повторно проверить точный кандидат.

---

# r2 verification (candidate `a79961fba`)

Дата: 2026-12-04. Вердикт r2: **NEEDS_FIXES**.
Проверен точный кандидат `plans/reports/adaptive-voting-contracts-2026-12-04.md` @ `a79961fba`; r1 review @ `2ab5e10aa`; owner source и `release-2-58-307` @ `0290fe3fe`. Продукт/тесты не менялись, коммит не создавался.

## Статус находок r1

| ID | r1 | r2 | Комментарий |
|---|---|---|---|
| AVC-01 | blocking | **closed** | 4 класса; `kick`, конечный `ban`, `delete_new`, `mute > 1h` — serious; бессрочный `ban`/личность — severe (§2.3). |
| AVC-02 | blocking | **partial** | Арифметика `required=max(floor, ceil(eligible×share))` верна; 5 000 → serious 250, severe 500; 5 голосов не проходят. Но «неполный/неизвестный ростер» не сходится с V2: см. R2-01. |
| AVC-03 | blocking | **partial** | Early выключен, validator/V7, `EARLY_COMPLETION_SUPPORTED=False`; но остаются `finalize_vote`, drain и self-close tally: R2-02/R2-03. |
| AVC-04 | blocking | **partial** | UPDATE-trigger закрывает `policy_json/hash/intent_json/linkage`; но `DELETE`/`INSERT OR REPLACE`, `mark_published` hash-write и quote-check: R2-04. |
| AVC-05 | blocking | **partial** | Gate и drain добавлены; drain не state-specific и может рано финализировать open: R2-03. |
| AVC-06 | blocking | **partial** | 4-участника: serious required=5 > eligible=3; creator → owner_direct, обычный → unpublishable; обычный не получает unilateral. Неизвестный ростер — только `None`; partial roster не fails: R2-01. |
| AVC-07 | blocking | **mostly closed** | Классовый минимум и outbox `pending/sending/sent/failed`; остаётся duplicate-window после send-before-mark и moderate-min в тихом чате: R2-05. |
| AVC-08 | blocking | **partial** | Матрица §17.1–§17.6 полная по покрытию, но три oracle неверны/слабы: R2-01/R2-02. |
| AVC-09 | required | **closed** | `ActiveVoteRef`/`active_votes` в профиле и planner input; V12. |
| AVC-10 | required | **closed** | 15 исходов §14, `PROPOSAL_EXPIRED/ALREADY_RESTRICTED/ACTION_CONFLICT`, `existing_restriction_state`. |
| AVC-11 | required | **closed** | `valid_count` admin-only membership-validated; `recorded_count` отдельно. Остаётся bounded-оговорка: R2-06. |
| AVC-12 | blocking | **closed, с поправкой review** | См. R2-07: r2 прав, что 307 не содержит shape/lex; мой r1 вывод был частично неверен. Prepay rebase остаётся обязательным. |
| AVC-13 | required | **closed** | Точные `declare_prompt` для `shop.vote_policy`/`shop.vote_proposal`, consumer/файл в карте, seals/audit. |
| AVC-14 | required | **closed** | `early_completion_allowed=false` для всех классов; validator V7. |

## Арифметика r2 (проверено)

`required = max(floor, ceil(eligible × share_ppm / 1_000_000))`, `eligible = count_eligible_voters()`.

| eligible | light | moderate 1 % | serious 5 % | severe 10 % |
|---|---:|---:|---:|---:|
| 50 | 2 | max(3,1)=3 | max(5,3)=5 | max(7,5)=7 |
| 100 | 2 | 3 | 5 | 10 |
| 1 000 | 2 | 10 | 50 | 100 |
| 5 000 | 2 | 50 | 250 | **500** |
| 10 000 | 2 | 100 | 500 | 1 000 |
| 3 (4 участника) | 2 | 3 | **5 > 3 → small-chat** | **7 > 3 → small-chat** |

5 000-чат, бессрочный бан 5 голосами: V1 требует 500 → отказ. 24h mute 3 голосами: serious требует 5 → отказ. 4-участника (owner+bot+2 humans, eligible 3): owner-creator → `owner_direct`; обычный → `unpublishable`; unilateral ordinary нет. Это закрывает арифметическую часть AVC-01/02/06.

## Остаточные блокеры r2

### R2-01. Partial roster / new chat не дают `electorate_unverified`, хотя §17.1 и §2.3 это обещают

**Где:** r2 §2.1 (`eligible_voters = count_eligible_voters`, `confirmed_people` «только качество данных»), §2.3 («serious/severe при неизвестном составе — fail-closed»), V2 (`serious/severe требуют известного eligible; иначе electorate_unverified`), §17.1 (строки «неполный ростер» и «новая беседа без истории» → `serious/severe electorate_unverified`; «неполный ростер» → `confirmed_people < eligible`).

**Факт:** `count_eligible_voters()` = `get_chat_member_count() - 1`. Он возвращает число и при неполном `users_meta`; `confirmed_people < eligible` — это не `eligible is None`. V2 не содержит проверки `data_quality`/`confirmed_people`; следовательно, в чате с известным member count, но неполным ростере, serious/severe **публикуются** (required 5/10 %), а не fail-closed. То же для «новой беседы без истории»: `data_quality=unknown`, `eligible` известен → V2 пропускает. Acceptance-строки §17.1 не могут пройти на реализации V1–V15; builder получает противоречие.

**Влияние:** AVC-02 не закрыт в части «serious/severe refused when electorate is unverified»; §5.5/§7.4 (явно учитывать неполноту) не реализованы; §17.1 oracle ложный.

**Исправление:** либо добавить в V1/V2 явный completeness-gate для serious/severe (`data_quality`/`confirmed_people/eligible` порог, owner-editable, с понятным `electorate_unverified`), либо убрать fail-closed из §17.1 и честно записать, что member count — достаточный electorate, а неполный ростер влияет только на уведомления. Один из двух вариантов должен быть зафиксирован до builders.

### R2-02. `finalize_vote` и self-close обходят «early only at closes_at»; self-close test не RED против r1

**Где:** r2 §4.2 (`EARLY_COMPLETION_SUPPORTED=False`, validator V7, «lifecycle никогда не закрывает досрочно»), §4.3 (`native_total mismatch → incomplete_ballots`), §17.4 (AVC-03 self-close: «tally по durable; no false approval/early»), §17.5 («раннее disabled → нет закрытия до closes_at»).

**Факт:**
- `ShopVoteLifecycle.finalize_vote(vote_id)` — публичный метод; в 307 он напрямую вызывает `_finalize` без проверки `now >= closes_at`. Production worker использует `finalize_due`, но simulation/tests и будущие admin/API-вызовы могут закрыть open-опрос досрочно. Контракт не требует guard.
- Self-close: при `native_total=None` (`_stop_poll` self-closed) `_finish_finalizing` пропускает проверку native total и tally-ит durable бюллетени. Если `poll_answer` был пропущен (рестарт/сеть), локальный tally неполон, но может одобрить. R2 §4.3 говорит «mismatch → incomplete_ballots», но `None` — не mismatch; §4.2 proof говорит `native_total == recorded` до объявления, а §17.4 oracle разрешает tally. Это внутреннее противоречие.
- Тест «self-close» в таком виде пройдёт и на r1 (r1 тоже tally-ил durable при None), то есть не является RED/GREEN-доказательством и не проверяет исправление.

**Влияние:** остаётся путь досрочного/неполного закрытия и ложного approval; owner §10/§11.2/§14; AVC-03 не закрыт полностью.

**Исправление:** (1) в `finalize_vote` для v60 добавить `if now < closes_at: return False` (или сделать метод test-only и не считать production-путём); (2) при `native_total is None` не объявлять approval — `incomplete_ballots`/`outcome_unknown`/attention, либо восстановить total из `poll` update; (3) self-close test должен проверять именно отказ/attention, а не tally-by-durable; иначе он не RED против r1.

### R2-03. `votes drain --v60` — это путь досрочного закрытия; refund-семантика неполна

**Где:** r2 §5.3 (drain: «финализировать по v60-policy либо отменить с refund (`PROPOSAL_EXPIRED`/`BUYER_CANCELLED`/`ADMIN_EMERGENCY_STOP`)»), §9.1 (rollback gate), §17.5 (rollback open v60 → gate/drain).

**Факт:** «финализировать по v60-policy» для `state='open'` — это закрытие до `closes_at`, то есть early completion, которое r2 запретил; оно может одобрить частичную явку. `BUYER_CANCELLED` — сценарий покупателя, а drain — системная операция; `PROPOSAL_EXPIRED` — неверный reason для открытого опроса. Нет state-specific матрицы: `publishing` (poll не отправлен), `open` (нельзя early finalize), `finalizing` (доделать), `approved`/`executing` (execute/refund/attention). Gate `policy_hash<>''` пропускает повреждённую v60-строку с `policy_schema_version=60` и пустым hash; старый код после rollback посчитает её legacy.

**Влияние:** rollback может рано закрыть/одобрить open v60 или оставить v60 вне gate; owner §9/§11.2/§14; AVC-05 не закрыт.

**Исправление:** state-specific drain matrix: open/publishing → cancel + full refund with a **system** reason (new `ROLLBACK_DRAIN`/`ADMIN_EMERGENCY_STOP`), not buyer; finalizing → complete; approved/executing → execute if safe or refund/attention; no early finalize of open. Gate: `policy_schema_version >= 60 OR policy_json <> '' OR policy_hash <> ''`. Tests for each state.

### R2-04. Immutability: UPDATE закрыт, но `DELETE`/`INSERT OR REPLACE` и quote-check не закрыты; `mark_published` hash-write противоречит trigger

**Где:** r2 §2.5 (triggers; «policy/intent/linkage пишутся только INSERT»; `mark_published пересчитывает policy_hash ... сверяет с policy_id`; `load_verified_policy` сверяет hash), §5.1 DDL.

**Факт:**
- `shop_votes_policy_immutable` — `BEFORE UPDATE OF ...`; `DELETE` и `INSERT OR REPLACE` не защищены. Замена строки на новую policy с новым self-consistent hash не нарушит trigger; `load_verified_policy` проверит только hash, но не `policy_id` в `order.quote.terms["vote_policy_snapshot"]`, поэтому подмена эффекта после публикации остаётся возможной при recovery/DB-замене.
- `mark_published` «пересчитывает policy_hash»; trigger `UPDATE OF policy_hash` при `OLD.policy_hash <> ''` даст `RAISE(ABORT)`. Если это запись, а не проверка, публикация всегда падает; §2.5 сам говорит «пишутся только INSERT». Нужно явно: `mark_published` только **читает/сверяет** hash, не пишет.

**Влияние:** заявление «immutable» неполно; возможна подмена эффекта; неоднозначность hash-write ломает реализацию.

**Исправление:** добавить `BEFORE DELETE`/`BEFORE INSERT OR REPLACE` (или `load_verified_policy` сравнивает `policy_id` с quote-снимком и `order_id`/`grant_id`); зафиксировать, что `mark_published` hash не пишет; тест DELETE/REPLACE и hash-write.

### R2-05. Уведомления: duplicate-window после send-before-mark и moderate-min в тихом/новом чате

**Где:** r2 §2.6 (outbox: `sending` stale reclaim; `possible_duplicate`; таблица min для moderate=`recently_active`; `require_minimum`), §2.7 (`shop.votes.notify.require_minimum` описан как «Не публиковать serious/severe без минимума»).

**Факт:**
- Если send успешен, но `state='sent'`/`sent_at` не записаны (crash), reclaim `sending` после `claim_stale_seconds` повторит массовое упоминание; `possible_duplicate` только логируется. Owner §7.5 требует «отсутствие повторных одинаковых массовых упоминаний».
- `require_minimum` текст говорит только serious/severe, но таблица задаёт минимум для moderate (`recently_active`); в новом/тихом чате 0 получателей → `notification_unavailable` и moderate-опрос не публикуется. Owner §5.5/§7.1 «система должна работать при недостаточной статистике»; это скрытое ограничение, если не оговорено.

**Влияние:** редкий дубль mass mention; moderate в тихом чате может быть заблокирован; AVC-07 не полностью закрыт.

**Исправление:** выбрать at-most-once для массовых упоминаний (stale `sending` → `failed`/admin attention, без авто-повтора) либо явно принять duplicate-window у владельца; для moderate задать fallback (`none`/`known_members`) или ограничить `require_minimum` только serious/severe, с тестом нового/тихого чата.

### R2-06. `valid_count` «bounded» без точной семантики (неблокирующее, но §16)

`valid_count` должен быть точным либо явно `truncated`/paginated; «bounded по числу бюллетеней» без границы/условия может занизить «текущее количество действительных голосов» (owner §16). Указать точный предел, основание и поведение на границе; иначе это скрытый лимит.

### R2-07. AVC-12: поправка к моему r1-выводу

Мой r1-тезис «307 содержит shape/lex» **неверен**. Проверено: `release-2-58-307:services/direct_l1.py` не содержит `delivery_shape`/`reply_to_part`/`request_kind`; `release-2-58-307:services/response_extent.py` содержит `explicit_separate_messages`; shape/lex-ветки имеют merge-base `f892c0358` (2.58.305); `release-2-58-308` @ `9ac527699` — merge `8fcc95279` (307) + `ec0adb85d` (lex), то есть **308 базируется на 307 и содержит shape/lex**. Моя формулировка «308 305-based» была верна только для prepay-ветки (`feat/shop-prepay-clarify`, merge-base `ff9988199`), не для release-308. R2 §9.2 прав: prepay rebase на 307 до сборки 308; порядок 307 → rebase prepay → merge в 308 (shape/lex уже в 308) → дети. Пункт о необходимости rebase prepay остаётся.

## Итог r2

Закрыты: AVC-01, AVC-09, AVC-10, AVC-13, AVC-14; арифметика AVC-02; UPDATE-часть AVC-04; gate/часть AVC-05; 4-участниковый small-chat AVC-06; классовый минимум AVC-07; базовая матрица AVC-08; AVC-12 (с поправкой review).

Остаются блокеры: **R2-01** (partial/new electorate vs V2/oracle), **R2-02** (`finalize_vote`/self-close), **R2-03** (drain early/refund), **R2-04** (DELETE/REPLACE/quote/hash-write), **R2-05** (duplicate-window/moderate-min), плюс **R2-06** (valid_count bounded, неблокирующее). До их исправления r2 не является acceptance-контрактом.

Отдельно: `EARLY_COMPLETION_SUPPORTED=False` — **заявленное** сужение owner §11 (раннее завершение в v1 не поддерживается). Оно обосновано Bot API (закрытый электорат/revote/pre-close total) и допускается owner §11.2 «при необходимости дождаться штатного завершения», но §11.1 в v1 не поставлен; это нужно явно записать как deferred capability, а не как выполненное требование. Скрытым лимитом это не является, поскольку основание/область/поведение указаны.


---

# r3 verification (candidate `69cf3f4691340b85e13d2f589fa556d24c9d3d52`)

Дата: 2026-12-04. Вердикт r3: **NEEDS_FIXES**.
Кандидат: `plans/reports/adaptive-voting-contracts-2026-12-04.md` @ `69cf3f4` (docs-only; продукт, тесты, миграции не менялись). Предыдущий review r2: `1b2eefd2a`; r3 отвечает на R2-01…R2-06 (§0.1).
Owner source: `plans/owner_inputs/2026-12-04-adaptive-voting-engine.md` (полный текст, §4.2/§17 сверены).
Grounding: `release-2-58-307` @ `0290fe3fe`. В `master` (этот docs-коммит) модулей `services/shop_vote*.py` нет; все ссылки на код ниже — из 307, как и заявлено в шапке контракта.

## Независимо проверено (код, а не декларации)

| Что | Факт в 307 |
|---|---|
| R2-02 guard | `ShopVoteLifecycle.finalize_vote` — публичный метод, вызывает `_finalize` без проверки `closes_at`; `_stop_poll` при self-close (`stopPoll` бросил, `now >= closes_at`) возвращает `total_voter_count=None`; `_finish_finalizing` при `None` пропускает `native_total != recorded` и делает tally. r3 §4.3 закрывает это guard-ом/grace; oracle §17.4 «self-close» теперь RED против r1. **R2-02 закрыт.** |
| R2-01 источники | `users_meta` — per-chat (`PRIMARY KEY (chat_id,user_id)`), заполняется по сообщениям (`touch_user_meta`); `get_active_participants` — `smart_messages(chat_id,timestamp)`; `count_eligible_voters` = `getChatMemberCount-1`; `get_chat_administrators`/`get_chat_member` реально используются (`fetch_chat_owner`, `verify_target`). `confirmed_people`/`identity_coverage`/`roster_quality`/gate §2.1/§2.3/V2 опираются на существующие источники. **R2-01 закрыт** (оговорки ниже). |
| R2-03 drain | Gate §5.3 включает `policy_schema_version>=60 OR policy_json<>'' OR policy_hash<>''`; matrix полная (publishing/open/finalizing/approved/executing/повреждённая v60/терминальные/legacy), open не tally-ится; `ROLLBACK_DRAIN` FULL + STOP; `ADMIN_EMERGENCY_STOP` отдельно. `RefundScenario`/`RefundReason` допускают аддитивное расширение (`shop_orders`). **R2-03 закрыт.** |
| R2-04 триггеры | В реальном SQLite (схема v55 + триггеры §5.1) same-vote_id `INSERT OR IGNORE/REPLACE/UPSERT`, `DELETE`, `UPDATE policy` и повторная запись timing дают `RAISE(ABORT)`; legacy `OR IGNORE` не ломается. **Но REPLACE по другому unique-ключу и `UPDATE vote_id` проходят — R3-01/R3-02, R2-04 не закрыт.** |
| R2-05 notify | Чанкование 4096/бюджет 3800; outbox по чанкам; `mention_batch` at-most-once (stale sending → failed+attention); plain bounded retry; FloodWait `next_attempt_at`; pacing ~20/мин; moderate-min non-blocking; quiet hours только light/moderate. **R2-05 закрыт** (оговорка ниже). |
| R2-06 valid_count | Точный проход, cursor по `user_id`, `complete/checked/total/unknown_reason`, граница = число бюллетеней, не cap; `_tally` и `valid_count` используют одну membership-проверку. **R2-06 закрыт** (оговорка ниже). |
| Owner §4.2/§17 | Иллюстративные числа §4.2 не прошиты; §17.1–§17.6 покрыты; class defaults — owner-editable policy; early completion явно deferred (не выдан за реализованный). AVC-12: 307 действительно без `delivery_shape`/`reply_to_part`/`request_kind` (0 совпадений), `response_extent.py` содержит `explicit_separate_messages`; prepay merge-base `ff9988199`; 308 существует. |
| Миграция | Head v59 (`_SCHEMA_VERSION_SHOP_CLAIMS=59`); v60 свободен; `ensure_schema`/`MigrationStep` — существующие точки. |
| Prompt | `declare_prompt` принимает `code_source/consumers/composition_point/migration/owner_lane/speech`; `TEXT_TASKS` — 7-tuple. Декларации §2.9 совместимы. |

## Блокеры r3

### R3-01 (blocking, R2-04). REPLACE по другому unique-ключу обходит защиту v60-строки
**Где:** §2.5 (`shop_votes_no_duplicate_insert` — «если строка с таким `vote_id` уже существует»), §5.1 DDL, §6/§17.4 «подменить/удалить строку v60».

**Факт (точная схема v55 + триггеры §5.1, SQLite 3):** таблица имеет существующий `idx_shop_votes_order_revision UNIQUE(order_id, revision, kind)` и `idx_shop_votes_poll UNIQUE(poll_id) WHERE poll_id <> ''`. При существующей v60-строке `('V','O',1,'moderation','open','P1')`:
- `INSERT OR REPLACE ... VALUES('W','O',1,'moderation','approved', ...)` — **проходит**: BEFORE INSERT не срабатывает (`vote_id` другой), REPLACE удаляет `V` по unique-индексу, `shop_votes_no_delete` не срабатывает (delete-триггеры REPLACE по умолчанию выключены без `recursive_triggers` — это признаёт сам §2.5), остаётся `W/approved`;
- `INSERT OR REPLACE ... VALUES('W','O2',2,'moderation','approved','P1', ...)` — **проходит** по `idx_shop_votes_poll`, хотя `vote_id/order/revision/kind` другие.

**Почему это важно:** `load_verified_policy` проверяет policy/hash/quote; если policy скопирована (тот же `policy_id`), проверка проходит, а строка/идентичность/бюллетени заменены; `state`/`result` нового ряда можно выставить `approved`. Тест §17.4 с **тем же** `vote_id` даст ABORT и этот путь не поймает — green test при неверном контракте.

**Оговорка:** текущий `ShopVoteStore.create` использует `INSERT OR IGNORE`, поэтому обычный путь 307 REPLACE не вызывает. Дефект — в заявленной DB-гарантии и в oracle §17.4 (recovery/defect/ручной SQL), а не в текущем вызове.

**Требуемое исправление:** в `shop_votes_no_duplicate_insert` проверять все unique-ключи, которые могут заменить защищённую строку: `vote_id`, `(order_id, revision, kind)`, непустой `poll_id`; abort, если новая или существующая строка — v60. Тест: REPLACE с **другим** `vote_id` при том же `(order_id, revision, kind)` и отдельно при том же `poll_id` → ABORT, строка и её state не изменились.

### R3-02 (blocking, R2-04). `UPDATE vote_id` v60-строки разрешён
**Где:** §2.5 (`shop_votes_policy_immutable` — `UPDATE OF policy_json, ..., revision`; `vote_id` отсутствует), §6/§17.4.

**Факт:** `UPDATE shop_votes SET vote_id='W' WHERE vote_id='V'` для v60-строки **проходит** (проверено); `vote_id` — PK и идентичность голосования, но не защищён ни одним триггером. Это переименовывает строку, осиротяет `shop_vote_ballots(vote_id)` и открывает REPLACE-путь R3-01; `load_verified_policy` для переименованной строки по-прежнему проходит (policy не менялась).

**Требуемое исправление:** добавить `vote_id` в `UPDATE OF` immutable-триггера (или отдельный `BEFORE UPDATE OF vote_id` с тем же WHEN) и тест `UPDATE vote_id` → ABORT.

## Non-blocking (исправить при реализации; не блокируют r3)

1. **`policy_hash`/`policy_id` — circular.** §2.5: `create` canonicalizes `policy_json`, computes hash, затем `policy_json.policy_id = policy_hash`; `load_verified_policy` требует recomputed hash == `policy_id`. Явно зафиксировать, что hash считается по canonical JSON **без** `policy_id` (иначе проверка самоссылочна/нереализуема). §2.5.
2. **`valid_count` и retracted.** §2.8 называет общей только `membership_valid(user_id)`, но `_tally` сначала фильтрует `not b.retracted`. Указать, что `valid`/`checked`/`recorded` исключают retracted/пустые бюллетени, `total` считает все строки, и добавить §17.5 «отзыв голоса» в oracle `valid_count` (сейчас проверяется только tally `valid`).
3. **`known_bots` source.** §2.1: боты подтверждаются `getChatMember`, но источник кандидатов не задан (`users_meta` не содержит `is_bot`; `getChatMember` требует id). По умолчанию `known_bots=None`/`voter_upper_bound=eligible`, пока боты не подтверждены; §17.1 «много ботов» нужен конкретный источник.
4. **`confirmed_people` — исторический ростер.** `users_meta` хранит ушедших; §2.1 честно называет это снимком, не членством. Гейт может пройти по устаревшим идентичностям; зафиксировать это и/или ограничить `identity_coverage` 0..1 (формула может дать >1 при confirmed>eligible). Ложного approval не даёт (size-based quorum остаётся), но смысл гейта нужно назвать точно.
5. **Serious/severe notification terminal failure.** §2.6: все чанки failed → attention, `notified_at` NULL, но голосование может одобриться/исполниться без доставленных уведомлений. Зафиксировать следствие (продолжать с `coverage_partial` + attention или fail/refund) и oracle; owner §7.1/§7.3.
6. **V15 `already_restricted` (pre-existing).** §2.4 V15 требует, чтобы policy зафиксировала `already_restricted=refund_noop`, но в `vote_plan/v1` (§2.2) и `vote_policy/v1` (§2.5) такого поля нет; §7 обрабатывает это на execution через `existing_restriction_state`. Либо добавить поле/серверный input, либо сделать V15 серверным pre-publish отказом и согласовать с §7.
7. **`rationale <= 500`.** V13 не даёт основания и кода для слишком длинного rationale (`rationale_missing`/`parameters_contradict` не описывают длину). Указать основание и поведение на границе (reject-код/детерминированное усечение) по таксономии лимитов.
8. **`decide_refund` reason override.** §7 использует `SYSTEM_DELIVERY_FAILURE` + `ALREADY_RESTRICTED`/`ACTION_CONFLICT`, но `shop_orders._FULL_SCENARIOS` ключуется сценарием (`SYSTEM_DELIVERY_FAILURE -> SYSTEM_FAILURE_CONTRACT_UNMET`). Нужен `reason`-параметр или отдельные сценарии, иначе новые reason-коды недостижимы.
9. **Admin cancel states.** §4.3 запрещает buyer-cancel в `finalizing`, но текущий `cancel()` допускает buyer и admin в `publishing/open/finalizing/approved`; явно указать, что admin emergency stop остаётся доступен в `finalizing`/`approved` (owner §14), а buyer — нет.

## Итог r3

R2-01/02/03/05/06 закрыты; **R2-04 не закрыт**: DB-гарантия «подменить/удалить v60-строку» обходится REPLACE по `(order_id, revision, kind)`/`poll_id` (R3-01) и `UPDATE vote_id` (R3-02). До исправления DDL и тестов (включая тест с **другим** `vote_id`) r3 не является acceptance-контрактом. Остальные замечания — non-blocking и не требуют отдельного цикла до старта builders.


---

# r4 verification (candidate `3a9e08a6f8035e0998f000048e2ec356d2075e58`)

Дата: 2026-12-04. Вердикт r4: **NEEDS_FIXES**.
Кандидат: `plans/reports/adaptive-voting-contracts-2026-12-04.md` @ `3a9e08a6` (docs-only, +120/-38; продукт/тесты/миграции не менялись). Предыдущий review r3: `df078118f`; owner source и линия `release-2-58-307` @ `0290fe3fe` — без изменений. Проверялись только R3-01/R3-02, заявленные девять non-blocking r3, новые residual'ы и отсутствие новых обходов; R2-01…R2-06 повторно не пересматривались.

## 1. Реально прогнанные SQLite-тесты

Создана временная БД `sqlite3` (Python) с точной схемой `shop_votes` v55 (`SHOP_VOTES_DDL` + `SHOP_VOTES_INDEX_DDL`) и колонками v60; применены **точные** четыре триггера из r4 §5.1; каждый сценарий выполнен дважды: `PRAGMA recursive_triggers=OFF` (по умолчанию) и `ON`. В таблице — фактический результат; `V` — защищённая v60-строка, `L` — legacy.

| # | Сценарий (SQL) | rec=OFF | rec=ON |
|---|---|---|---|
| 1 | `INSERT OR REPLACE` W с тем же `(order_id, revision, kind)` | **ABORT `vote_duplicate_insert`**, V остаётся `open` | ABORT |
| 2 | `INSERT OR REPLACE` W с тем же `poll_id` | **ABORT**, V и `poll_id` целы | ABORT |
| 3 | `INSERT OR REPLACE` нового legacy поверх V | **ABORT**, V цела | ABORT |
| 4 | `INSERT OR REPLACE` нового v60 поверх L | **ABORT**, L цела | ABORT |
| 5 | legacy-vs-legacy `INSERT OR IGNORE` | без исключения, строка не изменилась | без исключения |
| 6 | legacy-vs-legacy `INSERT OR REPLACE` | **ALLOWED**, L заменена (residual §0.2) | ALLOWED |
| 7 | свежий v60 `INSERT` | **ALLOWED** | ALLOWED |
| 8 | `DELETE` V | **ABORT `vote_policy_no_delete`** | ABORT |
| 9 | `UPDATE vote_id` V | **ABORT `vote_policy_immutable`** | ABORT |
| 10 | in-place `UPDATE` L→v60 (policy columns) | **ABORT** (`NEW`-условие) | ABORT |
| 11 | `UPDATE policy_json` V | **ABORT** | ABORT |
| 12 | легитимный `UPDATE state='finalizing'` V | **ALLOWED** | ALLOWED |
| 13 | легитимный `mark_published` (publishing→open, первый `closes_at`, `poll_id`) | **ALLOWED** | ALLOWED |
| 14 | `INSERT ... ON CONFLICT(vote_id) DO UPDATE` v60 | **ABORT `vote_duplicate_insert`** | ABORT |
| 15 | `INSERT ... ON CONFLICT(order_id,revision,kind) DO UPDATE` с другим `vote_id` | **ABORT** | ABORT |
| 16 | **`UPDATE OR REPLACE` L SET `vote_id='V'`** | **ALLOWED; V удалена, остаётся L с vote_id=V** | ABORT `vote_policy_no_delete` |
| 17 | **`UPDATE OR REPLACE` L SET `order_id='O', revision=1, kind='moderation'`** | **ALLOWED; V удалена, остаётся L** | ABORT `vote_policy_no_delete` |
| 18 | **`UPDATE OR REPLACE` L SET `poll_id='P1'`** | **ALLOWED; V удалена, остаётся L** | ABORT `vote_policy_no_delete` |
| 19 | **`UPDATE OR REPLACE` V2 SET `poll_id='P1'`** (V2 — другая v60-строка) | **ALLOWED; V удалена, V2 получает P1** | ABORT `vote_policy_no_delete` |
| 20 | `UPDATE V SET poll_id='P9'` без конфликта (V уже open) | **ALLOWED** (immutability-дыра) | ALLOWED |

Вывод по R3-01/R3-02: на путях #1–#15 прежние эксплойты действительно закрыты; `INSERT OR REPLACE` по всем трём unique-ключам, `DELETE`, `UPDATE vote_id`, in-place L→v60 и `ON CONFLICT DO UPDATE` аварийны; legacy-vs-legacy `OR IGNORE` сохранён; свежий v60 `create` и `mark_published`/`transition` не сломаны. Это подтверждает заявленное закрытие **INSERT-путей**. Но #16–#20 — новые воспроизводимые обходы той же DB-гарантии.

## 2. Блокеры r4

### R4-01 (blocking, R3-01 residual). `UPDATE OR REPLACE` из legacy-строки удаляет v60
**Где:** §2.5 (`shop_votes_no_duplicate_insert` — `BEFORE INSERT`; `no_delete` — `BEFORE DELETE`), §5.1, §6/§17.4 «подменить/удалить/переименовать строку v60».

**Факт:** `no_duplicate_insert` — только `BEFORE INSERT`; `shop_votes_policy_immutable` — `BEFORE UPDATE` и проверяет policy OLD/NEW **обновляемой** строки. Если обновляется legacy-строка (`L`), её policy-поля пусты, поэтому `WHEN` ложен; `UPDATE OR REPLACE` разрешает конфликт по `vote_id` / `(order_id, revision, kind)` / `poll_id` удалением **v60-строки** `V`. `shop_votes_no_delete` для этого удаления не срабатывает при `recursive_triggers=OFF` (по умолчанию; это признаёт сам §2.5). Результаты #16–#18: `ALLOWED`, `V` исчезла, осталась legacy-строка под ключом `V`; при `recursive_triggers=ON` — `ABORT vote_policy_no_delete`, то есть защита зависит от pragma, хотя §2.5/§5.1 заявляют независимость от неё.

**Влияние:** v60-строка (policy/identity/audit) удаляется и заменяется legacy-строкой; `shop_vote_ballots` осиротеют; `load_verified_policy` для новой строки может не сработать, но строка уже потеряна. Тест §17.4 «REPLACE другим vote_id» использует `INSERT OR REPLACE` и этот путь не ловит; `UPDATE OR REPLACE` в матрице отсутствует.

**Требуемое исправление:** добавить `BEFORE UPDATE OF vote_id, order_id, revision, kind, poll_id` victim-guard: если NEW-ключ совпадает с **другой защищённой** строкой — `RAISE(ABORT)` до разрешения конфликта (`UPDATE OR REPLACE`), независимо от policy обновляемой строки. Либо явно включить `PRAGMA recursive_triggers=ON` на всех соединениях и доказать это, но текущее заявление «не зависит от pragma» тогда неверно. Тесты: #16–#18 при OFF и ON; плюс plain `UPDATE` с конфликтом не должен удалять защищённую строку.

### R4-02 (blocking, R3-01 residual). `poll_id` не защищён и позволяет заменить/перепривязать v60
**Где:** §2.5 (`shop_votes_policy_immutable` — `UPDATE OF` **не содержит** `poll_id`), §5.1, §6/§17.4.

**Факт:** `UPDATE shop_votes SET poll_id='P9' WHERE vote_id='V'` для **open** v60-строки — `ALLOWED` (#20); ни один триггер не проверяет `poll_id`. `UPDATE OR REPLACE V2 SET poll_id='P1'` (P1 принадлежит другой v60-строке V) — `ALLOWED`, V удалена (#19, rec=OFF); при rec=ON — ABORT. То есть после публикации v60-опрос можно перепривязать к другому Telegram-опросу, а `UPDATE OR REPLACE` — удалить чужую v60-строку по partial `UNIQUE(poll_id)`, который r4 сам объявил одним из трёх ключей.

**Влияние:** нарушена фиксация «идентификатор опроса Telegram» (owner §9) и заявление §2.5 «policy/intent/linkage immutable»; `load_verified_policy` проверяет policy/hash, но не спасает от перепривязки `poll_id`/удаления другой строки.

**Требуемое исправление:** отдельный `shop_votes_poll_id_immutable` (`BEFORE UPDATE OF poll_id`) с разрешением только первой установки в `publishing` (`OLD.state='publishing' AND (OLD.poll_id IS NULL OR OLD.poll_id='')`) и запретом после `open`/`finalizing`/`approved`; плюс victim-guard из R4-01 для `UPDATE OR REPLACE`. Тесты: #19–#20 при OFF/ON; `mark_published` first-set остаётся разрешённым.

## 3. Девять non-blocking замечаний r3: статус

| # | Замечание r3 | Статус r4 |
|---|---|---|
| 1 | Circular `policy_hash`/`policy_id` | **Закрыто:** §2.5 — canonical JSON **без** `policy_id`, `load_verified_policy` удаляет `policy_id` перед пересчётом. |
| 2 | `valid_count` и retracted | **Закрыто:** §2.8 — `total` все строки, `recorded`/`valid`/`checked` без retracted/пустых; §17.5 oracle. |
| 3 | `known_bots` source | **Частично:** источник — администраторы с `User.is_bot=true`, но Bot API `getChatAdministrators` по умолчанию **не возвращает других ботов**; нужен `return_bots=True` (документация метода: «By default, bots other than the current bot are omitted»). Без флага нижняя граница = 0, `voter_upper_bound=eligible` — консервативно, ложного approval нет; формулировку/вызов дополнить. |
| 4 | Исторический `confirmed_people` | **Закрыто:** §2.1 — снимок идентичностей, `identity_coverage` ограничен `[0,1]`, ложного approval не даёт (size-based quorum + tally membership). |
| 5 | Terminal failure уведомлений serious/severe | **Закрыто по существу:** §2.6/§4.3/§7 — 0 доставленных → `VOTE_FAILED notification_undelivered` + refund/attention; частичная доставка → `coverage_partial`. Замечание: ключ в §2.6/§4.3 — `notify_finalize_grace_seconds`, в §2.7 — `shop.votes.notify.finalize_grace_seconds`; согласовать имя; для нулевого outbox условие «все failed/cancelled» должно трактоваться как «нет sent» (`notified_at IS NULL`), иначе fail-closed не сработает. |
| 6 | V15 `already_restricted` | **Закрыто:** §2.4 V15 — серверная pre-publish проверка `existing_restriction_state`, поле model policy не требуется; §7 — execution re-check. Замечание: §7-строка «адресат уже ограничен» теперь относится к ограничению, появившемуся после публикации; уточнить формулировку. |
| 7 | `rationale` limit | **Закрыто:** §2.4 V13 — без отдельной квоты; §2.9 — отображение в пределах физического лимита Telegram 4096, полный текст в `policy_json`. |
| 8 | `decide_refund` reason override | **Закрыто:** §7 — `decide_refund(..., *, reason_override=None)`, `_FULL_SCENARIOS` по scenario, `_refund` передаёт override. |
| 9 | Admin cancel states | **Закрыто:** §4.3 — admin emergency stop в `publishing/open/finalizing/approved`, buyer — не в `finalizing`/`executing`. |

Итог: 8 из 9 закрыты по существу; `known_bots` — частично (`return_bots=True`), что не блокирует v60-контракт (консервативный fallback), но заявление «источник ботов-админов» без флага неполно.

## 4. Residual'ы r4 и лимиты

- **Early completion deferred** — как в r3: явно отложено, validator отклоняет, lifecycle не закрывает; не выдаётся за реализованное. Приемлемо.
- **Legacy-vs-legacy REPLACE** — честный residual: v60 защищён, legacy — нет; `v55` такой гарантии не давал. Это реальный риск для in-flight legacy-опросов; если owner §9 требует неизменяемости и для них, нужен drain/cleanup legacy перед выкатом. Не блокер v60-контракта, но residual должен называть риск явно, а не только «не защищён».
- **`known_bots` lower bound** — честно: Bot API не перечисляет не-админских ботов; нижняя граница консервативна. С учётом `return_bots` формулировка требует правки.
- **Fail-closed serious/severe notifications** — это исправление r3-замечания, а не residual-дефект: 0 доставленных → failed/refund; частичная доставка → coverage/attention. Приемлемо.
- **`valid_count` диагностический** — не вход в approval; membership-проверка; приемлемо.
- **Лимиты:** `shop.votes.notify.finalize_grace_seconds` (120) — инженерный таймаут ожидания outbox; scope — finalize serious/severe, boundary — `notification_undelivered`/refund; основание стоит записать так же явно, как у `self_close_grace_seconds`. `rationale` 4096 — физический лимит Telegram, только отображение; полный текст сохраняется. Новых лексических эвристик нет: `User.is_bot` — формальный флаг Bot API, `membership_valid` — membership, не словарь/регекс.

## 5. Итог r4

**R3-01/R3-02 закрыты на проверенных INSERT/DELETE/UPDATE-путях** (#1–#15), включая оба прежних эксплойта, `UPDATE vote_id`, in-place L→v60, `ON CONFLICT DO UPDATE`, legacy-vs-legacy `OR IGNORE` и легитимные `create`/`mark_published`/`transition`.

**Но DB-гарантия всё ещё не полная:** `UPDATE OR REPLACE` из legacy-строки (#16–#18) и незащищённый `poll_id` (#19–#20) удаляют/перепривязывают v60-строку при `recursive_triggers=OFF`; при `ON` спасает `no_delete`, то есть защита зависит от pragma, хотя r4 заявляет обратное. Нужны victim-guard на `BEFORE UPDATE` и отдельная защита `poll_id` (first-set только в `publishing`) + тесты #16–#20 при OFF/ON. До этого r4 не является acceptance-контрактом.


---

# r5 verification (candidate `9e7884a601e3aab8769a402984a43540263c4fe4`)

Дата: 2026-12-05. Вердикт r5: **APPROVED** (0 блокеров; non-blocking/residual ниже).
Кандидат: `plans/reports/adaptive-voting-contracts-2026-12-04.md` @ `9e7884a6` (docs-only, +123/-27; продукт/тесты/миграции не менялись). Предыдущий review r4: `dd2ddebff`; owner source и линия `release-2-58-307` @ `0290fe3fe` — без изменений. Проверялись R4-01/R4-02, новые обходы, легитимные runtime-пути, заявленные дополнительные пункты и residual'ы; R2-01…R2-06 повторно не пересматривались.

## 1. Реально прогнанные SQLite-сценарии

Создана временная БД `sqlite3` (Python) с точной схемой `shop_votes` v55 (`SHOP_VOTES_DDL` + `SHOP_VOTES_INDEX_DDL`) и v60-колонками; применены **точные шесть** триггеров r5 §5.1. Каждый сценарий выполнен при `PRAGMA recursive_triggers=OFF` (базовый) и `ON`; результат одинаков, если не указано иное.

| # | Сценарий | Результат |
|---|---|---|
| 1 | `INSERT OR REPLACE` W по тому же `(order_id, revision, kind)` | ABORT `vote_duplicate_insert`; V цела |
| 2 | `INSERT OR REPLACE` W по тому же `poll_id` | ABORT; V и `poll_id` целы |
| 3 | `INSERT OR REPLACE` нового legacy поверх V | ABORT; V цела |
| 4 | `INSERT OR REPLACE` нового v60 поверх L | ABORT; L цела |
| 5 | legacy-vs-legacy `INSERT OR IGNORE` | без исключения, строка не изменилась |
| 6 | legacy-vs-legacy `INSERT OR REPLACE` | **ALLOWED** (residual §0.3; обе rec) |
| 7 | свежий v60 `INSERT`/`INSERT OR IGNORE` | ALLOWED |
| 8 | `DELETE` V | ABORT `vote_policy_no_delete` |
| 9 | `UPDATE vote_id` V | ABORT `vote_policy_immutable` |
| 10 | in-place `UPDATE` L→v60 (policy columns) | ABORT (`NEW`-условие) |
| 11 | `UPDATE policy_json`/`chat_id` V | ABORT |
| 12 | `UPDATE state='finalizing'` V | ALLOWED |
| 13 | `mark_published` V (publishing→open, первый `poll_id`/`closes_at`) | ALLOWED |
| 13b | legacy `mark_published` (publishing→open, first `poll_id`) | ALLOWED |
| 14 | `INSERT ... ON CONFLICT(vote_id) DO UPDATE` v60 | ABORT `vote_duplicate_insert` |
| 15 | `INSERT ... ON CONFLICT(order_id,revision,kind) DO UPDATE` другим `vote_id` | ABORT |
| 16 | **`UPDATE OR REPLACE` L SET `vote_id='V'`** | ABORT `vote_key_collision`; L и V целы |
| 17 | **`UPDATE OR REPLACE` L SET `order_id/revision/kind` V** | ABORT `vote_key_collision`; L и V целы |
| 18 | **`UPDATE OR REPLACE` L SET `poll_id='P1'`** (L open) | ABORT `vote_poll_id_immutable`; L и V целы |
| 18b | `UPDATE OR REPLACE` L в `publishing` (first-set) на `poll_id` V | ABORT `vote_key_collision`; обе целы |
| 18c | `UPDATE OR REPLACE` L в `publishing` (first-set) на свободный `poll_id` | ALLOWED (legacy publish) |
| 19 | **`UPDATE OR REPLACE` V2 SET `poll_id='P1'`** | ABORT `vote_poll_id_immutable`; V и V2 целы |
| 19b | `UPDATE OR REPLACE` V2 в `publishing` NULL → V poll P1 | ABORT `vote_key_collision`; обе целы |
| 20 | `UPDATE` V SET `poll_id='P9'` в `open` | ABORT `vote_poll_id_immutable` |
| 21 | `UPDATE` V SET `poll_id='P1'` (no-op) | ALLOWED |
| 22 | `UPDATE` V SET `poll_id=NULL` | ABORT |
| 23 | first-set `poll_id` в `publishing` | ALLOWED |
| 24 | second-set `poll_id` в `publishing` (уже `P1`) | ABORT |
| 25 | `UPDATE OR REPLACE` L на ключи legacy L2 по `vote_id`/`order` | ABORT `vote_key_collision`; обе целы |
| 26 | `INSERT OR REPLACE` нового legacy поверх V по `poll_id` | ABORT `vote_duplicate_insert` |
| 27 | `INSERT OR REPLACE` нового v60 поверх L по `poll_id` | ABORT `vote_duplicate_insert` |
| 28 | `UPDATE` V `valid_until` first-set в `publishing` | ALLOWED; second-set — ABORT `vote_timing_immutable` |
| 29 | `UPDATE` legacy `vote_id`/`order_id` на **свободное** значение | **ALLOWED** (legacy-строка не защищена; residual precision) |
| 30 | `UPDATE` legacy `poll_id` в `open` | ABORT `vote_poll_id_immutable` |
| 31 | duplicate v60 `INSERT OR IGNORE` | ABORT `vote_duplicate_insert` (create должен поймать → False) |
| 32 | `UPDATE` V `notified_at`/`notification_json`/`reminded_at`/`pinned_message_id` | ALLOWED |
| 33 | `UPDATE` V `result_json`/`failure_reason`/`execution_ref`/`baseline_json`/`role_until`/`updated_at` | ALLOWED |

**Ключевой вывод:** `shop_votes_no_key_collision` — `BEFORE UPDATE OF vote_id, order_id, revision, kind, poll_id`, `WHEN EXISTS (... o.vote_id <> OLD.vote_id AND (o.vote_id=NEW.vote_id OR o.(order_id,revision,kind)=NEW... OR NEW.poll_id...))` — срабатывает до разрешения `UPDATE OR REPLACE`, поэтому victim-строка ещё существует и `RAISE(ABORT, 'vote_key_collision')` не даёт её удалить. Это подтверждено #16–#19/#25 при `recursive_triggers=OFF`: без guard'а (r4) эти сценарии удаляли V, с r5 — ABORT и обе строки целы; при `ON` результат тот же. `shop_votes_poll_id_immutable` (`BEFORE UPDATE OF poll_id`; `WHEN NOT (NEW.poll_id IS OLD.poll_id OR (OLD.state='publishing' AND (OLD.poll_id IS NULL OR OLD.poll_id='') AND NEW.poll_id IS NOT NULL AND NEW.poll_id <> ''))`) даёт #21–#24/#30. `no_delete`/pragma не используются для UPDATE-REPLACE.

## 2. Легитимные runtime-пути (release-2-58-307)

По `services/shop_votes.py` v55/v60:
- `ShopVoteStore.create` — `INSERT OR IGNORE`; свежий v60 (#7) и legacy-vs-legacy (#5) работают; duplicate v60 (#31) аварийный, контракт требует поймать `vote_duplicate_insert` и вернуть `False` (§5.1).
- `mark_published` — `UPDATE ... SET state, poll_id, message_id, control_message_id, closes_at, updated_at`; #13/#13b ALLOWED, first-set `poll_id`/`closes_at` разрешён в `publishing`; повторная установка тайминга/`poll_id` — ABORT (immutability).
- `transition` — `state/updated_at/result_json/failure_reason/execution_ref/baseline_json/role_until`; #12/#33 ALLOWED (эти поля не в `UPDATE OF` guard'ов).
- `record_poll_closed` — `result_json/updated_at`; `set_control_message` — `control_message_id/updated_at`; не задеты.
- `finalize`/`_finalize` — CAS `open→finalizing` (state), `_finish_finalizing` — state/result/failure; #12/#33 показывают, что guard не блокирует.
- В `ShopVoteStore` нет `UPDATE ... FROM`/коррелированных подзапросов; runtime использует простые `UPDATE ... WHERE`; `no_key_collision` — `BEFORE UPDATE`-триггер, поэтому `UPDATE ... FROM` (если появится) тоже попадёт под него; отдельный `UPDATE ... FROM` не нужен.

## 3. Дополнительные заявленные пункты

- **`known_bots`/`return_bots`.** Проверено фактически: `.venv` — `aiogram 3.31.0`, `requirements.txt:1` — `aiogram>=3.31.0,<4.0.0`; `inspect.signature(Bot.get_chat_administrators)` содержит `return_bots: bool | None = None`. Bot API docs: `return_bots` optional, default `False`, «bots other than the current bot are omitted». §2.1 теперь использует `getChatAdministrators(..., return_bots=True)`, `confirmed_people` — `User.is_bot=false`, `known_bots` — `is_bot=true` без текущего бота. **По существу закрыто.** Non-blocking: §0.3 пишет «установлен 3.29.1» — фактически 3.31.0/floor `>=3.31.0`; поправить версию в тексте (на вывод не влияет).
- **Единый finalize grace.** §2.6/§4.3/§7/§2.7 используют `shop.votes.notify.finalize_grace_seconds`; `notify_finalize_grace_seconds` не осталось. §2.6/§4.3 явно включают пустой outbox («notify-строк нет вовсе»); §2.7 задаёт basis/scope/границу (`notification_undelivered`+refund/attention). **Закрыто.**
- **`already_restricted` после публикации.** V15 — серверная pre-publish проверка (без поля model policy); §7-строка прямо говорит «ограничение появилось после публикации; pre-publish — V15»; `decide_refund` reason override из r4 сохраняется. **Закрыто.**

## 4. Residual'ы и пределы

- **Early completion** — deferred, validator отклоняет, lifecycle не закрывает; как в r3/r4, явно и обоснованно. Приемлемо.
- **Legacy-vs-legacy `INSERT OR REPLACE`/прямой `DELETE`** — §0.3: v55 не давал гарантии; v60-lifecycle legacy не переписывает; риск — ручной SQL/дефект; pre-check `SELECT count(*) ... state IN ('publishing','open','finalizing','approved','executing')` и план (дождаться/`cancel`/admin stop/drain) — процедурный, не DB-гарантия. Для заявленного риска достаточен, если выполняется в runbook до legacy-замены/восстановления. **Осознанный residual, не скрытый v60-обход.** Non-blocking precision: `no_key_collision` блокирует только коллизии; свободная смена `vote_id`/`order_id`/`kind`/`revision` у **legacy**-строки разрешена (#29) — это тоже часть «legacy не защищён», стоит добавить в §0.3; v60 не затронут.
- **`known_bots` lower bound** — Bot API не перечисляет не-админских ботов; граница нижняя, `voter_upper_bound` остаётся верхней оценкой; консервативно. Приемлемо.
- **Fail-closed serious/severe notifications** — 0 `sent` (включая пустой outbox) → `notification_undelivered`+refund/attention; частичная доставка → `coverage_partial`. Это исправление, а не residual-дефект. Приемлемо.
- **`valid_count`** — диагностический, не approval; membership-проверка; приемлемо.
- **Лимиты/эвристики:** новых придуманных лимитов нет; `shop.votes.notify.finalize_grace_seconds` (120) имеет basis/scope/границу в §2.7; `rationale` 4096 — физический лимит Telegram, только отображение; `User.is_bot`/membership — формальные проверки, не лексические словари/регексы.
- **Non-blocking test precision:** для пересекающихся случаев (#18/#19/#25) SQLite может сообщить `vote_key_collision` или `vote_poll_id_immutable` в зависимости от порядка BEFORE-триггеров; oracle должен проверять ABORT + обе строки целы + state/ballots не изменены, а не конкретный код, если порядок не зафиксирован. На поведение не влияет.

## 5. Итог r5

R4-01/R4-02 **закрыты**: `UPDATE OR REPLACE` любой строки по `vote_id`/`(order_id,revision,kind)`/`poll_id` аварийно завершается в `BEFORE UPDATE` до удаления victim-строки, не зависит от `PRAGMA recursive_triggers`; `poll_id` first-set только в `publishing`, no-op разрешён, смена/очистка/повтор — ABORT; legacy `mark_published` и легитимные `create`/`transition`/`finalize` не сломаны. Дополнительные пункты (`return_bots=True`, единый grace, `already_restricted` post-publish) закрыты по существу; residual legacy-vs-legacy `INSERT OR REPLACE`/`DELETE` — осознанный, ограниченный и с планом §0.3. **0 блокеров; APPROVED.**
