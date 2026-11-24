# UR-C — финальный путь к релизу (PM, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 15:35 +12:00 (2026-11-24 03:35Z).
Режим: планирование; продукт/тесты не менялись. Deploy/SSH/LLM/прод не вызывались.

Вход: UI-21 binding `9480e87ba`; карта 262 = 201 V / 61 P; UR-C 66 = 58 V / 8 P,
PARTIAL 6 (`21.11`, `21.18`, `13`, `13.8`, `BAN-03`, `23.6`), PENDING без partial: `RES-03`,
`09.9`.

```json
{
  "decision": "ur_c_final_path",
  "recorded_at": "2026-11-24",
  "ur_c": {"total": 66, "VERIFIED": 58, "PENDING": 8, "partial": 6},
  "cluster_A": ["UR-09.9", "UR-RES-03", "UR-BAN-03", "UR-21.11"],
  "cluster_B_decisions": ["UR-21.18", "UR-23.6", "UR-13", "UR-13.8"],
  "release_can_start_now": false,
  "gates_waived": 0,
  "new_gates": 0,
  "owner_qa": false
}
```

## 1. Оставшиеся 8 строк и классификация

| Строка | Статус | Что мешает | Класс | Мин. действие |
|---|---|---|---|---|
| `UR-09.9` | PENDING | блоки/один allocator уже доказаны (2b/UR-11a/UR-10), нужен candidate-bound proof «блоки там, где читают + один резак» | **A: proof-only** | тесты на live payload: tags Current/Thread/Global/RAG/OldEpisode + allocate_budget=0 |
| `UR-RES-03` | PENDING | 800/700/12×200 сняты (UR-10); нужен proof, что API/Telegram/антицикл-лимиты сохранены и видимы в трассе | **A: proof + возможное аддитивное trace-поле** | тест/трассировка; если `reason`/limits нет в trace — аддитивное read-only поле |
| `UR-BAN-03` | PENDING | bounded-чтение одного канала доказано; provenance/relevance как решающий фактор — нет | **A: proof-only** | live-selection сценарий: relevant old vs bulk, provenance/цепочка решают |
| `UR-21.11` | PARTIAL | legacy context-diagnostics не отдаёт `reason_code`; current-turn уже показывает код+метку | **A: малый backend DTO** | аддитивное read-only `reason_code` в `/api/direct/context-diagnostics`; UI уже умеет |
| `UR-21.18` | PARTIAL | `CHAT_BUDGET_RESERVE_RATIO` editable/backend-active; model-aware physical replacement не выполнен | **B: contract decision** | Architect/owner: заменить ratio на model-aware reserve или явно сузить acceptance до UI-презентации |
| `UR-23.6` | PARTIAL | semantic paraphrase не ловится (`evaluate_duplicate=False`); exact/n-грамм доказан | **B: product/scope decision** | либо семантический слой (отдельный инкремент), либо явное принятие детерминированного n-грамма как finite «по смыслу» |
| `UR-13` | PARTIAL | SQLite/FTS ok; `retrieve`/graph/vector/lore только callable; PG не прогнан | **B: proof/scope decision** | real-SQLite probe retrieve + static PG-контракт; literal PG — отдельная среда/решение |
| `UR-13.8` | PARTIAL | 20k/paging 500/FTS старше окна ok; `get_smart_window`/`search_long_term` не упражнялись; literal millions/PG | **B: proof/scope decision** | упражнять оба метода на большом seed; finite-инвариант вместо literal millions — решение Architect/owner |

## 2. Минимальный путь

### Шаг 0 — интеграция UI-21
UI-21 кандидат `8cf500325` на `fix/ur-21-ui` (merge QRNG UI-07 + UR main `b054b8d35`).
Перед cluster A: свести UI-21 в UR-линию (ff/merge), чтобы дальнейшие правки были одним
UR-кандидатом. Конфликтов с QRNG нет (разные файлы).

### Шаг 1 — **cluster A** (Builder, bounded, без Architect)
`UR-09.9`, `UR-RES-03`, `UR-BAN-03`, `UR-21.11` — 4 строки, один writer:
- tests: `tests/test_ur_final_residual.py` (или по строкам) — блоки/один allocator, caps/trace,
  provenance/relevance;
- product: только аддитивное read-only `reason_code` в context-diagnostics (UR-21.11) и, если
  доказано отсутствие, аддитивные trace-поля для лимитов (UR-RES-03); без DDL/UI/params.
- DoD: 4 строки → VERIFIED после независимого ревью; gates composition меняется, totals пока
  красные из-за B.

### Шаг 2 — **решения B** (Architect/owner, не QA)
`UR-21.18`, `UR-23.6`, `UR-13`, `UR-13.8` — material product/contract forks:
1. Reserve: model-aware физический резерв вместо editable ratio (backend-контракт) **или**
   явное сужение acceptance 21.18 до UI-презентации.
2. Semantic paraphrase: строить семантический слой **или** принять детерминированный n-грамм
   как finite-интерпретацию «по смыслу».
3. PG: обязателен ли real-PG прогон для `UR-13/13.8`, или SQLite-real + static PG-контракт
   достаточно (тогда literal PG — release-проверка, не строка).
4. Millions: literal объём vs инвариант bounded/LIMIT на большом seed.

Без этих решений нельзя честно закрыть B; PM не подменяет acceptance.

### Шаг 3 — release preparation
Стартовать можно **после** закрытия A и решений/доказательств B. Сейчас release gate красный:
8 PENDING UR-C (все preprod, не postdeploy), плюс `required dependency UR-A` в map-candidate
`edd7d4725`. Delivery-стадия с future-only evidence здесь **не применима**: acceptance строк не
postdeploy. Гейты не ослабляются.

## 3. Что блокирует релиз vs future/backlog

- **Блокирует UR-C release (literal acceptance):** все 8 P (A + B). A — малое исправление;
  B — решения + доказательства.
- **Future/backlog (не блокирует строки):** `RFL-UI21-1..6`, `RFL-UI07-*`, `UR23-R1-NB-01..04`,
  `UR13-R5-NB-01..04`, `UR12-R1-NB-01..03`, `UR11*`, `UR10-R1-NB-01..04`,
  `URC2B-R2-NB-02/03`, `URC3-*` — наблюдаемость/тест-гигиена, не acceptance.
- **UR-A dependency:** release-candidate должен пере-привязать/закрыть зависимость UR-A
  (сейчас 6 `required dependency UR-A is not evidenced VERIFIED` на map-candidate).
- **P5B/QRNG IBM:** отдельный трек. IBM-01..03 REVIEW, внешние package/key/CRN/QPU; не блокирует
  UR-C, но блокирует QRNG release.

## 4. Serialization

- Cluster A — один writer в UR-линии после сведения UI-21; QRNG P5B/UI — отдельный worktree
  (файлы не пересекаются). Planning-файлы — один writer.
- B — Architect/owner decision lane (read-only), затем точечный Builder по решению.
- Новых задач/очередей/гейтов/owner-QA нет; owner обращается только к material forks B.

## 5. Builder prompt (cluster A)

> Роль: Builder. **UR-C residual A**: `UR-09.9`, `UR-RES-03`, `UR-BAN-03`, `UR-21.11`, base =
> UR-линия после merge UI-21, один writer. Докажи: блоки Current/Thread/Global/RAG/OldEpisode
> сохранены и режет только allocator; 800/700/12×200 сняты, API/Telegram/антицикл-лимиты
> сохранены и видны в трассе; provenance/relevance решают против bulk; legacy
> context-diagnostics отдаёт read-only `reason_code` (аддитивно), UI уже умеет. Продуктовый
> диф — только аддитивное read-only поле/трасса, без DDL/UI/params/промптов/порогов.
> DoD: новые тесты + 327/89/59/161/21/live 10/UR-C-3 15/UR-11a 12/UR-11b 15/UR-10 7/UR-12 8/
> UR-13 8/UR-23 9/UI-21 node+pytest зелёные; `py_compile`/`diff --check` 0; evidence
> `evidence/ui21/final-a-2026-11-24.md`. Если нужен контракт/DDL/UI — stop.
