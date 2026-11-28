# FC-TRUST-01 — deployed-byte addendum к триажу 2.58.275 (2026-11-29)

**Назначение.** Ограниченная проверка 14 REVIEW-строк, у которых reviewed-кандидат не является
предком прода: идентичны ли проверенные байты выложенным. Это **не** новый цикл ревью и **не**
повторная приёмка эпика. Карта не редактировалась, деплой не заявляется, ни одна строка не
переведена в VERIFIED.

Прод: **2.58.275 @ `8daef97c8`** (tree `087b8888`), подтверждён
`plans/features/unified-reply/evidence/release-2.58.275/deploy-2.58.275.md` (prod HEAD, version
в трёх источниках, healthz 200). Продуктовые байты `8daef97c8` равны собранному `5c16e8e73`:
`git diff 5c16e8e73 8daef97c8 -- services/ handlers/ web/ config/ tests/` пуст.

**Важно про checkout.** Локальный `master` — другая линия: `8daef97c8` не его предок, а каталоги
`release-2.58.265/268/269/271` в master-дереве отсутствуют. Они существуют в объектах git на
release-ветках (коммиты `55178d5bd`, `e46aa0696`, `6d97c02d8`, `3a78484b9` и deploy-коммиты
`cb47e84c5`, `e636817f1`, `9b854a67a`, `cd30faac1`). Все сверки выполнены по git-объектам, не по
рабочему дереву.

## Метод

Для каждого кандидата взят точный список продуктовых файлов из его evidence и release-identity,
затем для каждой ревизии посчитан sha256 содержимого blob:

```
git show <rev>:<path> | python -c "import sys,hashlib;print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())"
git rev-parse <rev>:<path>          # git blob sha1 для сверки с identity.txt / assembly.md
git diff <release_sha> 8daef97c8 -- <files>
```

Независимая сверка: per-file sha256/blobs из `release-2.58.263/264/265/268/269/271/raw/identity*.txt`,
`raw/SHA256SUMS`, `assembly.md` и deploy-документов. Все они совпали с пересчётом из git.

## 1. Идентичность «reviewed-кандидат → его релиз»

| Группа строк | Reviewed-кандидат | Релиз | Deployed SHA релиза | Продуктовые файлы | Кандидат == релиз |
|---|---|---|---|---|---|
| FCT-113 ×4 | `c55b0ddb4` | 2.58.264 | `c67683dd6` | `services/factcheck_{planner,service,orchestrator}.py` | **да** (3/3) |
| FCT-504, FCT-604 | `6ab3b718a` | 2.58.265 | `55178d5bd` | `services/factcheck_{planner,service,orchestrator}.py` | **да** (3/3) |
| FCT-802, 803, 805 | `a0a34dcd3` | 2.58.268 | `e46aa0696` | `services/factcheck_service.py` | **да** (1/1) |
| FCT-901, 902, 904 | `fa3cb0391` | 2.58.269 | `6d97c02d8` | `handlers/factcheck.py`, `services/{database,factcheck_orchestrator,factcheck_service,temporal_factcheck}.py` | **да** (5/5) |
| FCT-903 | `936bc31a7` | 2.58.271 | `3a78484b9` | `services/temporal_factcheck.py` | **да** (1/1) |
| FCT-192 | `a50bcaf6a` | 2.58.263 | `4cdd72e17` | `services/{factcheck_context,factcheck_planner,factcheck_service,param_catalog}.py` | **да** (4/4) |

Это факт доставки: проверенные байты действительно были собраны и выложены в своих релизах
(identity/deploy-документы фиксируют равенство блобов на проде). Он **не** закрывает acceptance.

## 2. Идентичность «релиз → 2.58.275»

sha256-префиксы (16 hex) содержимого `git show <rev>:<path>`; полные суммы совпадают с
`raw/identity*.txt`/`SHA256SUMS` там, где они записаны.

| Строки | Файл | sha256 @ кандидат | sha256 @ релиз | sha256 @ 2.58.275 | cand==rel | rel==275 |
|---|---|---|---|---|---|---|
| FCT-113 | `services/factcheck_planner.py` | `3dfe8021a36f2136` | `3dfe8021a36f2136` | `ec49ca27fe14a474` | да | **нет** |
| FCT-113 | `services/factcheck_service.py` | `e38ab8a63fe566a5` | `e38ab8a63fe566a5` | `7866f3341fde9c0c` | да | **нет** |
| FCT-113 | `services/factcheck_orchestrator.py` | `62b64be13231a477` | `62b64be13231a477` | `01bb941b0d5a2b64` | да | **нет** |
| FCT-504/604 | `services/factcheck_planner.py` | `c5b9629c0efac4d1` | `c5b9629c0efac4d1` | `ec49ca27fe14a474` | да | **нет** |
| FCT-504/604 | `services/factcheck_service.py` | `5ec378f44897c42a` | `5ec378f44897c42a` | `7866f3341fde9c0c` | да | **нет** |
| FCT-504/604 | `services/factcheck_orchestrator.py` | `b2ad015e2d84fbf7` | `b2ad015e2d84fbf7` | `01bb941b0d5a2b64` | да | **нет** |
| FCT-802/803/805 | `services/factcheck_service.py` | `8d366068a721c9a4` | `8d366068a721c9a4` | `7866f3341fde9c0c` | да | **нет** |
| FCT-901/902/904 | `handlers/factcheck.py` | `42a467fc1ddb3660` | `42a467fc1ddb3660` | `6046df0c2f777446` | да | **нет** |
| FCT-901/902/904 | `services/database.py` | `84b82f808043caef` | `84b82f808043caef` | `84b82f808043caef` | да | да |
| FCT-901/902/904 | `services/factcheck_orchestrator.py` | `13b59e4257269561` | `13b59e4257269561` | `01bb941b0d5a2b64` | да | **нет** |
| FCT-901/902/904 | `services/factcheck_service.py` | `7866f3341fde9c0c` | `7866f3341fde9c0c` | `7866f3341fde9c0c` | да | да |
| FCT-901/902/904 | `services/temporal_factcheck.py` | `45175754fb4813f2` | `45175754fb4813f2` | `5f5d69bd8ea2599e` | да | **нет** |
| FCT-903 | `services/temporal_factcheck.py` | `5231d6b8238f5b17` | `5231d6b8238f5b17` | `5f5d69bd8ea2599e` | да | **нет** |
| FCT-192 | `services/factcheck_context.py` | `4b3f9b13d9d23e2a` | `4b3f9b13d9d23e2a` | `4b3f9b13d9d23e2a` | да | да |
| FCT-192 | `services/factcheck_planner.py` | `24fac41f25c67db4` | `24fac41f25c67db4` | `ec49ca27fe14a474` | да | **нет** |
| FCT-192 | `services/factcheck_service.py` | `2fddd5ca24348ca8` | `2fddd5ca24348ca8` | `7866f3341fde9c0c` | да | **нет** |
| FCT-192 | `services/param_catalog.py` | `225f4d152f4fd013` | `225f4d152f4fd013` | `225f4d152f4fd013` | да | да |

Итог (17 позиций «файл × группа»; `planner`/`service` повторяются в разных группах): **17/17 позиций равны своему релизу; 4/17 равны 2.58.275, 13/17 — нет.**
Ни один набор целиком не совпадает с 2.58.275.

Причина расхождений — последующие review-нутые слайсы FC-TRUST, менявшие те же файлы:
2.58.266 S4-U1 (`7d4ab2f00`), 2.58.267 S4-U3 (`390f146f0`), 2.58.268 S5-U1 (`4414a026c`),
2.58.269 S6-U1 (`f4ca6dc8d`), 2.58.271 S6-U2 (`b6132a81b`), 2.58.272 S6-U3 (`f6cd011e0`),
2.58.273 U1 (`324923b19`/`0fc7201ea`), 2.58.274 S4-reliability (`bd454b4fe`), 2.58.275 P0T-REPLY
(промпт-канон R4). Это не молчаливые правки: соответствующие строки карты (FCT-023/501/702/801/
1001/1002 и др.) имеют VERIFIED.

## 3. Менялась ли логика acceptance после релиза

| Строки | Файл(ы) с расхождением | Что именно изменилось | Логика acceptance |
|---|---|---|---|
| FCT-113 | planner, service, orchestrator | S4-U2 mapping PARTIAL→insufficient; S4-U1 publication_kind/время/медиа; S4-U3 подписи; S5 даты; S6-U1 relation/run-link; S6-U3 агрегаты и factory v2; U1 — семантический источник `assertion_kind` в `temporal_factcheck` | Ось `ASSERTION_KINDS` и структурный приоритет **сохранены** (`ASSERTION_KINDS`, `_analyst_assertion_kind` присутствуют в 2.58.275). Но семантический вход добавлен **после** reviewed-кандидата (`324923b19`); именно его наблюдаемое поведение ревью U1 оставило REVIEW. |
| FCT-504/604 | planner, service, orchestrator | S4-U1: publication_kind/раздельные даты/`unverified_media` и пересчёт `strength`; S5 даты; S6-U1 relation/run-link; S6-U3 factory v2 | Маппинг `CLAIM_OUTCOME_PARTIAL`→`insufficient` (ядро 504/604) **не тронут**; изменения аддитивны/относятся к evidence-strength и прошли отдельное ревью. |
| FCT-802/803/805 | service | Только `relation` в durable-evidence (+6 строк, S6-U1) | Логика блока `dates` и «unknown не подменяется now()» **не менялась**. |
| FCT-901/902/904 | handlers, orchestrator, temporal | S4-reliability: `cooldown_claim` + возврат слота при отмене; S6-U3: factory v2 ON; S6-U2/U1: агрегаты и нормализация частей — аддитивно | Run-link (`pipeline_run_id`, `record_delivery_stage`, колонки v50) **сохранён**; `database.py` и `factcheck_service.py` байт-идентичны. |
| FCT-903 | temporal | U1: `_analyst_assertion_kind`/`_validated_evidence_quotes` (+84 строки) и промпт | Функция `aggregate_factcheck_snapshots` и счётчики **не менялись** (кандидат `936bc31a7` byte-identical на 2.58.271). |
| FCT-192 | planner, service | S1, S4-U2, S4-U1, S5, S6-U1 — те же аддитивные слайсы; U1 добавил year-conflict/`evidence_quotes` в `search_aggregator`/`temporal_factcheck` | Структурный provider result, claim-aware basis и исключение rejected chunks **сохранены**; семантическая оценка claim↔passage по-прежнему отсутствует (S4). |

## 4. Покрытие acceptance по строкам

| req_id | Acceptance (кратко) | Чем покрыт | Что осталось недоказанным |
|---|---|---|---|
| FCT-113 ×4 | четыре типа утверждения различаются и не смешиваются | Структурная ось + closed set + downgrade; U1-тесты `test_fc_trust_assertion_kind.py` (byte-identical на проде) | Наблюдаемое семантическое различение `decision_status`/`normative_state_on_date` на deployed-пути; review U1 прямо оставляет REVIEW (semantic axis — U2/S4). |
| FCT-504 | единая доказательная логика temporal/non-temporal | 24 verdict-теста, negative control; маппинг сохранён | User-facing wording/basis (U3) и живое поведение на реальном прогоне. |
| FCT-604 | позитивные вердикты не запрещены, нет вечного insufficient | Те же verdict-тесты | Истинные новости с достаточными первоисточниками на реальном прогоне; живая проверка. |
| FCT-802 | публичная речь следует Personality Core/Expression/Style, выбору чата | Payload/структура дат; промпт-канон byte-identical | Живой Writer prose/жанр, выбор чата, не-перезапись пользовательских промптов. |
| FCT-803 | неизвестное не выдаётся за проверенное; нет второго текстового агента | Unknown-guard, negative control, renderer/orchestrator не тронуты, канон един | Живой Writer: «unknown не как verified» в фактическом тексте. |
| FCT-805 | даты/оговорки/ссылки не дублируются; человеческий жанр и типографика | Структура payload | Дублирование по абзацам, жанр и типографика — не тестировались/live. |
| FCT-901 | Статус/Аналитика показывают последние прогоны и агрегаты | U1 run data; U2 счётчики; U3 API+блок панели | Живой рендер панели и реальный прогон v2 (deploy-2.58.272 прямо фиксирует, что не выполнялись); полнота списка (providers/причины/страницы/API-токены). |
| FCT-902 | полная трасса target→…→фактически отправленный текст | U1: correlation + deliver + provenance; review: звено закрыто | Расширенные стадийные поля (queries/providers/tokens) вне U1/U3; живая сквозная трасса, включая фактически отправленный текст. |
| FCT-904 | приватная диагностика run; публичный ответ без trace id/CoT/промптов/конфигов | U1 legacy-run; U3 панель/API | Полный инвентарь запрещённого во всех публичных путях — отдельный шаг (так и записано в U3); живая проверка публичного ответа. |
| FCT-903 | счётчики только из реальных событий, не mock/UI | U2 счётчики; U3 панель | `entity_collision`/`media_partial` не имеют durable-сигнала (честный `None`); живой рендер панели. |
| FCT-192 | структурный результат, claim↔passage по существу, rejected chunks вне proof basis, bounded refinement | S3 structural + claim-aware basis + exclusion; U1 year-conflict/quotes shape | Семантическая оценка claim↔passage (решение модели, S4); живая проверка refinement на реальных ресурсах. |

## 5. Вердикт по строкам

Определения: `BYTE_IDENTICAL_ACCEPTANCE_COVERED` — байты кандидата равны выложенным **и** acceptance
покрыт; `BYTE_IDENTICAL_ACCEPTANCE_PARTIAL` — байты равны выложенным, acceptance частично;
`BYTES_DIFFER` — acceptance-релевантные байты в 2.58.275 отличаются от reviewed-кандидата.

| req_id | Reviewed candidate | Deployed release | Product files identical? | Acceptance covered? | Вердикт |
|---|---|---|---|---|---|
| FCT-113 ×4 | `c55b0ddb4` | 2.58.264 | к релизу — да; к 2.58.275 — **нет** (planner/service/orchestrator) | частично (структурная ось; семантика — нет) | **BYTES_DIFFER** (additive reviewed slices + U1 semantic source; acceptance остаётся partial) |
| FCT-504 | `6ab3b718a` | 2.58.265 | к релизу — да; к 2.58.275 — **нет** (3 файла) | частично (U3/live) | **BYTES_DIFFER** (additive; verdict mapping сохранён; acceptance partial) |
| FCT-604 | `6ab3b718a` | 2.58.265 | к релизу — да; к 2.58.275 — **нет** (3 файла) | частично (позитивные вердикты/live) | **BYTES_DIFFER** (то же; acceptance partial) |
| FCT-802 | `a0a34dcd3` | 2.58.268 | к релизу — да; к 2.58.275 — **нет** (service, +6 строк relation) | частично (live Writer prose/жанр) | **BYTES_DIFFER** (additive, acceptance logic не менялась; partial) |
| FCT-803 | `a0a34dcd3` | 2.58.268 | то же | частично (live) | **BYTES_DIFFER** (то же; partial) |
| FCT-805 | `a0a34dcd3` | 2.58.268 | то же | частично (live) | **BYTES_DIFFER** (то же; partial) |
| FCT-901 | `fa3cb0391` | 2.58.269 | к релизу — да; к 2.58.275 — **нет** (handlers/orchestrator/temporal; database/service идентичны) | частично (live панель/полнота) | **BYTES_DIFFER** (additive U2/U3/reliability; run-link сохранён; partial) |
| FCT-902 | `fa3cb0391` | 2.58.269 | то же | частично (extended fields/live) | **BYTES_DIFFER** (то же; partial) |
| FCT-904 | `fa3cb0391` | 2.58.269 | то же | частично (inventory публичных путей/live) | **BYTES_DIFFER** (то же; partial) |
| FCT-903 | `936bc31a7` | 2.58.271 | к релизу — да; к 2.58.275 — **нет** (temporal, только U1-аддитив) | частично (signals/live) | **BYTES_DIFFER** (counters не менялись; partial) |
| FCT-192 | `a50bcaf6a` | 2.58.263 | к релизу — да; к 2.58.275 — **нет** (planner/service; context/param идентичны) | частично (semantic claim↔passage) | **BYTES_DIFFER** (additive; structural logic сохранена; partial) |

**Итог: привязывать к deployed-byte 2.58.275 нельзя ни одну из 14 строк.** Ни одна не является
`BYTE_IDENTICAL_ACCEPTANCE_COVERED`; все — `BYTES_DIFFER` относительно 2.58.275, при этом все
равны байтам своего релиза. Даже при привязке к старому release-SHA acceptance остаётся частичным,
поэтому закрытия строк это не даёт.

## 6. Найденные факты (стабильные ID)

- **DBA-01 (факт доставки, не дефект).** 6/6 reviewed-кандидатов побайтово равны продуктовым файлам
  своих релизов (17/17 файлов); deploy-документы 263/264/265/268/269/271 фиксируют те же блобы на
  проде. Проверенные байты действительно выкладывались.
- **DBA-02 (ограничение привязки).** 13 из 17 позиций «файл × группа» отличаются на 2.58.275; ни один
  набор строк не идентичен полностью. Расхождения объяснимы последующими review-нутыми слайсами,
  но это **не** байт-идентичность кандидата проду.
- **DBA-03 (acceptance).** Все 14 строк остаются частично покрытыми; причины перечислены в §4.
  Ни одна не может быть закрыта этим addendum.
- **DBA-04 (расположение evidence, non-blocking).** Каталоги
  `release-2.58.265/268/269/271` отсутствуют в master-checkout; они доступны только через
  release-ветки. Это осложняет аудит из master, но не влияет на байты.
- **DBA-05 (ограничение измерения, non-blocking).** Deploy 2.58.275 измерял sha256 только файлов,
  изменённых этим релизом; байты factcheck-файлов на 2.58.275 подтверждаются цепочкой
  релизов/identity 2.58.273/274 и пустым diff `5c16e8e73..8daef97c8`, а не отдельным прямым
  измерением 275. Для вывода «кандидат == релиз» это не требуется; для утверждения о текущем
  проде это честно указано.
- **DBA-06 (нюанс FCT-113).** У строки есть и второй, ancestor-кандидат `0fc7201ea` (U1): его
  `temporal_factcheck.py` и `search_aggregator.py` байт-идентичны 2.58.275; `prompt_registry.py`/
  `prompt_migrations.py` изменены релизом 2.58.275 (канон P0T R4). Это не меняет вердикт:
  review U1 оставляет FCT-113 REVIEW по семантической оси.

## 7. Что не заявляется

- Ни одна строка не переведена в VERIFIED; карта и статусы не менялись.
- Байт-идентичность релизу не выдаётся за покрытие acceptance и не выдаётся за идентичность
  2.58.275.
- Деплой не заявляется и не проверялся; использованы существующие deploy-evidence.
- S7-харнесс, реальные провайдеры и живой Writer/панель не прогонялись.
