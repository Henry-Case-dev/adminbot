# EXP-E-TRUNC / EXP-E-LAG: независимое ревью R1 (кандидат `ece1e1ca9`)

```json
{
  "verdict": "NEEDS_FIXES",
  "review_id": "EXP-E-R1",
  "reviewed_tip": "ece1e1ca9f6de046b2c0c4f5211e17663be88947",
  "code_commit": "819361a71d8c5ce122dc4919107d464e085e2f92",
  "base": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
  "base_version": "2.58.234",
  "branch": "fix/exp-e-trunc-lag",
  "remote_matches_local": true,
  "merge_base_equals_base": true,
  "diff_files": 8,
  "owner_input_path": "plans/owner_inputs/2026-11-22-p0-embed-503-failover.md",
  "owner_input_sha256": "d23bf6f96c69e8ddd1537a07f8f203fbf434b0022f693e5368a64c8731828f09",
  "owner_input_section": "B",
  "amendment_map": "plans/features/smart-execution-reliability-01/requirements-map-exp-amendment.json",
  "requirements": {
    "EXP-E-TRUNC-01": "NOT_CLOSED",
    "EXP-E-LAG-01": "PARTIAL_NOT_CLOSED",
    "EXP-E-DOD-B-01": "NOT_CLOSED",
    "EXP-E-AMEND-STAMP-01": "PASS"
  },
  "blockers": ["EXP-E-R1-B01"],
  "non_blocking": ["EXP-E-R1-N01", "EXP-E-R1-N02", "EXP-E-R1-N03", "EXP-E-R1-N04", "EXP-E-R1-N05", "EXP-E-R1-N06", "EXP-E-R1-N07"],
  "tests": {
    "new_9": "9 passed",
    "related_18_files": "318 passed, 1 deselected, 1 warning",
    "py_compile": "exit 0",
    "git_diff_check": "exit 0",
    "plan_gate": "stage=plan inventory=15 manual=2 scoped=0 errors=0",
    "pre_existing_failure": "test_deep_sleep_not_mixed_with_lessons fails identically at base (graph_facts in docstring)"
  },
  "independent_challenge": {
    "base_vs_head_red": "reproduced (base 1500/1 call/300 rows/head-of-line; head 4488-8192/3 calls/120 rows/fresh band)",
    "merge_at_boundary_minus_2": "correctly refused; merge only at boundary-1; duplicate merge is a no-op",
    "fresh_cursor_below_boundary": "clamped to boundary-1; boundary row not skipped",
    "restart_between_bands": "durable; 0 duplicates; full coverage after drain",
    "partial_batch_write_failure": "failed chat cursor frozen, other chat advances, retry replays only failed chat",
    "fresh_traffic_vs_truncating_tail": "DEFECT B01: tail window/backoff reset by fresh-lane success"
  },
  "release_2_58_235_blocked_for_this_slice": true,
  "deploy_ssh_llm_prod": "not performed",
  "progress_scope_or_workflow_state_changed": false
}
```

## 1. Фактический кандидат и scope

- Ветка `fix/exp-e-trunc-lag`, tip `ece1e1ca9` (evidence), код `819361a71`. Merge-base с `56e2450d2` равен базе; два коммита: код + evidence. `origin/fix/exp-e-trunc-lag` = `ece1e1ca9`; worktree чист (force-push отдельно не проверялся).
- Diff `56e2450d2..ece1e1ca9`: 8 файлов - `services/mca_experience_jobs.py` (+1062/-136), `tests/test_exp_e_trunc_lag_amendment.py` (+531), `tests/test_mca16_experience_block_d_round1039.py` (+11/-4, source-pin), пять файлов `evidence/exp-e/*`.
- Нет DDL/миграций/схемы БД, нет ACL/UI/embedding правок, нет `progress_scope.json`/`workflow_state.md`, нет второго job/очереди/экстрактора. `git diff --check` чист.
- Evidence честный: production-спад lag не измерен, provider на 8192 не проверялся, `VERIFIED` не заявлен, RFL перечислены.

## 2. Что проверено по контракту

| ID | Итог | Факт |
|---|---|---|
| `EXP-E-AMEND-STAMP-01` | PASS | Карта: `amended=true`, `2026-11-22`, owner ref + sha `d23bf6f9...`, связи `EXP-FIX-02/03`, `SXR-I2-01`, `EP-E-EXTRACT/ACCEPT`; `status=PENDING`; plan §12; новый эпик/очередь не созданы; plan gate `errors=0`. |
| `EXP-E-TRUNC-01` | NOT_CLOSED | Бюджет считается из контракта/`capability`/размера промпта (`semantic_output_budget`), универсальных 1500 нет, reasoning не становится контентом, typed parse/SourceRef/идемпотентность сохранены, курсор при обрезке стоит. Но уменьшение окна не сохраняется при свежем трафике (B01). |
| `EXP-E-LAG-01` | PARTIAL | Fresh-полоса, merge без потерь/дублей, измеренный COUNT по обеим полосам, durable restart, discovery catch-up 5k, backpressure, история не удаляется, курсор не двигается фиктивно - подтверждено. Причина несходимости хвоста не устранена: окно обрезки откатывается (B01), throughput хвоста остается 0 в стресс-модели. |
| `EXP-E-DOD-B-01` | NOT_CLOSED | reasoning-only воспроизводится и ретраится, durable/restart проверены, но "корректное восстановление" делением окна не наступает при постоянном притоке (B01); production-спад lag по-прежнему RFL. |
## 3. B01 (IN_SCOPE, блокер, high): свежая полоса сбрасывает окно/backoff обрезанного хвоста

- Ссылки: owner §B E-TRUNC ("отказавшееся окно не крутится вечно", "деление батча"); acceptance `EXP-E-TRUNC-01`/`EXP-E-DOD-B-01`; инвариант 7 `contract.md`.
- Код: `_consume_semantic_batch` (`services/mca_experience_jobs.py:2731-2764`) для ЛЮБОЙ полосы вызывает `_clear_semantic_retry(payload, cid)` (строка 2762). Именно в `semantic_retry[chat]` `_defer_truncated_semantic_chat` хранит `row_limit` и `attempts` (2804-2808), а `_semantic_window_limit` читает их для хвоста (2766-2774). Успешный fresh-батч (1-3 новых строки) стирает состояние обрезки хвоста до того, как хвост прочитает окно в этом же проходе.
- Ожидаемо: каждое повторное обрезание уменьшает окно на следующую попытку (50 -> 25 -> 12 -> ...), `attempts` растет, повтор не идентичен; отказавшееся окно не повторяется вечно.
- Фактически: пока в чате есть свежий трафик, хвост каждый проход снова читает 50 строк и обрезается; `attempts` снова 1, `row_limit` снова 25. Курсор хвоста не двигается.
- Репро (инструментальный, fake LLM + SQLite, эмуляция production-формы: 6000 строк, курсор 1000, fresh-полоса boundary 6000, хвост обрезается при любом бюджете, по 2-3 новых сообщения): проходы 1-3 (есть fresh) дают хвостовые батчи `[50, 50, 50]`, `attempts=1`, `row_limit=25` после каждого; проход 4 (fresh пуст) дает `[25]`, `attempts=2`, `row_limit=13`. Курсор все 4 прохода = 1000, throughput хвоста = 0.
- Причина, почему тесты не ловят: `test_unrecoverable_truncation_keeps_cursor_and_backs_off` использует 30 строк, без fresh-полосы и без притока, поэтому окно действительно уменьшается. Сценарий "приток + обрезаемый хвост" не покрыт.
- Направление исправления: хранить truncation-окно/backoff хвоста отдельно от fresh-состояния (например, в `semantic_truncation`), либо не вызывать `_clear_semantic_retry` при `lane == "fresh"` (очищать только lane-ключи); добавить тест "fresh-трафик + обрезаемый хвост" с проверкой монотонного уменьшения окна и роста `attempts`.
- Классификация: кандидатский дефект, не pre-existing; блокирует текущий срез и подготовку 2.58.235.
## 4. Non-blocking findings

- **EXP-E-R1-N01** (IN_SCOPE, не блокер): fresh-полоса того же чата гейтится retry_at хвоста: `_semantic_fresh_batch` -> `_semantic_chat_order`, который пропускает чат при `semantic_retry.retry_at > now` (3120, 3112-3123). Инструментально: проход в пределах backoff хвоста не обрабатывает новые строки (`new_rows_processed=false`), после `retry_at=0` обрабатывает. Потери/дублей нет, но DoD "новые события при отстающем хвосте" выполняется с задержкой до backoff-потолка. Рекомендуется чинить вместе с B01: упорядочивать fresh-полосы только по их собственному `lane.retry_at`.
- **EXP-E-R1-N02** (BACKLOG_ONLY): `SEMANTIC_FRESH_LANE_EVERY_BATCHES` объявлена, но нигде не читается (мертвая настройка).
- **EXP-E-R1-N03** (BACKLOG_ONLY): `semantic_fresh_lanes_merged` инкрементится в ветке "empty", даже если `_merge_semantic_fresh_lane` отказал (main < boundary-1); диагностический счетчик может завышать merge.
- **EXP-E-R1-N04** (BACKLOG_ONLY): при разрыве id внутри чата (нет строк в `(main, boundary)`) merge никогда не срабатывает, и каждый проход тратит один батч на пустой хвост. Потерь нет (полосы вместе покрывают пространство), эффект - расход бюджета.
- **EXP-E-R1-N05** (BACKLOG_ONLY, pre-existing): когда semantic-чат отложен, `_archive_pass` может заново тратить до 3 попыток на тот же обрезаемый архивный 40-строчный блок; поведение архива существовало до кандидата, зафиксировано один раз.
- **EXP-E-R1-N06** (INFO): попытки 2 и 3 получают одинаковый потолок 8192 (`budget * attempt` упирается в ceiling); число попыток ограничено 3, вечного цикла нет.
- **EXP-E-R1-N07** (RFL): `_semantic_capability` резолвит `_chat_model` на старте прохода; при fallback-переключении модели внутри `generate()` бюджет остается от primary. Направление ошибки консервативное/неизмеренное.
## 5. Команды и наблюдения (мой прогон, кандидат `ece1e1ca9`)

| Проверка | Команда | Результат |
|---|---|---|
| Новый набор | `pytest tests/test_exp_e_trunc_lag_amendment.py -q` | 9 passed in 6.59s |
| Релевантный набор (18 файлов, мой superset) | `pytest <SXR-I2, semantic checkpoint, B02, D05, blocks A-F, stale recheck, M2 consumers, humor, lesson strategy, evol020, mca05, amendment> -q -k "not deep_sleep_not_mixed_with_lessons"` | 318 passed, 1 deselected, 1 warning in 50.44s |
| Source-pin | `pytest tests/test_mca16_experience_block_d_round1039.py` (в наборе) | проходит; `SEMANTIC_BATCH_MAX_TOKENS` отсутствует, `max_output_tokens=budget` пиннится |
| Pre-existing | `pytest ...::test_deep_sleep_not_mixed_with_lessons` | 1 failed; `graph_facts` присутствует и в base, и в head (1 вхождение), т.е. падение идентично базе |
| Синтаксис | `python -m py_compile services/mca_experience_jobs.py tests/...` | exit 0 |
| Diff | `git diff --check 56e2450d2..ece1e1ca9` | exit 0 |
| Plan gate | `requirements_gate.py check --repo <planning checkout> --map <amendment map> --stage plan` | `stage=plan inventory=15 manual=2 scoped=0 errors=0` |

## 6. Независимый контрпример: base vs head (мой harness)

| Сценарий | Base `56e2450d2` | Head `ece1e1ca9` |
|---|---|---|
| reasoning-only, 30 строк | 1 вызов, budget 1500, курсор 0, throughput 0, `llm_unavailable=1`, durable-причины/retry нет | 3 вызова, budget 4488/8192/8192, курсор 0, `llm_unavailable=0`, `semantic_truncation{-100}.count=1`, retry `row_limit=15` через 900с |
| 6 чатов x 50 строк | 1 вызов, 300 строк, budget 1500 | 3 вызова, 120/120/60 строк, budget 4608, все 300 строк обработаны без дублей |
| 6000-строчный хвост + 3 новых | новые не обрабатываются (`False`), fresh-полосы нет, lag 3803 | новые обрабатываются, lane `{boundary:6000,cursor:6003}`, основной курсор 1550->2100, lag 3899 (измеренный COUNT) |

Дополнительно проверено (head): merge при `main=boundary-2` отказывает (курсор 498, полоса жива), при `main=boundary-1` сливает в 505, повторный merge - no-op; lane-курсор ниже boundary-1 нормализуется в boundary-1, первая свежая строка = boundary (500), строки ниже не перечитываются; restart между полосами - 0 дублей и полное покрытие после дренажа; частичный сбой записи - курсор сбойного чата стоит (0), второй чат двигается (30), повтор читает только сбойный чат, после успеха 60.

## 7. Ограничения и RFL

- Нет deploy/SSH/БД production/LLM-вызовов: реальный спад lag и реальная успешность батчей на 8192/уменьшенном окне не измерены (`REVIEW/RFL`).
- Archive re-anchor для чата без `archive_start` намеренно не выполнен (owner допускает); историческое покрытие архива - отдельный RFL/backlog.
- Amendment-карта и `lag-recon` живут в planning checkout (master), не в ветке кандидата; `candidate_commit` в карте пуст - заполняет Orchestrator.
- Production-записи не выполнялись; recon read-only по собственному описанию и списку запросов.

## 8. Итог

Кандидат `ece1e1ca9` **не одобрен** для подготовки релиза 2.58.235 в текущем виде. Механизмы E-TRUNC/E-LAG в основном корректны и доказаны (бюджет от контракта/модели, отсутствие 1500, reasoning не становится контентом, fresh-полоса, безопасный merge, durable restart, идемпотентность, измеренный lag), но блокер B01 ломает именно тот production-сценарий, ради которого делался E-TRUNC: обрезаемый хвост при постоянном притоке не уменьшает окно и не сходится. После исправления B01 (и желательно N01) нужен re-review затронутого набора: B01-тест, новый набор, 18 связанных файлов, RED-инварианты окна/курсора.