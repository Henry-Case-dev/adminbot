# VMQ-MEM-02/03/04 — привязка root cause и corrective mapping (2026-11-23)

Роль: **PM**. Локальное время 2026-11-23 18:30 +12:00 (2026-11-23 06:30Z).
Режим: read-only сверка evidence + запись `requirements-map.json`, `plan.md`, `plans/backlog.md`
и этого артефакта в master. Продукт, тесты, DDL, `progress_scope.json` и `workflow_state.md`
не изменялись. **SSH/deploy/Telegram/LLM не вызывались.** Кода corrective нет.

```json
{
  "binding": "root_cause_2026_11_23_mem02_03",
  "evidence": "plans/features/vmq-onto-01/evidence/vmq-mem/root-cause-mem02-03-2026-11-23.md",
  "evidence_sha256": "6ffae4fac3641d7ce7cbe6250d691d1a432a0b18cdf63eb1868d38d5ebe1cdf5",
  "evidence_commit": "0e84f545ad4e0f1f29ba78c81dedfc0c25453b1f",
  "deployed": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "deployed_version": "2.58.238",
  "snapshot": "2.58.225 @ b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
  "verdict": "root causes установлены; REVIEW/RFL, не VERIFIED",
  "rows": {
    "VMQ-MEM-02": "PENDING → REVIEW",
    "VMQ-MEM-03": "REVIEW (сохранён)",
    "VMQ-MEM-04": "READY_FOR_LIVE → REVIEW (честная коррекция)"
  },
  "counts": {"total": 70, "VERIFIED": 16, "REVIEW": 12, "READY_FOR_LIVE": 6, "PENDING": 36},
  "corrective_slice": "VMQ-MEM-RC1",
  "gates": {"plan": "errors=0", "review_VMQ_MEM": "errors=6", "deploy_VMQ_MEM": "errors=8",
            "release_VMQ_MEM": "errors=7", "forced": false},
  "not_vmq_done": true
}
```

## 1. Root cause — что установлено

Evidence `0e84f545a` (32 839 B, sha256 `6ffae4fa…`), read-only на snapshot 2.58.225 и коде
deployed 2.58.238; retrieval-функции между 2.58.225 и 2.58.238 не менялись (RC §0).

| RC | Класс | Причина | Код |
|---|---|---|---|
| RC-B1 | B | фасад `list_stories_for_retrieval` сортирует 213 новых + legacy по `updated_at` и режет до 200 → legacy 8 (2022/нач. 2023) вытеснены 198 новыми; mapping legacy↔new пуст → 3/14 | `mca_episodes.py:1741-1790`, `mca_retrieval_context.py:3751-3798` |
| RC-B2 | B | production `<Old_Episode>` не запрашивает `episode`-канал; `_add_anchor` не принимает `episode`; нет story→message bridge | `direct_chat_service.py:11673-11682, :11793-11860` |
| RC-B3 | B (degraded) | при недоступной vector-ноге base FTS OR-ит `с` (19 823), `начала` (35); historical сортирует по `weight` | `summary_memory.py:6311-6312, :6353-6379` |
| RC-D1 | D | у сообщения 60823 нет `graph_fact`; окно 60821-60832 фактов не дало | `graph_facts` / producer |
| RC-D2 | D | базовый срез без explicit-year; append `limit//5=2`; consumer выбрасывает message-кандидаты | `direct_chat_service.py:15709-15820, :15919-15945` |
| RC-D3 | D | `<Old_Episode>` для explicit year — `order="time"` + `LIMIT 8`; апрельский 60823 не в top20 | `direct_chat_service.py:11683-11695`, `database.py:9503-9519` |
| RC-D4 | D | `2025`/`году` остаются content-токенами при структурном фильтре года | `mca_retrieval_context.py:3293`, `summary_memory.py:1775` |
| RC-A1 | A1 | `auto` + `query_marker` не разрешает period replace | `mca_retrieval_context.py:643-666` |
| RC-A2 | A1 | `stem_word("шизах")` ≠ `шиз` (min stem 4): `"шизах"*` = 2 против `"шиз"*` = 103; strict threshold 2 оставляет 1 | `text_morphology.py:33-61`, `mca_retrieval_context.py:527,928` |
| RC-C1 | C | 598/611 subject_ref фактов о Лехе помечены `world_knowledge` и всегда исключаются; card/profile видят 7 | `database.py:12668-12685`, `summary_memory.py:1955-1993, :5081-5150` |
| RC-C2 | C | `get_persona_card` отдаёт только `fact`; у 598 нет `message_timestamp`; links по точному `entity_name` | `database.py:12596-12631` |
| RC-E1 | E | пул 24/32 — 2026; старые строки делят только `диан` (1), порог 2 режет; soft fallback не включается; append 2 | `mca_retrieval_context.py:527,928-964` |
| RC-E2 | E | relations 0 — projection не запрашивалась; C links 0 — exact-name probe без alias-canon | `mca_retrieval_context.py:1524`, `database.py:12631` |

**Не причины:** квота 50/decay/freshness (отвергнуты TIME-05), отсутствие годового предиката в FTS,
vector-нога как причина base-2026 (не доказано), «выдуманные связи» (`not_applicable`).
**Стабильные** (не vector-dependent): B1/B2, D1-D4, A2, C1/C2, E1. **Degraded:** B3 и base-2026.

## 2. Строки: как привязано

| Строка | Было | Стало | Почему |
|---|---|---|---|
| `VMQ-MEM-02` | PENDING | **REVIEW** | Причина отсутствия episode/source-ref в трейсе доказана (B1/B2); сам per-run трейс с авторами и связями по-прежнему не создан → не VERIFIED. Approval/close-out отсутствует, live-clause не покрыта |
| `VMQ-MEM-03` | REVIEW | **REVIEW** | Метрики матрицы объяснены причинно (coverage 3/14 ← B1/B2; хронология D ← D1/D2/D3; relevance ← B3; fabricated 0/0 вакуумна). Пересчёта на 2.58.238 и Reviewer close-out нет |
| `VMQ-MEM-04` | READY_FOR_LIVE | **REVIEW** | **Честная коррекция:** root cause доказывает, что паритет обычного пути не достигается (B/D/A1/C/E), поэтому live-наблюдение паритета до corrective дало бы ложный результат. Acceptance (включая owner direction 2026-11-20) не менялся; понижение зафиксировано в `status_correction_2026_11_23`; `postrelease_wait` сохранён как история и не активируется |

`VMQ-MEM-04` восстановление: после corrective и пересчёта матрицы на 2.58.239+ + Reviewer
close-out → `REVIEW → READY_FOR_LIVE → live parity`.

VERIFIED не заявлен ни по одной строке.

## 3. Bounded corrective slice `VMQ-MEM-RC1`

Ровно 7 инкрементов, без новых store/DDL/эмбеддингов/квот и без изменения L1. Порядок — по blast
radius и сериализации.

| # | Приоритет | RC | Файлы | Тест | Приёмка |
|---|---|---|---|---|---|
| **RC1** | P0 | B1 | `services/mca_episodes.py` | `tests/test_vmq_mem_rc1_episode_facade.py` | fixture 213 new + 14 legacy: 2022 IDs 4-8 достижимы в top-200; негатив — новые не вытесняют legacy |
| **RC2** | P1 | D3 | `services/database.py`, `services/direct_chat_service.py` | `tests/test_vmq_mem_rc2_message_rank.py` | 60823 (апрель 2025) в top8/16; декабрьские сообщения не вытесняют цель |
| **RC3** | P1 | D2 | `services/direct_chat_service.py` | `tests/test_vmq_mem_rc3_period_slots.py` | при explicit year цель/её anchor в блоке; 2026:10 не остаётся |
| **RC4** | P1 | A2, D4 | `services/text_morphology.py`, `services/mca_retrieval_context.py`, `services/summary_memory.py` | `tests/test_vmq_mem_rc4_short_stem.py` | `шизах` находит 103, не 2; 2023-2025 достижимы; subject threshold не менялся |
| **RC5** | P1 | C1 | `services/summary_memory.py` | `tests/test_vmq_mem_rc5_subject_provenance.py` | 611 subject_ref → ≥N non-world; card years >1; world/news остаются world |
| **RC6** | P2 | C2, E2, E1 | `services/database.py`, `services/mca_retrieval_context.py` | `tests/test_vmq_mem_rc6_persona_card.py` | годы/источники в envelope; «Леха» links ≥1 при alias-canon; Диана 2023/24/25 достижима, current-state 2026 |
| **RC7** | P0/P1 | B2 | `services/direct_chat_service.py`, `services/mca_episodes.py` | `tests/test_vmq_mem_rc7_episode_bridge.py` | 14 lore → ≥N source spans; сообщения «начала» не занимают B-слоты |

**Порядок:** `RC1 → RC2+RC3 → RC4 → RC5 → RC6 → RC7`.
Почему: RC1 — один файл, минимальный blast radius, сразу измерим на fixture; RC2 и RC3 живут в
одном файле (`direct_chat_service.py`) и обязаны идти одним инкрементом/одним писателем; RC4 —
MEM-путь стемминга и полосы; RC5 — provenance; RC6 — metadata/alias; RC7 (самый крупный
story→message bridge) — после того как фасад и ранжирование уже исправлены.

**Сериализация (один писатель на файл):**

- `services/mca_episodes.py` — срез **VMQ-M1**;
- `services/mca_retrieval_context.py` — срез **VMQ-MEM**;
- `services/direct_chat_service.py` и `services/database.py` — срез **VMQ-M2**;
- `services/summary_memory.py`, `services/text_morphology.py` — новые bounded scope (по одному писателю).
- Запрещено параллельно править `mca_retrieval_context.py` и `direct_chat_service.py` разными
  писателями; RC4 и RC5 не параллельны (`summary_memory.py`); RC2+RC3 — один инкремент.

**Зависимости:** `VMQ-MEM depends_on VMQ-M2`; `VMQ-M2 depends_on VMQ-M1, VMQ-ONTO-B`. Corrective
наследует эти зависимости; **новый узел в `slice-graph.json` не добавлялся** (файл вне commit scope).

**Тесты:** 7 новых файлов выше; `tests/test_memory_multi_formulation_parity.py` **ещё не существует** —
это приёмочный harness MEM-04 (7 сценариев), а не unit-тест инкремента. Должны остаться зелёными:
`tests/test_mca05_episodes_stories_round1027.py`, `tests/test_mca07_retrieval_context_round1027.py`,
`tests/test_bot_persona.py`.

## 4. Блокеры corrective

1. **Vector leg (RFL-1):** `compat_not_proven`, `vector_rows=0`, `knn_ms=None`; base-2026-доминирование,
   B-literal и A1/E base — degraded. Before/after на базовом fact-блоке — только на рабочем KNN
   либо с явной пометкой degraded.
2. **L1/Writer (RFL-2):** `memory_scope`/`response_act` и Writer/Telegram не наблюдались;
   `auto`/`historical` — управляемый вход.
3. **Snapshot age (RFL-3):** snapshot 2.58.225 предшествует 2.58.230 embeddings fix; нужен свежий
   snapshot 2.58.236+.
4. **Нет parity-close-out:** MEM-03 без Reviewer close-out, MEM-04 без `parity-report.md`;
   `mca_associations=0` и `mca_entity_canonical=0` — relations-метрика `not_applicable`.

## 5. Безопасность второго трека

- **VMQ RC1 безопасен параллельно:** один файл `services/mca_episodes.py`, не пересекается с
  mod-acl M5C (`experience_diagnostics.py`/`mca_experience_jobs.py`) и M6 (закрыт).
- **M5C write-тест заблокирован:** нет тестового чата с явным OFF; нужны settings writes + rollback.
- **M6 закрыт:** M5C имеет 6 REVIEW/RFL, `MAC-M5-01` PENDING.
- **VMQ re-measure:** retry `61281b076` — провайдер всё ещё недоступен (26 `EMBED_API_FAILED`,
  `vector_leg=error`, rows=0).

## 6. Гейты (точные, без форсирования)

```
--stage plan --repo .  -> inventory=380 manual=69 scoped=0 errors=0 (rc=0)

--stage review --slice VMQ-MEM --candidate f68e7631d… -> scoped=8 errors=6
   (MEM-01 no-bound; MEM-02 нет Reviewer approval + live; MEM-03/04/07 no-bound)

--stage deploy --slice VMQ-MEM --candidate f68e7631d… -> scoped=8 errors=8
   (+ O-04 dependency VMQ-M2; MEM-06 нет approval)

--stage release --slice VMQ-MEM --candidate f68e7631d… --deployed-commit b81ec52aa… -> errors=7
   (O-04 dependency + 5 «mandatory not VERIFIED» + deployed≠candidate)
```

Краснота — историческая бухгалтерия слайса, не новый дефект: у VMQ-MEM нет нового product-кандидата
(это evidence-binding), строки привязаны к разным поколениям (f68e7631d / f7a9c596 / 456cf769 /
0e84f545a), а dependency VMQ-M2 не VERIFIED. Карта не подгонялась: `candidate_commit` оставлен
`f68e7631d`, обновлён только `deployed_commit/deployed_version` = `b81ec52aa`/2.58.238.

## 7. Счётчики

| Показатель | Было | Стало |
|---|---|---|
| Всего required | 70 | 70 |
| VERIFIED / REVIEW / READY_FOR_LIVE / PENDING | 16 / 10 / 7 / 37 | **16 / 12 / 6 / 36** |
| VMQ-MEM (8 строк) | 3 / 3 / 1 / 1 | 3 / 5 / 0 / 0 |

Дельта: `VMQ-MEM-02` PENDING→REVIEW, `VMQ-MEM-04` READY_FOR_LIVE→REVIEW. VERIFIED не прибавилось.

## 8. Границы честности

- Root cause — read-only анализ (код + SQL по snapshot); полный `_build_old_episodes`/сервисный
  трейс не исполнялся; B-«начала» и D-60823 подтверждены SQL-пробой message-FTS.
- Строки не повышены; `VMQ-MEM-04` понижен честно, с условием восстановления.
- Кода/тестов/DDL в этом binding нет; corrective не начат; whole-VMQ не DONE.
- Owner QA нет; новых Human Gate нет; `progress_scope.json`/`workflow_state.md` не редактировались.

## 9. Артефакты

- `root-cause-mem02-03-2026-11-23.md` — sha256 `6ffae4fac3641d7ce7cbe6250d691d1a432a0b18cdf63eb1868d38d5ebe1cdf5`, коммит `0e84f545a`.
- Карта: `root_cause_2026_11_23_mem02_03`, `corrective_slice_2026_11_23`,
  `current_production_2026_11_23_vmq_rc`, `counts_2026_11_23_vmq_mem_rc`, `gates_2026_11_23_vmq_rc`.
- `plan.md` §7.6 и `plans/backlog.md` — состояние VMQ после root cause.
