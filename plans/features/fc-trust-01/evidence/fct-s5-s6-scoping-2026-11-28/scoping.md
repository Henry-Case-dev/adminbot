# FCT-S5 / FCT-S6 — разложение на юниты; что нужно для S7/S8 (PM-scoping, 28.11.2026)

Read-only по продукту и по планировочным файлам. Изменён только этот каталог evidence.
`plans/features/fc-trust-01/requirements-map.json`, `plans/progress_scope.json`,
`plans/workflow_state.md`, карты и код не редактировались — дельта возвращается
Orchestrator'у отдельным списком (§8).

---

## 0. База, источник и метод

| Что | Факт |
|---|---|
| Выложено | `9709b14af` = **2.58.267** |
| Продуктовый кандидат | `718fe0a82` (reviewed), в релизной линии — `390f146f0` побайтово |
| Карта | `plans/features/fc-trust-01/requirements-map.json`: 47 `additional_requirements` + **161 `items`** |
| Статусы `items` | 25 VERIFIED, 8 READY_FOR_LIVE, 7 REVIEW, **121 PENDING** |
| Строк в слайсах | S5: 8 items + 1 additional (duplicate) · S6: 6 items + 3 additional · S7: 32 items + 3 additional · S8: 8 items + 5 additional |
| Якорь кода | Все `file:line` ниже — по blob'ам `9709b14af` (release-линия). `master` (`54e46395b`) — плановая линия, продуктовые файлы там старее; рабочая копия якорем не служила |

Подтверждено выложенным (без переоткрытия): S1 (`ClaimUnit.subject/predicate/object/negation/
author/anchor/provenance/assertion_kind` — `factcheck_planner.py:391-452, 370-387`), S3
(таксономия исходов/статусов и `coverage_summary` — `factcheck_planner.py:2503-2541`), S4 U1
(`publication_kind`, раздельные даты, `unverified_media` — `temporal_factcheck.py:1493-1516`), S4 U2
(`execution_status/execution_cause/proof_basis` — `factcheck_orchestrator.py:2049-2060, 2229-2231`),
S4 U3 (`factcheck_renderer.py:299-413, 589-691`; 19 тестов `tests/test_fc_trust_render.py`).

**Поправка к посылке задачи.** S4 закрыт не целиком: `FCT-503` PENDING, `FCT-504` / `FCT-604` /
`FCT-1002` REVIEW, `FCT-1001` PENDING (открыт вопрос D8 «что именно считается backoff» —
`s4-design.md §5`). S5/S6 по контракту от этих строк не зависят, но эпик без них не закрывается (§9).

**Трактовка статусов (канон `requirements_gate`).** `READY_FOR_LIVE` — только то, чья единственная
оставшаяся обязательная проверка возможна **после** деплоя. `REVIEW` — детерминированная часть
готова и независимо проверена на кандидате, живая часть открыта. Тест без row-bound evidence
статус не меняет.

---

## 1. Что уже физически есть в 2.58.267 по линиям S5/S6

| Линия | Факт в выложенном коде | Чего нет |
|---|---|---|
| Рендер/публикация | Заголовок по `execution_status`/`execution_cause` (`renderer.py:341-365`); тело Writer'а как есть (`:616-617`); список частей — только fallback при пустом теле (`:627-631`); ссылки только из `EvidenceMap` прогона и только процитированные (`:366-382`); техническая/partial-оговорка один раз (`:383-406`); привязанные URL не повторяются в «Источниках» (`:682-688`); `strip_service_tokens` (`:410-412`) | — |
| Writer payload | `_temporal_verbalize` (`factcheck_service.py:4492-4668`): verdict/freshness/period/caveats/parts/claims/claim/server_time/numbers/situation/partial-или-limit-заметка; `partial_inventory` разделяет confirmed/refuted/partial/insufficient/technical (`:2373-2427`); `claim_payload_rows` (`:2690`); `<claim_coverage>` для аналитика (`:2898-2921`) | дата публикации оригинала как поле; `parts[i]` несут только `ev-N`, URL Writer'у не отдаются (это соответствует «компактной структуре», но «фактическая дата» неполна) |
| Доставка | `split_entity_safe` + `deliver_factcheck` → существующий `send_chunked_reply` (`renderer.py:752-817`); постфактумной обрезки нет (`_trim(text, None)`, `:653-654`) | детерминированного теста на >4096 символов с HTML-сущностями/тегами |
| Durable run | `mca_factcheck_runs` + `mca_factcheck_evidence` (`database.py:1890-1962`), write-once запись (`:5006-5088`), `record_temporal_run` (`temporal_factcheck.py:1519-1572`), envelope-ветка пишет run (`factcheck_orchestrator.py:2216-2218`) | legacy-ветка run не пишет (`:2251-2285`); **run row не сшит с прогоном**: `run_id = "tfr-"+uuid` генерируется внутри записи, а `pipeline_run_id` (`:1370`) уходит в события и в `mca_bot_outputs.correlation_id` — общего id нет |
| Телеметрия | `factcheck_claims` с per-claim метаданными, `execution_status/cause`, `final_headline_code`, `media_state` (`orchestrator.py:2372-2483`); `coverage_summary` (`planner.py:2503-2541`); stage-события с usage/токенами (`turn_payload_events.py:124-170`) | счётчиков `snippet_only/enum`, `date_unknown`, `entity_collision`, `media_partial`, `verdict_mismatch` нет; `relation`/`opened`/`strength` evidence в БД не сохраняются (`temporal_factcheck.py:1496-1513`, DDL `database.py:1943-1958`) |
| API/UI аналитики | `GET /api/factcheck/temporal/runs` и `/{run_id}` (global-admin, `routes.py:5899-5947`); существующая вкладка «Проверки во времени» (`app.js:1037-1043`); подписи источника effective-значений (`app.js:30212-30214, 20595`) | агрегатов нет; деталь показывает только то, что попало в строку run/evidence |
| Конфиг | Группы и ключи фактчека (`param_catalog.py:512, 628, 754, 874, 945, 2959-3007`); `effective_value` + `source` + `eff` (`routes.py:773-812`); тесты регистрации/эффективных значений/провенанса (`tests/test_fc_trust_retrieval.py`) | «влияние на работу» для лимитов фактчека (есть только `reason_inactive` у части ключей) |
| Отправленный текст | `mca_bot_outputs` c `correlation_id=pipeline_run_id` после подтверждённой отправки (`orchestrator.py:1991-2017`; `bot_output_ledger.py:144-165`), gate `MCA_BOT_OUTPUT_LEDGER_ENABLED` default ON (`mca_gates.py:1265-1271`) | связь с run row (см. выше) |

---

## 2. FCT-S5-RENDER — 9 строк

`E` — инженерная дельта, `T` — только доказательство тестом/ревью, `L` — живое наблюдение,
`D` — нужно решение.

| req_id | источник | Что покрыто 2.58.267 | Что осталось | Тип | После |
|---|---|---|---|---|---|
| L00076 (dup FCP-06) | §8 | Один Writer-вызов + validator (`factcheck_service.py:4664-4684, 4172-4193`), второго текстового агента нет; renderer публикует текст как есть (`renderer.py:616-617`) | доказать тестом «один проход, нет второго агента/этапа перефразирования» | T | следует за 802/803 |
| **FCT-304** | §3 | Обрезки постфактум нет; чанкование без разрыва тегов/сущностей (`renderer.py:752-817`) | тест на длинный HTML-ответ (границы чанков, голден), проверка `_CHUNK_LIMIT`; живая отправка — стандартная доставка (UR-19.5 VERIFIED) | T | **VERIFIED** |
| **FCT-801** | §8 | Writer payload уже компактный и структурный (`:4533-4644`), без логов/ORM/сырого OCR/списка запросов/rejected search-text; `partial_inventory` даёт раздельные confirmed/refuted/partial/insufficient/technical | (а) в payload нет **даты публикации оригинала / фактической даты** — только `period` (оцениваемый период) и `server_time`; (б) тест на отсутствие запрещённого содержимого и на claim-привязку частей | E (малая аддитивная) + T | **VERIFIED** |
| L00174 (dup FC-06/06.1/06.2) | §8 | Тело Writer'а проходит как есть, обязательной композиции нет (`renderer.py:614-617`) | «первое предложение отвечает по существу» — только живая проза | L | следует за 802/805 |
| **FCT-802** | §8 | Промпты не перезаписаны (U3: `390f146f0` — 4 файла, `factcheck_prompts.py` не менялся; review §5); слои Core/Expression/Style через `_compose_genre_speech` (`service.py:3572-3574, 4662-4663`); критика по политике вердикта (`renderer.py:273-296`) | тест «путь фактчека не перезаписывает prompts и не добавляет локальных tone-правил»; живая пропорциональность сарказма | T + L | **REVIEW** → VERIFIED после live |
| **FCT-803** | §8 | Вердикт/заголовок/метки — серверные (`renderer.py:299-413`); один LLM-проход + validator; numeric contract (`service.py:4594-4599`); единый `resolve_prompt` | тест «текст тела не может повысить серверный статус/метки»; семантика прозы — живая | T + L | **REVIEW** → VERIFIED после live |
| **FCT-804** | §8 | Заголовок по статусу; повтора тела нет; reason/`ev-N` не публикуются; ссылки только из EvidenceMap/cited; правила «всегда три» в коде нет | row-bound тест+ревью на эти четыре инварианта | T | **VERIFIED** (live не требуется) |
| **FCT-805** | §8 | Оговорка один раз (§7.3), partial-оговорка один раз, привязанные ссылки не дублируются; серверные даты не добавляются в каждый абзац — они живут в блоке частей/источников | тест мульти-оговорки; RV-S4U3-01 (смешение неродственных notice) — backlog, **не блокирует**; живой жанр/типографика | T + L | **REVIEW** → VERIFIED после live |
| MAN-FCT-23 (dup 804/805) | §1 | — | следует за 804/805, своего acceptance нет | — | — |

Замечание по scope: единственная продуктовая дельта S5 (`FCT-801`, дата) живёт в
`services/factcheck_service.py`, которого **нет** в write scope S5 (`slice-graph.json`).
Нужно решение D-S5-1 (§4.5).

---

## 3. FCT-S6-OBSERVABILITY — 9 строк

| req_id | источник | Что покрыто 2.58.267 | Что осталось | Тип | После |
|---|---|---|---|---|---|
| **FCT-901** | §9 | Durable runs+evidence, envelope-прогон пишется, API списка/деталей, существующая вкладка, per-claim событие и `coverage_summary` | агрегатов (извлечено/проверено/непроверено, провайдеры, причины отказов, открытые/прочитанные, принятые/отвергнутые с причинами, coverage, latency, токены) нет; legacy-ветка не пишет run → «последние фактические прогоны» неполны | E | S6-U1+U2 → REVIEW |
| **FCT-902** | §9 | target есть в envelope; evidence-строки с URL/support/датами; `stage_trace` 7 стадий (`temporal_factcheck.py:305-327`); фактически отправленный текст в `mca_bot_outputs` | **нет общего id run↔события↔отправка**; не сохраняются claim_id/части/`relation`/`opened`/`strength`/`ev-N`; тексты запросов только счётчиком; Writer payload не сохраняется; `deliver` не в stage_trace | E | S6-U1 (+U2) → REVIEW |
| **FCT-903** | §9 | Есть: `off_topic`, `source_unreadable`, `budget_exhausted`, `provider_timeouts`/`rate_limits`, `fallback` (`planner.py:2521-2540`; `orchestrator.py:2372-2483`) | нет: `snippet_only`, `date_unknown`, `entity_collision`, `media_partial`, `verdict_mismatch`. Выводимы из существующих сигналов (`opened=False`; `date_source=unknown`/`temporal_date_unknown`; `media_state`/part-флаг; validator `corrected`; `attribution`/`author_identity_kind`) — **решение D-S6-2**, новых метрик не изобретать | E + D | S6-U1+U2 → REVIEW |
| **FCT-904** | §9 | Приватная деталь только global-admin (`routes.py:5911-5914, 5924-5947`); публичный текст без внутренних токенов (U3-тесты) | разборки legacy-run нет; нет теста на полный перечень запрещённого во всех публичных путях (вердикт, ambiguous-реплика, fallback-текст) | E + T | S6-U1+U3 → REVIEW |
| **FCT-905** | §9 | События R17-safe (только id/коды, `orchestrator.py:2372-2400`); run/evidence — global-admin; ключи не пишутся; запросы строятся из тезиса, не из сырого чата | тест «ключи/сырой чат не попадают в run/evidence/события»; тест «запрос не содержит сырого текста чата»; фиксация RBAC/хранения; прод-данные — после деплоя | T + L | S6-U3 → REVIEW/READY_FOR_LIVE |
| **FCT-906** | §9 | Ключи/группы фактчека в каталоге; `effective_value`+`source`+`eff`; UI-подписи источника; тесты регистрации/эффективных значений/провенанса/дефолтов в админке | «влияние на работу» для каждого лимита фактчека; тест, что каждый настраиваемый лимит виден с источником; live: фактические prod PG/hot | E + T + L | S6-U3 → REVIEW/после деплоя |
| **FCT-316** | §1/§6 | Effective-значения читаются в общем конфиг-API; v2-путь фактически ON (preflight 2.58.148: `flags.factcheck_pipeline_v2 = true`), при заводском `False` (`config/settings.py:2906-2908`) | (а) заводское значение готового пути = ON (правило проекта 09.11.2026); (б) запись effective PG/hot/env/per-chat в артефакт; (в) подтверждение фактического использования после деплоя | E + L | после S6-U3 → **READY_FOR_LIVE** |
| **FCT-317** | §1 | Три независимых ключа/группы: `FACTCHECK_MAX_SYMBOLS`/`limits.factcheck_max_symbols`, `limits.factcheck_retrieval_seconds(_max)`, `FACTCHECK_COOLDOWN_SECONDS` | тест независимости (изменение одного не меняет другие, effective виден) + фиксация, что сетевые/транспортные защиты не сняты | T | **VERIFIED** (без live) |
| **FCT-194** | §9 | — | панель реальных прогонов/агрегатов и реального effective конфига (после U1/U2); проверка — на проде | E → L | после S6-U1/U2 → **READY_FOR_LIVE** |

---

## 4. Юниты S5/S6

Порядок и размер заданы так, чтобы один писатель владел файлом: `factcheck_orchestrator.py`
участвует в двух юнитах, `routes.py` — в двух, поэтому они сериализуются.

### 4.1 S5-U1 — «Publication/delivery contract proof + дата в Writer payload» (Builder)

* **Строки:** FCT-304, FCT-801, FCT-802, FCT-803, FCT-804, FCT-805 (+ dup L00076, L00174, MAN-FCT-23).
* **Файлы:** `services/factcheck_service.py` (только payload `_temporal_verbalize`: аддитивное поле
  даты публикации/фактической даты; unknown → поле отсутствует, `now()` не подставляется),
  `services/factcheck_renderer.py` (только если тест вскроет дефект),
  `services/factcheck_orchestrator.py` (только `media_note`/notice — опциональная половина
  RV-S4U3-01), `tests/test_fc_trust_render.py`, **новый** `tests/test_fc_trust_s5_writer.py`.
* **Жёсткое ограничение:** `services/factcheck_prompts.py` **не трогаем** — это канон Аналитика;
  любые изменения текста правил возможны только отдельным решением. Всё, что делает U1, —
  серверные данные и структура публикации.
* **Изменения:** одно аддитивное поле в payload; тесты на: (1) наличие раздельных
  confirmed/refuted/partial/insufficient/technical и claim-привязки; (2) отсутствие логов/ORM/
  сырого OCR/списка запросов/rejected search-text; (3) серверный статус нельзя повысить текстом;
  (4) один Writer-проход; (5) чанкование длинного HTML без разрыва тегов/сущностей и без обрезки
  середины утверждения; (6) отсутствие повторных дат/оговорок/ссылок; (7) заголовок/ссылки/
  внутренние коды. Опционально (RV-S4U3-01, backlog): отбор `media_note` только по медиа-причинам
  `notice_reason()` + интеграционный тест orchestrator→part.
* **Проверка:** тесты зелёные на 2.58.267; **мутационный контроль обязателен** — иначе тесты
  ничего не доказывают: (i) вернуть `verdict → insufficient` в заголовок; (ii) показать
  нецитированный URL; (iii) подставить `now()` вместо unknown-даты; (iv) убрать чанкование.
  Каждая мутация → RED. Плюс независимое ревью на кандидате.
* **DoD:** row-bound evidence (test + review) на кандидате; 304/801/804 → VERIFIED,
  802/803/805 → REVIEW с открытой только живой частью.
* **Риск:** тесты, написанные «под текущий код», могут быть тавтологией — поэтому мутации,
  а не только зелёный прогон.

### 4.2 S6-U1 — «Durable run record completion» (Builder)

* **Строки:** FCT-901 (данные), FCT-902, FCT-903 (хранение), FCT-904 (legacy run), FCT-316 (запись).
* **Файлы:** `services/database.py` (шаг миграции **v50** по образцу v48/v49:
  `MigrationStep` + `_migrate_*`, `PRAGMA table_info`-guard, PG — no-op; аддитивные nullable-колонки),
  `services/temporal_factcheck.py` (`record_temporal_run`/evidence: `correlation_id`, `relation`,
  `opened`, `strength`, `publication_kind`, `role`, `snippet_only`, `claim_id`,
  `execution_status`, `execution_cause`, `proof_basis`, `claims_summary`, `queries_count`,
  `providers`, `latency_ms`, `writer_payload_digest`, `tokens_in/out` — только то, что реально
  есть в прогоне), `services/factcheck_orchestrator.py` (прокинуть `pipeline_run_id` в запись;
  минимальная run-строка для legacy-ветки с честным `route=legacy`), `handlers/factcheck.py`
  (тот же id в ручном пути), `tests/test_fc_trust_observability.py`,
  `tests/test_t5150_startup_migrations_round1046.py`.
* **Ключевой фикс:** сегодня `run_id` генерируется внутри записи и **не совпадает** с
  `pipeline_run_id`, который уходит в события и в `mca_bot_outputs.correlation_id`; деталь прогона
  и отправленный текст несшиваемы. Аддитивная колонка `correlation_id` (или передача id в
  `record_temporal_run`) закрывает FCT-902 в звене «run ↔ события ↔ отправка».
* **Проверка:** тест «run со всеми полями пишется и читается через list/get»; тест
  «`correlation_id` строки = `pipeline_run_id` события и `mca_bot_outputs.correlation_id`»;
  тест «legacy-ветка оставляет строку и не теряет вердикт»; миграция идемпотентна и не ломает
  старую БД (повторный запуск, `user_version` 49→50); старый код колонки не читает (cold revert).
* **DoD:** строка прогона отвечает на «кто, что, чем, с каким исходом и чем закончилось» без
  догадок; evidence-строки сохраняют роль/открытость/силу и `ev-N`.
* **Риск:** расширение DDL — обязателен `disk`/`ddl-check` в релизе; объём таблицы ограничен
  `MCA_TEMPORAL_MAX_EVIDENCE_PER_RUN` (не менять).

### 4.3 S6-U2 — «Агрегаты в существующей Аналитике» (Builder, после U1)

* **Строки:** FCT-901 (агрегаты), FCT-903 (счётчики), FCT-194 (данные панели).
* **Файлы:** `services/database.py` (один `summarize_factcheck_runs(days)` — SQL по своей таблице,
  без нового модуля), `web/api/routes.py` (`GET /api/factcheck/temporal/aggregate`, тот же
  global-admin RBAC), `web/app.js` (расширение существующей вкладки «Проверки во времени»
  сводным блоком — **без нового раздела**), `tests/test_fc_trust_observability.py`,
  `tests/js/round1044_temporal_factcheck_ui_test.js`.
* **Что показывать:** по окну — прогоны; claims извлечено/проверено/непроверено; запросы;
  провайдеры; причины отказов; страницы открыты/прочитаны; evidence принято/отвергнуто с
  причинами; coverage; latency; токены (если измерены). Отсутствующая метрика → `null`, а не 0.
* **Проверка:** API-тест на засеянных строках (точные числа), тест «пустая БД → null, не нули»,
  JS-тест рендера; негативный контроль — подмена источника значений на UI-заглушку должна ломать
  тест («значения только из событий реального запуска»).
* **DoD:** агрегаты = ровно то, что записано U1; панель не дублирует формулировки продукта.

### 4.4 S6-U3 — «Effective-настройки, приватная разборка, секреты» (Builder, параллельно U1)

* **Строки:** FCT-904, FCT-905, FCT-906, FCT-316 (заводское значение), FCT-317 (тест).
* **Файлы:** `services/param_catalog.py` (описания «влияние на работу» для лимитов фактчека;
  регистрация уже есть), `config/settings.py` (заводское `FACTCHECK_PIPELINE_V2_ENABLED = True`
  по правилу готовых функций — существующие PG/hot/per-chat overrides не сбрасываются),
  `web/app.js` (только если тест вскроет, что источник/эффект не показан),
  `tests/test_fc_trust_observability.py`, `tests/js/*` (расширение существующего UI-теста).
* **Проверка:** тест «каждый настраиваемый лимит фактчека имеет spec, группу, effective и
  источник»; тест «эффективные значения трёх осей независимы»; тест «ключи/сырой текст чата не
  попадают в run/evidence/события»; тест «публичный ответ не содержит trace id/CoT/конфигов»;
  мутация «источник = сохранённое поле вместо effective» → RED.
* **Риск:** смена заводского дефолта — продуктовое изменение; откат = существующий PG/hot override,
  поэтому проверять оба состояния (как требует D6 из `s4-design.md`).

### 4.5 Требуемые решения Orchestrator (до dispatch)

| ID | Решение | Почему нужно |
|---|---|---|
| D-S5-1 | Расширить write scope S5 на `services/factcheck_service.py` (payload-дата), `services/factcheck_orchestrator.py` (только notice/media_note) и `tests/test_fc_trust_s5_writer.py` — либо вынести payload-дельту в отдельный S4-remainder юнит | в графе S5 только renderer/system2_handoff/render-тест |
| D-S6-1 | Расширить write scope S6 на `services/database.py`, `services/temporal_factcheck.py`, `services/factcheck_orchestrator.py`, `handlers/factcheck.py`, `tests/test_t5150_startup_migrations_round1046.py`; **не** тянуть `usage_events.py`/`pipeline_analytics.py` (они про summary/cover) | в графе нет ни БД, ни записи прогона; без них FCT-901/902 невыполнимы |
| D-S6-2 | Утвердить вывод 5 отсутствующих счётчиков из существующих сигналов; там, где сигнала нет — честно «не измеряется», новых метрик не вводить | FCT-903 иначе превращается в новую телеметрическую подсистему |
| D-S6-3 | Подтвердить границу приватной трассы: тексты запросов/passages — в `mca_factcheck_runs` под global-admin, события остаются R17-safe | иначе либо ломается R17, либо FCT-902 невыполним |
| D-S8-1 | Назначить владельца сверки старых карт FC/FCP с deployed SHA (PM/Orchestrator артефакт) | FCT-225 — административная работа, не Builder |

---

## 5. Порядок и параллельность

```
S5-U1  ──►  S6-U1  ──►  S6-U2  ──►  S7  ──►  S8
              │
              └────►  S6-U3  (параллельно U1; routes.py не трогает)
```

* **S5-U1 → S6-U1** последовательно: оба касаются `factcheck_orchestrator.py`
  (`media_note` vs запись прогона) — один писатель.
* **S6-U1 → S6-U2** последовательно: U2 читает поля, которые вводит U1 (иначе двойная работа).
* **S6-U3 ∥ S6-U1** допустимо: разные файлы (`param_catalog`/`settings` vs `database`/`temporal`),
  `routes.py` не меняется. Если U3 понадобится `app.js` — сериализуется с U2.
* **S7 — после S5 и S6** (граф уже требует S6), т.к. приёмка проверяет и публикацию, и трассу.
* Второй параллельный трек (если нужен) — только S6-U3; больше одного писателя в фактчек-контуре
  не требуется и создаёт риск.

---

## 6. FCT-S7-ACCEPT — что реально требуется

Строк 35: FCT-150…179 (30 сценариев §5), FCT-020/021 (те же кейсы в другой формулировке),
FCT-001 (смысл на двух кейсах), FCT-140/180 (процесс приёмки).

**Что нужно построить (в рамках существующего scope S7):**

1. `tests/test_fc_trust_acceptance.py` + `tests/fixtures/fc_trust/` — harness, который вызывает
   **настоящий вход** `run_factcheck` с `FactcheckRequest` (как handler), проходит реальный
   planner/aggregator/safe_fetch/service/renderer и складывает: trace (стадии + claims), видимый
   текст, список ссылок, классы вердикта. Режимы: `recorded` (провайдер-фикстуры, детерминированно)
   и `live` (реальные ключи, маркер `@pytest.mark.live_provider`, не в дефолтном прогоне).
2. По сценариям — группы и проверяемый наблюдаемый факт:

| Сценарии §5 | Что проверяется детерминированно | Live |
|---|---|---|
| 1–5 (Миронов, медиа, атрибуция) | заявление установлено; «предложение ≠ принято»; календарь 2027 ≠ текущий статус; USD/RUB и ник — не evidence; OCR-сбой ограничивает только медиа-часть | 1 (полный replay с медиа) |
| 6–9 (истинная новость, перепечатки, off-topic, иная терминология) | `supported` по одному качественному первичному; перепечатки — одна цепочка; off-topic → `unrelated`; low-overlap корректный материал принимается | 6 |
| 10–12 (тестостерон/Reddit, числа, причинность) | off-topic не в evidence; число с иной единицей не подтверждает; корреляция ≠ причинность | — |
| 13–15 (составная новость, одна опровергнутая часть, реальный mixed) | per-claim coverage; односторонний partial → `insufficient` (не `mixed`); две стороны → `mixed` | 13 |
| 16–21 (уточнение, каскад, падение провайдера, нет даты, будущее правило, логика) | refinement находит первоисточник; каскад и trace; технический/partial без ложного insufficient; `unknown` дата; будущее не выдаётся за состоявшееся; `proof_basis=logical` без фиктивной ссылки | 18 |
| 22–24 (мем, Reply на комментарий, forward+album) | смысловая цель без нового regex; контекст разрешает предмет; якоря альбома и разные авторы не сливаются | 22 |
| 25 (стиль) | правильный тезис не «разъясняется» вопреки фактам; Core/Expression/Style не изменены | 25 |
| 26–27 (реальный провайдер, отправленный текст) | — | 26 (реальные ключи) / 27 — после деплоя из `mca_bot_outputs` |
| 28–30 (конкуренция, injection/SSRF, мутация) | два чата не делят evidence; malicious HTML не меняет роль; мутация «неверный источник/подделанный supports/удалённая дата» меняет исход | 28 |

3. **Честная граница.** Буквальное «30/30 на реальных провайдерах» не является пропорциональным
   обязательством (правило 25.11.2026): обязательны настоящий вход, детерминированные наблюдаемые
   факты и **живой поднабор** — §5.1, §5.6, §5.18/§5.26, §5.30 + FCT-223 (свежее, не
   использованное при разработке утверждение). Ключи для live есть локально (`TAVILY_API_KEY`,
   `EXA_API_KEY`, `OPENROUTER_API_KEY` в `.env`), просить доступ у владельца не нужно; сообщения в
   рабочие чаты не отправляются.
4. **FCT-140/179:** формулировки для проверки выбирает Reviewer, не Builder; мутационный прогон
   делает Reviewer и фиксирует RED.
5. **FCT-180/224:** регрессия direct/vision/summary/search + существующие команды/админка/стиль/
   QRNG/самодиагностика/память/истории/PG — существующими наборами, не новым фреймворком.
6. **Артефакт приёмки:** `plans/features/fc-trust-01/acceptance/` — по одному компактному
   результату на группу (сценарий → наблюдаемый факт → trace/ref → вердикт), без гигабайтных
   дампов и без секретов.
7. **Невыполнимо без деплоя:** §5.27 (фактически отправленный текст) — только READY_FOR_LIVE.

---

## 7. FCT-S8-RELEASE — что требуется для закрытия эпика

| req_id | Что требуется | Когда закрывается |
|---|---|---|
| FCT-220 | независимый replay Миронова (из S7, §5.1) | до релиза |
| FCT-221 | ревью-подтверждение отсутствия подмены «лексика=доказательство», «URL=первоисточник», «raw search_text=evidence» | до релиза |
| FCT-222 | различение technical/refuted/conflict/logical/unknown во всех стадиях (тест + E2E) | до релиза |
| FCT-223 | живой E2E с действующими провайдерами и свежим утверждением | до релиза |
| FCT-224 | отсутствие регрессий (наборы + смоук) | кандидат + подтверждение после деплоя |
| FCT-225 | сверка старых FC/FCP-карт с deployed SHA | **после деплоя** (D-S8-1) |
| FCT-226 | настройки владельца/промпты не изменены (хеши до/после) | до + после |
| FCT-227 | стандартные merge/review/deploy/health + краткий отчёт | **после деплоя** |
| FCT-195 | негативные кейсы Reviewer + реальный провайдер DevOps + штатный деплой + пост-проверки | **после деплоя** |
| FCT-196 | уборка временных артефактов после каждого среза | по ходу (сейчас частично) |
| FCT-197 | Reviewer может вернуть блокирующий дефект с контрактом; нефундаментальное → backlog | по ходу (история это уже показывает) |
| FCT-198 | human gate только при реальной развилке | по ходу |
| FCT-208 | запрет DONE при оставшихся наблюдаемых нарушениях протокола | финальный аудит |

**Релизный конвейер (существующий, без новых гейтов):** сборка на выделенной release-ветке →
`requirements_gate.py check --stage review --slice … --candidate …` → независимое ревью →
`--stage deploy` → штатный деплой (`git pull --ff-only` + restart на 192.255.209.205) →
`--stage release --deployed-commit …` → пост-проверки (identity/version/DDL/health/settings/
bot_outputs/эффективные флаги) → отчёт. Для честного разделения «инженерия готова / приёмка
ждёт будущего» — `--stage delivery --strict-evidence` только для genuinely future-only строк
(здесь таких нет, кроме §5.27/панелей на проде).

---

## 8. Статусная дельта

### 8.1 Что можно перевести **сейчас** (без нового кода)

**Ни одной строки S5–S8.** Основания:

1. `READY_FOR_LIVE` по канону — только postdeploy-проверка; у S5/S6 осталась незакрытая
   детерминированная часть (FCT-801 дата, FCT-901/902/903/904/906), поэтому перевод был бы
   перекрашиванием.
2. Ни у одной строки S5–S8 нет row-bound evidence на `9709b14af`: все PENDING (S5 — 8 items + 1
   dup, S6 — 6 + 3). Артефакты S4 U3 (`50ad6040`) привязаны к 193/023/602/603/305/702, а не к
   801–805/901–906.

### 8.2 Что переводится после какого юнита

| После | req_id | Целевой статус | Основание |
|---|---|---|---|
| S5-U1 | FCT-304, FCT-801, FCT-804 | **VERIFIED** | контракт детерминирован, live не требуется |
| S5-U1 | FCT-802, FCT-803, FCT-805 | **REVIEW** → VERIFIED после живого прогона | детерминированная часть закрыта, проза — живая |
| S5-U1 | L00076, L00174, MAN-FCT-23 | следует за owner-строками | своего acceptance нет |
| S6-U1+U2 | FCT-901, FCT-903 | **REVIEW** | агрегаты/счётчики на реальных прогонах кандидата |
| S6-U1(+U2) | FCT-902 | **REVIEW** | сквозная трасса на реальном прогоне |
| S6-U1+U3 | FCT-904 | **REVIEW** | приватная разборка + запрет внутреннего в публичном |
| S6-U3 | FCT-905, FCT-906, FCT-317 | **REVIEW** (905/906) / **VERIFIED** (317) | 317 полностью детерминирован |
| S6-U3 | FCT-316 | **READY_FOR_LIVE** | после смены заводского значения остаётся только прод |
| S6-U1+U2 | FCT-194 | **READY_FOR_LIVE** | панель на реальных прод-прогонах |
| S7 | FCT-150…175, FCT-177…179, FCT-020/021, FCT-001, FCT-140/180 | **VERIFIED** после приёмки | приёмка на кандидате + ревью |
| S7 | FCT-176 | **READY_FOR_LIVE** | нужен фактически отправленный текст |
| S8 | FCT-220…223, FCT-226 | **VERIFIED** до релиза | артефакты приёмки/хеши |
| S8 | FCT-224 | **VERIFIED** после подтверждения на деплое | регрессия на выложенном |
| S8 | FCT-195, FCT-225, FCT-227 | **READY_FOR_LIVE**/закрытие после деплоя | по определению |
| S8 | FCT-196, FCT-197, FCT-198, FCT-208 | закрываются в финальном аудите | процессные |

### 8.3 Что остаётся PENDING и почему

* FCT-801/304/804 — PENDING до S5-U1 (нет доказательства).
* FCT-802/803/805 — PENDING до S5-U1 (нет row-bound теста/ревью).
* FCT-901/902/903/904/905/906 — PENDING до S6-U1/U2/U3 (инженерия не сделана).
* FCT-316/317/194 — PENDING до S6-U3/U2.
* S7 — все PENDING: приёмки не было; часть строк принципиально закрывается только приёмкой.
* S8 — все PENDING: релиза 2.58.267-эпика ещё не было.

---

## 9. Что осталось до DONE эпика (вне S5–S8)

| Слайс | Открытые строки | Что нужно |
|---|---|---|
| S0 | FCT-209, FCT-211, FCT-011 (×4), FCT-131…136 + additional FCT-214/209/211/212/010/011/012/130/137/190 | FCT-209/211 закрываются уже существующими артефактами (readiness 27.11 + `s4-design §0`: HEAD/деревья/настройки/deployed SHA); FCT-011 — контрольная база из 4 ссылок в приёмке; FCT-131…136 — таблица сверки старых карт (D-S8-1); FCT-010 — replay инцидента (S7) |
| S1 | FCT-113 (×4, REVIEW) | ось `assertion_kind` выложена (`planner.py:370-387, 436-452`), нужен row-bound review/live-уточнение |
| S2 | FCT-022, 101–106, 701 (READY_FOR_LIVE ×8) | закрываются живой проверкой Telegram-входов (S7/после деплоя) |
| S3 | FCT-192 (REVIEW), 3 duplicate PENDING | FCT-192 — review/live по текущему кандидату; duplicate следуют за owner-строками |
| S4 | FCT-503 PENDING, FCT-504/604/1002 REVIEW, FCT-1001 PENDING | 503/504/604/1002 — живая семантика и публикация (S7); **FCT-1001 — открытый scope-вопрос D8** (search backoff vs LLM backoff) — решение Architect/PM, иначе строка зависнет |
| S5/S6 | 14 items + 4 additional | §4 |

Итого до DONE: закрыть S5/S6 (§4), провести S7 и S8, плюс 5 решений/проверок вне слайсов
(FCT-011 база, FCT-131…136 сверка, FCT-1001 scope, FCT-192 review, READY_FOR_LIVE S2).

---

## 10. Что невыполнимо в этом контуре (честно)

1. **30/30 сценариев на реальных провайдерах** как обязательное условие — не требуется и не
   пропорционально (правило 25.11.2026); заменяется детерминированным прогоном через настоящий
   вход + живой поднабор (§6.3).
2. **Визуальный Telegram-рендеринг** — веб-маршрута публикации нет; проверяется текстовый уровень
   (U3) и фактически отправленный текст после деплоя (`mca_bot_outputs`).
3. **`entity_collision` и `verdict_mismatch` как новые метрики** — вводить новые счётчики нельзя
   без решения; либо вывод из существующих сигналов (`attribution`/`author_identity_kind`,
   validator `corrected`), либо честное «не измеряется» (D-S6-2).
4. **Качество «естественности/характера» как критерий приёмки** — вне инженерной приёмки; живая
   оценка владельцем при обычном использовании не является гейтом и не блокирует очередь.
5. **Сверка старых FC/FCP-карт** — административная работа PM/Orchestrator (D-S8-1), не код.
6. **Единый «второй» контур наблюдаемости** — запрещён; агрегаты считаются по своей таблице и
   существующей вкладке.

---

## 11. Машиночитаемый блок

```json
{
  "schema": "fc-trust-s5-s6-scoping-v1",
  "date": "2026-11-28",
  "base": {
    "deployed_commit": "9709b14af6d87a9de18a53825542f7c60c2ffe1f",
    "product_commit": "718fe0a824522d68aa58605fc2b8ef1711e62534",
    "version": "2.58.267",
    "map": "plans/features/fc-trust-01/requirements-map.json"
  },
  "row_counts": {
    "FCT-S5-RENDER": {"items": 8, "additional": 1, "required": 6, "duplicate": 3},
    "FCT-S6-OBSERVABILITY": {"items": 6, "additional": 3, "required": 9, "duplicate": 0},
    "FCT-S7-ACCEPT": {"items": 32, "additional": 3, "required": 35, "duplicate": 0},
    "FCT-S8-RELEASE": {"items": 8, "additional": 5, "required": 13, "duplicate": 0}
  },
  "units": [
    {
      "id": "S5-U1",
      "slice": "FCT-S5-RENDER",
      "role": "Builder",
      "rows": ["FCT-304", "FCT-801", "FCT-802", "FCT-803", "FCT-804", "FCT-805",
               "L00076", "L00174", "MAN-FCT-23"],
      "files": [
        "services/factcheck_service.py",
        "services/factcheck_renderer.py",
        "services/factcheck_orchestrator.py",
        "tests/test_fc_trust_render.py",
        "tests/test_fc_trust_s5_writer.py"
      ],
      "depends_on": [],
      "serializes_on": ["factcheck_orchestrator.py"],
      "verification": ["contract tests", "mutation control (4)", "independent review"],
      "decision": "D-S5-1"
    },
    {
      "id": "S6-U1",
      "slice": "FCT-S6-OBSERVABILITY",
      "role": "Builder",
      "rows": ["FCT-901", "FCT-902", "FCT-903", "FCT-904", "FCT-316"],
      "files": [
        "services/database.py",
        "services/temporal_factcheck.py",
        "services/factcheck_orchestrator.py",
        "handlers/factcheck.py",
        "tests/test_fc_trust_observability.py",
        "tests/test_t5150_startup_migrations_round1046.py"
      ],
      "depends_on": ["S5-U1"],
      "serializes_on": ["factcheck_orchestrator.py"],
      "migration": "schema v50 (additive ALTER, PRAGMA table_info guard, PG no-op)",
      "verification": ["write/read round-trip", "correlation join test", "legacy row test",
                       "idempotent migration"],
      "decision": "D-S6-1"
    },
    {
      "id": "S6-U2",
      "slice": "FCT-S6-OBSERVABILITY",
      "role": "Builder",
      "rows": ["FCT-901", "FCT-903", "FCT-194"],
      "files": [
        "services/database.py",
        "web/api/routes.py",
        "web/app.js",
        "tests/test_fc_trust_observability.py",
        "tests/js/round1044_temporal_factcheck_ui_test.js"
      ],
      "depends_on": ["S6-U1"],
      "serializes_on": ["web/api/routes.py", "web/app.js"],
      "verification": ["API aggregate on seeded rows", "empty DB -> null", "JS render test",
                       "negative control: UI stub values"],
      "decision": "D-S6-2"
    },
    {
      "id": "S6-U3",
      "slice": "FCT-S6-OBSERVABILITY",
      "role": "Builder",
      "rows": ["FCT-904", "FCT-905", "FCT-906", "FCT-316", "FCT-317"],
      "files": [
        "services/param_catalog.py",
        "config/settings.py",
        "web/app.js",
        "tests/test_fc_trust_observability.py"
      ],
      "depends_on": [],
      "serializes_on": ["web/app.js"],
      "verification": ["every factcheck limit has spec+effective+source",
                       "three axes are independent", "no secrets/raw chat in rows/events",
                       "public text has no trace id/CoT/config",
                       "mutation: stored value instead of effective -> RED"],
      "decision": "D-S6-3"
    }
  ],
  "order": ["S5-U1", "S6-U1", "S6-U2", "S7", "S8"],
  "parallel": [["S6-U3", "S6-U1"]],
  "decisions": [
    {"id": "D-S5-1", "owner": "Orchestrator",
     "question": "extend S5 write scope to factcheck_service.py (payload date) + s5_writer test, or split a S4-remainder unit"},
    {"id": "D-S6-1", "owner": "Orchestrator",
     "question": "extend S6 write scope to database/temporal/orchestrator/handler/migration test; drop usage_events/pipeline_analytics"},
    {"id": "D-S6-2", "owner": "Orchestrator/PM",
     "question": "approve derivation of snippet_only/date_unknown/entity_collision/media_partial/verdict_mismatch from existing signals, honest 'not measured' otherwise"},
    {"id": "D-S6-3", "owner": "Orchestrator",
     "question": "private trace texts live in mca_factcheck_runs under global-admin; events stay R17-safe"},
    {"id": "D-S8-1", "owner": "PM/Orchestrator",
     "question": "owner of the old FC/FCP map reconciliation with deployed SHA (FCT-225)"}
  ],
  "status_plan": [
    {"after": "S5-U1", "rows": ["FCT-304", "FCT-801", "FCT-804"], "status": "VERIFIED"},
    {"after": "S5-U1", "rows": ["FCT-802", "FCT-803", "FCT-805"], "status": "REVIEW"},
    {"after": "S6-U1+U2", "rows": ["FCT-901", "FCT-903"], "status": "REVIEW"},
    {"after": "S6-U1", "rows": ["FCT-902"], "status": "REVIEW"},
    {"after": "S6-U1+U3", "rows": ["FCT-904"], "status": "REVIEW"},
    {"after": "S6-U3", "rows": ["FCT-905", "FCT-906"], "status": "REVIEW"},
    {"after": "S6-U3", "rows": ["FCT-317"], "status": "VERIFIED"},
    {"after": "S6-U3", "rows": ["FCT-316"], "status": "READY_FOR_LIVE"},
    {"after": "S6-U1+U2", "rows": ["FCT-194"], "status": "READY_FOR_LIVE"},
    {"after": "S7", "rows": ["FCT-150..175", "FCT-177..179", "FCT-001", "FCT-140", "FCT-180"],
     "status": "VERIFIED"},
    {"after": "S7", "rows": ["FCT-176"], "status": "READY_FOR_LIVE"},
    {"after": "S8", "rows": ["FCT-195", "FCT-225", "FCT-227"], "status": "READY_FOR_LIVE"}
  ],
  "now": {"transitions": 0,
          "reason": "no row-bound evidence on 9709b14af and no row whose only remaining proof is postdeploy"},
  "infeasible": [
    "30/30 scenarios against live providers as a mandatory gate",
    "visual Telegram rendering without a real send",
    "new entity_collision/verdict_mismatch metrics without a decision",
    "long-term speech quality as an acceptance criterion",
    "old FC/FCP map reconciliation as Builder work"
  ]
}
```

---

## 12. Итог в одну фразу

Завтра начинать с **S5-U1** (одна малая продуктовая дельта — дата в Writer payload — плюс
доказательные тесты и обязательные мутации), сразу после него **S6-U1** (сшить run ↔ события ↔
отправленный текст и сохранить недостающие звенья), затем параллельно **S6-U3** и, после U1,
**S6-U2**; S7 — детерминированная приёмка через настоящий вход со живым поднабором, S8 — штатный
релиз и пост-проверки. До закрытия эпика, кроме S5–S8, остаются FCT-503/504/604/1001/1002,
READY_FOR_LIVE-строки S2, FCT-192 и административная сверка старых карт.
