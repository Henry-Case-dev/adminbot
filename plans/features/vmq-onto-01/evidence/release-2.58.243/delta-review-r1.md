# Delta review r1 — релиз 2.58.243 (VMQ-MEM RC1–RC7)

- **Роль:** независимый Reviewer (delta). Продукт, тесты, планы и ledger не редактировались; коммитов нет.
- **Кандидат:** `release/vmq-rc-2.58.243`, tip **`10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6`** (`origin` совпадает).
  Линия: merge `95336488d` (родители `ff226ca0a` + `51f60a3c6`) → bump `fc1d25242` → test-alignment `250eb0653` → docs `10f7c0f5e`.
- **База/rollback:** `ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e` (2.58.242).
- **Контракт:** RC1–RC7 как инкременты corrective `VMQ-MEM-RC1` (строки `VMQ-MEM-02/03/04`), приёмка —
  `plans/features/vmq-onto-01/evidence/vmq-mem/remeasure-2026-11-25.md` (blob `b47d6c9ac`, sha256
  `853eb58f5158a7e4c8a3eccf865f8faf3b134d7ac9559d41e3de9c365696c261` — пересчитан на blob, совпал).

## 1. Вердикт

```json
{
  "artifact": "delta-review-r1",
  "release": "2.58.243",
  "slice": "VMQ-MEM-RC1-RC7",
  "covered_rows": [
    "VMQ-MEM-02",
    "VMQ-MEM-03",
    "VMQ-MEM-04"
  ],
  "verdict": "APPROVED_FOR_DEPLOY",
  "deploy_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
  "deploy_branch": "release/vmq-rc-2.58.243",
  "remote_equals_local": true,
  "base_sha": "ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e",
  "base_version": "2.58.242",
  "version": "2.58.243",
  "content_tip": "95336488d83f192900192cf55ae60f5e2d1dcd02",
  "bump_tip": "fc1d25242d20dc09d443bfcad5aea8a108f2324e",
  "test_alignment_tip": "250eb06536f16196e86412a902e1461ffe8871f1",
  "merge_parents": [
    "ff226ca0ae187e8f41fa6cbb3de5317bdcce8f6e",
    "51f60a3c65a031bcc790309ca3db7e9aa51007db"
  ],
  "merge_tree": "b7c9621630e6a3af57f30d9fa80ae0d6f643d2c2",
  "merge_tree_equals_predicted": true,
  "delta_content_tip": {
    "files": 50,
    "insertions": 6097,
    "deletions": 90,
    "services": 6,
    "tests": 8,
    "evidence": 36
  },
  "delta_final_tip": {
    "files": 85,
    "insertions": 6406,
    "deletions": 126,
    "migrations": 0,
    "web": 0,
    "requirements": 0,
    "config": "config/settings.py — только строка APP_VERSION (bump)"
  },
  "checks": [
    {
      "id": "C1-lineage",
      "result": "PASS",
      "detail": "merge 95336488d имеет ровно двух предков ff226ca0a + 51f60a3c6; tree b7c962163 совпал с предвычисленным merge-tree; 0 конфликтов"
    },
    {
      "id": "C2-content-integrity",
      "result": "PASS",
      "detail": "в merge-дереве все 103 blob-а дельты 2.58.242 (3f42cfdd1..ff226ca0a) побайтно равны базе; все 50 blob-ов дельты RC (3f42cfdd1..51f60a3c6) побайтно равны RC-ветке; пересечение путей 0"
    },
    {
      "id": "C3-scope",
      "result": "PASS",
      "detail": "delta ff226ca0a..95336488d: 6 services (database, direct_chat_service, mca_episodes, mca_retrieval_context, summary_memory, text_morphology), 8 tests, 36 evidence; migrations/config/web/requirements/tools = 0; P5/embedding/chat-clock/tool_router = 0; DDL/feature-flags = 0"
    },
    {
      "id": "C4-bump-purity",
      "result": "PASS",
      "detail": "95336488d..fc1d25242: 32 файла, +35/-35; каждая +/- строка содержит только версию 2.58.242->2.58.243 (проверено программно: строк без версии 0); config/settings.py — ровно 1 строка"
    },
    {
      "id": "C5-manifest",
      "result": "PASS",
      "detail": "dry-run на 10f7c0f5e: deployed_sha=10f7c0f5e, version=2.58.243, previous_sha=ff226ca0a, previous_version=2.58.242, dirty_tracked=false, schema=1, release_branch=release/vmq-rc-2.58.243; seed .deploy удалён, worktree чист"
    },
    {
      "id": "C6-tests-rc",
      "result": "PASS",
      "detail": "31 passed in 13.33s (7 focused RC-файлов)"
    },
    {
      "id": "C7-tests-episodes",
      "result": "PASS",
      "detail": "261 passed in 44.04s (episodes+retrieval+period, 8 файлов)"
    },
    {
      "id": "C8-tests-graphrag",
      "result": "PASS",
      "detail": "316 passed in 45.99s (graphrag_memory+graphrag_database+summary_memory)"
    },
    {
      "id": "C9-tests-sliced-f8",
      "result": "PASS",
      "detail": "70 passed in 8.15s (slice_d + round1025_f8_registry)"
    },
    {
      "id": "C10-version-pins",
      "result": "PASS_WITH_PREEXISTING",
      "detail": "pytest tests -k app_version: 20 passed, 1 failed — только README (2.58.243 not in README); на базе ff226ca0a тот же тест падает (1 failed, AssertionError 2.58.242)"
    },
    {
      "id": "C11-compile-lint",
      "result": "PASS",
      "detail": "py_compile 6 модулей+settings+period_intent test rc=0; git diff --check (worktree и ff226ca0a..HEAD) rc=0"
    },
    {
      "id": "C12-secrets-debug",
      "result": "PASS",
      "detail": "в дельте services нет ключей/паролей/BEGIN-ключей/breakpoint/pdb/print(...) (grep 0)"
    },
    {
      "id": "C13-data-schema",
      "result": "PASS",
      "detail": "в дельте services нет CREATE/ALTER/DROP/ADD COLUMN/SCHEMA_VERSION/user_version/ClassVar[bool]; database.py — только read-path SQL (параметризованный) + facts_meta проекция"
    },
    {
      "id": "C14-readonly-contract",
      "result": "PASS",
      "detail": "get_persona_card новый ключ facts_meta аддитивен; потребители (direct_chat_service 16968-16969, web/api/chat_lore 859) используют facts/links; facts_meta читается только тестом RC6a; подпись с kw-only alias_names совместима"
    },
    {
      "id": "C15-fixture-change",
      "result": "PASS",
      "detail": "250eb0653 = только фикстура (+4/-1), порог PERIOD_MIN_SHARED_STEMS=2 и assertions не изменены; см. §4"
    },
    {
      "id": "C16-remote",
      "result": "PASS",
      "detail": "origin/release/vmq-rc-2.58.243 == 10f7c0f5e (локальный tip)"
    }
  ],
  "mutation_tests": [
    {
      "id": "M1-rc3-year-identity",
      "expected": "KILLED",
      "observed": "KILLED",
      "detail": "подмена dcs._rag_row_year=lambda _: 2024 возвращает 2026-строки в explicit-year выборку; независимая проверка отличает результат"
    },
    {
      "id": "M2-rc4-threshold",
      "expected": "KILLED",
      "observed": "KILLED",
      "detail": "PERIOD_MIN_SHARED_STEMS=3 при probe-времени убирает приём 2-стемовой строки (accepted 0 вместо 1)"
    }
  ],
  "fixture_change": {
    "commit": "250eb06536f16196e86412a902e1461ffe8871f1",
    "files": 1,
    "insertions": 4,
    "deletions": 1,
    "threshold_before": 2,
    "threshold_after": 2,
    "base_old_text": {
      "shared": 1,
      "accepted": 0
    },
    "tip_old_text": {
      "shared": 2,
      "accepted": 1
    },
    "base_new_text": {
      "shared": 1,
      "accepted": 0
    },
    "tip_new_text": {
      "shared": 1,
      "accepted": 0
    },
    "masks_regression": false
  },
  "findings": [
    {
      "id": "VMQ243-R1-N01",
      "class": "IN_SCOPE_DOC",
      "severity": "non-blocking",
      "summary": "assembly.md §2 приписывает direct_chat_service.py только RC1+RC7; фактически там RC2/RC3 (explicit-year base/rank/slots) и RC7, а RC1 живёт в mca_episodes.py; ChatClock/embedding действительно не затронуты",
      "action": "исправить формулировку в assembly.md (docs-only; код не меняется)"
    },
    {
      "id": "VMQ243-R1-N02",
      "class": "IN_SCOPE_DEPLOY_PROC",
      "severity": "non-blocking",
      "summary": "deploy-checklist §1 ждёт отсутствие config/ в git diff ff226ca0a..<target>, но target включает bump config/settings.py (1 строка APP_VERSION); буквальная проверка ложно провалится",
      "action": "ожидаемая дельта финального tip: 85 файлов = 50 RC (6 services+8 tests+36 evidence) + 32 bump + 1 test-alignment + 2 release-evidence; config/settings.py — только версия; обновить формулировку checklist"
    },
    {
      "id": "VMQ243-R1-N03",
      "class": "BACKLOG_ONLY",
      "severity": "low",
      "summary": "_ranked_message_rows: fallback-ветка для double без search_messages_fts_ranked_window вызывает search_messages_fts(..., order='rank') без TypeError-фолбэка; в проде недостижимо (метод есть), в тестах двойники принимают kwargs",
      "action": "backlog: обернуть fallback в try/except TypeError как в прежней ветке"
    },
    {
      "id": "VMQ243-R1-N04",
      "class": "BACKLOG_ONLY",
      "severity": "low",
      "summary": "RC7 добавляет bounded чтение episode/story-anchors на каждый direct-ход при отсутствии episode-кандидатов (top_k=16, cap 8, per_story 2); production p95 не измерен",
      "action": "после деплоя снять latency/логи direct; при росте — вернуть в backlog с числами"
    }
  ],
  "blockers": [],
  "gaps_stay_open": [
    "RC5b C-data: read-path/backfill существующих персональных world-фактов не реализован (меняются только новые строки)",
    "RC6a E1: сценарий E/Диана 2023-2025 не заявляется (alias E2 пройден)",
    "RC7 RFL-7: legacy 14 lore-историй без links/anchors не покрыты bridge"
  ],
  "deploy_conditions": [
    "Деплой ровно на 10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6; manifest --effect deploy на этом SHA (previous ff226ca0a/2.58.242, dirty=false)",
    "После рестарта: health 200/version 2.58.243/identity verified_deployed/schema 48/DDL 0/настройки и промпты не сброшены",
    "Episode windows: explicit-year запрос -> _build_old_episodes отдаёт target-year anchors в окне, <Old_Episode> содержит target, order=rank; пустой/legacy путь не падает",
    "Ranking: target explicit-year в top-8/16 (ожидаемо позиция 2), декабрьские не вытесняют; p50 rank-запроса в измеренном диапазоне (~124-130 ms локально)",
    "Year-scope: explicit-year fact block только target year, '2025:2 + 2026:10' не воспроизводится; current-state остаётся 2026; 'шизах' находит старые 2024-факты",
    "Reserve/fallback: /api/status.random reserve/fallback counters и фактические переходы IBM/ANU/LfDr не изменились дельтой, скрытого PRNG нет",
    "journalctl за окно: без новых ERROR/Traceback; disk/backup retention по штатному пути; 31 focused RC-тест на deployed SHA",
    "Rows VMQ-MEM-02/03/04 остаются REVIEW; VERIFIED по релизу не заявляется"
  ],
  "rollback_trigger": "Любой из: новые ERROR/Traceback в direct/retrieval путях; пустой <Old_Episode> при непустых target-анкорах; out-of-year строка в explicit-year блоке; регрессия reserve/fallback QRNG; identity/version не совпали -> code-only checkout ff226ca0a (2.58.242) + restart + manifest --effect rollback; DDL/данные/настройки не откатывать",
  "gate_note": "Это delta-вердикт по RC1-RC7, не отмена deploy-гейта: старый requirements-map release_decision.can_release_now=false (2026-11-23) относится к периоду до сборки; checkpoint plans/workflow_state.md фиксирует фазу релиза 2.58.243. Dependency-closure VMQ-M2/O-04 и итоговый deploy-гейт остаются за Orchestrator; строкам VERIFIED не добавляется.",
  "limitations": [
    "Нет production-деплоя/SSH/LLM и нет живой БД: runtime-утверждения проверены unit/integration-путями на локальном venv (Python 3.12.0, pytest 9.1.1) и собственными probe-скриптами, production p95 не измерен",
    "Визуальный контракт не меняется: 0 файлов web/; единственное видимое различие — строка версии в status/пинах; обязательный Playwright+Browser Use не применим к этому дельту (нет изменения UI-разметки/поведения)",
    "README-падение version-pin признано pre-existing: воспроизведено на ff226ca0a тем же тестом",
    "Требования строк VMQ-MEM-02/03/04 читались по requirements-map и remeasure-2026-11-25 (sha256 853eb58f... подтверждён на blob b47d6c9ac); строка-за-строкой acceptance перепроверена только выборочно (RC3/RC4 counterexample)"
  ]
}
```

## 2. Проверки (фактические результаты)

| # | Проверка | Результат |
|---|---|---|
| C1 | Линия merge | `95336488d` — ровно 2 предка `ff226ca0a` + `51f60a3c6`; tree `b7c962163` = предвычисленному `merge-tree`, конфликтов 0 |
| C2 | Содержимое merge | 103/103 blob-а дельты 2.58.242 побайтно равны базе; 50/50 blob-ов RC побайтно равны `51f60a3c6`; пересечение путей 0 |
| C3 | Границы scope | 50 файлов: 6 services, 8 tests, 36 evidence; `migrations/config/web/requirements/tools` = 0; P5/embedding/chat-clock/`tool_router` = 0; DDL/ClassVar-флагов = 0 |
| C4 | Bump | `95336488d..fc1d25242`: 32 файла, +35/−35; строк без версии — 0; `config/settings.py` — одна строка |
| C5 | Manifest dry-run | `10f7c0f5e` / 2.58.243 / prev `ff226ca0a` 2.58.242 / `dirty_tracked=false` / branch release; seed удалён, worktree чист |
| C6 | 7 focused RC | **31 passed** (13.33 s) |
| C7 | episodes+retrieval+period | **261 passed** (44.04 s) |
| C8 | graphrag+summary | **316 passed** (45.99 s) |
| C9 | slice_d+F8 | **70 passed** (8.15 s) |
| C10 | Version-pin guard | **20 passed, 1 failed** — README; на базе `ff226ca0a` тот же тест: **1 failed** (AssertionError 2.58.242) → pre-existing |
| C11 | py_compile / `git diff --check` | rc=0 / rc=0 (worktree и `ff226ca0a..HEAD`) |
| C12 | Secrets/debug в дельте | 0 совпадений (ключи/пароли/BEGIN/breakpoint/pdb/print) |
| C13 | DDL/схема/флаги | 0; `database.py` — только параметризованный read-path SQL + `facts_meta` |
| C14 | Совместимость read-API | `facts_meta` аддитивен; потребители `facts`/`links` не затронуты; `alias_names` kw-only |
| C15 | Правка фикстуры | только текст фикстуры; порог/assertions не изменены (см. §4) |
| C16 | Remote | `origin/release/vmq-rc-2.58.243` = `10f7c0f5e` |

## 3. Независимые контрпримеры (свои, не тесты кандидата)

Прогон на двух деревьях: tip `10f7c0f5e` и base `ff226ca0a` (sparse worktree, тот же venv).

**RC3 (explicit year):**
- база: 3 строки 2026 + 1 строка 2024 («конференция 2024 в Праге») + 1 строка без даты; запрос «что было на конференции в 2024 году?» →
  доставлено **7 строк, все 2024**; `base_out_of_year_candidates=3`, `base_out_of_year_dropped=3`, `base_year_fallback=0`, `breadth_cap=9`;
  интент `explicit_year`.
- fallback-сценарий: в base нет target-строк, в period-пуле 4×2024 → доставлены **только 2024** (`base_year_fallback=1`, `dropped=2`).
- честный S7: target нет нигде → сохранён прежний base (`2026:2`), год не выдуман.
- **мутация M1 (KILLED):** `dcs._rag_row_year := lambda _: 2024` → в выборку возвращаются 2026-строки; проверка это ловит.

**RC4 (short-stem):**
- tip: строка 2024 «шизы на конфе обсуждали» на запрос «…об основных шизах конфы» → `shared=2`, **accepted=1**;
  строка «обсуждали на конфе» (1 стем) → rejected, `dropped_subject=1`.
- base: та же 2024-строка → `shared=1`, **accepted=0** (до RC4 не проходила порог).
- **мутация M2 (KILLED):** `PERIOD_MIN_SHARED_STEMS=3` → приём 2-стемовой строки исчезает (accepted 0).

Обе измеренные claim-ы (RC3 «out-of-year dropped, только target year»; RC4 «старый 2024-факт принимается по 2 стемам») воспроизведены независимо.

## 4. Правка фикстуры `250eb0653` — не ослабление

`tests/test_vmq_mem_period_intent.py::TestHistoricalSoftFallback::test_single_weak_row_does_not_assemble_block`:
изменён только текст строки `«шизы на конфе обсуждали»` → `«обсуждали на конфе»` (+4/−1: комментарий и строка). Порог и assertions
(`accepted == []`, `soft_fallback == 0`, `dropped_subject == 1`) не менялись.

| Дерево | Прежний текст | Новый текст |
|---|---|---|
| base `ff226ca0a` | shared=**1**, accepted=**0** (тест проходил) | shared=**1**, accepted=**0** |
| tip `10f7c0f5e` | shared=**2**, accepted=**1** (старый тест законно падал) | shared=**1**, accepted=**0** |

Причина: RC4 `short_stem_word` сводит `шизы` и `шизах` к `шиз`, поэтому прежняя фикстура перестала быть «слабой» (2 общих стема при пороге 2).
Это подтверждает правку как выравнивание ожиданий, **не** маскировку регрессии: регрессия выглядела бы как рост принятых *слабых* строк
при неизменном пороге, а здесь новый текст по-прежнему отвергается на обоих деревьях.

## 5. Замечания (не блокируют)

- **VMQ243-R1-N01** (doc, non-blocking): `assembly.md` §2 приписывает `direct_chat_service.py` только RC1+RC7. Фактически в файле
  RC2/RC3 (explicit-year base/rank/slots) и RC7; RC1 — в `mca_episodes.py`. Существо (только RC-работа) верно; текст поправить.
- **VMQ243-R1-N02** (deploy-proc, non-blocking): checklist §1 ждёт «`config/` отсутствует» в `git diff ff226ca0a..<target>`, но target
  обязательно содержит `config/settings.py` (строка `APP_VERSION`). Фактическая дельта финального tip — **85 файлов**:
  50 RC (6 services + 8 tests + 36 evidence) + 32 bump + 1 test-alignment + 2 release-evidence; `config/settings.py`
  входит в bump только строкой версии. Буквальная проверка «config отсутствует» ложно провалится; ожидание обновить.
- **VMQ243-R1-N03** (backlog, low): fallback `_ranked_message_rows` для double без `search_messages_fts_ranked_window` вызывает
  `search_messages_fts(..., order="rank")` без TypeError-фолбэка (в проде метод есть).
- **VMQ243-R1-N04** (backlog, low): RC7 добавляет bounded чтение story-anchors на каждый direct-ход без episode-кандидатов
  (`top_k=16`, `cap=8`, `per_story=2`); production p95 не измерен — снять после деплоя.

## 6. Условия деплоя

Деплой ровно `10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6`, manifest `--effect deploy` на этом SHA (previous `ff226ca0a`/2.58.242, dirty=false).
После рестарта проверить:

1. `/healthz` 200, `version=2.58.243`, identity `verified_deployed`, schema 48/DDL 0, настройки/промпты не сброшены.
2. **Episode windows:** explicit-year запрос → `_build_old_episodes` отдаёт target-year anchors в окне, `<Old_Episode>` содержит target,
   `order=rank`; пустой/legacy путь не падает.
3. **Ranking:** target explicit-year в top-8/16 (ожидаемо позиция 2), декабрьские не вытесняют; p50 rank-запроса ~124–130 ms (локально).
4. **Year-scoped:** explicit-year факт-блок — только target year, «2025:2 + 2026:10» не воспроизводится; current-state остаётся 2026;
   «шизах» находит старые 2024-факты.
5. **Reserve/fallback не тронуты:** `/api/status.random` counters и переходы IBM→ANU/LfDr не изменились; скрытого PRNG нет.
6. `journalctl` без новых ERROR/Traceback; disk retention; 31 focused RC-тест на deployed SHA.

**Rollback trigger:** новые ошибки direct/retrieval; пустой `<Old_Episode>` при непустых target-анкорах; out-of-year строка в explicit-year
блоке; регрессия reserve/fallback; несовпадение identity/version → code-only checkout `ff226ca0a` + restart + manifest `--effect rollback`
(DDL/данные/настройки не откатывать).

**Границы остаются открытыми:** RC5b C-data, RC6a E1, RC7 RFL-7 legacy 14 lore. Строки `VMQ-MEM-02/03/04` остаются REVIEW; VERIFIED не заявляется.

## 7. Ограничения доказательств

- Нет production-деплоя, SSH, LLM и живой БД: runtime-утверждения проверены локальным venv (Python 3.12.0, pytest 9.1.1) на unit/integration
  швах и собственных probe-скриптах; production p95 и живая семантика KNN не измерялись.
- Визуальный контракт не меняется: 0 файлов `web/`; единственное видимое различие — строка версии в status/пинах, поэтому обязательный
  Playwright+Browser Use к этому дельту не применим (UI-разметка и поведение не изменены).
- README-падение version-pin воспроизведено на базе `ff226ca0a` тем же тестом — pre-existing, релизом не вызвано.
- Acceptance строк перепроверен выборочно (RC3/RC4 counterexamples + чтение assertions RC1/RC4/RC6a/RC7); полный per-row аудит не заявляется.
- Старый `requirements-map.release_decision.can_release_now=false` (2026-11-23) относится к периоду до сборки; текущая фаза релиза зафиксирована
  в `plans/workflow_state.md`. Итоговый deploy-гейт/зависимости VMQ-M2/O-04 — за Orchestrator; этот вердикт их не отменяет.
