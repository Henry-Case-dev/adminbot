# EXP-E-TRUNC / EXP-E-LAG: точечное ре-ревью R2 (B01/N01, кандидат `1df6fff16`)

```json
{
  "verdict": "NEEDS_FIXES",
  "review_id": "EXP-E-R2",
  "reviewed_tip": "1df6fff1668882af187e0564c64d159498b56235",
  "fix_commit": "a5049c8428dc0ac4aca519b10789027c8a4d5bb6",
  "previous_reviewed": "ece1e1ca9f6de046b2c0c4f5211e17663be88947",
  "base": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
  "base_version": "2.58.234",
  "branch": "fix/exp-e-trunc-lag",
  "remote_matches_local": true,
  "merge_base_equals_base": true,
  "diff_files": 7,
  "diff_code": "+15/-6",
  "requirements": {
    "EXP-E-TRUNC-01": "NOT_CLOSED",
    "EXP-E-LAG-01": "PARTIAL_NOT_CLOSED",
    "EXP-E-DOD-B-01": "NOT_CLOSED",
    "EXP-E-AMEND-STAMP-01": "PASS"
  },
  "closed_findings": ["EXP-E-R1-B01", "EXP-E-R1-N01"],
  "blockers": ["EXP-E-R2-B02"],
  "non_blocking": ["EXP-E-R2-N01", "EXP-E-R2-N02"],
  "carried_r1_nonblocking": ["EXP-E-R1-N02", "EXP-E-R1-N03", "EXP-E-R1-N04", "EXP-E-R1-N05", "EXP-E-R1-N06", "EXP-E-R1-N07"],
  "tests": {
    "new_11": "11 passed",
    "related_18_files": "320 passed, 1 deselected, 1 warning",
    "red_on_ece1e1ca9": "2 failed, 9 passed (both new tests fail)",
    "py_compile": "exit 0",
    "git_diff_check": "exit 0",
    "plan_gate": "stage=plan inventory=15 manual=2 scoped=0 errors=0",
    "pre_existing_failure": "test_deep_sleep_not_mixed_with_lessons unchanged (graph_facts in base and head)"
  },
  "independent_challenge": {
    "b01_tail_window_persists": "PASS (50->25->13->7; attempts 1->2->3; cursor 1000->1007 with continuous fresh inflow)",
    "b01_per_lane_isolation": "PASS (fresh success leaves tail retry untouched; tail success leaves lane untouched; key sets disjoint)",
    "n01_fresh_ignores_tail_backoff": "PASS (fresh processed while tail retry_at in future; no tail batch; retry unchanged)",
    "n01_restart": "PASS (tail retry and lane cursor preserved across DB restart; no dup/loss)",
    "fresh_lane_own_backoff_durability": "FAIL B02 (attempts/retry_at/row_limit not inherited by next job; fresh window repeats 50 forever)"
  },
  "release_2_58_235_blocked_for_this_slice": true,
  "deploy_ssh_llm_prod": "not performed",
  "progress_scope_or_workflow_state_changed": false
}
```

## 1. Кандидат и scope

- Ветка `fix/exp-e-trunc-lag`, tip `1df6fff16` (evidence), fix `a5049c842`, родитель ревью `ece1e1ca9`, база `56e2450d2`. Merge-base = база, worktree чист, `origin/fix/exp-e-trunc-lag` = tip.
- Diff `ece1e1ca9..1df6fff16`: 7 файлов, +349/-17; код `services/mca_experience_jobs.py` **+15/-6**, тесты +173, evidence. Нет DDL/ACL/UI/embedding, нет `progress_scope.json`/`workflow_state.md`, нет нового job/очереди. `git diff --check` чист.
- Кодовый diff - ровно три изменения: (1) `_clear_semantic_retry` перенесен в tail-ветку `_consume_semantic_batch`; (2) `_semantic_chat_order(..., respect_retry=False)` для fresh-полосы; (3) параметр `respect_retry` с дефолтом True. Остальной код E-TRUNC/E-LAG (бюджет, merge, lag, discovery) не изменен.

## 2. B01: ЗАКРЫТ

Код: `self._clear_semantic_retry(payload, cid)` теперь только в tail-ветке (2766); fresh-успех снимает только свои ключи в `_book_semantic_fresh_window` (2946). Инструментальная проверка (6000 строк, fresh-полоса, хвост обрезается при >=10 строках, приток 2 строки каждый проход, `retry_at` принудительно истек):

| Проход | Tail-окно | Совпало с прошлым row_limit | attempts | row_limit после | cursor |
|---|---|---|---|---|---|
| 0 | 50,50,50 | - | 1 | 25 | 1000 |
| 1 | 25,25,25 | да (25) | 2 | 13 | 1000 |
| 2 | 13,13,13 | да (13) | 3 | 7 | 1000 |
| 3 | 7 -> успех, затем новый блок 50 | да (7) | 1 (новый блок) | 25 | 1007 |
| 4 | 25,25,25 | да (25) | 2 | 13 | 1007 |

Уменьшенное окно применяется даже при успешном fresh-притоке, `attempts` растет, курсор двигается на успешном окне. RED `ece1e1ca9` воспроизведен: оба новых теста падают (tail `[50,50,50]`, ожидалось `{25}`; fresh не обработан при tail backoff), 9 старых проходят.

## 3. N01: ЗАКРЫТ

`_semantic_fresh_batch` строит порядок с `respect_retry=False` (3011), готовность fresh - только `semantic_fresh[chat].retry_at` (`_fresh_lane_ready`, 2992). Инструментально: при tail `retry_at` в будущем fresh обрабатывает 2 новых события, tail-батчей нет, tail retry не изменен (точное равенство словаря). После restart БД tail retry (`attempts=1,row_limit=25,retry_at`) и lane-курсор сохраняются; fresh снова обрабатывает 2 события без дублей. После истечения backoff хвост читает **25** (не 50), затем `attempts=2,row_limit=13`.

Изоляция состояний: tail-успех не трогает lane (`lane_unchanged=true`), fresh-успех не трогает tail (`tail_retry_unchanged=true`); наборы ключей `semantic_fresh[chat]` (`boundary,cursor[,attempts,retry_at,row_limit,reason]`) и `semantic_retry[chat]` (`attempts,retry_at,reason,row_limit`) не пересекаются (`key_overlap=[]`).
## 4. B02 (IN_SCOPE, блокер): own-backoff fresh-полосы не durable между job'ами

- Ссылки: owner §B E-TRUNC ("не допускать вечного повторения одного отказавшегося окна"); acceptance `EXP-E-TRUNC-01`; DoD B ("новые события при отстающем архиве"); N01-контракт "готовность fresh определяется только `semantic_fresh[chat].retry_at`".
- Механизм: `_defer_semantic_fresh_lane` (2972) пишет `attempts/retry_at/row_limit/reason` в `semantic_fresh[chat]`, но `_inherit_cursor` (1676, fresh-блок 1755-1777) переносит в новый job **только** `boundary` и `cursor`. `_normalize_semantic_state` эти поля поддерживает, но получает уже урезанную полосу. Следствие: `row_limit`/`retry_at` fresh-полосы применяются только внутри одного job, а `_semantic_fresh_batch` исполняется не более одного раза за job, то есть уменьшение окна не применяется никогда; backoff тоже теряется.
- Ожидаемо: fresh-окно после обрезки уменьшается на следующем job (50 -> 25 -> 13 ...), `attempts` растет, повтор не идентичен, при достаточно малом окне fresh-курсор двигается.
- Фактически: при устойчивой обрезке fresh-батча каждый новый job снова читает полное окно 50 (или 120 в catch-up) и снова обрезается; fresh-курсор стоит.
- Репро (инструментальный, fake LLM + SQLite): 6000 строк, pass 1 создает полосу `boundary=6000,cursor=6000`; добавляются 60 новых строк 6001..6060; в терминальном job полосе выставлены `attempts=2,retry_at=now-1,row_limit=5`. Новый job видит полосу `{boundary,cursor}` без retry-полей и читает **50** строк (не 5).
- Репро "вечного окна": fresh всегда обрезается на строках >= 6001. Три последовательных job'а дают fresh-батчи `[50,50,50]`, `[50,50,50]`, `[50,50,50]`; `attempts=1`, `row_limit=25` после каждого; fresh-курсор 6000 все три job'а.
- Не регресс фикса a5049c842: полоса и ее defer появились в `819361a71`, наследование не менялось. Это пробел исходного кандидата, который r1 не поймал; текущее ре-ревью обязано проверить именно durable per-lane state, и он проявляется.
- Направление исправления: в `_inherit_cursor` переносить `attempts`/`retry_at`/`row_limit`/`reason` полосы (max для attempts/retry_at, min для row_limit, как уже сделано для tail `semantic_retry`); добавить тесты: (a) полоса с `row_limit=5,retry_at` в прошлом переживает новый job и fresh-окно = 5; (b) `retry_at` в будущем - fresh-батча в новом job нет; (c) устойчивая обрезка - окно 50->25->13 между job'ами, курсор двигается на малом окне.
- Классификация: blocking (контракт E-TRUNC/E-LAG), без потерь/дублей и без security/data-риска.

## 5. Non-blocking

- **EXP-E-R2-N01**: evidence `review-fixes-b01-n01.md` и `tests.json` указывают код-диф `+21/-6`; фактический numstat `+15/-6` (21 - это суммарно измененных строк). Документационная неточность, не код.
- **EXP-E-R2-N02**: в `tests.md` после вставки появились два пункта "3." (Review RED->GREEN и Source-pin). Косметика.
- Carried from r1 без изменений: `EXP-E-R1-N02` (мертвый `SEMANTIC_FRESH_LANE_EVERY_BATCHES`), `N03` (счетчик merge), `N04` (разрыв id), `N05` (archive retry pre-existing), `N06` (попытки 2/3 с одним потолком), `N07` (capability primary модели при fallback). В этом раунде глубоко не перепроверялись.

## 6. Проверки (мой прогон, tip `1df6fff16`)

| Проверка | Команда | Результат |
|---|---|---|
| Новый набор | `pytest tests/test_exp_e_trunc_lag_amendment.py -q` | 11 passed in 7.17s |
| Релевантный superset (18 файлов) | `pytest <...> -q -k "not deep_sleep_not_mixed_with_lessons"` | 320 passed, 1 deselected, 1 warning in 55.15s |
| RED на `ece1e1ca9` | новые тесты против старого модуля (temp conftest, репозиторий не менялся) | 2 failed, 9 passed |
| Синтаксис | `python -m py_compile services/mca_experience_jobs.py tests/...` | exit 0 |
| Diff | `git diff --check ece1e1ca9..1df6fff16` | exit 0 |
| Plan gate | `requirements_gate.py check --map <amendment map> --stage plan` | `stage=plan inventory=15 manual=2 scoped=0 errors=0` |
| Pre-existing | `test_deep_sleep_not_mixed_with_lessons` | не трогался, падает идентично базе |

## 7. Ограничения и RFL

- Реальный production-спад lag/throughput не измерен (нет деплоя); успешность модели на 4608/8192 и на уменьшенных окнах не проверялась.
- Archive re-anchor для чата без `archive_start` намеренно не выполнен.
- B02 воспроизведен на детерминированном fake LLM; реальная частота fresh-окон >= 50 строк в проде не измерялась (оценка: ~19 строк/15 мин в норме, всплески/простой могут превысить порог).
- Deploy/SSH/LLM/prod не выполнялись, production-записей нет.

## 8. Итог

Коррекция B01/N01 корректна и подтверждена: tail-окно и `attempts` больше не стираются fresh-успехом, fresh не ждет tail backoff, per-lane состояния изолированы, restart сохраняет tail retry и lane-курсор, RED->GREEN честный. Но в том же seam остался блокер B02: fresh-полоса не наследует свой `row_limit/attempts/retry_at` между job'ами, поэтому устойчиво обрезаемое fresh-окно повторяется вечно и новые события этого чата не двигаются. Для 2.58.235 нужен минимальный фикс наследования lane-состояния и тест на 50->25->13 между job'ами; после этого - точечное ре-ревью только этого изменения.