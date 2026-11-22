# B03 review R1: heartbeat/lease, per-attempt counters, bounded retry (кандидат `66ed5cd28`)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "review_id": "EXP-E-B03-R1",
  "reviewed_tip": "66ed5cd28363a1ab7b4074f838126b1d0135fcfe",
  "fix_commit": "2b5347af46fd0a1520a2c7e5c51dbb05f6cad967",
  "parent": "066909923b1366e84e544b3aa5dfb3c7eb8fa18a",
  "deployed_release": "2.58.235 tip f4ad6902f, content b1036c53d (tree = 066909923)",
  "base_rollback": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
  "branch": "fix/exp-e-trunc-lag",
  "remote_matches_local": true,
  "diff_files": 4,
  "diff_code": "+238/-41",
  "production_finding": "job 4f63b7b8: attempt1/2 worker_lost, attempt3 failed attempts_exhausted 3/3, COUNTERS={}, truncation 119@8192, heartbeat only start/terminal",
  "requirements": {
    "EXP-E-TRUNC-01": "B03_CLOSED_REVIEW",
    "EXP-E-LAG-01": "B03_CLOSED_REVIEW_RFL",
    "EXP-E-DOD-B-01": "B03_REVIEW_RFL_PRODUCTION_LAG",
    "EXP-E-AMEND-STAMP-01": "PASS"
  },
  "closed_findings": ["EXP-E-R1-B01", "EXP-E-R1-N01", "EXP-E-R2-B02", "B03"],
  "blockers": [],
  "non_blocking": ["EXP-E-B03-N01", "EXP-E-B03-N02", "EXP-E-B03-N03"],
  "tests": {
    "amendment_17": "17 passed",
    "related_superset_18": "326 passed, 1 deselected, 1 warning",
    "red_on_066909923": "4 failed, 13 deselected (the 4 new B03 tests)",
    "py_compile": "exit 0",
    "git_diff_check": "exit 0",
    "plan_gate": "stage=plan inventory=15 manual=2 scoped=0 errors=0"
  },
  "independent_challenge": {
    "periodic_heartbeat": "PASS (3 beats at 0.4s, 10 at 2.0s during a 2.5s LLM call; timestamp advanced)",
    "mid_run_counters": "PASS (during attempt 2: counters present, semantic_truncated=1, truncation count=1, retry row_limit=15, cursor 0)",
    "bounded_retry": "PASS (exactly 2 calls 4488/8192; truncation count=1, row_limit 15 not re-halved; no 3rd call)",
    "tail_inheritance": "PASS (next job inherits attempts=1, retry_at, row_limit=15, reason; fresh B02 unchanged)",
    "fencing_token0": "EDGE N01 (heartbeat passes None for _fence=0; first takeover not detected; run returns completed though the store rejects the terminal write and the row stays interrupted)",
    "fencing_token1": "PASS (token 1->2: heartbeat False, fence_lost, run interrupted, no writes)",
    "task_leak": "PASS (asyncio task count unchanged after runs)"
  },
  "release_2_58_236_can_be_prepared": true,
  "production_lag_verified": false,
  "deploy_ssh_llm_prod": "not performed",
  "progress_scope_or_workflow_state_changed": false
}
```

## 1. Кандидат и scope

- Ветка `fix/exp-e-trunc-lag`, tip `66ed5cd28` (evidence), fix `2b5347af4`, родитель `066909923`, база/rollback `56e2450d2`. Merge-base = база; worktree чист; `origin/fix/exp-e-trunc-lag` = tip.
- Diff `066909923..66ed5cd28`: 4 файла, +541/-43; код `services/mca_experience_jobs.py` **+238/-41**, тесты +170/+4, evidence +129. Нет DDL/ACL/UI/embedding/version bump, нет новых job/очередей.
- Production-находка 2.58.235: job `4f63b7b8`, attempt 1/2 `worker_lost`, attempt 3 `failed/attempts_exhausted` (3/3, lifetime 1923 s), пустые COUNTERS, truncation rows 116/119 на бюджете 4608/8192, heartbeat только на старте/терминале; данные целы, lag -489, fresh lanes 2, next_retry_at 11:41:27Z.
## 2. Heartbeat/lease

- `_semantic_heartbeat_loop` запускается на время `_semantic_extract`, интервал = существующий `heartbeat_period_seconds()` (default 15s, clamp 0.2-60), heartbeat идет с `fencing_token=self._fence or None`; при False выставляется `_fence_lost`, бросается `_FencedJob`; `_checkpoint`/`_finish` после fence не пишут; loop отменяется и ожидается в `finally`.
- Мой прогон (2.5s LLM, интервал 0.2): 3 heartbeat к 0.4s и 10 к 2.0s, `heartbeat_at` сдвинулся; run завершился completed; число asyncio-задач до/после одинаково (утечки нет). Нормальные job'ы не изменились (17/17, 326 superset).

## 3. Counters / per-attempt checkpoint

- `run()` после `mark_running` пишет базовый payload (checkpoint) сразу: `counters`/defaults durable до первой стадии. `_semantic_invoke` вызывает `on_attempt` после КАЖДОЙ LLM-попытки; `on_truncated` пишет durable `semantic_truncation`/`row_limit`/`retry_at` до следующей попытки.
- Мой прогон: во время 2-го вызова payload уже содержит непустые `counters`, `semantic_truncated=1`, `semantic_truncation.count=1`, `semantic_retry.row_limit=15`, cursor 0; после завершения `semantic_truncated=2`, `truncated_retries=1`, history count=1 (не удваивается), retry durable. `COUNTERS={}` в этом сценарии невозможен.
## 4. Bounded retry и durable split

- `SEMANTIC_OUTPUT_RETRY_ATTEMPTS=1` (initial + 1 повтор, 2 вызова). Deadline проверяется перед первым батчем (`_semantic_pass`), перед повтором (`_semantic_invoke`) и после батча. `on_truncated` пишет durable `semantic_truncation`/`row_limit`/`retry_at` после первого отказа; повтор с `adjust=False` не дробит окно и не удваивает backoff; после второго отказа invoke возвращает truncated без третьего вызова; чат блокируется на проход.
- Мой прогон (30 строк, всегда truncated): ровно 2 вызова [4488, 8192], `semantic_truncated=2`, `truncated_retries=1`, `semantic_truncation.count=1`, `retry.row_limit=15` (50->15 один раз), cursor 0. Второй отказ не уменьшил окно повторно; вечного цикла нет.
- Tail inheritance (`_inherit_cursor`): max attempts/retry_at, min positive row_limit, reason; fresh B02-merge не изменен. Следующий job получил retry `attempts=1, retry_at, row_limit=15, reason`; fresh-полоса отсутствовала и не смешалась.
## 5. Non-blocking

- **EXP-E-B03-N01** (fencing token 0): heartbeat передает `self._fence or None`, поэтому для `_fence=0` (обычная первая попытка) heartbeat безусловный. Мой реальный прогон: takeover (status interrupted, token+1) во время 1-й попытки не обнаружен (`fence_lost=false`, run вернул completed). При этом store.finish с no-token защитой S5A/W-07 отклонил терминальную запись: строка осталась interrupted, token 1 (double-finish на уровне строки не произошел). Остаточный риск: `_checkpoint` безусловно пишет payload по job_id, поэтому stale-владелец может записать payload после takeover (идемпотентный replay, без потери данных); run возвращает ложный completed. Для `_fence=1` takeover (token 2) обнаружен корректно: heartbeat False, fence_lost, interrupted, без записей. Рекомендация: передавать токен явно, включая 0 (`fencing_token=self._fence`), и добавить тест с реальным store + takeover; при желании - status-guard в `_checkpoint`.
- **EXP-E-B03-N02** (archive stage): heartbeat-loop живет только в `_semantic_extract`; `_archive_pass` после него вызывает `_semantic_llm_batch` без deadline/on_attempt и без периодического heartbeat. При пустом semantic-backlog архив (200 строк, чанки 40, 2 вызова на chunk) может дать длинную серию LLM-вызовов без heartbeat. В текущем production-сценарии архив пропускается (есть backlog), к B03-находке не относится; pre-existing, backlog.
- **EXP-E-B03-N03** (config edge): `semantic_heartbeat_interval` clamp max 60s, а `mca_gates.job_stale_seconds()` default 60; env-override на 60 ставит heartbeat на границу stale. Default 15 безопасен; конфигурационный край, не блокер.
- Carried from r1: N02-N07 (мертвый `SEMANTIC_FRESH_LANE_EVERY_BATCHES`, счетчик merge, разрыв id, archive retry, потолок попыток, capability primary при fallback) остаются backlog-only.
## 6. Тесты (мой прогон, tip `66ed5cd28`)

| Проверка | Команда | Результат |
|---|---|---|
| B03/amendment | `pytest tests/test_exp_e_trunc_lag_amendment.py -q` | 17 passed in 13.90s |
| Релевантный superset (18 файлов) | `pytest <18 experience files> -q -k "not deep_sleep_not_mixed_with_lessons"` | 326 passed, 1 deselected, 1 warning in 84.01s |
| RED на `066909923` | новые тесты против старого модуля (temp conftest, репозиторий не менялся), `-k` 4 B03-теста | 4 failed, 13 deselected |
| SXR fake-clock | `test_run_bounded_by_wall_clock_budget` в наборе | passed; assertions (`llm.calls==1`, budget_exhausted=1, cursor ids[49]) сохранены; отдельный B03-тест покрывает pre-batch stop |
| Static | `py_compile`, `git diff --check`, plan gate | 0 / 0 / `inventory=15 manual=2 scoped=0 errors=0` |

Ассерты новых тестов реальные: heartbeat mid-call, interrupted+fenced без cursor/кандидатов при durable counters, 0 вызовов при бюджете до старта, tail merge min/max. Модифицированный `test_reasoning_truncation_recovers...` теперь проверяет durable историю truncation (count>=1) при снятом retry; это отражает новое поведение, не ослабление recovery-проверок.
## 7. Release implications (2.58.236)

- B03 parent `066909923`; deployed release content `b1036c53d` имеет тот же product tree (tree = `066909923`), отличаясь только version pins/evidence. Значит product-base delta для cherry-pick нет: `2b5347af4` (+ evidence `66ed5cd28`) накладывается на `f4ad6902f` без конфликтов по product-файлам.
- 2.58.236: на базе deployed `f4ad6902f` cherry-pick только B03-коммитов (не повторять уже выкаченные `819361a71..066909923`), затем отдельный bump 2.58.235 -> 2.58.236 по всем version pins (32 файла) и release evidence/manifest/runbook. DDL 0, code-only; rollback target - `f4ad6902f` (2.58.235) до нового DDL-изменения нет.
- Fix не задеплоен; production lag/throughput и модель на 8192 проверяются после 2.58.236 bounded 2-3 проходами. `VERIFIED` не заявляется.

## 8. RFL / ограничения

- Точный триггер `worker_lost` в 2.58.235 (registry/watchdog vs heartbeat) остается RFL: фикс закрывает heartbeat-механизм, durable counters и bounded retry, но сам инцидент не воспроизведен.
- Реальный production-спад lag/throughput и успешность модели на 8192/уменьшенных окнах не измерены (deploy не выполнялся).
- Archive re-anchor не выполнялся; N02 (archive heartbeat gap) - backlog.
- Я не выполнял deploy/SSH/LLM/прод; проверки основаны на fix worktree, локальных тестах и реальном store/heartbeat-прогоне.
- `progress_scope.json`/`workflow_state.md` не изменялись.

## 9. Итог

B03 закрывает production-находку: heartbeat идет во время длинного LLM-вызова (реальный прогон 3->10 beats за 2.5s), базовый payload и per-attempt checkpoint дают durable counters/truncation (COUNTERS={} исключен в сценарии), bounded retry ровно 2 вызова с durable уменьшением окна и без повторного дробления, tail retry наследуется между job'ами. Остается non-blocking N01: fencing не срабатывает для `_fence=0` (первый takeover не детектится; терминальная запись защищена store-гардом, payload может быть перезаписан идемпотентно), N02 archive-stage heartbeat gap, N03 config edge 60s. Кандидат `66ed5cd28` **APPROVED_FOR_RELEASE_PREPARATION**; 2.58.236 можно готовить cherry-pick'ом B03 на `f4ad6902f` + bump.