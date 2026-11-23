# M5B (mod-acl-ux-01) — независимый re-review r2 по M5B-R1-F01

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: точечное read-only ре-ревью correction set; единственная запись — этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED. Временные RED/mutation worktrees и probe закрыты.

~~~json
{
  "review": "M5B MAC-EXP-08 re-review r2 — F01 correction",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_tip": "a8a3d75a2c4e11c5993ad988436ed25d70a22414",
  "reviewed_code": "697a28f9ec17181377a2e219a10af34e083d1fb3",
  "base": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "parent_reviewed": "4b79360c7a324a0a385d1d3356a71edbd634d17d",
  "branch": "feat/m5b-exp-08",
  "trees": {
    "tip": "ffb559b25f8726b457e89a2c690df4a9d9c4b605",
    "code": "5693c2155f9e8276700987c918b5ade30600d16e",
    "base": "52fa9f0b755a0391d107a3d7737a4c26e92b6a9c",
    "parent_reviewed": "38a09f84f4aece73bd78bba5fc8aeb5033707dc3"
  },
  "scope": {
    "files": 6,
    "code_files": 1,
    "test_files": 1,
    "evidence_files": 4,
    "additions": 861,
    "deletions": 0,
    "service_additions": 29,
    "service_additions_r1": 17,
    "ddl": 0,
    "acl_ui": 0,
    "embedding": 0,
    "serialized": 0
  },
  "tests": {
    "m5b": "11 passed",
    "m2_m5a_m5b": "66 passed",
    "related": "309 passed, 1 deselected (reviewer 19-file selection; Builder claims 310 on a different set; no failures)",
    "red_4b79360c7": "3 failed, 1 passed, 7 deselected",
    "mutation_p3": "2 failed, 9 deselected (killed)",
    "mutation_defense": "1 failed, 10 deselected (killed)",
    "static": "code/test diff-check 0; py_compile 0; full diff-check 2 (CRLF evidence mac-exp-08.md, N05)"
  },
  "findings": {
    "M5B-R1-F01": "CLOSED",
    "M5B-R1-N01": "CLOSED",
    "M5B-R1-N02": "CLOSED",
    "M5B-R1-N03": "CLOSED",
    "M5B-R1-N04": "CLOSED",
    "M5B-R1-N05": "OPEN_NONBLOCKING"
  },
  "rows": {
    "MAC-EXP-08": "REVIEW/RFL (live preprod not measured; not VERIFIED)",
    "MAC-M5-01": "PENDING",
    "whole_m5": "NOT DONE"
  },
  "blocking": [],
  "nonblocking": ["M5B-R1-N05"],
  "release": {
    "approved_for_release_preparation": true,
    "proposed": "code-only 2.58.238 combined with approved M5A 3REVIEW (disjoint files)",
    "deployed": false
  },
  "next_action": "Orchestrator may bind MAC-EXP-08 as REVIEW/RFL on 697a28f9e/a8a3d75a2; keep MAC-M5-01 PENDING. DevOps may assemble code-only 2.58.238 with approved M5A 3REVIEW; do not duplicate M5A review. No deploy/SSH/LLM in this review."
}
~~~

## 1. Scope и lineage

| Проверка | Команда | Результат |
|---|---|---|
| Tip | git show -s --format='%H %P %T' a8a3d75a2 | tip a8a3d75a2, parent 697a28f9e, tree ffb559b25 |
| Code | git show -s --format='%H %P %T' 697a28f9e | code 697a28f9e, parent d455d9025, tree 5693c2155 |
| Parent review | git show -s --format='%H %P %T' 4b79360c7 | reviewed r1 code 4b79360c7, tree 38a09f84f |
| База | git show -s --format='%H %P %T' f40402660 | 2.58.237, tree 52fa9f0b7 |
| Дельта base..tip | git diff --name-status f40402660 a8a3d75a2 | 6 файлов: service, test, 4 evidence; 0 deletions |
| Дельта r1..code | git diff --name-status 4b79360c7 697a28f9e | только service, M5B test, M5B evidence |
| Строки | git diff --numstat | service +29 (12 initial + 17 R1), test +382, evidence +450; 0 deletions |
| Запрещённые зоны | name-only grep | нет experience_diagnostics, ACL/UI/embedding/DDL, requirements-map, progress_scope, workflow_state |
| Код/тест diff | git diff --check ... -- service test | exit 0 |
| Полный diff | git diff --check f40402660 a8a3d75a2 | exit 2: CRLF/trailing whitespace в evidence/m5b/mac-exp-08.md (N05) |
| Static | py_compile service + test | exit 0 |

M5A 3REVIEW (services/experience_diagnostics.py), ACL/UI/embedding/DDL, progress_scope.json, workflow_state.md не затрагивались. Изменение кода — только services/mca_experience_jobs.py: P3-gate (+2) и defense-in-depth в _validate_and_activate (+15); P1/P2/P4/resume-гейты и E-TRUNC/E-LAG/M5A-код не менялись.

## 2. Закрытие M5B-R1-F01

### P3 preference gate

В кандидате 697a28f9e, _propose_batch P3, строки 4663–4667:

~~~text
chat_id = row.get("chat_id")
if chat_id is None:
    continue
if not await learning_enabled_for_chat(int(chat_id)):
    continue                       # M5B: disabled scope не учится
applicability = pref_applicability(user_id, pref_token)
~~~

Gate стоит до _lesson_exists, _reconfirm_existing, _propose_preference и до seen_pref/_link_message_provenance; OFF-чат не создаёт и не подтверждает preference-кандидата. ON-чат не затронут.

### Defense-in-depth

_validate_and_activate, строки 4998–5012: перед validate/activate читается pref_chat_id кандидата или scope_chat_id урока из mca_lessons; если scope выключен — continue до validate/activate. Durable candidate сохраняется, ON-scope не пропускается (ON preference-тесты дают active).

### Независимое подтверждение

- **RED на 4b79360c7** (до fix, новый test file): 3 failed, 1 passed, 7 deselected.
  - FAILED test_global_on_chat_off_preference_not_created
  - FAILED test_global_off_chat_on_preference_only_for_enabled_chat
  - FAILED test_validate_and_activate_defense_in_depth_off_chat
  - PASSED test_resume_off_candidate_not_activated (resume-gate уже был)
- **P3 mutation** (удалить gate): 2 failed, 9 deselected — оба preference-теста падают; OFF-чат получает social_preference candidate.
- **Defense mutation** (удалить блок в _validate_and_activate): 1 failed, 10 deselected — defense-тест падает (activated == 1 вместо 0); preference-тесты при этом проходят, то есть мутация различает именно защитный слой.
- **GREEN:** 11 M5B-тестов; ON-чат active в обоих сценариях, OFF-чат не имеет candidate/validated/active social_preference; resume OFF-кандидата остаётся candidate; defense OFF-кандидата остаётся candidate.

**F01 закрыт.** Дефект P3 устранён в точке создания/подтверждения preference и продублирован защитой на validate/activate; durable-строки не удаляются.

## 3. Тесты и команды

| Проверка | Команда | Результат |
|---|---|---|
| M5B | pytest tests/test_mod_acl_ux_m5b_shared_review.py -q | 11 passed (4.83s) |
| M2+M5A+M5B | pytest test_mod_acl_ux_m5b_shared_review.py test_mod_acl_ux_m2_resolver.py test_mod_acl_ux_m2_consumers.py test_mod_acl_ux_m2_capability_state.py test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q | 66 passed (9.28s) |
| Related 19 files | pytest 19 experience/mca files -q -k "not deep_sleep_not_mixed_with_lessons" | 309 passed, 1 deselected (45.28s); Builder's 310 — другой набор, падений нет |
| RED 4b | новый test file против 4b79360c7 (detached worktree) | 3 failed, 1 passed, 7 deselected |
| Mutation P3 | удалить P3-gate в temp worktree 697 | 2 failed, 9 deselected |
| Mutation defense | удалить defense-in-depth в temp worktree 697 | 1 failed, 10 deselected |
| Static | py_compile; git diff --check code/test | exit 0; exit 0 |

RED/mutation выполнялись в отдельных временных worktree; продуктовые файлы восстановлены, worktree удалены, probe/run закрыты. Кандидатный worktree не изменялся.

## 4. Статус findings

- **M5B-R1-F01 — CLOSED.** P3 gate + defense-in-depth; RED/mutations; OFF-чат не создаёт/не активирует preference; durable candidate preserved; ON не затронут.
- **M5B-R1-N01 — CLOSED.** Evidence обновлён: P3/defense tests, 11 тестов, contract/red-green/tests.json; P3 больше не заявляется без gate.
- **M5B-R1-N02 — CLOSED.** RED count уточнён: initial RED был на 6 тестах (1 failed, 5 passed); текущий файл — 11 тестов; отдельный RED на 4b даёт 3 failed, 1 passed.
- **M5B-R1-N03 — CLOSED.** Добавлен test_resume_off_candidate_not_activated; OFF candidate остаётся candidate.
- **M5B-R1-N04 — CLOSED.** mac-exp-08.md delta использует type: live для live-артефакта, candidate SHA обновлён в tip a8a3d75a2; binding остаётся REVIEW/RFL, не VERIFIED.
- **M5B-R1-N05 (new, nonblocking, evidence hygiene):** evidence/m5b/mac-exp-08.md хранится с CRLF; git diff --check f40402660..a8a3d75a2 возвращает exit 2 (trailing whitespace на этом evidence-файле). Код, тесты и остальные evidence — LF/clean. Продуктового влияния нет; нормализовать файл перед/при сборке релиза или принять как evidence-only гигиену. Не блокирует release preparation.

## 5. Rows, release и RFL

- **MAC-EXP-08:** после этого review рекомендуется **REVIEW/RFL**, candidate 697a28f9e (tip a8a3d75a2), не VERIFIED. live_required=true, live_when=preprod: реальная пара GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF на production не измерялась.
- **MAC-M5-01:** остаётся **PENDING** (M5C/native question). M5B не закрывает M5; whole-M5 DONE не заявляется.
- **Release:** M5B approved for release preparation. Code-only **2.58.238** может объединить M5B 697a28f9e с уже одобренным M5A 3REVIEW (кандидат 19a4fabbc / код 0907dbae6): файлы disjoint (services/mca_experience_jobs.py + M5B test/evidence vs services/experience_diagnostics.py + M5A test/evidence). M5A review не дублировать; deploy/SSH/LLM не выполнялись.
- **RFL:** live/preprod-пара; consumer-гейт для уже существующих OFF-уроков — MAC-M2-01 PENDING вне write scope; MAC-M5-01 PENDING; N05 evidence CRLF.

## 6. Honest boundaries

- Это re-review correction set, не deploy и не VERIFIED; production/live observation не выполнялась.
- MAC-EXP-08 остаётся REVIEW/RFL до live/preprod; MAC-M5-01 PENDING.
- Проверены P3/defense seam и неизменность P1/P2/P4/resume; полный аудит эпика не повторялся.
- Код/тесты/карта не менялись; единственная запись — этот артефакт. Временные worktrees/probes закрыты.

## 7. Команды

~~~powershell
# candidate worktree (tip a8a3d75a2, code 697a28f9e)
cd C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\m5b-exp-08-2f454eff5c2a-4e001d56
python -m pytest tests/test_mod_acl_ux_m5b_shared_review.py -q
python -m pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_mod_acl_ux_m2_resolver.py tests/test_mod_acl_ux_m2_consumers.py tests/test_mod_acl_ux_m2_capability_state.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q
python -m pytest <19 related experience/mca files> -q -k "not deep_sleep_not_mixed_with_lessons"
python -m py_compile services/mca_experience_jobs.py tests/test_mod_acl_ux_m5b_shared_review.py

# RED (detached 4b79360c7) and mutations (detached 697a28f9e)
# - RED: 3 failed, 1 passed, 7 deselected
# - P3 mutation: 2 failed, 9 deselected
# - defense mutation: 1 failed, 10 deselected
~~~

- Reviewed tip a8a3d75a2c4e11c5993ad988436ed25d70a22414 (tree ffb559b25), code 697a28f9ec17181377a2e219a10af34e083d1fb3 (tree 5693c2155), base f4040266013bb19374c24c39ed001ba1ccb815f4 (2.58.237, tree 52fa9f0b7), parent reviewed 4b79360c7a324a0a385d1d3356a71edbd634d17d (tree 38a09f84f).
