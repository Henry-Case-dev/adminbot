# FCT-S2-TARGET — реализация цели, claim-сегментов и провенанса (Builder, 27.11.2026)

Роль: Builder. Срез `FCT-S2-TARGET` эпика `fc-trust-01`.
Деплоя, записи в production-данные и рестарта НЕ было: работа только в
отдельном worktree от deployed SHA, прод не опрашивался.

Замороженный контракт: `plans/features/fc-trust-01/evidence/fct-s1-contract-2026-11-27.md`,
sha256 `29a29052015e0df0a5c79c6a6747e8ca8d222ebd30404acb02a55712cdc3167b`
(пересчитан `Get-FileHash` перед началом работы — совпал).

## 0. Corrective r1 (ревью `review-r1.md`, NEEDS_FIXES → исправлено)

Ревью: `review-r1.md`, sha256 `a44bb1d97fd2ba52f591ca60adb5385f45a76f689d077df1a1d2c3dc238d3e90`,
вердикт `NEEDS_FIXES`, один блокирующий пункт (F1) + B1 (backlog, закрыт попутно).

| | |
|---|---|
| Кандидат до правки | `ceda222ce71d233ca0976bc6ff2e74a8c42c814f` |
| **Tip после corrective r1** | **`70e03c97f0f76d73c9c0203f66583d61cb2bff46`** |
| Найдено/исправлено | **F1** (blocking, IN_SCOPE), **B1** (backlog, закрыт тем же изменением) |
| Не трогалось | B2, B3, B4 — остаются backlog, как и указано в ревью |

### F1 — `claim_anchor_ids` против контракта (§7/TP4/§6)

**Что было:** `_claim_anchor_ids` отдавал по одному анкору на сегмент в порядке
вставки. Для §7-контрпримера (один тезис на caption#2 + OCR#1/#3) трасса давала
`claim_count=1`, `members=(71,72,73)`, но `claim_anchor_ids=[71]`; при ответе на
поздний элемент — `[72,71]`. Трасса — единственная поверхность приёмки, значит
«один тезис на трёх носителях» и «один носитель» были в проде неразличимы.

**Что стало (точно):** `ClaimPublication._claim_anchor_ids()` теперь выдаёт ВСЕ
`member_tg_message_ids` схлопнутых сегментов, **отсортированные по возрастанию**
(`return tuple(sorted(anchors))`), с существующим честным fallback на
`claim_anchor_tg_message_id`, когда сегментов нет. `claim_count` не менялся
(1 на сегмент / `len(claim_segments)`), анти-переслияние по-прежнему даёт «один
анкор на сегмент», потому что у каждого такого сегмента ровно один носитель.

| Наблюдение | До | После |
|---|---|---|
| §7: один тезис на 71/72/73, Reply на 71 | `[71]` | **`[71,72,73]`**, `claim_count=1` |
| §7, Reply на 73 | `[71]` (порядок не проверялся) | **`[71,72,73]`**, анкор 71 |
| два разных тезиса, Reply на 72 | `[72,71]` (не по возрастанию) | **`[71,72]`**, `claim_count=2` |

**Новые/обновлённые тесты** (`tests/test_fc_trust_target.py`, 27 → 30):

- `TestClaimSegments::test_repeated_thesis_collapses_to_one_segment` — ассерт
  приведён к контракту: `claim_anchor_ids == [71, 72, 73]` (было `[71]`).
- `TestClaimSegments::test_anchor_ids_descending_reply_matches_ascending_contract`
  (новый) — тот же схлопнутый тезис, Reply на элемент 73: `target_tg_message_id=73`,
  `claim_anchor_tg_message_id=71`, `claim_count=1`, `claim_anchor_ids == [71,72,73]`
  и проверка `== sorted(...)`.
- `TestClaimSegments::test_anchor_ids_ascending_for_distinct_theses_late_reply`
  (новый, анти-переслияние) — OCR-тезис A на 71, тезис B на 72, Reply на 72:
  `claim_count=2`, `claim_anchor_ids == [71,72]` (не `[72,71]`).
- `TestClaimSegments::test_buffered_caption_not_attributed_to_replied_element`
  (новый, B1) — см. ниже.

### B1 — caption из same-turn буфера не делает адресат Reply носителем (закрыто)

**Что было:** если `base_text` приходил из `media_group_buffer`
(`handlers/factcheck.py:_extract_target_text` → `get_media_group_caption`),
он атрибутировался `tg_id` цели, поэтому в `member_tg_message_ids` попадал
элемент, который тезис не несёт (ответ на 72, caption на 71 → `members=(71,72)`).
Анкор при этом оставался корректным.

**Что стало (в пределах scope — только `resolve_claim_publication`):** если
`base` совпадает с буферным caption группы и собственная строка адресата Reply
этого текста не содержит, носитель ищется по сохранённой строке элемента,
которая несёт ровно этот текст; если durable-строки ещё нет (истинно same-turn)
— носитель честно неизвестен (`None`, без выдуманного id). Тест: ответ на 72 при
caption на 71 → `claim_anchor_tg_message_id=71`, `claim_count=1`,
`claim_anchor_ids=[71]`, `members=(71,)` — лишнего 72 нет.

**Честное ограничение B1:** точный носитель из самого буфера не читается —
`get_media_group_caption()` не отдаёт id элемента-носителя, а добавление такого
аксессора в `services/media_group_buffer.py` вышло бы за scope корректировки.
Поэтому «строка ещё не сохранена и текст найден только в буфере» остаётся с
прежним fallback на адрес Reply (анкор не ломается). Это осознанно оставленный
край, а не забытый дефект.

### Прогоны после corrective r1

| Прогон | Результат |
|---|---|
| `tests/test_fc_trust_target.py` (30 тестов) | **30 passed**, exit 0 |
| 11 смежных наборов (как в §4) | **343 passed**, 0 failed (как на базе и до правки) |
| полный фактчек + срез + target/registry | **781 passed, 0 failed**, exit 0 |
| RED на базе (исправленный тест-файл) | **20 failed, 10 passed** (17 прежних + 3 новых) |
| Мутации r1 | **M4, M5, X2, X3, X4 — все убиты** |
| Паритет флагов | 23 поля идентичны, одна резолюция публикации на вход (без изменений) |
| Узкий scope `factcheck_service.py` | `outside_scope_lines=0`, `forbidden_symbols_touched=[]` |

Мутации r1 (`raw/mutations_c1.json`, каждая применялась по одной и откатывалась):

| ID | Мутация | Результат | Убитые тесты |
|---|---|---|---|
| M4 | убран дедуп сегментов | KILLED | `test_repeated_thesis_collapses_to_one_segment` |
| M5 | разные тезисы слиты в один сегмент | KILLED | `test_distinct_theses_stay_separate` |
| X2 | `claim_anchor_ids` по убыванию | KILLED | §7-тест, reply-to-late-element, distinct-late |
| X3 | «лишние» анкоры отброшены (по одному на сегмент) | KILLED | §7-тест, reply-to-late-element |
| X4 | буферный caption атрибутирован адресату Reply | KILLED | `test_buffered_caption_not_attributed_to_replied_element` |

X3 — та самая новая мутация, доказывающая, что новый ассерт различает
«все носители» и «только первый»; X2 доказывает требование порядка по
возрастанию.

## 1. Ветка и кандидат

| | |
|---|---|
| База (deployed) | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` = 2.58.256 |
| Ветка | `feat/fct-s2-target` |
| Tip (кандидат) | `ceda222ce` → после corrective r1 **`70e03c97f0f76d73c9c0203f66583d61cb2bff46`** |
| Worktree | `WorkspaceData/worktrees/c742e4de9e92c489/fc-trust-01-5efb63338e2a-b5fd7248` |
| Состояние worktree | чисто (scratch `.fct_evidence/` в кандидат не входит и удалён после прогонов) |

Построено от deployed SHA, НЕ от планировочной линии: `handlers/factcheck.py`
в этой ветке — 1535 строк прода (в `master` другой, более старый файл).
Все якоря контракта проверены в этом дереве: буфер альбома/подпись
(`_extract_target_text`, `get_media_group_caption`), `forward_source or
author_name`, три пути диспетчеризации, сборка альбома в
`services/factcheck_service.py`.

## 2. Изменённые файлы и узкая проверка scope

```
 handlers/factcheck.py                            |  70 +-
 services/factcheck_orchestrator.py                |   6 +-
 services/factcheck_service.py                     | 349 ++++++-
 tests/fixtures/fc_trust_target/album_claims.json  |  27 +
 tests/test_factcheck_handlers.py                  |  10 +-
 tests/test_fc_trust_target.py                     | 935 +++++++++++++++++++++++
```

**Узкая проверка `services/factcheck_service.py`** (AST-спаны + фактический
дифф; после corrective r1 — `raw/scope_check_c1.py`, exit 0):

```json
{
  "added_lines": 381,
  "removed_lines": 21,
  "allowed_symbols": ["ClaimMediaMaterial", "ClaimPublication", "emit_target_trace",
                      "load_claim_media", "resolve_claim_publication", "trace_fields"],
  "owners": {"ClaimMediaMaterial": 7, "load_claim_media": 23, "ClaimPublication": 24,
             "ClaimPublication._claim_anchor_ids": 36, "ClaimPublication._claim_count": 4,
             "ClaimPublication.trace_fields": 23, "resolve_claim_publication": 264},
  "outside_scope_lines": [],
  "forbidden_symbols_touched": [],
  "ok": true
}
```

Каждая изменённая строка лежит внутри разрешённых символов; `_check_claim_pipeline`,
`FactCheckService`, вердикт/coverage/EvidenceMap не тронуты. `_claim_anchor_ids` и
`_claim_count` — новые методы ВНУТРИ `ClaimPublication` (тот же разрешённый символ),
без нового module-level символа. `config/settings.py`, `services/temporal_factcheck.py`,
промпты, схема и эндпоинты не изменялись (`git diff --stat` выше).

`tests/test_factcheck_handlers.py`: ровно один существующий ассерт обновлён, потому
что он кодировал отменяемое контрактом поведение —
`TestTranscriptionClaimAttribution::test_claim_clean_and_attributed_to_original_author`
ожидал `forward_source == "Гена"` из `author_name` (FCT-S1 §3 TP8: «`forward_source`
никогда не выводится из `author_name`»). Теперь ожидается `None`; структурная
атрибуция из `forward_origin` проверяется отдельным тестом.

## 3. Что реализовано (по пунктам контракта)

- **TP1/TP4 (§3):** `resolve_claim_publication` собирает текст публикации
  НЕСУЩИМИ элементами (`carriers`: `(element_id, source, text)`), а не плоским
  списком строк. `claim_anchor_tg_message_id` — анкор первого сегмента
  (минимальный tg id среди носителей тезиса, F1), `target_tg_message_id` остаётся
  адресом Reply; все носители видны в `claim_anchor_ids` по возрастанию.
  Ответ на 1-й элемент альбома с подписью на 3-м даёт subject из 3-го (FCT-022).
- **TP2 (§3):** референциальная реплика (`factcheck_suitability._is_referential`)
  теперь тоже проходит существующий `_probe_context` → `resolve_context_claim`
  (структурная цепочка `reply_to` → `quote` → родитель альбома по `reply_to_id`).
  Поиск **аддитивный**: если антецедент не разрешён, собственный текст цели
  проверяется прежним путём (FCT-102 не ломается). Основание объявляется в
  `hint_resolution` (`structural|topic|tiebreak|ambiguous|none`).
- **TP3/TP8 (§3):** идентичность пересылки — только структурная:
  `forward_origin` (aiogram duck-typing: `sender_user` / `sender_user_name` /
  `sender_chat` / `chat`+`message_id`) либо сохранённые колонки
  `origin_type`/`origin_sender_user_id`/`origin_chat_id`/`origin_message_id`/
  `origin_display_name`. `author_identity_kind` ∈
  `chat_participant|public_user|public_chat|hidden_name|unknown`, `author_user_id`
  — `user_id`/`origin_sender_user_id`. `_transcription_forward_author` больше не
  берёт `author_name` (display-name не связывается с персоной/каналом).
- **TP7 (§3):** caption/тело пересылки/транскрипт остаются текстовой частью;
  OCR — материал с собственным анкором; визуальное описание в тезис не попадает
  (как и раньше). Сбой Vision даёт только оговорку о медиа (FCT-104/105).
- **§4 дедуп:** `claim_segments` = уникальный нормализованный текст
  (casefold, схлопывание пробелов, снятие обрамляющей пунктуации и служебных
  меток `Текст с изображения N (OCR, не слова автора):` /
  `Визуальное описание изображения`). Представитель — минимальный tg id,
  `member_tg_message_ids` — все носители по возрастанию, `publication.text`
  содержит тезис один раз. Разный нормализованный текст (другие числа) — разные
  сегменты. LLM не вызывается, новых регулярок нет.
- **§6 трасса:** аддитивные поля `target_chat_id`, `reply_to_tg_id`,
  `media_group_id`, `claim_count`, `claim_anchor_ids`, `target_elements`
  (per-element provenance: id, материал, origin), `forward_origin_type`,
  `forward_sender_user_id`, `forward_chat_id`, `forward_message_id`,
  `forward_display_name`, `author_identity_kind`, `author_user_id`, `url_count`,
  `hint_resolution`, `media_dependency`. Пустая строка/`None` = «не установлено».
  Ровно ОДНА запись `factcheck_target` на вход: legacy-ветка теперь объявляет её
  сама (`route=handler_legacy`) вместо дубля ingress+temporal; temporal/v2
  объявляют внутри себя.
- **§2 паритет:** `hint_resolution` объявляется в той же публикации, что видит
  temporal-ветка (в v2-подмене тоже), поэтому при обоих состояниях
  `flags.factcheck_pipeline_v2` target/provenance-поля идентичны.

## 4. Тесты и фактические результаты

Новый файл: `tests/test_fc_trust_target.py` — **27 тестов** + фикстура
`tests/fixtures/fc_trust_target/album_claims.json` (данные альбома, анти-merge
пары, decoy для намёка).

| Прогон | Команда (cwd = worktree) | Результат |
|---|---|---|
| Новый срез | `python -m pytest tests/test_fc_trust_target.py -q` | **27 passed**, exit 0 |
| Смежные наборы | media, handlers, orchestrator, context, service, rc_target_media_evidence, subject_contract, attribution, gate, f8 registry, cfg07 tail, evidence_delivery, evol_critical | **все passed** |
| Полный фактчек+срез | `python -m pytest (все tests/*factcheck*.py) test_fc_trust_target.py test_rc_target_media_evidence.py test_cfg07_guard_tail.py test_round1025_f8_registry.py -q` | **778 passed, 0 failed**, exit 0 |

База для сравнения (deployed SHA, ДО любых правок, тот же смежный набор из 11
файлов): **343 passed, 0 failed** (`.fct_evidence/baseline.txt`). То есть
pre-existing падений в смежных наборах нет, счёт «не хуже базы»: 343 → 343 (тот
же набор) и +27 новых. Реестр `test_round1025_f8_registry.py` проходит без
re-pin: маршруты и `pg_db.py` не менялись, пины не затронуты.

### 4.1 RED до исправления (тесты на базовом коде)

Источники возвращены к `c974d3b81` (`git checkout c974d3b81 -- <3 файла>`),
новый тест-файл оставлен. Исходный прогон (27 тестов): `17 failed, 10 passed`;
после corrective r1 (30 тестов) — **`20 failed, 10 passed`** (добавились 3 новых
F1/B1-теста, все три на базе падают). Полные списки — `raw/red_base_trimmed.txt`
и `raw/red_base_c1.txt`.

Падавшие node ids (27-тестовый прогон; в 30-тестовом добавляются
`test_anchor_ids_descending_reply_matches_ascending_contract`,
`test_anchor_ids_ascending_for_distinct_theses_late_reply`,
`test_buffered_caption_not_attributed_to_replied_element`):

```
TestClaimSegments::test_repeated_thesis_collapses_to_one_segment
TestClaimSegments::test_distinct_theses_stay_separate
TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked
TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy
TestIdentity::test_participant_identity_is_uid_not_display_name
TestIdentity::test_hidden_forward_identity_is_honest_unknown
TestIdentity::test_forward_uid_comes_from_origin_not_display
TestIdentity::test_transcription_author_never_from_author_name
TestSevenInputShapes::...[reply_text|reply_caption|forward_caption|link|transcript|album|related_reply]
TestSingleIngress::test_exactly_one_target_trace_per_ingress[legacy]
TestFlagParity::test_target_fields_identical_in_both_flag_states
```

Честное уточнение: часть этих падений на базе — отсутствие контрактных полей
(`AttributeError`/`KeyError` на `claim_segments`, `trace_fields`), т.е. RED
доказывает отсутствие наблюдаемого контракта, а не только неверное значение.
Поведенческие RED отдельно видны в мутациях ниже (каждая ломает уже
реализованное поведение и даёт assertion failure/неверную доставку).

10 прошедших на базе — охранительные тесты (короткий текст доходит до допуска,
explicit-команда, pending+caption, literal-hint без антецедента и т.п.): они
обязаны были проходить и до, и после.

### 4.2 Мутации (§8) — каждая обязана убить свой тест

Все применялись по одной к кандидату, target-тесты прогонялись, файл
восстанавливался из git. Итог: **14/14 экспериментов среза убиты** («NOT
KILLED» нет) + после corrective r1 **5/5 корректирующих убиты** (M4, M5, X2,
X3, X4 — детали в §0 и `raw/mutations_c1.json`).

| ID | Мутация | Убитый тест |
|---|---|---|
| M1 | идентичность по display-name вместо `user_id` | `TestIdentity::test_participant_identity_is_uid_not_display_name` |
| M2 | альбом только из caption первого элемента (буфер) | `TestClaimSegments::test_repeated_thesis_collapses_to_one_segment`, `TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked` |
| M2b | reply на элемент 1, caption на 3-м → отказ | `TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked` |
| M3 | текст намёка = тезис (без антецедента) | `TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy` |
| M4 | убран дедуп сегментов | `TestClaimSegments::test_repeated_thesis_collapses_to_one_segment` |
| M5 | разные тезисы слиты в один сегмент | `TestClaimSegments::test_distinct_theses_stay_separate` |
| M6 | `vision_failed` подавляет текстовую проверку | `TestAlbumCarrier::test_forward_caption_checked_when_vision_fails` |
| M7 | pending-медиа = «нет тезиса» | `TestPendingMedia::test_pending_media_without_text_defers` |
| M8 | цель по tg-близости/теме (структурное ребро отброшено) | `TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy` |
| M9 | текст чата передан как тезис | `TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy` |
| M10 | v2 резолвит цель сам (temporal расходится) | `TestFlagParity::test_target_fields_identical_in_both_flag_states` |
| M11 | убрано supersede/cancel отложенного намерения | `TestSingleIngress::test_fresh_request_cancels_deferred_intent_once` |
| M12 | автор пересылки из строки имени | `TestIdentity::test_transcription_author_never_from_author_name` |
| M13 | новая триггер-регулярка в ingress | `TestIngressUnchanged::test_no_new_trigger_regex_in_ingress` |

### 4.3 Паритет при обоих состояниях флага

`TestFlagParity::test_target_fields_identical_in_both_flag_states` прогоняет
один и тот же вход дважды — (a) temporal-direct (`flags.factcheck_pipeline_v2`
off), (b) v2 (on) — и сравнивает 23 контрактных поля
(`PARITY_FIELDS`: target_source/kind/chat/id, reply_to, media_group,
claim_origin, claim_count, claim_anchor_*, claim_anchor_ids, target_elements,
forward_*, author_identity_kind, author_user_id, url_count, hint_resolution,
association_status, media_dependency). Дополнительно проверяется, что публикация
резолвится **ровно один раз** за вход и что route каждой ветки свой
(`handler_v1` / `orchestrator_v2`). Результат: поля идентичны (тест проходит),
мутация M10 ломает сравнение. Явный `фактчек`-командный путь и legacy-ветка
проверены отдельно (`TestSevenInputShapes`, `test_exactly_one_target_trace_per_ingress`).

## 5. Статус по строкам (на кандидате, не на деплое)

| Строка | Что подтверждено тестом | Статус среза |
|---|---|---|
| FCT-022 | 7 форм входа дают непустой subject и фактический `claim_origin`/`target_source`; reply на 1-й элемент с подписью на 3-м → subject из 3-го | реализовано, тесты зелёные |
| FCT-101 | `target_chat_id`, реальные tg id, `reply_to_tg_id`, forward origin type+UID, `url_count`, caption, `target_elements` с порядком и per-element provenance | реализовано |
| FCT-102 | явная команда как раньше; «это правда?» reply на новость доходит до допуска; пин модульных регулярок ingress (M13 убивает) | реализовано |
| FCT-103 | референциальный reply → структурный оригинал, decoy ближе по tg id не побеждает, `hint_resolution=structural`, текст чата не становится тезисом | реализовано |
| FCT-104 | forward+caption проверяется при сбое Vision; оговорка только про изображение | реализовано |
| FCT-105 | pending без текста → durable-намерение; pending+caption → немедленная проверка | реализовано |
| FCT-106 | идентичность по UID, display-name не персона, hidden-forward = `hidden_name`/unknown, `author_name` не становится `forward_source` | реализовано |
| FCT-701 | повторённый нормализованный тезис → 1 сегмент с N анкорами (`claim_count=1`, `claim_anchor_ids=[71,72,73]` после corrective r1); разные числа → 2 сегмента с анкорами `[71,72]` по возрастанию | реализовано; F1 закрыт, ожидает повторного ревью |

Строки закрываются только после независимого ревью и выкладки на SHA — здесь
только кандидат.

## 6. Честные парки и ограничения

- **P1:** effective-значение `flags.factcheck_pipeline_v2` на проде в этой
  работе не проверялось (прод не опрашивался). Срез не зависит от значения:
  паритет проверен при обоих состояниях.
- **P2:** семантическая идентичность перефразированных тезисов и независимость
  доказательств — S4. Здесь дедуп детерминированный (нормализованное равенство).
- **P3:** реальный hidden-forward update и живой Telegram не наблюдались
  (unit-уровень с aiogram-подобным origin); это наблюдение, не приёмка среза.
- **P4:** рендер пересланных альбомов в клиенте вне контракта S2.
- **P5:** долгосрочные FP/FN — наблюдение, не приёмка.
- **P6:** заводской default `FACTCHECK_PIPELINE_V2_ENABLED` и
  `FACTCHECK_SUITABILITY_GATE_ENABLED` не менялись.
- **P7:** tool/UI-ingress (`services/tool_router.py`) не менялся.
- **Реализационные уточнения (не выдаются за контракт):**
  - legacy-ветка теперь объявляет одну трассу `factcheck_target` с
    `route=handler_legacy` (раньше не объявляла вовсе) — это следствие
    требования «ровно одна трасса на вход», а не новая продуктовая развилка;
  - `claim_count` без сегментов (одиночный материал: команда/транскрипт без
    многоматериальной сборки) честно равен 1 при непустом тексте — сегментного
    учёта там не было, второй анкор не выдумывается;
  - при полном схлопывании всех OCR-блоков визуальные описания остаются в
    материале отдельным блоком (существующее правило «описание идёт с OCR»), в
    тезис не попадают;
  - нормализация снимает только служебные метки OCR/vision и обрамляющую
    пунктуацию: перефразировка намеренно не угадывается;
  - `claim_anchor_author` сохранён как был (`requester_name`); замена автора
    материала не входит в строки S2 и не делалась.
  - **после corrective r1:** `claim_anchor_ids` — все носители по возрастанию
    (F1), буферный caption не приписывается адресату Reply (B1). Точный носитель
    из самого `media_group_buffer` не читается (нет аксессора id, а его
    добавление вышло бы за scope корректировки) — в истинно same-turn случае без
    durable-строки остаётся прежний fallback на адрес Reply; анкор при этом не
    ломается. B2/B3/B4 из ревью сознательно не трогались (backlog).
- Не проверено: реальный Telegram update/live-альбом, прод-конфигурация,
  деплой. Деплоя не было, прод не менялся.

## 7. Точные команды

```powershell
# worktree от deployed SHA
python C:\Users\main\.config\opencode\tools\workflow_housekeeping.py worktree-path --repo C:\Code\Python\adminbot --epic fc-trust-01
git worktree add <path> -b feat/fct-s2-target c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c
python C:\Users\main\.config\opencode\tools\workflow_housekeeping.py register-worktree --repo C:\Code\Python\adminbot --path <path> --epic fc-trust-01

# базовый прогон ДО правок (adjacent set, 11 файлов)
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest tests\test_factcheck_media_2026_10_25.py tests\test_factcheck_handlers.py tests\test_factcheck_orchestrator_cfg06.py tests\test_factcheck_context_cfg06.py tests\test_factcheck_service.py tests\test_rc_target_media_evidence.py tests\test_factcheck_subject_contract.py tests\test_factcheck_attribution_cfg06.py tests\test_factcheck_gate_cfg06.py tests\test_round1025_f8_registry.py tests\test_cfg07_guard_tail.py -q -p no:cacheprovider -rf

# новый срез
C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest tests\test_fc_trust_target.py -q -p no:cacheprovider -rf

# полный фактчек + срез (778 passed; после corrective r1 — 781 passed)
# (все tests/*factcheck*.py) + test_fc_trust_target.py + test_rc_target_media_evidence.py + test_cfg07_guard_tail.py + test_round1025_f8_registry.py

# RED на базе и мутации
# (харнессы исполнялись как <worktree>/.fct_evidence/*.py; архивные копии
#  байт-идентичны — их ROOT = parents[1] от скрипта, поэтому перед запуском
#  скопируйте их в <worktree>/.fct_evidence/)
Copy-Item raw\mutate.py <worktree>\.fct_evidence\mutate.py
C:\Code\Python\adminbot\.venv\Scripts\python.exe <worktree>\.fct_evidence\mutate.py
Copy-Item raw\scope_check.py <worktree>\.fct_evidence\scope_check.py
C:\Code\Python\adminbot\.venv\Scripts\python.exe <worktree>\.fct_evidence\scope_check.py

# corrective r1 (F1/B1): RED базы под исправленный тест-файл + 5 мутаций
Copy-Item raw\mutate_c1.py <worktree>\.fct_evidence\mutate_c1.py
C:\Code\Python\adminbot\.venv\Scripts\python.exe <worktree>\.fct_evidence\mutate_c1.py
Copy-Item raw\scope_check_c1.py <worktree>\.fct_evidence\scope_check_c1.py
C:\Code\Python\adminbot\.venv\Scripts\python.exe <worktree>\.fct_evidence\scope_check_c1.py
```

Артефакты прогонов (`raw/`, sha256):

```
baseline.txt          cf9c4863cfac4815d52eda6895fbb2afe20fb608b660e72f6ad3d55b8ac766c6
final.txt (778)       6aeb016f82e1c9d6950e5d0dc7aafa2acd431e75d78c93001b08df1124ac6592
final_c1.txt (781)    fb3249502db313356a931ad102a3503ae27ce42edc36544d38e1b57de651d685
red_base_trimmed.txt  b6058fb3de0346958cfc074ae8505a49a9b66398bbf80f6352d640deb777bd63
red_base_c1_trimmed.txt 4e2c2878e7cda7839cd2ed7f6248e13f9ebc7eff77e2046ee4e6c11464d8481a
mutations.json        d92b8035ea2c9828a6cbccce62f3957d77c47c6057108c2c223f21f922220e18
mutations.txt         dc59e6877f9a7c96dec40628c84b7185e5c62c2ab7fb8eb1691dbb0e2da36586
mutations_c1.json     d05153bcf5bf97c5c71de20f28d07c6e1e1c7f0282805e94d1fef1133c071842
mutations_c1.txt      72c2057c68fe0b8559351e063e59bc9587fadc02051e727a93f988feaeee9f81
mutate.py             a8389ff0800fe8d31d8d58d9381442a1e0cab970b9afda4e58da832fcf254016
mutate_c1.py          ef71201b17f3b15292c270f90d8ed43fa5ac8df592cc59da4fa3d9a38091ebdf
scope_check.py        346c445afa9180ec1629ba80d6847b88a5980ac9a193ff0c377936721d42520a
scope_check_c1.py     6eb4e65f7d0ccdd3c893916d4d0ab7dd2861cd61308f30c579c5bd51155181ac
scope_c1.txt          b5fb3364ec49bff083f52b9515dfe03b8bf6f917c3e40c67d166ef98ea802d95
```

## 8. Машиночитаемый блок

```json
{
  "slice": "FCT-S2-TARGET",
  "contract": {
    "path": "plans/features/fc-trust-01/evidence/fct-s1-contract-2026-11-27.md",
    "sha256": "29a29052015e0df0a5c79c6a6747e8ca8d222ebd30404acb02a55712cdc3167b"
  },
  "base_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
  "base_version": "2.58.256",
  "branch": "feat/fct-s2-target",
  "tip_sha": "70e03c97f0f76d73c9c0203f66583d61cb2bff46",
  "previous_candidate_sha": "ceda222ce71d233ca0976bc6ff2e74a8c42c814f",
  "worktree_clean": true,
  "review_r1": {
    "artifact": "plans/features/fc-trust-01/evidence/fct-s2-target-implementation-2026-11-27/review-r1.md",
    "sha256": "a44bb1d97fd2ba52f591ca60adb5385f45a76f689d077df1a1d2c3dc238d3e90",
    "verdict": "NEEDS_FIXES",
    "fixed": [
      {"finding_id": "F1-claim-anchor-ids-vs-contract", "kind": "IN_SCOPE", "rows": ["FCT-701"], "disposition": "fixed", "what": "claim_anchor_ids emits every member_tg_message_ids of the collapsed segments, sorted ascending; claim_count unchanged", "new_assertions": ["TestClaimSegments::test_repeated_thesis_collapses_to_one_segment -> [71,72,73]", "TestClaimSegments::test_anchor_ids_descending_reply_matches_ascending_contract", "TestClaimSegments::test_anchor_ids_ascending_for_distinct_theses_late_reply"], "mutations_killed": ["X2", "X3"]},
      {"finding_id": "B1-member-includes-reply-target-on-buffered-caption", "kind": "BACKLOG", "disposition": "fixed_cheap", "what": "buffered album caption is no longer attributed to the Reply-addressed element; carrier = element whose stored row carries that text, otherwise honestly unknown", "test": "TestClaimSegments::test_buffered_caption_not_attributed_to_replied_element", "residual": "no carrier-id accessor in services/media_group_buffer.py (outside corrective scope): true same-turn without a durable row keeps the existing Reply fallback", "mutations_killed": ["X4"]},
      {"finding_id": "B2-hint-resolution-non-structural-untested", "kind": "BACKLOG", "disposition": "not_addressed_this_corrective"},
      {"finding_id": "B3-channel-forward-origin-unasserted", "kind": "BACKLOG", "disposition": "not_addressed_this_corrective"},
      {"finding_id": "B4-base-red-dedup-attribute-level", "kind": "INFO", "disposition": "not_addressed_this_corrective"}
    ]
  },
  "changed_files": [
    {"path": "handlers/factcheck.py", "kind": "modified", "role": "TP2 additive referential antecedent probe, single trace per ingress, forward_source without author_name, hint_resolution"},
    {"path": "services/factcheck_service.py", "kind": "modified", "role": "ClaimPublication/ClaimMediaMaterial/resolve_claim_publication/load_claim_media/trace_fields narrow symbols only", "narrow_scope_ok": true, "outside_scope_lines": 0, "forbidden_symbols_touched": []},
    {"path": "services/factcheck_orchestrator.py", "kind": "modified", "role": "v2 contextual substitution declares hint_resolution (flag parity)"},
    {"path": "tests/test_fc_trust_target.py", "kind": "added", "role": "30 contract tests (27 + 3 corrective r1)"},
    {"path": "tests/fixtures/fc_trust_target/album_claims.json", "kind": "added", "role": "album/dedup/decoy fixture"},
    {"path": "tests/test_factcheck_handlers.py", "kind": "assertion_superseded", "role": "forward_source no longer from author_name (FCT-S1 TP8)", "tests": ["TestTranscriptionClaimAttribution::test_claim_clean_and_attributed_to_original_author"]}
  ],
  "test_counts": {
    "new_file": {"passed": 30, "failed": 0},
    "new_file_before_corrective": {"passed": 27, "failed": 0},
    "adjacent_set_base": {"passed": 343, "failed": 0},
    "adjacent_set_candidate": {"passed": 343, "failed": 0},
    "full_factcheck_plus_slice": {"passed": 781, "failed": 0, "exit_code": 0},
    "full_factcheck_plus_slice_before_corrective": {"passed": 778, "failed": 0},
    "base_red_new_tests": {"failed": 20, "passed": 10},
    "base_red_before_corrective": {"failed": 17, "passed": 10}
  },
  "flag_parity": {
    "configs": ["temporal_direct (flags.factcheck_pipeline_v2=false)", "orchestrator_v2 (flags.factcheck_pipeline_v2=true)"],
    "fields_compared": ["target_source", "target_kind", "target_chat_id", "target_tg_message_id", "reply_to_tg_id", "media_group_id", "claim_origin", "claim_count", "claim_anchor_tg_message_id", "claim_anchor_ids", "claim_anchor_source", "target_elements", "forward_origin_type", "forward_sender_user_id", "forward_chat_id", "forward_message_id", "forward_display_name", "author_identity_kind", "author_user_id", "url_count", "hint_resolution", "association_status", "media_dependency"],
    "identical": true,
    "single_resolution_per_ingress": true,
    "test": "tests/test_fc_trust_target.py::TestFlagParity::test_target_fields_identical_in_both_flag_states"
  },
  "mutations": [
    {"id": "M1", "rows": ["FCT-106"], "killed": true, "test": "TestIdentity::test_participant_identity_is_uid_not_display_name"},
    {"id": "M2", "rows": ["FCT-104", "FCT-701"], "killed": true, "test": "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment + TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked"},
    {"id": "M2b", "rows": ["FCT-022"], "killed": true, "test": "TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked"},
    {"id": "M3", "rows": ["FCT-103"], "killed": true, "test": "TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy"},
    {"id": "M4", "rows": ["FCT-701"], "killed": true, "test": "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment"},
    {"id": "M5", "rows": ["FCT-701"], "killed": true, "test": "TestClaimSegments::test_distinct_theses_stay_separate"},
    {"id": "M6", "rows": ["FCT-104"], "killed": true, "test": "TestAlbumCarrier::test_forward_caption_checked_when_vision_fails"},
    {"id": "M7", "rows": ["FCT-105"], "killed": true, "test": "TestPendingMedia::test_pending_media_without_text_defers"},
    {"id": "M8", "rows": ["FCT-103"], "killed": true, "test": "TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy"},
    {"id": "M9", "rows": ["FCT-106"], "killed": true, "test": "TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy"},
    {"id": "M10", "rows": ["FCT-022", "FCT-101", "FCT-103", "FCT-701"], "killed": true, "test": "TestFlagParity::test_target_fields_identical_in_both_flag_states"},
    {"id": "M11", "rows": ["FCT-105"], "killed": true, "test": "TestSingleIngress::test_fresh_request_cancels_deferred_intent_once"},
    {"id": "M12", "rows": ["FCT-101", "FCT-106"], "killed": true, "test": "TestIdentity::test_transcription_author_never_from_author_name"},
    {"id": "M13", "rows": ["FCT-102"], "killed": true, "test": "TestIngressUnchanged::test_no_new_trigger_regex_in_ingress"},
    {"id": "X2", "rows": ["FCT-701"], "killed": true, "round": "corrective-r1", "what": "claim_anchor_ids descending", "test": "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment + test_anchor_ids_descending_reply_matches_ascending_contract + test_anchor_ids_ascending_for_distinct_theses_late_reply"},
    {"id": "X3", "rows": ["FCT-701"], "killed": true, "round": "corrective-r1", "what": "extra member anchors dropped (one anchor per segment)", "test": "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment + test_anchor_ids_descending_reply_matches_ascending_contract"},
    {"id": "X4", "rows": ["FCT-701 (B1)"], "killed": true, "round": "corrective-r1", "what": "buffered caption attributed to the replied element", "test": "TestClaimSegments::test_buffered_caption_not_attributed_to_replied_element"}
  ],
  "rows": [
    {"id": "FCT-022", "status": "implemented_tested", "tests": ["TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked", "TestSevenInputShapes::test_shape_yields_subject_and_factual_origin[7 shapes]"]},
    {"id": "FCT-101", "status": "implemented_tested", "tests": ["TestIdentity::test_forward_uid_comes_from_origin_not_display", "TestIdentity::test_transcription_author_never_from_author_name", "TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked"]},
    {"id": "FCT-102", "status": "implemented_tested", "tests": ["TestIngressUnchanged::test_no_new_trigger_regex_in_ingress", "TestIngressUnchanged::test_explicit_command_and_natural_request_both_admitted"]},
    {"id": "FCT-103", "status": "implemented_tested", "tests": ["TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy", "TestReferentialHint::test_unresolved_hint_never_becomes_refusal_with_verdict"]},
    {"id": "FCT-104", "status": "implemented_tested", "tests": ["TestAlbumCarrier::test_forward_caption_checked_when_vision_fails"]},
    {"id": "FCT-105", "status": "implemented_tested", "tests": ["TestPendingMedia::test_pending_media_without_text_defers", "TestPendingMedia::test_pending_media_with_caption_checks_immediately"]},
    {"id": "FCT-106", "status": "implemented_tested", "tests": ["TestIdentity::test_participant_identity_is_uid_not_display_name", "TestIdentity::test_hidden_forward_identity_is_honest_unknown"]},
    {"id": "FCT-701", "status": "implemented_tested", "tests": ["TestClaimSegments::test_repeated_thesis_collapses_to_one_segment", "TestClaimSegments::test_anchor_ids_descending_reply_matches_ascending_contract", "TestClaimSegments::test_anchor_ids_ascending_for_distinct_theses_late_reply", "TestClaimSegments::test_buffered_caption_not_attributed_to_replied_element", "TestClaimSegments::test_distinct_theses_stay_separate"], "corrective_r1": "F1 closed: claim_anchor_ids = all member ids ascending"}
  ],
  "single_trace_per_ingress": {"test": "TestSingleIngress::test_exactly_one_target_trace_per_ingress[legacy|temporal|v2]", "emissions_per_ingress": 1},
  "new_flag": false,
  "settings_changed": false,
  "schema_changed": false,
  "new_endpoints": 0,
  "deployed": false,
  "production_writes": false,
  "restart": false,
  "parks": [
    "P1 production effective flags.factcheck_pipeline_v2 not verified (read-only slice); parity verified in both states",
    "P2 paraphrase identity / evidence independence = S4",
    "P3 live hidden-forward Telegram update not observed (unit-level only)",
    "P4 client rendering of forwarded albums out of contract",
    "P5 long-run FP/FN rates are observation",
    "P6 factory defaults of FACTCHECK_PIPELINE_V2_ENABLED / FACTCHECK_SUITABILITY_GATE_ENABLED unchanged",
    "P7 tool/UI ingress untouched",
    "implementation: legacy route now emits one factcheck_target trace (route=handler_legacy)",
    "implementation: claim_count=1 fallback for single-material publications without segments",
    "implementation: descriptions stay material when all OCR blocks collapse",
    "implementation: claim_anchor_author left as requester_name (out of S2 rows)"
  ],
  "evidence_scratch": "raw/ in this directory: baseline.txt (adjacent set at base, 343 passed), final.txt/final_c1.txt (778/781 passed runs), red_base_trimmed.txt + red_base_c1_trimmed.txt (base RED 17/10 and 20/10), mutations.json/txt (14/14 killed) + mutations_c1.json/txt (5/5 killed), scope_check*.py + mutate*.py (byte-identical harness copies; run from <worktree>/.fct_evidence/), scope_c1.txt",
  "evidence_artifact_sha256": {
    "baseline.txt": "cf9c4863cfac4815d52eda6895fbb2afe20fb608b660e72f6ad3d55b8ac766c6",
    "final.txt": "6aeb016f82e1c9d6950e5d0dc7aafa2acd431e75d78c93001b08df1124ac6592",
    "final_c1.txt": "fb3249502db313356a931ad102a3503ae27ce42edc36544d38e1b57de651d685",
    "red_base_trimmed.txt": "b6058fb3de0346958cfc074ae8505a49a9b66398bbf80f6352d640deb777bd63",
    "red_base_c1_trimmed.txt": "4e2c2878e7cda7839cd2ed7f6248e13f9ebc7eff77e2046ee4e6c11464d8481a",
    "mutations.json": "d92b8035ea2c9828a6cbccce62f3957d77c47c6057108c2c223f21f922220e18",
    "mutations.txt": "dc59e6877f9a7c96dec40628c84b7185e5c62c2ab7fb8eb1691dbb0e2da36586",
    "mutations_c1.json": "d05153bcf5bf97c5c71de20f28d07c6e1e1c7f0282805e94d1fef1133c071842",
    "mutations_c1.txt": "72c2057c68fe0b8559351e063e59bc9587fadc02051e727a93f988feaeee9f81",
    "mutate.py": "a8389ff0800fe8d31d8d58d9381442a1e0cab970b9afda4e58da832fcf254016",
    "mutate_c1.py": "ef71201b17f3b15292c270f90d8ed43fa5ac8df592cc59da4fa3d9a38091ebdf",
    "scope_check.py": "346c445afa9180ec1629ba80d6847b88a5980ac9a193ff0c377936721d42520a",
    "scope_check_c1.py": "6eb4e65f7d0ccdd3c893916d4d0ab7dd2861cd61308f30c579c5bd51155181ac",
    "scope_c1.txt": "b5fb3364ec49bff083f52b9515dfe03b8bf6f917c3e40c67d166ef98ea802d95"
  }
}
```
