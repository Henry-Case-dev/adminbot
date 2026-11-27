# FCT-S2-TARGET — независимое ревью r1 (Reviewer, 27.11.2026)

Роль: Reviewer, read-only. Продуктовый код, тесты, карты, `progress_scope.json`, очередь и
чужие evidence-файлы НЕ изменялись; в рабочем дереве кандидата не выполнено ни одной правки
(`git status --porcelain` пуст, blob-хеши файлов совпадают с `ceda222ce`). Создан только этот
артефакт. Биндинга, деплоя, рестарта и запросов к production не было.

| | |
|---|---|
| База (deployed) | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` = 2.58.256 |
| Кандидат | `ceda222ce71d233ca0976bc6ff2e74a8c42c814f` (`feat/fct-s2-target`) |
| Worktree | `WorkspaceData/worktrees/c742e4de9e92c489/fc-trust-01-5efb63338e2a-b5fd7248` |
| Контракт | `fct-s1-contract-2026-11-27.md`, sha256 `29a29052015e0df0a5c79c6a6747e8ca8d222ebd30404acb02a55712cdc3167b` (пересчитан, совпал) |
| Evidence Builder | `index.md`, sha256 `b56a5ba03531aa4520865c8a566ba82eff5f1d0b3f17efd9cc77c48a3d8f4000` (пересчитан, совпал) |
| Строки | `FCT-022`, `FCT-101`, `FCT-102`, `FCT-103`, `FCT-104`, `FCT-105`, `FCT-106`, `FCT-701` |
| Сессия Reviewer | `ses_de448b01effeepiP1WqdrPXnGX` |

## 1. Проверенная поверхность

Диф `c974d3b81..ceda222ce` — ровно 6 файлов:

```
handlers/factcheck.py                            (M, +70/-…)
services/factcheck_orchestrator.py               (M, 6 строк)
services/factcheck_service.py                    (M, +330/-19)
tests/test_fc_trust_target.py                    (A, 935)
tests/fixtures/fc_trust_target/album_claims.json (A, 27)
tests/test_factcheck_handlers.py                 (M, один ассерт)
```

Прочитаны фактически: `handlers/factcheck.py:700-1450` (ingress, `_extract_target_text`,
`_resolve_publication`, referential-ветка, трасса legacy), `services/factcheck_service.py:640-1000`
(`ClaimMediaMaterial`, `load_claim_media`), `:985-1240` (`ClaimPublication`, `trace_fields`,
`media_dependency`), `:1240-1795` (`resolve_claim_publication` целиком), `:2044-2090`
(`emit_target_trace`), `services/factcheck_orchestrator.py:1348-1560` (`_run_inner`,
contextual-подмена, трасса v2), `services/factcheck_suitability.py:640-760`
(`_is_referential`, `_infer_source_claim`), `services/media_group_buffer.py:60-140`,
`tests/test_fc_trust_target.py` целиком, изменение ассерта в `tests/test_factcheck_handlers.py`.

## 2. Write scope — независимая проверка (`outside_scope_lines=0`)

Свой AST-разбор (а не скрипт Builder'а): для каждой добавленной/удалённой строки кандидата
определён ближайший охватывающий символ; разрешённые — `ClaimMediaMaterial`, `ClaimPublication`,
его новые методы `_claim_anchor_ids`/`_claim_count`, `trace_fields`, `load_claim_media`,
`resolve_claim_publication` (включая вложенные `_norm_claim`, `_segment_of`, `_add_member`),
`emit_target_trace`.

```json
{
  "added_lines": 330,
  "removed_lines": 19,
  "added_by_owner": {"ClaimMediaMaterial": 7, "ClaimPublication": 24,
                     "ClaimPublication._claim_anchor_ids": 16,
                     "ClaimPublication._claim_count": 4,
                     "ClaimPublication.trace_fields": 23, "load_claim_media": 23,
                     "resolve_claim_publication": 194,
                     "resolve_claim_publication._add_member": 16,
                     "resolve_claim_publication._norm_claim": 9,
                     "resolve_claim_publication._segment_of": 14},
  "removed_by_owner": {"load_claim_media": 2, "resolve_claim_publication": 17},
  "outside_scope_lines": 0,
  "forbidden_symbols_touched": []
}
```

`_check_claim_pipeline`, `FactCheckService`, `merge_claim_coverage`, `classify_retrieval`,
`_downgrade_unbacked_positive` — ни одной изменённой строки. `config/settings.py`,
`services/temporal_factcheck.py`, промпты, `services/tool_router.py`, схема БД, эндпоинты — вне
дифа. Новых флагов/`settings.*`/`hot.get` в дифе нет. Единственное обновление существующего
теста — `TestTranscriptionClaimAttribution::test_claim_clean_and_attributed_to_original_author`
(`forward_source` ожидался из `author_name`), что прямо отменяется TP8 контракта; ассерт
заменён различающим (структурная атрибуция проверяется отдельным тестом), не ослаблен.

## 3. Соответствие контракту (свои пробы)

Проверено чтением реализации и собственными пробами (не только тестами Builder'а):

- **TP1** — `base_text` цели становится носителем `(tg_id, "text", base)`; соседние сообщения не
  подмешиваются (`carriers` только из `element_rows`/`base`/structurally attached альбома).
- **TP2** — `_is_referential_target` использует существующий `factcheck_suitability._is_referential`
  (новых регулярок нет), при непустом референциальном тексте вызывается существующий
  `_probe_context → resolve_context_claim` (цепочка `reply_to`/окно), подмена объявляется
  `target_source="contextual"` + `hint_resolution`; при неразрешённом антекоре — аддитивный
  прежний путь, не отказ.
- **TP3/TP7** — идентичность пересылки только из `forward_origin` (aiogram duck-typing) либо
  сохранённых `origin_*`; caption/тело пересылки остаются текстовой частью, OCR — материал;
  `_transcription_forward_author` больше не берёт `author_name`.
- **TP4** — альбом: durable-элементы группы, `target_elements` по возрастанию tg id с per-element
  provenance, лимит `_MAX_ALBUM_ELEMENTS=10` (существующий), анкор сегмента — минимальный tg id
  среди носителей.
- **TP5** — инференция только при отсутствии структурной связи; tiebreak остаётся внутри
  существующего `_infer_source_claim`; для цели с собственным текстом ambiguous-уточнение не
  навязывается (поведение базы сохранено).
- **TP6** — связанное медиа по-прежнему только через `media_readiness.resolve_target_media`
  (`allow_adjacent`, автор/имя), «последнее видео рядом» не появляется.
- **TP8** — участник по `user_id` (`from_user.id` → `smart_messages.user_id`),
  `author_identity_kind ∈ chat_participant|public_user|public_chat|hidden_name|unknown`,
  display-name не создаёт персону (проверено пробой и тестом «Илон» отсутствует в трассе),
  `forward_source` не выводится из `author_name`, текст чата в трассу не попадает.

Дедуп: `_norm_claim` (casefold, схлопывание пробелов, снятие обрамляющей пунктуации и служебных
меток OCR/vision), сегменты `text|caption|ocr_block`, представитель — минимальный tg id,
`member_tg_message_ids` отсортированы; `publication.text` содержит тезис один раз; разные числа —
разные сегменты. LLM не вызывается.

Приватность трассы: `trace_fields` не содержит текстов реплик/OCR/URL — только коды, ID, счётчики
и `forward_display_name` (разрешён контрактом как отображение).

## 4. RED на базе — воспроизведено

Восстановлена база по-настоящему: `git archive c974d3b81` для трёх источников, blob-хеши
совпали (`462e79b0…`, `2573912f…`, `7aaed19b…`), тест-файл кандидата оставлен.

```
17 failed, 10 passed
```

Node ids совпали с evidence Builder'а: `TestClaimSegments::test_repeated_thesis_collapses_to_one_segment`,
`::test_distinct_theses_stay_separate`, `TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked`,
`TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy`,
`TestIdentity::test_participant_identity_is_uid_not_display_name`, `::test_hidden_forward_identity_is_honest_unknown`,
`::test_forward_uid_comes_from_origin_not_display`, `::test_transcription_author_never_from_author_name`,
7× `TestSevenInputShapes`, `TestSingleIngress::test_exactly_one_target_trace_per_ingress[legacy]`,
`TestFlagParity::test_target_fields_identical_in_both_flag_states`.

Причины падений (проверены по тексту ошибок):

- **поведенческие**: альбом — `AssertionError: assert 71 == 73` (анкор = адрес Reply, а не
  носитель caption); намёк — `assert 'ну и что там?' == 'Мост через Волгу обрушился 26.11.2026'`
  (текст намёка стал тезисом); транскрипт — `assert 'Илон Маск' is None` (`author_name` →
  `forward_source`); legacy — `assert 0 == 1` (трасса не объявлялась);
- **отсутствие контрактной поверхности**: `AttributeError: 'ClaimPublication' object has no
  attribute 'claim_segments'`, `KeyError: 'claim_count'/'target_chat_id'/'author_identity_kind'/
  'forward_origin_type'`.

Честная оговорка: у правил **дедуп** и **анти-переслияние** RED на базе — только
отсутствие-атрибута/ключа, не поведенческое. Различающую способность этих тестов я проверил
мутациями M4/M5 (см. §5): каждая ломает именно свой тест.

## 5. Мутации — мои, в отдельной временной копии

Копия дерева кандидата в `%TEMP%\opencode\rev_s2_cand` (без `plans/media/docs`), рабочий worktree
не изменялся. Каждая мутация применялась по одной, прогон `tests/test_fc_trust_target.py`, файл
восстанавливался. Итог: **7 из 7 убиты, 1 дополнительная выжила**.

| Мутация | Результат | Убитый тест |
|---|---|---|
| M1 идентичность по display-name | убита | `TestIdentity::test_participant_identity_is_uid_not_display_name` |
| M2 альбом только по первому элементу | убита | `TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked`, `TestClaimSegments::*`, `TestFlagParity::*`, `TestSevenInputShapes[album]` |
| M3 текст намёка = тезис (снят TP2-ingress) | убита | `TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy` |
| M4 убран дедуп сегментов | убита | `TestClaimSegments::test_repeated_thesis_collapses_to_one_segment` |
| M5 все тезисы слиты в один сегмент | убита | `TestClaimSegments::test_distinct_theses_stay_separate` |
| M11 убраны supersede/cancel | убита | `TestSingleIngress::test_fresh_request_cancels_deferred_intent_once` |
| M10 расхождение только в v2 (`hint_resolution="v2_only"`) | убита | `TestFlagParity::test_target_fields_identical_in_both_flag_states` |
| X2 `claim_anchor_ids` по убыванию | убита | `TestClaimSegments::test_distinct_theses_stay_separate` |
| **X1 `hint_resolution` жёстко `"structural"`** | **выжила** | — (27 passed) |

X1 — не дефект сам по себе (значение реально берётся из `probe.claim.basis`, который
`resolve_context_claim` всегда заполняет одним из `structural|topic|tiebreak|ambiguous|none`), но
показывает: не-структурные значения `hint_resolution` ничем не различаются. См. backlog B2.

## 6. Паритет флага — проверено независимо

`TestFlagParity` сравнивает 23 поля (`PARITY_FIELDS`) при `flags.factcheck_pipeline_v2` off
(temporal-direct) и on (v2); публикация резолвится ровно один раз на вход (`resolve_calls==1` в
обеих конфигурациях; v2 вызывает резолвер только при `publication is None`, а ingress всегда её
передаёт); route каждой ветки свой (`handler_v1`/`orchestrator_v2`). Мутация «изменить только v2»
(M10, X-проба) сравнинение ломает — паритет не тавтологичен по ветке. Дыр в паритете не нашёл:
handler разрешает цель до диспетчеризации для обеих веток, поэтому v2 не переразрешает её.

## 7. Смежные наборы — без нового base-red

| Прогон | База `c974d3b81` | Кандидат `ceda222ce` |
|---|---|---|
| 11 файлов смежного набора (как в evidence) | **343 passed** | **343 passed** |
| все `tests/*factcheck*.py` + срез + `rc_target_media_evidence` + `cfg07_guard_tail` + `f8_registry` | — | **778 passed** |
| 6 дополнительных файлов с общим потребителем трассы (`test_evol_fc_admission`, `test_evol_rc_accept_fixes`, `test_initiative_coordination`, `test_search_source_dates`, `test_unified_reply_ur_b_*`) | 6 failed / 240 passed | **те же 6 failed / 240 passed** |

`test_round1025_f8_registry.py` зелёный и на базе, и на кандидате, без re-pin (маршруты и `pg_db.py`
не менялись). Идентичный набор из 6 падений на базе и кандидате — pre-existing в моей
ограниченной копии (вне дифа), новых base-red узлов кандидат не даёт.

## 8. Находки

### BLOCKING

**F1. `claim_anchor_ids` не соответствует контракту (FCT-701, TP4/§6/§7).**
`services/factcheck_service.py:1052-1067` (`_claim_anchor_ids`) отдаёт по одному анкору на сегмент
в порядке вставки; `:1167` — единственная эмиссия в трассу. Трасса — единственная поверхность
приёмки по контракту (§6), и `claim_segments`/`member_tg_message_ids` в неё не выводятся вообще.

- (а) Контракт §7 (строка FCT-701, контрпример Reviewer): «caption #2 + OCR #1/#3 с тем же текстом
  → `claim_count=1`, `claim_anchor_ids=(71,72,73)`». Факт на кандидате (своя проба на фикстуре
  §7): `claim_count=1`, `segments.member_tg_message_ids=(71,72,73)`, **`claim_anchor_ids=[71]`**,
  и это же значение закреплено тестом `tests/test_fc_trust_target.py:346-348`. То есть в
  production-трассе нельзя отличить «один тезис на трёх носителях» от «один носитель»: именно это
  и должно было доказывать наблюдение §4/§7.
- (б) Порядок: TP4/§6 требуют «порядок — по возрастанию `tg_message_id`» и «`claim_anchor_ids`
  (упорядоченные)». Своя проба (альбом: тезис A на элементе 71 через OCR, тезис B — собственный
  текст элемента 72, ответ на 72) даёт `claim_anchor_ids=[72,71]` — не по возрастанию. Тест
  покрывает только ответ на минимальный элемент (`[81,82]`), поэтому эту ветку не ловит.
- Исправление, удовлетворяющее обоим чтениям контракта (и §7, и `anti_merge_observable`
  «по одному анкору на сегмент» — там у сегментов ровно по одному носителю): отдавать все
  `member_tg_message_ids` сегментов, отсортированные по возрастанию; добавить тест «ответ на
  последний элемент альбома с разными тезисами» и поправить ассерт `claim_anchor_ids` в тесте
  §7. Если Architect считает §7 ошибочным — нужно явное изменение замороженного контракта, а не
  молчаливое расхождение теста с §7.

### BACKLOG_ONLY (не блокируют срез)

- **B1.** `member_tg_message_ids` может включать элемент-адресат Reply, который сам тезис не несёт:
  когда same-turn буфер отдаёт caption, а текст атрибутируется `tg_id` цели
  (`services/factcheck_service.py:1368-1369` + `1453-1468`, буфер —
  `handlers/factcheck.py:819-823`, `services/media_group_buffer.py:60-104`). Проба: ответ на
  элемент 72 при caption на 71 → `members=(71,72)`, анкор 71 (корректен). Анкор не ломается,
  `claim_segments` в трассу не выводится; при исправлении F1 через «все носители» эту неточность
  нужно закрыть тем же изменением, иначе в трассу попадёт лишний анкор.
- **B2.** Ни один тест не различает не-структурные `hint_resolution` (`topic|tiebreak|ambiguous`):
  мутация X1 (жёстко `"structural"`) выживает. В коде продублирован мёртвый fallback
  `or "structural"` (`handlers/factcheck.py:1265-1266`, `services/factcheck_orchestrator.py:1477`).
  Покрытие добавить одним тестом на topic-антецедент без структурного ребра.
- **B3.** Для forward-origin `chat`/`channel` ни один тест не проверяет `forward_origin_type`,
  `forward_chat_id`, `forward_message_id`, `author_identity_kind=public_chat` (проверены только
  `user` и `hidden_user`); регрессия атрибуции канала не будет поймана.
- **B4.** RED базы для дедупа и анти-переслияния — attribute/KeyError (поля не было), не
  поведенческий; различающая способность подтверждена только мутациями M4/M5 (убиты). Для
  evidence-качества — иметь поведенческий base-контрпример (например, счётчик вхождений тезиса в
  `publication.text` на базе).

## 9. Судьба парков Builder'а

P1 (effective-флаг прода не опрашивался) — приёмка S2 действительно требует двух состояний флага,
паритет проверен в обоих; отсутствие прод-значения не скрывает часть среза. P2 (перефразировка /
независимость доказательств) — исключено контрактом (§9/S4). P3 (живой hidden-forward) —
наблюдение, контракт прямо называет его необязательным; unit-уровень честно различает
`hidden_name`/`unknown`. P4 (рендер) — вне контракта. P5 (FP/FN) — наблюдение. P6 (заводские
defaults) — подтверждено: `config/settings.py` вне дифа. P7 (tool/UI-ingress) — `services/tool_router.py`
вне дифа; общий резолвер получил только аддитивные поля. Реализационная оговорка «legacy теперь
объявляет одну трассу `route=handler_legacy`» — не парк, а требование §2/§6 (база не объявляла
ни одной), проверено тестом. Скрытой невыполненной части приёмки парки не содержат; единственное
реальное расхождение с контрактом — F1, и оно не спрятано в парках.

## 10. Что осталось непроверенным (честно)

Effective-значение `flags.factcheck_pipeline_v2` и `MCA_TEMPORAL_FACTCHECK_ENABLED` на production
(прод не опрашивался), живой Telegram update/реальный альбом и hidden-forward, реальная
конфигурация деплоя. Это не блокирует кандидат, но строки не могут считаться закрытыми до
выкладки на SHA; проверить их обязан агент после деплоя, не владелец.

## 11. Точные команды

```powershell
# временные копии (без plans/media/docs) — рабочий worktree не изменялся
robocopy <worktree> C:\Users\main\AppData\Local\Temp\opencode\rev_s2_cand /E /XD plans media docs extra_images docker .git .venv .fct_evidence
cmd /c "git -C <worktree> archive c974d3b81 handlers/factcheck.py services/factcheck_service.py services/factcheck_orchestrator.py > base3.tar"
cmd /c "tar -xf base3.tar -C C:\Users\main\AppData\Local\Temp\opencode\rev_s2_base"
cmd /c "git -C <worktree> archive c974d3b81 tests/test_factcheck_handlers.py > base_th.tar"
cmd /c "tar -xf base_th.tar -C C:\Users\main\AppData\Local\Temp\opencode\rev_s2_base2"

# срез
python -m pytest tests\test_fc_trust_target.py -q -p no:cacheprovider -rf

# RED базы
python -m pytest tests\test_fc_trust_target.py -q -p no:cacheprovider -rf   # 17 failed, 10 passed

# смежные наборы (база и кандидат)
python -m pytest tests\test_factcheck_media_2026_10_25.py tests\test_factcheck_handlers.py tests\test_factcheck_orchestrator_cfg06.py tests\test_factcheck_context_cfg06.py tests\test_factcheck_service.py tests\test_rc_target_media_evidence.py tests\test_factcheck_subject_contract.py tests\test_factcheck_attribution_cfg06.py tests\test_factcheck_gate_cfg06.py tests\test_round1025_f8_registry.py tests\test_cfg07_guard_tail.py -q -p no:cacheprovider
# полный фактчек + срез: 778 passed

# мутации: run_mut.py / run_mut2.py / run_mut3.py (применение одной правки, прогон, восстановление)
```

## 12. Машиночитаемый блок

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "ceda222ce",
  "base": "c974d3b81",
  "contract_sha256": "29a29052015e0df0a5c79c6a6747e8ca8d222ebd30404acb02a55712cdc3167b",
  "blocking": [
    {
      "finding_id": "F1-claim-anchor-ids-vs-contract",
      "kind": "IN_SCOPE",
      "severity": "medium",
      "rows": ["FCT-701"],
      "contract_refs": [
        "FCT-S1 §7 FCT-701 counterexample: claim_count=1, claim_anchor_ids=(71,72,73)",
        "FCT-S1 §3 TP4: порядок — по возрастанию tg_message_id",
        "FCT-S1 §6: claim_anchor_ids (упорядоченные); единственная поверхность — trace_fields/emit_target_trace",
        "FCT-S1 §4: member_tg_message_ids — все элементы-носители в порядке сообщений",
        "FCT-S1 §12 dedup.anti_merge_observable: two theses -> claim_count=2 with one anchor each"
      ],
      "files": [
        "services/factcheck_service.py:1052-1067 (_claim_anchor_ids: один анкор на сегмент, порядок вставки)",
        "services/factcheck_service.py:1167 (list(self._claim_anchor_ids()))",
        "tests/test_fc_trust_target.py:346-348 (ассерт claim_anchor_ids == [71] для контрпримера §7)"
      ],
      "expected": "для caption#2 + OCR#1/#3 с тем же тезисом trace reports claim_count=1 и claim_anchor_ids=(71,72,73); в общем случае анкоры по возрастанию tg_message_id",
      "actual": "claim_count=1, segments.member_tg_message_ids=(71,72,73), claim_anchor_ids=[71]; ответ на более поздний элемент при разных тезисах даёт [72,71]",
      "reproduction": "probe_s7.py (фикстура §7) и probe_anchor.py case B на коде ceda222ce",
      "disposition": "fix: emit all member_tg_message_ids sorted ascending + test for reply-to-later-element + align the §7 assertion (or Architect explicitly amends §7)"
    }
  ],
  "backlog_only": [
    {"finding_id": "B1-member-includes-reply-target-on-buffered-caption", "severity": "low", "note": "member_tg_message_ids may include the replied element when the same-turn buffer supplies the caption; anchor unaffected; close together with F1 if emitting members"},
    {"finding_id": "B2-hint-resolution-non-structural-untested", "severity": "low", "note": "mutation X1 (hint_resolution hardcoded structural) survives; dead 'or structural' fallback; add topic/tiebreak/ambiguous test"},
    {"finding_id": "B3-channel-forward-origin-unasserted", "severity": "low", "note": "no test asserts chat/channel origin fields"},
    {"finding_id": "B4-base-red-dedup-attribute-level", "severity": "info", "note": "dedup/anti-merge base RED is missing-attribute; discrimination proven by mutations M4/M5"}
  ],
  "rows": {
    "FCT-022": {"status": "PASS", "evidence": "TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked (base RED behavioural 71!=73), TestSevenInputShapes[7]"},
    "FCT-101": {"status": "PASS", "evidence": "TestIdentity::test_forward_uid_comes_from_origin_not_display, TestAlbumCarrier (target_elements [71,72,73]), TestFlagParity 23 fields"},
    "FCT-102": {"status": "PASS", "evidence": "TestIngressUnchanged (AST pin of 3 regexes, no new triggers), natural request admitted"},
    "FCT-103": {"status": "PASS", "evidence": "TestReferentialHint (structural beats closer decoy; hint text not the thesis; base RED behavioural)"},
    "FCT-104": {"status": "PASS", "evidence": "TestAlbumCarrier::test_forward_caption_checked_when_vision_fails"},
    "FCT-105": {"status": "PASS", "evidence": "TestPendingMedia (defer without text, immediate check with caption); M11 killed"},
    "FCT-106": {"status": "PASS", "evidence": "TestIdentity (UID, hidden_name, no author_name -> forward_source); base RED behavioural"},
    "FCT-701": {"status": "BLOCKED", "evidence": "claim_count=1 and members (71,72,73) hold, but trace claim_anchor_ids=[71] vs contract (71,72,73) and non-ascending order in reply-to-later-element case (F1)"}
  },
  "checks": {
    "diff_files": 6,
    "outside_scope_lines": 0,
    "forbidden_symbols_touched": [],
    "settings_prompts_touched": false,
    "new_flag": false,
    "new_tests": {"passed": 27, "failed": 0},
    "base_red": {"failed": 17, "passed": 10, "behavioural": ["album caption anchor", "hint text as thesis", "transcription author_name", "legacy trace emission"]},
    "adjacent_set": {"base": {"passed": 343, "failed": 0}, "candidate": {"passed": 343, "failed": 0}},
    "full_factcheck_set_candidate": {"passed": 778, "failed": 0},
    "extra_shared_consumer_tests": {"base": {"failed": 6, "passed": 240}, "candidate": {"failed": 6, "passed": 240}, "same_failed_nodes": true},
    "f8_registry": {"base": "pass", "candidate": "pass", "re_pinned": false},
    "flag_parity": {"fields_compared": 23, "identical": true, "single_resolution_per_ingress": true, "v2_only_mutation_kills": true},
    "mutations": {"killed": ["M1", "M2", "M3", "M4", "M5", "M10", "M11", "X2"], "survived": ["X1"], "total": 9},
    "production_untouched": true,
    "deploy": false
  },
  "reviewer_session": "ses_de448b01effeepiP1WqdrPXnGX"
}
```