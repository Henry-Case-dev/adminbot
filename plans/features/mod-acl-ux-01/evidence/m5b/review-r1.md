# M5B (mod-acl-ux-01) — независимый review r1 кандидата 4b79360c7

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись — этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED. Временные RED/mutation worktrees и probe закрыты.

~~~json
{
  "review": "M5B MAC-EXP-08 shared review при GLOBAL OFF + CHAT ON",
  "verdict": "NEEDS_FIXES",
  "reviewed_tip": "d455d90257d84d61e94c774ea5bb68b92c138c54",
  "reviewed_code": "4b79360c7a324a0a385d1d3356a71edbd634d17d",
  "base": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "branch": "feat/m5b-exp-08",
  "trees": {
    "tip": "01b9eadf027d6b7c2d6d79c4c97e3a2c1b25a8f9",
    "code": "38a09f84f4aece73bd78bba5fc8aeb5033707dc3",
    "base": "52fa9f0b755a0391d107a3d7737a4c26e92b6a9c"
  },
  "scope": {
    "files": 6,
    "code_files": 1,
    "test_files": 1,
    "evidence_files": 4,
    "additions": 627,
    "deletions": 0,
    "service_additions": 12,
    "ddl": 0,
    "acl_ui": 0,
    "embedding": 0,
    "serialized": 0
  },
  "tests": {
    "m5b": "7 passed",
    "m2_m5a_m5b": "62 passed",
    "related": "305 passed, 1 deselected (reviewer 18-file selection; Builder claims 299 on a different set)",
    "red_base": "1 failed, 6 passed (test_global_on_chat_off_no_lessons_from_existing_episodes; {-200:1,-100:1})",
    "mutation": "P2 gate removed -> 1 failed, 6 passed (killed); restored",
    "static": "py_compile exit 0; git diff --check exit 0"
  },
  "rows": {
    "MAC-EXP-08": "do not bind this candidate; after F01 fix and re-review -> REVIEW/RFL (live preprod not measured)",
    "MAC-M5-01": "PENDING",
    "whole_m5": "NOT DONE"
  },
  "blocking": ["M5B-R1-F01"],
  "nonblocking": ["M5B-R1-N01", "M5B-R1-N02", "M5B-R1-N03", "M5B-R1-N04"],
  "release": {
    "this_candidate": "no release; NEEDS_FIXES",
    "after_fix": "code-only 2.58.238 may combine M5B with approved M5A 3REVIEW (disjoint files: services/mca_experience_jobs.py vs services/experience_diagnostics.py); no deploy/SSH/LLM in review"
  },
  "next_action": "Builder fixes M5B-R1-F01 (P3 preference gate + discriminating tests/evidence); Reviewer re-reviews the exact correction set. Do not bind MAC-EXP-08 VERIFIED; live preprod remains RFL."
}
~~~

## 1. Точное дерево и scope

| Проверка | Команда | Результат |
|---|---|---|
| Кандидат (binding) | git show -s --format='%H %P %T' d455d9025 | tip d455d9025, parent 4b79360c7, tree 01b9eadf0 |
| Код | git show -s --format='%H %P %T' 4b79360c7 | code 4b79360c7, parent/base f40402660, tree 38a09f84f |
| База | git show -s --format='%H %P %T' f40402660 | 2.58.237, tree 52fa9f0b7, parent c7db72be0 |
| Дельта | git diff --name-status f40402660..d455d9025 | 6 файлов: 1 service, 1 test, 4 evidence; все additions |
| Строки | git diff --numstat | service +12, test +275, evidence +199, binding +141; 0 deletions |
| DDL/ACL/UI/embedding | git diff grep + name-only | нет; только services/mca_experience_jobs.py |
| Serialized/map | git diff --name-only | progress_scope.json, workflow_state.md, requirements-map.json, DB отсутствуют |
| M5A 3REVIEW | git diff --name-only | services/experience_diagnostics.py отсутствует; M5A-файлы не тронуты |
| Гигиена | git diff --check f40402660..4b79360c7; py_compile | exit 0; exit 0 |

E-TRUNC/E-LAG/M5A-инварианты не переписаны: service-diff — только 12 строк в _propose_batch/_resume_incomplete; heartbeat/fencing, per-attempt counters, bounded retry, fresh lane, tail merge и semantic stage не изменены. Кандидатный worktree чистый (git status --porcelain пуст); binding d455d9025 добавляет только evidence/m5b/mac-exp-08.md.

## 2. Per-chat gate: что действительно проверено

learning_enabled_for_chat (строка 898) — существующий M2.1 resolver через chat_params.resolve_param_capability; review_enabled() (926) зависит только от env K1/K3. tick (1478) выполняет semantic -> capture -> _resume_incomplete (2128) -> _propose_batch (2143) -> _validate_and_activate (2149); при отсутствии eligible чатов проход завершается completed без LLM (тест 4).

| Путь | Код кандидата | Результат проверки |
|---|---|---|
| P1 technical | gate 4552-4554 | OFF-чат не создаёт урок; ON-чат создаёт tool_usage (probe) |
| P2 explicit | gate 4600-4602 | RED->GREEN тест 5; mutation kill (ниже) |
| P3 preference | **нет gate**; цикл 4641-4712 | **OFF-чат получает active social_preference** — F01 |
| P4 semantic/local | gate 4747-4749 | OFF-чат не создаёт урок; ON-чат создаёт (probe) |
| resume candidate/validated | gate 4388-4393 | OFF-чат не активируется (probe: active не появился); durable-строка не удаляется |
| ON-чат / GLOBAL OFF+CHAT ON | — | capture/detector/semantic/LLM только ON; тесты 1, 2, 6, 7; cursor OFF-чата drained; stored override не переписан |
| inert pass | — | тест 4: completed, LLM 0, feedback 0 |
| retrieval | — | тест 6: active ON-урок возвращается select_for_context; у OFF-чата уроков нет |

_propose_batch P3 создаёт/revise кандидата через _propose_preference (4786), а _validate_and_activate (4986) не содержит per-chat gate и активирует кандидата в том же тике. Поэтому отсутствие gate в P3 — не только «лишний candidate»: урок становится active.

## 3. Blocking finding

### M5B-R1-F01 — P3 preference не гейтится по чату

- **Severity:** blocking / high.
- **Classification:** IN_SCOPE (contract breach; не pre-existing polish).
- **Contract refs:** plans/owner_inputs/2026-11-09-mod-acl-ux-01.md §2.3 (чатовый OFF запрещает потребление/инициацию для этого чата), §2.5 (у выключенного чата не возникает новых затратных задач), таблица «Опыт и уроки — не запускать новое обучение из данного чата», §7.6; plans/features/mod-acl-ux-01/requirements-map.json MAC-EXP-08 acceptance («shared worker обрабатывает enabled scope»); slice-graph.json M5B acceptance; evidence/m5b/contract.md §1/§3 (P3 preference явно назван в gap/fix).
- **Candidate:** 4b79360c7.
- **Expected:** при GLOBAL ON + CHAT OFF и при GLOBAL OFF + CHAT INHERIT (OFF) preference-feedback выключенного чата не создаёт и не активирует урок; _reconfirm_existing/revise для этого чата также не выполняются.
- **Actual:** P3-цикл не проверяет learning_enabled_for_chat; _propose_preference создаёт social_preference, _validate_and_activate активирует его. В probe OFF-чат получил active-урок.
- **Reproducer (reviewer probe, реальная SQLite-схема, fake LLM):**

~~~python
# GLOBAL ON; chat -100 explicit OFF; chat -200 INHERIT ON
# для каждого чата: record_feedback(owner_correction,
#   signal={"preference": "style.short", "user_id": 42, "author_user_id": 42, "msg": ...})
# затем: tick_experience_review(db, llm=FakeLLM())
# observed: tick=completed, llm=0
# lessons: -100 -> active social_preference "user:42 pref:style.short"
#          -200 -> active social_preference + failure_pattern
~~~

~~~text
== P3_global_on_chat_off == tick=completed llm=0
lessons: [{"scope_chat_id": -200, "status": "active", "type": "failure_pattern", ...},
          {"scope_chat_id": -200, "status": "active", "type": "social_preference", ...},
          {"scope_chat_id": -100, "status": "active", "type": "social_preference", ...}]
expect: no -100 lesson; -200 lesson
~~~

Тот же дефект воспроизводится в основном acceptance-сценарии GLOBAL OFF + CHAT ON: -100 explicit ON получает уроки, -200 INHERIT->OFF получает active social_preference (probe; resolver -200 = False).

- **Evidence:** services/mca_experience_jobs.py 4641-4712 (P3 без gate), 4786-4817 (_propose_preference), 4986-5035 (_validate_and_activate без gate); contract.md §3 называет P3 среди трёх циклов, но diff добавляет gate в P4 (4747), а не в P3. 7 новых тестов не содержат preference-сценария; tests.json/red-green.md заявляют proposal/resume coverage, но проверяют только explicit-эпизоды (P2).
- **Disposition:** исправить в services/mca_experience_jobs.py: gate в P3 до _lesson_exists/_reconfirm_existing/_propose_preference; желателен defense-in-depth gate в _validate_and_activate (кандидаты из любых источников). Добавить discriminating tests: (a) GLOBAL ON + CHAT OFF + существующий preference-feedback -> 0 уроков/0 active у OFF, ON-чат работает; (b) GLOBAL OFF + CHAT ON + preference-feedback OFF-чата -> 0 уроков; (c) resume validated candidate OFF-чата не активируется. Обновить evidence/tests.json. Re-review — только correction set и затронутые инварианты.

## 4. Nonblocking findings

- **M5B-R1-N01 (medium, evidence/coverage):** contract.md §3 и tests.json заявляют P3 preference и resume покрытыми; фактически gate добавлен в P4, тестов на P3 preference и resume нет. Закрыть вместе с F01; отдельным release-блокером не является.
- **M5B-R1-N02 (low, evidence accuracy):** RED на базе в red-green.md/tests.json указан «1 failed, 5 passed»; независимый прогон дал «1 failed, 6 passed» (7 тестов). Продуктового влияния нет; поправить счётчик.
- **M5B-R1-N03 (low, coverage):** gate _resume_incomplete присутствует и по коду стоит до validate/activate; в probe OFF validated candidate не стал active. Отдельного теста нет — добавить в corrective set.
- **M5B-R1-N04 (handoff, PM/Orchestrator):** предложенная Builder delta карты использует "type": "test" для MAC-EXP-08, у которой live_required=true и expected_evidence.type="live". mac-exp-08.md честно описывает RFL, но binding должен остаться REVIEW/RFL, не VERIFIED/live; тип evidence в delta следует привести к фактическому.

## 5. Тесты, RED, мутации

| Проверка | Команда | Результат |
|---|---|---|
| M5B | pytest tests/test_mod_acl_ux_m5b_shared_review.py -q | **7 passed** (4.09s) |
| M2+M5A+M5B | pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_mod_acl_ux_m2_resolver.py tests/test_mod_acl_ux_m2_consumers.py tests/test_mod_acl_ux_m2_capability_state.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q | **62 passed** (8.42s) |
| Related 18 files | pytest <18 experience/mca files> -q -k "not deep_sleep_not_mixed_with_lessons" | **305 passed, 1 deselected** (43.86s); Builder's 299 — другой набор, падений нет |
| RED на базе | новый test file против f40402660 (detached worktree) | **1 failed, 6 passed**: test_global_on_chat_off_no_lessons_from_existing_episodes, {-200:1,-100:1} |
| Mutation | удалить P2-gate в temp worktree кандидата | **KILLED**: 1 failed, 6 passed; файл восстановлен, worktree удалён |
| Static | py_compile; git diff --check | exit 0; exit 0 |

RED/mutation выполнялись в отдельных временных worktree; после проверки продуктовые файлы восстановлены, worktree удалены, probe/run закрыты. Кандидатный worktree не изменялся.

## 6. Retrieval и RFL

- **Retrieval positive:** тест 6 подтверждает, что active ON-урок возвращается select_for_context при GLOBAL OFF + CHAT ON. Это проверяет контур чтения для enabled scope.
- **Retrieval OFF-чата:** тест 6 утверждает sel_off.lessons == (), но у OFF-чата в этом сценарии урок не создаётся, поэтому проверка тривиальна. Гейт для уже существующих уроков OFF-чата — consumer-adapter MAC-M2-01 (PENDING) вне write scope M5B; это не заявляется как доказанное.
- **Live/preprod:** MAC-EXP-08 имеет live_required=true, live_when=preprod; реальная пара GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF на production не измерялась. После исправления F01 строка остаётся **REVIEW/RFL**, не VERIFIED.
- **M5:** MAC-M5-01 остаётся **PENDING** (M5C/native question); M5B не закрывает M5, whole-M5 DONE не заявляется.

## 7. Release implication

- **Этот кандидат не выпускается:** NEEDS_FIXES; binding MAC-EXP-08 в REVIEW на 4b79360c7 не рекомендуется.
- **После F01 fix + re-review:** code-only 2.58.238 может объединить M5B с уже одобренным M5A 3REVIEW (кандидат 19a4fabbc / код 0907dbae6): файлы disjoint (services/mca_experience_jobs.py + M5B test/evidence vs services/experience_diagnostics.py + M5A test/evidence). M5A review не дублировать и не ждать; сборку/деплой выполняет DevOps/Orchestrator, не Reviewer.
- В этом review нет deploy/SSH/LLM/prod и нет заявления о production-проверке.

## 8. Honest boundaries

- M5B — review-инкремент, не deploy и не VERIFIED; production/live observation не выполнялась.
- MAC-EXP-08 остаётся неподтверждённой до live/preprod и до исправления F01; MAC-M5-01 PENDING.
- P3-дефект доказан на реальной SQLite-схеме с fake LLM; это не production-инцидент и не security/data-loss, но прямое нарушение per-chat ACL-контракта, поэтому блокирует текущий кандидат.
- Код/тесты/карта не менялись; единственная запись — этот артефакт. Временные worktrees/probes закрыты.

## 9. Команды

~~~powershell
# candidate worktree
cd C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\m5b-exp-08-2f454eff5c2a-4e001d56
python -m pytest tests/test_mod_acl_ux_m5b_shared_review.py -q
python -m pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_mod_acl_ux_m2_resolver.py tests/test_mod_acl_ux_m2_consumers.py tests/test_mod_acl_ux_m2_capability_state.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q
python -m pytest <18 related experience/mca files> -q -k "not deep_sleep_not_mixed_with_lessons"
python -m py_compile services/mca_experience_jobs.py tests/test_mod_acl_ux_m5b_shared_review.py
git diff --check f40402660 4b79360c7

# RED (detached f40402660 worktree) and mutation (detached 4b79360c7 worktree)
# - RED: 1 failed, 6 passed
# - mutation P2 gate removed: 1 failed, 6 passed (killed); restored
~~~

- Reviewed tip d455d90257d84d61e94c774ea5bb68b92c138c54 (tree 01b9eadf0), code 4b79360c7a324a0a385d1d3356a71edbd634d17d (tree 38a09f84f), base f4040266013bb19374c24c39ed001ba1ccb815f4 (2.58.237, tree 52fa9f0b7).
- Candidate service sha256 105438390bcf952e6444924d1f1ad80af116f60847dec1b4103185bd04f676e3; test file sha256 f929d31458588ea285de6e21941051c7cb7e32a7d0474310bc7e0bc087a14085.
