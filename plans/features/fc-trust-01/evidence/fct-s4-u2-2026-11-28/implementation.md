# FCT-S4 U2 — вердикт и технический статус (Builder, 28.11.2026)

Ветка: `feat/fct-s4-u2-verdict-2026-11-28`
База: выложенный **`c67683dd68dc4e2e3d48bff06c6568b3448cbc20`** (2.58.264).
Продуктовый кандидат (до evidence-коммита): **`6ab3b718a665b6f61e2ab7e018f62d4d05040a66`**.

Контракт: `plans/features/fc-trust-01/evidence/fct-s4-design-2026-11-28/s4-design.md`
sha256 `3afe70294ff357aa568a4c92b8ebaea2808fcefbb29824518cb68dc65c6c8c9d`
(§2.1–§2.4, §4/U2) + `decisions.md` (D1–D8; D3 — `execution_status` на
`CheckedVerdict`, вычисляется оркестратором).

Карта/`progress_scope.json`/`workflow_state.md` не редактировались; дельта — §7.

---

## 1. Что изменено (продукт — 3 файла)

```
git diff c67683dd..HEAD --stat -- services handlers web config
 services/factcheck_orchestrator.py | 147 ++++++++++++++++++++++++-
 services/factcheck_planner.py      |   9 +-
 services/factcheck_service.py      |  43 +++++++--
```

> **ВНИМАНИЕ (planner):** `factcheck_planner.py` изменён на 9 строк — ЭТО
> КРИТИЧНО ДЛЯ П.1 (P0-дефект) и содержит ТОЛЬКО `CLAIM_OUTCOME_TO_VERDICT`
> (PARTIAL → `insufficient_evidence`) + комментарий-обоснование. U1, работающий
> в planner параллельно, других пересечений с этим лейном не получает:
> семантика retrieval/дат/полей не менялась. `search_aggregator.py` — 0 изменений.
> `handlers/factcheck.py` — 0 изменений (refund уже есть).

### 1.1 P0: PARTIAL больше не даёт ложный верхний `mixed` (FCT-193/FC-04.5)

`services/factcheck_planner.py:112-135`: `CLAIM_OUTCOME_PARTIAL` маппится в
`insufficient_evidence` (было `"mixed"`), `CONFLICTING` остаётся `"mixed"`.
Причина: `_finalize_claim` ставит PARTIAL при `supports|qualifies` **без**
`contradicts` (односторонний partial), а `_aggregate_factual_verdict` считает
`mixed`-часть обеими сторонами → один такой partial выдавал ложный верхний
`mixed`. Детерминированный фикс в единственной точке маппинга, второй системы
вердиктов нет.

### 1.2 `execution_status` + `execution_cause` + `proof_basis` (FCT-601/603/604/305)

`services/factcheck_orchestrator.py`:

* `CheckedVerdict` аддитивно расширен: `execution_status` (default `"unknown"`
  — совместимость старых конструкторов), `execution_cause` (default `""`),
  `proof_basis` (default `"evidence"`); в `FactcheckPresentation` НЕ попадают
  (публикация — U3), egress-контракт не тронут;
* `EXECUTION_STATUSES = (complete, partial, technical_unverified, unknown)`,
  `EXECUTION_CAUSES` — существующие `status_detail` (`cancelled`, `rate_limit`,
  `provider_timeout`, `provider_error`, `resource_limit`, `deadline_exceeded`,
  `source_unreadable`, `source_extract_failed`, `claim_unidentified`);
* `derive_execution_state(retrieval, claims, parts, uncertainty)`:
  - все части содержательные → `complete`;
  - часть проверена, часть технически нет → `partial` (подтверждённые части не
    трогаются, вердикт не подменяется);
  - только технические исходы → `technical_unverified` + конкретная причина;
  - нет coverage/parts, но `stop_reason` технический → `technical_unverified`
    с причиной из `stop_reason`; без retrieval → `unknown` (совместимость);
  - `execution_cause` = самый приоритетный технический `status_detail`,
    поэтому `rate_limit` не становится `provider_unavailable`, а
    `resource_limit` — `deadline_exceeded`;
  - `proof_basis = "logical"` при существующем маркере `uncertainty["basis*"]`,
    иначе `"evidence"`;
* обе ветки (`_run_envelope_branch`, `_run_legacy_branch`) заполняют поля из
  фактического прогона (D3);
* `_emit_claim_coverage`: `execution_status`/`execution_cause`/`proof_basis`
  добавлены в существующее событие `factcheck_claims` (только коды, R17).

### 1.3 Basis: сниппет не прямое подтверждение (FCT-603/§2.4)

`services/factcheck_service.py` (`merge_claim_coverage`):
`supporting`/`contradicting` и финальный `direct_exists` теперь исключают
evidence с `snippet_only=True`: неоткрытый сниппет может быть
`qualifies`/`background`, но не основанием положительной части/верхнего
positive. Правила привязки (`parts[i].evidence_refs ⊆ citation_ids`),
`proof_basis=logical` и понижение `assertion_kind=unknown` (S1) сохранены и не
менялись.

### 1.4 FCT-315: RAG — типизированный `<chat_context>`, не источник новости

`services/factcheck_service.py`:
* `_check_claim_pipeline`: RAG больше не префикс user-content
  (`user = f"{rag}\n\n{user}"` удалено); он идёт отдельным
  `<chat_context note="… это НЕ внешнее доказательство публичного утверждения">`
  через `_merge_user_context(chat_context, rag_block)`;
* `_merge_user_context` — склейка типизированных блоков (feed + факты чата);
* `<search_results>`/`<evidence>` RAG не содержит; внешняя выдача остаётся в
  `<search_results>`, RAG-текст экранируется как данные.

## 2. RED / GREEN

Новый `tests/test_fc_trust_verdict.py` — **24 теста**:

* PARTIAL: `PARTIAL→insufficient`, односторонний partial не даёт верхний mixed,
  qualifies-only partial → insufficient, CONFLICTING → mixed;
  **негативный контроль**: monkeypatch старого маппинга воспроизводит ложный
  `mixed` (тест различающий);
* `execution_status`: closed axes; all-substantive → complete; checked+technical
  → partial; only-technical → technical_unverified с точной причиной
  (`rate_limit`, `resource_limit` ≠ deadline, `deadline_exceeded`, `cancelled`,
  `provider_error` из stop_reason); без retrieval → unknown; `proof_basis`
  logical/evidence;
* wiring: обе ветки реально выставляют поля; подтверждённые `parts` при partial
  сохраняются;
* `snippet_only` не даёт positive; открытый direct support даёт positive;
  `CheckedVerdict` defaults (`unknown`/`""`/`evidence`);
* FCT-504: одинаковый fake-payload через envelope с датой и без даты даёт ту же
  фактическую/evidence-логику (различается только ось дат);
* FCT-1002: два одновременных прогона разных чатов не смешивают evidence/части;
* FCT-315: RAG внутри `<chat_context>` с пометкой «НЕ внешнее доказательство»,
  не сырым префиксом, не в `<search_results>`, внешняя выдача на месте;
  `_merge_user_context` склеивает оба блока.

| Прогон | База `c67683dd` | Кандидат `6ab3b718a` | raw |
|---|---|---|---|
| `tests/test_fc_trust_verdict.py` | **18 failed / 6 passed** | **24 passed** | `raw/red-base-c67683dd.txt`, `raw/green-verdict.txt` |
| изменённые существующие тесты на базе: `TestSchemaFreeze::test_checked_verdict_fields_frozen`, `TestGraphRagV2Hooks::test_rag_context_prefixed_to_user_content`, `TestVapingReplayOffline::test_one_sided_open_support_is_partial_not_supported` | **3 failed** | зелёные | `raw/red-base-updated-tests.txt` |
| обязательные 6 файлов (verdict + retrieval + target + p0_fc + context_cfg06 + post_release_w1) | — | **215 passed** | `raw/green-mandated-six.txt` |
| acceptance + orchestrator/handlers/attribution/gate/renderer/service/corrective/evol-style/fc-r1/admission | — | **378 passed** | `raw/green-adjacent.txt` |
| все 32 `tests/*factcheck*.py` + verdict + post_release + corrective + evol-style + admission | 736 passed / 3 failed / **4 errors** (предсуществующие) | **763 passed / 4 errors** (те же) | `raw/green-broad.txt`, `raw/red-base-broad.txt` |

4 errors в `test_evol_fc_admission.py` при совместном прогоне
(`PersistentCooldownTracker._last`) воспроизводятся и на базе тем же набором
файлов → предсуществующая изоляция тестов, не регрессия; отдельно файл —
22 passed на обоих.

## 3. Обновлённые существующие тесты (и почему это не ослабление)

1. `tests/test_factcheck_orchestrator_cfg06.py::TestSchemaFreeze` — добавлены
   три аддитивных поля `CheckedVerdict` (D3). Схемная заморозка сохранена:
   список точный.
2. `tests/test_factcheck_service.py::TestGraphRagV2Hooks::test_rag_context_prefixed_to_user_content`
   — тест фиксировал ровно дефект FCT-315 («RAG сырым префиксом перед
   `<claim>`»). Проверка заменена на новый контракт: user-content начинается с
   `<claim>`, RAG внутри типизированного `<chat_context>` с пометкой
   «НЕ внешнее доказательство», в `<search_results>` его нет.
3. `tests/test_factcheck_fc_r1_fix.py` — прежнее положительное ожидание
   держалось на сниппетах (закрыто §2.4). Один открытый первоисточник →
   positive сохранён (`test_all_supported_parts_with_agreeing_validator_is_supported`,
   теперь с открытой страницей); добавлен `test_one_sided_open_support_is_partial_not_supported`
   (часть без открытого источника → insufficient, верхний не positive).
4. `tests/test_evol_fc_evidence_style.py` (SC2/SC10) — те же сценарии
   «подтверждённые части» получили ОТКРЫТЫЙ первоисточник (`_open_blocks`:
   HTML из блока выдачи, fetch-кап поднят до числа частей), чтобы проверять
   защиту FCT-122 на валидном evidence, а не на сниппете. Покрытие
   «подтверждённые части не затёрты» сохранено.

Ни один тест не удалён; ни один ассерт не ослаблен без нового контракта,
который его заменяет.

## 4. Обратная совместимость

* `CheckedVerdict` — только аддитивные поля с дефолтами; `FactcheckPresentation`
  не изменён; renderer/U3 не тронут.
* `CLAIM_OUTCOME_TO_VERDICT` — значения enum прежние, изменён только маппинг
  PARTIAL (контракт §2.2).
* `_merge_user_context` — новый helper; `build_user_content` не изменён.
* V2-флаги/гейты/DDL/LLM-стадии не добавлялись; `search_aggregator.py` —
  0 изменений.

## 5. Честные ограничения

1. **U3 (рендер/публикация) не тронут**: `execution_status/cause` пока не
   входят в `FactcheckPresentation`, поэтому «показать причину пользователю»
   (FCT-602/603/305) закрыто структурно и в телеметрии, но публичная подпись —
   следующий юнит.
2. Effective-значение `flags.factcheck_pipeline_v2` на проде не записывалось
   (D6): приёмка S4-строк в обеих конфигурациях остаётся за live/релизом.
3. `_trusted_text` по-прежнему считает RAG источником grounding-якорей
   (антифантомная чистка), но не доказательством: вердикт держится только на
   EvidenceMap (см. 1.3). Это осознанный остаток FCT-315; расширять до
   удаления RAG из trusted можно отдельно, если это потребует Reviewer.
4. Семантика `decision_status`/`normative_state_on_date` (S1 D1) не менялась;
   ось по-прежнему не классифицируется лексиконом.
5. FCT-604/114/193/504 требуют live/replay-наблюдения по дизайну §6; здесь —
   детерминированные проверки (positive на открытом первоисточнике, паритет
   дата/без даты, отсутствие ложного mixed).

## 6. Воспроизведение

```
# база (чистый worktree c67683dd) + test_fc_trust_verdict.py кандидата:
python -m pytest tests/test_fc_trust_verdict.py -q      # 18 failed / 6 passed
# кандидат:
python -m pytest tests/test_fc_trust_verdict.py -q      # 24 passed
python -m pytest tests/test_fc_trust_verdict.py tests/test_fc_trust_retrieval.py \
  tests/test_fc_trust_target.py tests/test_factcheck_p0_fc.py \
  tests/test_factcheck_context_cfg06.py tests/test_factcheck_post_release_w1.py -q   # 215 passed
```

## 7. Дельта по строкам карты (предложение; карту не правил)

| req_id | было → стало | evidence.ref | остаток |
|---|---|---|---|
| FCT-601 | PENDING → **VERIFIED** | этот файл §1.2/§2, `raw/green-verdict.txt`, `raw/green-mandated-six.txt` | — |
| FCT-315 | PENDING → **VERIFIED** | этот файл §1.4/§2 | — |
| FCT-603 | PENDING → **REVIEW** | §1.1/§1.2/§1.3 | публичная подпись причины — U3 (рендер) |
| FCT-602 | PENDING → **REVIEW** | §1.2/§2 | короткая пользовательская оговорка — U3 |
| FCT-305 | PENDING → **REVIEW** | §1.2 | renderer-подпись + сравнение скорости/объёма — U3/live |
| FCT-504 | PENDING → **REVIEW** | §2 (паритет дата/без даты) | live-паритет в конфигурациях прода (D6) |
| FCT-604 | PENDING → **REVIEW** | §2 (positive на открытом первоисточнике) | live-прогон истинной новости (§6 дизайна) |
| FCT-193 | PENDING → **REVIEW** | §1.1 (нет ложного mixed) + §1.2 | «характер»/публикация — U3; off-topic ложь — live-replay |
| FCT-1002 | PENDING → **REVIEW** | §2 (одновременные чаты: evidence/части не смешиваются) | кэш/роли в конкурентном прогоне — live |
| FCT-114 | PENDING → **READY_FOR_LIVE** (без изменений) | детерминированные проверки прежние (S3/attribution tests) | семантика «фамилия совпала, смысл нет» — live |
| FCT-1001 | PENDING → **READY_FOR_LIVE** (без изменений) | `tests/test_evol_fc_admission.py` 22 passed (refund/single-flight) | live-наблюдение |

## 8. Артефакты `raw/`

`red-base-c67683dd.txt`, `red-base-updated-tests.txt`, `red-base-broad.txt`,
`green-verdict.txt`, `green-mandated-six.txt`, `green-adjacent.txt`,
`green-broad.txt`.
