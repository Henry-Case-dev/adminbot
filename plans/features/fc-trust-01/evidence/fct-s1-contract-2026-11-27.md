# FCT-S1-CONTRACT — заморозка контракта цели, claim и провенанса (Architect, 27.11.2026)

Роль: Architect, read-only. Продуктовый код, тесты, карты, `progress_scope.json`, очередь и другие
evidence-файлы не изменялись. Создан только этот файл.

База контракта: **production `c974d3b81` = 2.58.256** (release/2.58.256-bundle). Планировочный
checkout (`master`, HEAD `6fa4017cf`) — линия документации; продуктовый код в ней расходится с
продом (см. §1). Все file:line ниже проверены через `git show c974d3b81:<path>`.

Срез: `FCT-S2-TARGET`, строки `FCT-022`, `FCT-101`, `FCT-102`, `FCT-103`, `FCT-104`, `FCT-105`,
`FCT-106`, `FCT-701`. Предшественники: `FCT-S0-CAUSE` (фактическая причина и effective-конфигурация)
и этот контракт. Контракт не создаёт новых сущностей, флагов, эндпоинтов, гейтов и обязательных
LLM-вызовов.

---

## 1. Обязательная поправка к readiness-артефакту

Readiness (`readiness-2026-11-27.md`, sha256 `f96a16e4…`) приводит якоря «код на HEAD»
`handlers/factcheck.py:422-426`, `:446-467`, `:515-522`. На **deployed SHA** этих строк в таком
смысле нет:

| Утверждение readiness | Факт на `c974d3b81` |
|---|---|
| `handlers/factcheck.py:422-426` — альбом как caption первого элемента | файл на проде 1363 строки; альбомная ветка `_extract_target_text`: **807-828**, `get_media_group_caption` — **821**; полный сбор альбома — `services/factcheck_service.py:1145-1481` |
| `:446-467` — `forward_source or author_name` без UID | `_transcription_forward_author`: **1126-1148**, возврат `row["forward_source"] or row["author_name"]` — **1145**; публикационная атрибуция — `services/factcheck_service.py:1420-1427`, `claim_anchor_author=requester_name` — **1476** |
| `:515-522` — три пути | диспетчеризация: **1338-1362** (`_pipeline_v2_enabled` → `_factcheck_temporal` → legacy) |
| «Файлы среза не пересекаются с S3..S6» | `services/factcheck_service.py` входит в write scope **S4**; тип `ClaimPublication` и `resolve_claim_publication` живут там. Пересечение существует и снимается порядком S2→S4 + разделением функций, а не декларацией (§5) |

Причина: планировочная линия и release-линия разошлись 29.10.2026 (`merge-base 3193b657`), у каждой
~2000 своих коммитов. **Builder обязан строить срез от `c974d3b81` (или от актуального deployed
HEAD), а не от `master`.** Якоря readiness годны только как указание на функции, не как file:line.

Ещё одна фактическая поправка: заводское значение `FACTCHECK_PIPELINE_V2_ENABLED=False`
(`config/settings.py:2906-2908`), но исторические evidence расходятся по effective-значению
(cfg-final/canary и smart-corrective-01: PG `true`; canary-run-20261114: `false`). В этом
read-only контракте прод не опрашивался. Effective-значение фиксирует S0/релиз; контракт ниже
не зависит от него и требует паритета цели при обоих состояниях флага.

---

## 2. Нормативный пайплайн (решение 1)

**Точка входа одна:** `handlers/factcheck.py:factcheck_handler` (1151-1365). Для нового входящего
сообщения цель, публикация и предмет разрешаются **один раз** в ingress (`_parse_trigger` 712-728 →
`_resolve_publication` 847-902 → `_probe_context` 905-929 → `_resolve_subject` 658-691), после чего
выполняется ровно одна исполняющая ветка. Нормативный исполняющий вход по архитектуре владельца
(`plans/current_task.md:10810`) — `factcheck_orchestrator.run_factcheck()` (1259-1332), т.е. путь
`pipeline_v2`. Пока миграционный рубильник `flags.factcheck_pipeline_v2` выключен, ту же роль
исполняет прямой `_factcheck_temporal` (135-360): он **обязан** давать те же target/provenance-поля
и не вправе иметь собственные эвристики цели. Legacy-ветка (1363+) допустима только когда
`MCA_TEMPORAL_FACTCHECK_ENABLED` выключен, потребляет уже разрешённые `target_text`/`forward_source`
и не является отдельным путём приёмки. Все ветки взаимоисключающие (ранний `return`); внутри v2
envelope→legacy fallback допустим только при недоступном envelope и обязан использовать тот же
`publication`/`subject` (`factcheck_orchestrator.py:1787`, `:2011-2095`).

**Один claim не обрабатывается дважды:** ровно одна ветка доставляет один ответ; отложенное
намерение отменяется свежим запросом (`_supersede_deferred_factcheck` 1051-1062;
`cancel_deferred_factcheck` 1136-1170); наблюдаемое — ровно одна трасса `factcheck_target` с
`route` и ровно одна доставка на (chat, цель, claim). Четвёртый путь не создаётся; tool/UI-ingress
(`services/tool_router.py:5993+`) — не message-путь и в этом срезе не меняется.

**Конфигурационный контракт активации.** Исправленное разрешение цели **не заводит нового флага**
и поэтому действует на всех маршрутах и при любом состоянии `pipeline_v2`. Приоритет существующего
флага сохраняется: hot `flags.factcheck_pipeline_v2` → env `FACTCHECK_PIPELINE_V2_ENABLED` → заводское
`False`; сохранённые PG/per-chat значения не сбрасываются. Приёмка S2 обязана пройти в **двух**
конфигурациях: (a) effective-конфигурация прода, зафиксированная S0/релизом; (b) противоположное
состояние `flags.factcheck_pipeline_v2`. Обе дают идентичные target/provenance-поля. Заводской
default в S2 **не меняется** (см. парк P6).

---

## 3. Приоритет разрешения цели (решение 2)

Порядок заморожен; каждый шаг либо даёт якорь, либо честно останавливается.

1. **TP1 — явный Reply-указатель.** Цель — сообщение, на которое ответили (`reply_to_message`), и
   его собственная публикация (text/caption/его media group). Соседнее сообщение не подставляется.
2. **TP2 — структурный антецедент намёка.** Если цель — референциальная реплика (местоимение/
   короткая реакция, существующий предикат `_is_referential`/`_claim_like_text`), исходная
   публикация ищется по структурной цепочке: `reply_to` цели → `quote` → родитель альбома по
   `reply_to_id`. Разрешается оригинал, несущий проверяемый тезис; ответ адресуется триггеру.
   Это закрывает инцидент «ответ о чужом видео/цели»: **непустой текст намёка не становится
   тезисом**, если есть структурный оригинал.
3. **TP3 — forward.** Если триггер/цель — пересылка, публикация = тело пересылки + caption; текст
   пересылки авторитетнее Vision. Идентичность источника — только из `forward_origin`
   (`origin_type` ∈ user/hidden_user/chat/channel, `origin_sender_user_id`), не из строки имени.
4. **TP4 — альбом.** Цель — вся media group; якорь каждого тезиса — элемент, который его несёт;
   порядок — по возрастанию `tg_message_id`; лимит 10 — предел Telegram, не искусственный cap.
5. **TP5 — контекстная инференция.** Только когда структурной связи нет и цель пустая/
   референциальная: существующий `_infer_source_claim` (662-684): тема по стеммам, при
   неразличимых кандидатах — `ambiguous` → уточнение, не вердикт. `tg`-близость допустима только
   как tiebreak равных по семантике и обязана быть видна как `basis=tiebreak`.
6. **TP6 — связанное медиа.** Только через существующий `media_readiness.resolve_target_media`
   (reply/quote/album/ветка/тот же UID); «последнее видео рядом» запрещено; неоднозначность →
   уточнение (`association_status=ambiguous`).
7. **TP7 — приоритет текста над Vision.** Caption/тело пересылки/транскрипт — текстовая часть
   тезиса; OCR/описание изображения — материал, не доказательство и не замена тексту. Сбой
   Vision ограничивает только медиа-часть (FCT-104/105).
8. **TP8 — запреты идентичности и доказательности.** Участник чата сопоставляется по `user_id`
   (`smart_messages.user_id`, `origin_sender_user_id`); совпадение display-name не создаёт связь с
   публичной персоной; `forward_source` никогда не выводится из `author_name`; текст чата —
   только `<chat_context>` (non-evidence), никогда не внешнее доказательство и не claim внешней
   новости. Узкое исключение: существующий name-fallback `media_readiness._same_author`
   (443-460) для привязки соседнего медиа при неизвестном UID сохраняется как есть; он не
   используется для идентичности персоны, forward origin или доказательности.

---

## 4. «Тот же claim» и наблюдаемое дедупликации (решение 3)

**Определение.** В S2 claim-идентичность — это **сегмент материала публикации** с уникальным
нормализованным текстом. Нормализация: casefold, схлопывание пробелов, снятие обрамляющей
пунктуации, снятие служебных меток (`Текст с изображения … (OCR, не слова автора):`,
`Визуальное описание изображения …`). Сегменты: text, caption, каждый OCR-блок, транскрипт,
command text, contextual claim.

**Правило.** Совпавшие после нормализации сегменты схлопываются в один: представитель — первый по
возрастанию `tg_message_id`, `member_tg_message_ids` — все элементы-носители в порядке сообщений.
Разный нормализованный текст (перефразировка, другие числа/сущности) — **разные** сегменты; их
семантическое слияние и независимость доказательств — S4, не S2. Перефразировка намеренно не
угадывается: детерминированное правило без LLM.

**Наблюдаемое (что доказывает, что дедуп сработал):**
- `publication.claim_segments` содержит ровно одну запись на повторённый тезис; у неё
  `member_tg_message_ids` = все элементы-носители (например `(71, 72, 73)`), `anchor_tg_message_id`
  = 71;
- `publication.text` содержит нормализованный тезис ровно один раз;
- `subject.text`/envelope `claim_text` совпадают с `publication.text` (существующая проверка
  `envelope_claim_matches_publication`);
- трасса `factcheck_target` содержит `claim_count=1` и упорядоченный `claim_anchor_ids`;
- два разных тезиса в альбоме дают `claim_count=2` и по одному анкору на сегмент (анти-переслияние).

---

## 5. Write scope и пересечение с S3..S6 (решение 6)

Основные файлы S2: `handlers/factcheck.py`, `services/factcheck_context.py`,
`services/factcheck_suitability.py`, `services/factcheck_orchestrator.py`,
`tests/test_fc_trust_target.py`, `tests/fixtures/fc_trust_target/**`.

**Вынужденное узкое расширение:** `services/factcheck_service.py` — только типы/функции
`ClaimPublication`, `ClaimMediaMaterial`, `resolve_claim_publication`, `load_claim_media`,
`trace_fields`, `emit_target_trace`. Без них нельзя добавить per-element provenance и claim-сегменты,
не создавая второй резолвер (запрещено). Этот файл входит в write scope S4, поэтому:

- S2 пишет **первым**; S4 по графу зависит от S2 и перебазируется, не откатывая поля S2;
- S2 не трогает `_check_claim_pipeline`, `FactCheckService`, вердикт/coverage/EvidenceMap;
- S4 не переразрешает цель и не переопределяет `claim_segments`;
- S3 (`factcheck_planner.py`, `search_aggregator.py`, `safe_fetch.py`, `factcheck_attribution.py`)
  не пересекается с S2 и остаётся параллельным; S5/S6 файлов S2 не касаются.

Изменения существующих тестов допускаются только там, где ассерт кодирует отменяемое поведение
(например `test_pipeline_v2_default_off_and_hot_prio` — **не** меняется, default не трогаем), с
поимённым обоснованием в evidence; ослаблять ассерты без заменяющего различающего кейса запрещено.
`config/settings.py` и `services/temporal_factcheck.py` в S2 **не входят**.

---

## 6. Контракт ответа/трассы (решение 4)

Новый эндпоинт не создаётся. Единственная поверхность — существующие
`ClaimPublication.trace_fields()` → `emit_target_trace` → `mca_events.emit_mca_event("factcheck_target")`
и лог-строка (`factcheck_service.py:1733-1777`). Только коды/ID/счётчики, без текстов реплик и URL.

Разрешённые и расширяемые аддитивно поля:

- **Разрешённая цель:** `target_source`, `target_kind`, `target_chat_id`, `target_tg_message_id`,
  `reply_to_tg_id`, `media_group_id`, `claim_origin`, `claim_anchor_tg_message_id`,
  `claim_anchor_source`, `claim_count`, `claim_anchor_ids` (упорядоченные), `target_elements`.
- **Провенанс:** `forward_origin_type` (user|hidden_user|chat|channel|none),
  `forward_sender_user_id` (int|null), `forward_chat_id`, `forward_message_id`,
  `forward_display_name` (только отображение), `author_identity_kind`
  (chat_participant|public_user|public_chat|hidden_name|unknown), `author_user_id`, `url_count`,
  `hint_resolution` (structural|topic|tiebreak|ambiguous|none).
- **Честное неизвестное:** пустая строка/`None` означает «резолвер не установил», а не
  правдоподобный флаг; `association_status` ∈ resolved|ambiguous|missing|not_attempted; при
  неразрешённом намёке `target_source` не выставляется в `contextual` без реального анкора;
  `author_identity_kind=unknown` + `attribution_method=unknown` для скрытого имени; медиа-pending
  выражается `media_dependency=pending`/`image_not_analyzed`, а не «нет тезиса».
- Совместимость: существующие поля и имена событий сохраняются; новые — только добавление.

---

## 7. Приёмка по строкам (решение 5)

| Строка | Наблюдаемая приёмка (S2) | Контрпример Reviewer |
|---|---|---|
| `FCT-022` | Для 7 форм входа (reply-text, reply-caption, forward+caption, ссылка, видео/транскрипт, альбом, связанная реплика) есть непустой subject; `target_source`/`claim_origin` называют фактический источник; отказ «нечего проверять» только при реально отсутствующем тезисе | reply на 1-й элемент альбома, caption на 3-м → subject из 3-го, не отказ |
| `FCT-101` | `target_chat_id`, реальные tg id, `reply_to_tg_id`, forward origin (type+UID), URL-якоря, caption, `elements` всех элементов альбома с порядком и per-element provenance | reply на 2-й из 3 элементов → `elements` = 3 по возрастанию, media_group_id и provenance на месте |
| `FCT-102` | Явный `фактчек` работает как раньше; произвольная просьба проходит существующий смысловой L1; дифф не добавляет новых триггер-регулярок/обязательных слов | статическая проверка диффа: новых regex в ingress нет; «это правда?» доходит до допуска |
| `FCT-103` | Reply на референциальный намёк с непустым текстом разрешается в структурный оригинал; при отсутствии структуры — однозначный контекстный антецедент; иначе уточнение без вердикта | «ну и что там?» reply на новость → цель = новость, не намёк; decoy ближе по tg id не побеждает |
| `FCT-104` | Тезис из caption/тела пересылки проверяется; сбой Vision добавляет только медиа-оговорку, не отменяет текстовую проверку | forward с caption + нечитаемое фото → вердикт по caption, оговорка только про изображение |
| `FCT-105` | Нет caption + Vision pending → durable-намерение, не «нет тезиса»; терминальный отказ ограничен медиа; при наличии текста проверка идёт сразу | фото pending + caption-тезис → проверка сразу; фото pending без текста → отложенное намерение |
| `FCT-106` | Идентичность — `author_identity_kind`+`author_user_id`; display-name нигде не связывается с персоной; `forward_source` не выводится из `author_name`; чат-текст только non-evidence | участник «Илон Маск» с тезисом → identity=chat_participant/UID, не персона; hidden-forward «Илон Маск» → unknown, не персона |
| `FCT-701` | Все элементы альбома с индивидуальными якорями и порядком; повторный нормализованный тезис → 1 сегмент с N анкорами; разные тезисы → N сегментов | caption #2 + OCR #1/#3 с тем же текстом → `claim_count=1`, `claim_anchor_ids=(71,72,73)`; два разных числа → `claim_count=2` |

Тип доказательства: unit/integration на фикстурах + прогон существующих focused-наборов фактчека;
live-часть (реальный Telegram update) — наблюдение агентов, не условие закрытия. Доказательство
привязывается к deployed SHA; строки закрываются только на выложенном SHA.

---

## 8. Контрпримеры Reviewer (мутации, которые обязаны убить тесты)

| ID | Мутация | Ожидаемое падение |
|---|---|---|
| M1 | вернуть сопоставление идентичности по display-name | FCT-106 |
| M2 | альбом только по caption первого элемента (`get_media_group_caption` вместо элементов) | FCT-104/701 |
| M3 | не разрешать антецедент референциального намёка (text намёка = тезис) | FCT-103 |
| M4 | убрать дедуп сегментов | FCT-701 (`claim_count` 3 вместо 1) |
| M5 | слить разные тезисы в один сегмент | FCT-701 (2 разных тезиса → 1) |
| M6 | при `vision_failed` подавлять текстовую проверку | FCT-104 |
| M7 | считать pending-медиа как «нет тезиса» | FCT-105 |
| M8 | выбирать цель по близости tg id / только по теме | FCT-103 (decoy) |
| M9 | передать чат-текст как claim/evidence | FCT-106 |
| M10 | изменить только v2-ветку, оставив temporal прямой иным | паритет при обоих состояниях флага |
| M11 | убрать supersede/cancel отложенного намерения | два ответа на один запрос |
| M12 | взять автора пересылки из строки имени вместо origin UID | FCT-106/101 |

---

## 9. Исключения среза (решение 6)

Не входят: retrieval, даты провайдера, чтение источников и доказательная фильтрация (S3); EvidenceMap,
вердикт, coverage/execution_status, промпты Analyst/Writer (S4); рендер/доставка (S5); счётчики,
трасса в админке, effective-настройки UI (S6); 30 сценариев §5 (S7); релиз и закрытие старых карт
(S8); tool/UI-ingress, второй FactCheck, параллельный SearchAggregator, новые сабагенты, новый общий
LLM-пайплайн, перестройка эмбеддингов, массовая чистка памяти/промптов; любые ручные проверки
владельца; новые эндпоинты и флаги.

---

## 10. Честные парки (не блокируют срез, не выдаются за сделанное)

- **P1.** Effective-значение `flags.factcheck_pipeline_v2` на проде в этой read-only работе не
  перепроверялось (исторические evidence расходятся). Его фиксирует S0/релиз; приёмка идёт на
  записанной конфигурации + альтернативном состоянии флага.
- **P2.** Семантическая идентичность перефразированных тезисов и независимость доказательств —
  S4. В S2 дедуп детерминированный (нормализованное равенство); перефразировка намеренно не
  сливается.
- **P3.** `hidden_user` forward не даёт UID: идентичность честно `unknown`/`hidden_name`, персона не
  утверждается. Живой чек реального hidden-forward update — необязательное наблюдение.
- **P4.** Внешний вид/рендер пересланных альбомов в клиенте не является контрактом S2; проверки —
  существующие harness/фикстуры, без QA владельца.
- **P5.** Долгосрочные показатели ложных срабатываний/пропусков — наблюдение, не приёмка.
- **P6.** Заводской default `FACTCHECK_PIPELINE_V2_ENABLED` и `FACTCHECK_SUITABILITY_GATE_ENABLED`
  в S2 не меняются: исправленный контракт цели безусловен и действует при любом состоянии флага.
  Если консолидирующий shell должен быть включён заводски, это отдельное активационное изменение
  с полным suite-доказательством (строка 10802 ТЗ), а не скрытая часть S2.
- **P7.** Tool/UI-ingress использует тот же сервис, но его target-путь — вне S2; менять его в этом
  срезе запрещено.

---

## 11. Что не переделывать (решение 7)

Q-07 (review `4b2ead7a…`, deploy 2.58.256); 27 VERIFIED строк QRNG-карты и 3 внешних IBM;
D6 (`SD1-D6-16`, `D6-19/20` на `aa4e9098a`); переиспользуемые VERIFIED-строки фактчека `FC-01.1`,
`FC-01.3`, `FC-03.2`, `FC-04.2..04.5`, `FC-07.1`, `FC-07.2`, `C1.7`, `C1.9`, `FC-05.3`, `RC-S031`,
`RC-TGT-EXPLICIT-HINT`, `RC-MED-RELATION-NOT-PRESENCE`, `FCV-ORD-01`, `ASAP-FC-ADMISSION-01`;
`FC-BACKEND` a9e91310; SafeFetcher/SSRF, версионную инвалидацию кеша, определения вердиктов,
запрет дампа промежуточных данных, L1→L2→Renderer; глобальный аудит 7536 требований и повторную
сверку deployed SHA/effective-флагов; архитектурный выбор трёх путей — он заморожен здесь и не
переоткрывается Builder'ом.

---

## 12. Машиночитаемый блок

```json
{
  "slice": "FCT-S1-CONTRACT",
  "base_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
  "base_version": "2.58.256",
  "planning_head": "6fa4017cf5a87852dfa7de28396a7a122c438fc3",
  "readiness_artifact_sha256": "f96a16e48800317488b438a8c832d7aef090a6e84f38bc6b60311fc85b5a9fe8",
  "normative_pipeline": {
    "authoritative_entry": "handlers/factcheck.py:factcheck_handler -> single target/publication/subject resolution -> services/factcheck_orchestrator.py:run_factcheck",
    "authority_source": "plans/current_task.md:10810 (owner: single ingress -> run_factcheck -> Planner/Search/Analyst/Writer/Renderer)",
    "route_roles": {
      "pipeline_v2": "normative execution entry; consumes handler-resolved publication/subject; envelope -> legacy fallback only when envelope unavailable",
      "temporal_direct": "compatibility shell used when flags.factcheck_pipeline_v2 resolves false; must produce identical target/provenance fields; no own target heuristics",
      "legacy": "fallback only when MCA_TEMPORAL_FACTCHECK_ENABLED is off; consumes the single resolved target_text/forward_source; not a separate acceptance path"
    },
    "activation": {
      "new_flag": false,
      "target_resolution_unconditional": true,
      "precedence": "hot flags.factcheck_pipeline_v2 -> env FACTCHECK_PIPELINE_V2_ENABLED -> factory false",
      "factory_default_changed_in_s2": false,
      "stored_overrides_preserved": true,
      "acceptance_configs": [
        "effective production configuration recorded by S0/release",
        "opposite state of flags.factcheck_pipeline_v2"
      ],
      "production_effective_value": "unknown_in_this_readonly_contract; recorded by S0",
      "suitability_gate_default_changed_in_s2": false
    },
    "single_resolution": true,
    "no_double_processing": "exactly one branch returns; deferred intent superseded/cancelled on fresh request; exactly one factcheck_target trace and one delivered verdict per (chat, target claim)",
    "no_fourth_path": true,
    "tool_ui_ingress": "out_of_scope_not_a_message_path"
  },
  "target_precedence": [
    "TP1 explicit reply pointer: replied message and its own publication; never a neighbour",
    "TP2 referential hint: structural antecedent (reply_to -> quote -> album parent reply_to_id) resolves the original publication; non-empty hint text is not the claim",
    "TP3 forward: forwarded body plus caption; forwarded text outranks Vision; identity only from forward_origin type and UID",
    "TP4 album: whole media group; per-thesis anchor on the element carrying it; ascending tg_message_id order; 10 is Telegram's limit",
    "TP5 context inference: only without structural link, existing _infer_source_claim; tiebreak by tg distance only among semantic equals and labelled basis=tiebreak; comparable candidates -> clarification",
    "TP6 linked media: existing media_readiness structural association only; no nearest-video rule; ambiguity -> clarification",
    "TP7 text over Vision: caption/forward body/transcript are the text claim; OCR/description is material and never a substitute; Vision failure limits only the media part",
    "TP8 identity and evidence boundary: chat participant matched by user_id; display-name equality never binds persona or forward identity (existing media_readiness name-fallback for adjacent media when UID is unknown is preserved); forward_source never derived from author_name; chat text is non-evidence context only"
  ],
  "dedup": {
    "claim_identity": "material segment of the publication with a unique normalized text",
    "normalization": "casefold; collapse whitespace; strip surrounding punctuation; strip service labels ('Текст с изображения ... (OCR, не слова автора):', 'Визуальное описание изображения ...')",
    "segment_sources": ["text", "caption", "ocr_block", "transcript", "command_text", "context_window"],
    "identity_rule": "normalized equality collapses into one segment; first carrier by ascending tg_message_id is the representative anchor; all carriers become member_tg_message_ids in message order",
    "distinctness_rule": "different normalized text (paraphrase, different numbers/entities) stays a different segment; semantic merge and evidence independence are S4",
    "observable": [
      "publication.claim_segments has exactly one entry per repeated thesis",
      "its member_tg_message_ids enumerates every carrier element in order",
      "publication.text contains the normalized thesis exactly once",
      "subject.text and envelope claim_text equal publication.text",
      "factcheck_target trace reports claim_count and ordered claim_anchor_ids"
    ],
    "anti_merge_observable": "two different theses in one album yield claim_count=2 with one anchor each",
    "forbidden": "no LLM call, no new regex set, no semantic paraphrase guessing inside S2"
  },
  "response_contract": {
    "surface": "existing ClaimPublication.trace_fields -> emit_target_trace -> mca_events 'factcheck_target' + log line; no new endpoint",
    "resolved_target_fields": [
      "target_source", "target_kind", "target_chat_id", "target_tg_message_id",
      "reply_to_tg_id", "media_group_id", "claim_origin", "claim_anchor_tg_message_id",
      "claim_anchor_source", "claim_count", "claim_anchor_ids", "target_elements"
    ],
    "provenance_fields": [
      "forward_origin_type", "forward_sender_user_id", "forward_chat_id", "forward_message_id",
      "forward_display_name", "author_identity_kind", "author_user_id", "url_count", "hint_resolution"
    ],
    "unknown_states": {
      "empty": "empty string or null means the resolver did not establish the value",
      "association_status": ["resolved", "ambiguous", "missing", "not_attempted"],
      "unresolved_hint": "target_source is never contextual without a real claim_anchor_tg_message_id; ambiguous -> clarification, missing -> honest refusal",
      "hidden_name": "author_identity_kind=hidden_name, author_user_id=null, attribution_method=unknown; no persona assertion",
      "media_pending": "media_dependency=pending / image_not_analyzed, not 'no claim'"
    },
    "compatibility": "existing field names and event names preserved; only additive fields",
    "privacy": "codes, IDs and counts only; no message texts, OCR texts or URLs in the event"
  },
  "rows": [
    {
      "id": "FCT-022",
      "slice": "FCT-S2-TARGET",
      "acceptance": "seven input shapes (reply-text, reply-caption, forward+caption, link, video/transcript, album, related reply) produce a non-empty subject with factual target_source/claim_origin; refusal only when no checkable thesis exists",
      "counterexample": "M2b",
      "evidence": ["unit", "integration", "existing focused factcheck suite"]
    },
    {
      "id": "FCT-101",
      "slice": "FCT-S2-TARGET",
      "acceptance": "publication carries chat_id, real tg ids, reply_to, forward origin type+UID, URL anchors, caption and ordered per-element provenance",
      "counterexample": "M12",
      "evidence": ["unit", "trace event fields"]
    },
    {
      "id": "FCT-102",
      "slice": "FCT-S2-TARGET",
      "acceptance": "explicit command unchanged; natural request admitted by existing semantic L1; diff adds no new trigger regex or required word",
      "counterexample": "M13",
      "evidence": ["diff check", "admission regression test"]
    },
    {
      "id": "FCT-103",
      "slice": "FCT-S2-TARGET",
      "acceptance": "reply to a referential hint with non-empty text resolves to the structural original; otherwise unambiguous context antecedent; ambiguity yields clarification without verdict",
      "counterexample": "M3",
      "evidence": ["unit", "decoy fixture"]
    },
    {
      "id": "FCT-104",
      "slice": "FCT-S2-TARGET",
      "acceptance": "caption/forward body is checked even when Vision fails; media notice covers only the affected part",
      "counterexample": "M6",
      "evidence": ["unit", "media fixture"]
    },
    {
      "id": "FCT-105",
      "slice": "FCT-S2-TARGET",
      "acceptance": "no caption plus pending Vision registers a durable intent; terminal media failure is an honest media-only refusal; a text thesis proceeds immediately",
      "counterexample": "M7",
      "evidence": ["unit", "deferred intent test"]
    },
    {
      "id": "FCT-106",
      "slice": "FCT-S2-TARGET",
      "acceptance": "identity is author_identity_kind plus author_user_id; display-name equality never binds persona or forward identity (existing media_readiness name-fallback for adjacent media when UID is unknown is preserved); forward_source never from author_name; chat text is non-evidence context",
      "counterexample": "M1",
      "evidence": ["unit", "trace event fields", "no name-in-query assertion"]
    },
    {
      "id": "FCT-701",
      "slice": "FCT-S2-TARGET",
      "acceptance": "all album elements collected with individual anchors and order; repeated normalized thesis is one claim segment with all member anchors; distinct theses stay separate",
      "counterexample": "M4",
      "evidence": ["unit", "claim_segments trace"]
    }
  ],
  "counterexamples": [
    {"id": "M1", "mutation": "revert identity matching to display name", "must_fail": ["FCT-106"]},
    {"id": "M2", "mutation": "album resolved only from first-element caption", "must_fail": ["FCT-104", "FCT-701"]},
    {"id": "M2b", "mutation": "reply to album element 1 while caption lives on element 3 yields refusal", "must_fail": ["FCT-022"]},
    {"id": "M3", "mutation": "skip referential antecedent resolution", "must_fail": ["FCT-103"]},
    {"id": "M4", "mutation": "remove segment dedup", "must_fail": ["FCT-701"]},
    {"id": "M5", "mutation": "merge distinct theses into one segment", "must_fail": ["FCT-701"]},
    {"id": "M6", "mutation": "suppress text claim when Vision fails", "must_fail": ["FCT-104"]},
    {"id": "M7", "mutation": "treat pending media as no claim", "must_fail": ["FCT-105"]},
    {"id": "M8", "mutation": "pick target by tg proximity or topic only", "must_fail": ["FCT-103"]},
    {"id": "M9", "mutation": "pass chat text as claim or evidence", "must_fail": ["FCT-106"]},
    {"id": "M10", "mutation": "change v2 target semantics only, leave temporal direct divergent", "must_fail": ["FCT-022", "FCT-101", "FCT-103", "FCT-701"]},
    {"id": "M11", "mutation": "remove supersede/cancel of deferred intent", "must_fail": ["FCT-105"]},
    {"id": "M12", "mutation": "take forward author from display string instead of origin UID", "must_fail": ["FCT-101", "FCT-106"]},
    {"id": "M13", "mutation": "add a new trigger regex or required word", "must_fail": ["FCT-102"]}
  ],
  "write_scope": {
    "primary_files": [
      "handlers/factcheck.py",
      "services/factcheck_context.py",
      "services/factcheck_suitability.py",
      "services/factcheck_orchestrator.py",
      "tests/test_fc_trust_target.py",
      "tests/fixtures/fc_trust_target/**"
    ],
    "narrow_shared_file": {
      "path": "services/factcheck_service.py",
      "owned_symbols": ["ClaimPublication", "ClaimMediaMaterial", "resolve_claim_publication", "load_claim_media", "trace_fields", "emit_target_trace"],
      "must_not_touch": ["_check_claim_pipeline", "FactCheckService", "verdict", "coverage", "EvidenceMap"],
      "serialization": "S2 writes first; S4 depends on S2 and rebases; no parallel S2/S4 write"
    },
    "existing_tests": "narrow assertion updates only where they encode superseded behavior; per-test justification; no weakening without a replacement discriminating case",
    "not_in_scope": ["config/settings.py", "services/temporal_factcheck.py", "services/factcheck_planner.py", "services/factcheck_renderer.py", "web/**"]
  },
  "exclusions": [
    "retrieval, provider dates, source reading, evidence filtering (S3)",
    "EvidenceMap, verdict, coverage/execution_status, Analyst/Writer prompts (S4)",
    "rendering and delivery (S5)",
    "counters, admin trace, effective settings UI (S6)",
    "30 scenario suite (S7)",
    "release and old map closure (S8)",
    "tool/UI ingress, second FactCheck, parallel SearchAggregator, new subagents, new generic LLM pipeline, embedding rebuild, memory/prompt mass cleanup",
    "any owner manual QA",
    "new endpoints, new flags, new gates, artificial caps"
  ],
  "parks": [
    "P1 production effective flags.factcheck_pipeline_v2 not re-verified in this read-only contract; recorded by S0/release",
    "P2 paraphrase-level claim identity and evidence independence are S4; S2 dedup is deterministic normalized equality only",
    "P3 hidden_user forward has no UID: honest unknown identity; live hidden-forward check is optional observation",
    "P4 client rendering of forwarded albums is not an S2 contract; agent harness/fixtures, no owner QA",
    "P5 long-run false-positive/false-negative rates are observation, not acceptance",
    "P6 factory defaults of FACTCHECK_PIPELINE_V2_ENABLED and FACTCHECK_SUITABILITY_GATE_ENABLED are not changed in S2; corrected target contract is unconditional; a separately evidenced activation change is required if the consolidation shell must be factory-on",
    "P7 tool/UI ingress target path is out of S2 and must not be altered"
  ],
  "do_not_redo": [
    "Q-07 review 4b2ead7a and release 2.58.256",
    "27 VERIFIED QRNG rows and 3 external IBM rows",
    "D6: SD1-D6-16, D6-19/D6-20 on aa4e9098a",
    "reusable VERIFIED factcheck rows FC-01.1, FC-01.3, FC-03.2, FC-04.2..04.5, FC-07.1, FC-07.2, C1.7, C1.9, FC-05.3, RC-S031, RC-TGT-EXPLICIT-HINT, RC-MED-RELATION-NOT-PRESENCE, FCV-ORD-01, ASAP-FC-ADMISSION-01",
    "FC-BACKEND pvr-fc-corrective-01 candidate a9e91310",
    "SafeFetcher/SSRF, cache versioning, verdict definitions, no intermediate dump, L1->L2->Renderer",
    "global 7536-requirement audit and repeated deployed SHA/effective flag cross-check",
    "the three-path architectural choice: frozen here, not reopened by Builder"
  ],
  "source_verification": [
    {"file": "handlers/factcheck.py", "lines": "70-86", "what": "_temporal_on and _pipeline_v2_enabled gates"},
    {"file": "handlers/factcheck.py", "lines": "88-132", "what": "v2 entry builds FactcheckRequest and calls run_factcheck"},
    {"file": "handlers/factcheck.py", "lines": "135-215", "what": "temporal entry builds InputRef and envelope, emits target trace"},
    {"file": "handlers/factcheck.py", "lines": "639-691", "what": "material author name and subject resolution"},
    {"file": "handlers/factcheck.py", "lines": "712-728", "what": "_parse_trigger: reply target or forward self"},
    {"file": "handlers/factcheck.py", "lines": "807-828", "what": "_extract_target_text album buffer caption at 821"},
    {"file": "handlers/factcheck.py", "lines": "847-902", "what": "_resolve_publication calls resolve_claim_publication"},
    {"file": "handlers/factcheck.py", "lines": "905-929", "what": "_probe_context for empty/irrelevant target"},
    {"file": "handlers/factcheck.py", "lines": "1035-1109", "what": "media pending, deferred intent, pending phrase"},
    {"file": "handlers/factcheck.py", "lines": "1126-1148", "what": "transcription author from forward_source or author_name at 1145"},
    {"file": "handlers/factcheck.py", "lines": "1151-1365", "what": "single ingress; dispatch at 1338-1362"},
    {"file": "services/factcheck_service.py", "lines": "642-707", "what": "ClaimMediaMaterial and _MAX_ALBUM_ELEMENTS=10"},
    {"file": "services/factcheck_service.py", "lines": "956-1101", "what": "ClaimPublication fields and trace_fields"},
    {"file": "services/factcheck_service.py", "lines": "1145-1481", "what": "resolve_claim_publication: album rows, captions, images, forward_source, target/anchor fields"},
    {"file": "services/factcheck_service.py", "lines": "1420-1427", "what": "forward_source from display string or origin_display_name"},
    {"file": "services/factcheck_service.py", "lines": "1471-1481", "what": "claim_anchor_tg_message_id=tg_id, claim_anchor_author=requester_name"},
    {"file": "services/factcheck_service.py", "lines": "1733-1777", "what": "emit_target_trace event factcheck_target"},
    {"file": "services/factcheck_orchestrator.py", "lines": "117-132", "what": "FactcheckRequest fields"},
    {"file": "services/factcheck_orchestrator.py", "lines": "307-332", "what": "CheckSubject fields"},
    {"file": "services/factcheck_orchestrator.py", "lines": "634-646", "what": "pipeline_v2_enabled precedence"},
    {"file": "services/factcheck_orchestrator.py", "lines": "1259-1332", "what": "run_factcheck entry"},
    {"file": "services/factcheck_orchestrator.py", "lines": "1409-1519", "what": "subject, contextual substitution gate, envelope"},
    {"file": "services/factcheck_orchestrator.py", "lines": "1787", "what": "use_envelope when temporal master is on"},
    {"file": "services/factcheck_suitability.py", "lines": "565-591", "what": "ContextClaim and ContextProbe"},
    {"file": "services/factcheck_suitability.py", "lines": "662-684", "what": "_infer_source_claim frozen order and statuses"},
    {"file": "services/factcheck_suitability.py", "lines": "847-960", "what": "resolve_context_claim chain then window"},
    {"file": "services/factcheck_suitability.py", "lines": "976-1030", "what": "_resolve_contextual reply_to, topic, dominant dispute"},
    {"file": "services/claim_envelope.py", "lines": "122-161", "what": "ClaimEnvelope attribution_method, verification, subject_resolution"},
    {"file": "services/provenance.py", "lines": "58-74", "what": "VERIFICATIONS, ATTRIBUTION_METHODS and unknown value"},
    {"file": "services/temporal_factcheck.py", "lines": "64-240", "what": "SOURCE_TYPES and TemporalClaimEnvelope origin/attribution fields"},
    {"file": "services/temporal_factcheck.py", "lines": "623-660", "what": "envelope construction: origin_type, origin_sender_user_id, attribution"},
    {"file": "services/database.py", "lines": "292-311", "what": "message identity columns incl. forward_author_id"},
    {"file": "services/database.py", "lines": "1571-1583", "what": "origin_type, origin_sender_user_id, origin_chat_id, origin_display_name"},
    {"file": "services/database.py", "lines": "2361-2381", "what": "smart_messages user_id as participant UID"},
    {"file": "services/media_readiness.py", "lines": "36-47", "what": "association statuses and kinds"},
    {"file": "services/media_readiness.py", "lines": "443-460", "what": "_same_author prefers numeric user_id over name"},
    {"file": "config/settings.py", "lines": "2906-2908", "what": "FACTCHECK_PIPELINE_V2_ENABLED factory False"},
    {"file": "services/mca_gates.py", "lines": "2685-2691", "what": "temporal master default True (env only)"},
    {"file": "tests/test_factcheck_orchestrator_cfg06.py", "lines": "271-284", "what": "pinned default-off and hot-priority test (not changed by S2)"},
    {"file": "tests/test_factcheck_media_2026_10_25.py", "lines": "360-484", "what": "existing album and forwarded-publication coverage"},
    {"file": "tests/test_rc_target_media_evidence.py", "lines": "180-407", "what": "existing target, contextual anchor and ambiguity coverage"}
  ]
}
```

---

## 13. Итог для Builder / Reviewer / Orchestrator

- **Builder** начинает от deployed SHA `c974d3b81` (не от master), реализует §2-§4, не меняет
  флаги/промпты/рендер/ретрив, пишет `services/factcheck_service.py` только в перечисленных
  символах.
- **Reviewer** прогоняет каждую мутацию §8 как отдельный контрпример, проверяет `claim_count`,
  `member_tg_message_ids`, идентичность по UID и паритет при двух состояниях `pipeline_v2`; лично
  читает дифф и ассерты на различающую способность.
- **Orchestrator** фиксирует S2 как первый срез после S0/S1; S3 остаётся параллельным, S4
  сериализуется после S2 по `services/factcheck_service.py`; релиз S2 самостоятелен.

Парки §10 не являются блокерами и не назначают владельцу QA. Отсутствие live-наблюдения за
hidden-forward не мешает закрытию строк на deployed SHA.
