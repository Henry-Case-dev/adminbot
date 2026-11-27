# SELF-DIAG-01 — пост-деплойная приёмка на выложенном SHA (`SP-DIAG-PD3`), 2026-11-27

Read-only проход на фактически выложенном кандидате. Ни продуктовых правок, ни правок карты/очереди/
`progress_scope.json`, ни деплоя, ни рестарта. Единственная запись в прод — один штатный прогон
golden-набора (§6.1), который по контракту сам пишет одно диагностическое событие `mca_events`.
Запись evidence — только этот каталог.

- **Кандидат (фактически выложен):** `9516c912554bb1062f62a63b6689f418c1cb5425` (2.58.257), tree `1aa0ebd24a35e3b5c950027075e3949e073dbee4`
- **Предыдущий:** `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` (2.58.256); деплой `2026-11-27T07:30:30.822619Z`
- **Предыдущий пост-деплойный проход:** `evidence/postdeploy-2-2026-11-26/index.md` (2.58.252, `b5bb71c7a`), план `evidence/next-increment-plan-2026-11-26.md`
- **Роль/сессия исполнителя:** Builder, subagent-сессия этого задания
- **Время срезов (UTC):** identity/роли/API `2026-11-27T08:19:06Z`; чат-слой/журнал `2026-11-27T09:08:45Z`; golden-прогон `2026-11-27T09:30:06Z` (8.7 с), repeat-check — сразу после него
- **Host-дисциплина:** шесть коротких SSH-сеансов (recon, probe#1, probe#2, probe#3, golden-run, post-check), все под `timeout`, без поллеров и параллельных коннектов; публичный `/healthz` — по HTTP, не ограничен. Рабочие чаты и настройки не затрагивались, временных файлов на сервере не осталось (`TMP_LEFT=0`, `git status -uno` = 0 после каждого прогона).

## 1. Машинный блок вердиктов

```json
{
 "schema": 1,
 "pass": "SP-DIAG-PD3",
 "candidate_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
 "candidate_tree": "1aa0ebd24a35e3b5c950027075e3949e073dbee4",
 "deployed_version": "2.58.257",
 "previous_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
 "deployed_at": "2026-11-27T07:30:30.822619Z",
 "captured_utc": "2026-11-27T09:08:45Z",
 "tree_integrity": {
  "files_expected": 10937,
  "files_seen": 10937,
  "mismatched": 0,
  "missing": 0,
  "extra": 0,
  "verdict": "IDENTICAL"
 },
 "identity": {
  "manifest_equals_head": true,
  "checkout_dirty_tracked": "",
  "healthz_local": "{\"status\":\"ok\",\"version\":\"2.58.257\"}",
  "healthz_public": "{\"status\":\"ok\",\"version\":\"2.58.257\"}",
  "carrier_files_byte_identical": 21,
  "carrier_files_total": 21,
  "main_pid": 861259,
  "nrestarts": 0,
  "process_count": 1
 },
 "rows": [
  {
   "id": "SD1-AC-11",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "global /api/config: user 578 items / 0 prompts.* / subject absent; moderator 582 / 0 prompts.* / subject absent; admin 631 / 27 prompts.* / subject 4596 chars sha12 258b12daf94a. Withheld vs admin: user 53 = 22 secret + 31 prompt-text, moderator 49 = 22 + 27, unexplained 0, extra 0. Chat scope: moderator 0 prompts.*, user 403 «нет доступа к чату», admin 27 + subject. Denial legs: prompt versions 200/403, speech 200/403, policy 200/403. Auth legs 401 missing/invalid/expired. Test tests/test_selfdiag_ac11_config_uptime.py 7 passed; RED (guard removed) fails exactly the member+moderator cases",
   "proof_refs": ["raw/live-probe-2.json", "raw/live-analysis.json", "raw/red-green-ac11-uptime.log", "raw/scripts/sd3_probe2.py"]
  },
  {
   "id": "SD1-D6-12",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "runtime.uptime_seconds = 4859 (int) in the snapshot and 5894 (int) in the paired sample, while /api/status gives 5894.0 then 5894.6 with the identical started_at 2026-11-27T07:30:35.223977+00:00 (delta 0 s within the 4 s request window). PID 861259 == systemd MainPID; deployed_sha == checkout_sha == 9516c9125; sources 26 (all not_checked, 0 observed because no checkup ran); missing_evidence 26; code_check provider github / source_read true / repo Henry-Case-dev/adminbot. UI renders «uptime: 4859 c», PID, sha, «лог-бэкенд: github · source read: включён», 0 console/page errors",
   "proof_refs": ["raw/selfdiag-derived.json", "raw/live-probe-3.txt", "raw/ui-report.json", "raw/ui-status-1440.png"]
  },
  {
   "id": "SD1-D6-19",
   "verdict": "PARTIAL",
   "proof": "incidents available+measured: active 3, unacknowledged 3, in_window 5, scope job_watchdog, 3 subsystems (qnd.event 1/20 repeats, summary 1/3, vision.media 1/12) + errors_by_component. golden_eval available+measured on the DEPLOYED sha: the standard `scripts.record_self_diag_golden` run at 2026-11-27T09:30:06Z returned rc=0 in 8.7 s, cases 37/37, failed 0, false_diagnosis 0, code_sha 9516c9125…, dirty=false, and wrote exactly one mca_events row (id 638042, ts 1795771814, self_diag/golden/INFO, 5842 ms); the read-back payload now reports run_ts 1795771814, code_sha = deployed, matches=true. code_checks still available+measured=false, reason no_reads_in_window (the golden pytest run emits no read_source_* events). observed_vs_hypothesis still available+measured=false, runs 0, reason no_diagnostic_runs_in_window (golden emits no claims; only a real checkup/inspect_runtime run does). hypothesis parked (no producer) per the approved contract §2.3/§7, so the row remains PARTIAL by contract even after the golden leg is closed",
   "proof_refs": ["raw/golden-run-2.58.257.json", "raw/golden-run-transcript.txt", "raw/selfdiag-derived.json", "raw/ui-report.json"]
  },
  {
   "id": "SD1-D6-20",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "self_diag_samples: 87 rows in the 24 h window, cadence 300 s (7 consecutive 300 s gaps), user_version 49, sample_source maintenance_tick. Process separation: 3 segments, pids 753466 / 813709 / 861259 with app_version 2.58.255 / 2.58.256 / 2.58.257. db_growth measured: db 6705410048 → 6777929728 (+72 519 680 B), WAL 4581472 → 11111672 (+6 530 200 B), free +6 364 000 256 B (deploy cleanup), queue depth 0. UI: «Рост за 24 ч: БД +69.2 МБ, WAL +6.2 МБ, свободно +5.93 ГБ · срезов: 87 · сегментов процессов: 3»",
   "proof_refs": ["raw/selfdiag-derived.json", "raw/live-probe-1.json", "raw/ui-report.json"]
  },
  {
   "id": "SD1-GRAL-04",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "live flags.checkup_enabled = true, source=global, updated_at 2026-09-10T17:17:07.793360+00:00 (the owner's saved value is not reset), view_roles [moderator, local_admin]; module checkup: desired true, source global, emergency_block false, effective_runtime true, pending_restart false, runtime_gate per_chat, permissions can_read/can_edit true. Missing right/source degrades honestly: moderator and user get 403 on /api/access/diagnostic_policy, self-diagnosis answers 200 with declared-only sources instead of failing",
   "proof_refs": ["raw/live-probe-2.json", "raw/live-probe-1.json"]
  },
  {
   "id": "SD1-D6-03",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "prompts.checkup_system_prompt: 4 revisions, newest 2026-11-17T10:20:58.239941Z, 0 after the 2026-11-27T07:30:30Z deploy; active rev:5430d85134ed origin manual, sha12 258b12daf94a, 4596 chars, effective_origin=global, effective_status=matched; factory 3462 chars sha256 3140bb36… (computed from the deployed bytes). Owner-chat override unchanged byte-for-byte vs the 2.58.252 record: 12469 chars, sha12 31d175065461, source=chat. Carriers services/checkup_prompts.py blob baf9f0828 and services/prompt_readback.py blob e19ac860 identical to the accepted 2.58.251/252 state",
   "proof_refs": ["raw/live-probe-2.json", "raw/live-probe-3.txt", "raw/live-probe-1.json"]
  },
  {
   "id": "SD1-AC-21",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "DENIED_ARGUMENT_KEYS = frozenset of 21 keys (runtime_probes.py:152-156), required superset covered, no extras; AST over the self-diag carriers: 0 forbidden imports (subprocess/pty/shlex), 0 os.system/os.popen/eval/exec, 0 shell=True, 0 sqlite3.connect; the only subprocess in product code is services/deploy_identity.py:663-686 _run_git (argv starts with git, shell=False, pruned env, timeout). tests/test_diagnostic_probes.py::TestValidation 14 passed (10 dangerous arguments + unknown/mistyped/out-of-range); RED removing 'token' fails exactly bad9",
   "proof_refs": ["raw/ast-audit.json", "raw/ast-followup.json", "raw/tests-validation-14.log", "raw/red-green-ac21.log"]
  },
  {
   "id": "SD1-D7-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "build suite on the deployed bytes: 332 passed (11 files), including test_tool_result_never_leaks_secret, test_every_credential_source_value_is_redacted, test_incomplete_secret_sources_block_raw_tool_result_and_final, test_checkup_report_redacts_secrets. In-process scan of the real payloads: complete snapshot, 21 values, 0 hits in /api/status/self-diagnosis and /api/access/diagnostic_policy. Controls: injected real value found, near-miss not found, sanitize redacts a real value (1, kind secret_value), and without a complete inventory raw output is refused (fail-closed)",
   "proof_refs": ["raw/tests-suite-332.log", "raw/live-probe-1.json", "raw/secret-control.json"]
  },
  {
   "id": "SD1-D2-32",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "GET /api/access/diagnostic_policy (admin) 200: items 9 with data_class PUBLIC_TECH ×6, CHAT_SCOPED ×2, PROMPT_CONTENT ×1; roles 3 (user / local_admin / global_admin implicit); actions view/run/edit; secret_policy; effective_state {secret_class_denied_always true, chat_admin_source telegram_get_chat_member, audit_records 4/500}; moderator/user 403 «доступ только для global admin». UI 1440×900 and 390×844: 9 capability cards, 16 action rows with Просмотр/Запуск/Правка, role toggles «Участник / Админ этого чата / Владелец бота (неявно)», source label «по классу данных», 0 horizontal overflow, 0 console/page errors, 0 POST/PUT",
   "proof_refs": ["raw/policy-summary.json", "raw/ui-report.json", "raw/ui-access-1440.png", "raw/ui-access-390.png"]
  },
  {
   "id": "SD1-AMX-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "the subsection lives in the existing «Доступы» section (web/index.html:923-1060 data-self-diag-access, v-if=isGlobalAdmin) and renders read-only from the existing /api/access/diagnostic_policy*; capabilities come from services.diagnostic_policy (9) and roles from the policy payload itself; no second ACL surface (no matrix computation in the render, 0 POST/PUT, all data from the one policy endpoint)",
   "proof_refs": ["raw/ui-report.json", "raw/policy-summary.json"]
  },
  {
   "id": "SD1-AMX-06",
   "verdict": "PARTIAL",
   "proof": "render legs verified on 257: toggles by role×action, effective roles, explain with reason_code allowed_project_owner and a plain-language message, inheritance note, mobile 390 render, 0 errors. The legs «изменения сохраняются и применяются к реальным tool calls» and «переживают рестарт» need an authorised settings write and a service restart — outside a read-only pass",
   "proof_refs": ["raw/ui-report.json", "raw/policy-summary.json"]
  },
  {
   "id": "SD1-GRAL-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "inventory on the deployed tree: exactly 1 DiagnosticCollector class, 1 ToolRouter class, collect_for_checkup defined once (services/diagnostic_collector.py:770) with 2 product call sites (handlers/checkup.py:212, services/tool_router.py:6686); 0 shell=True in product code (12 historical evidence scripts under plans/ only); the only new table since 2.58.199 is the contract-approved additive self_diag_samples + index; no second orchestrator/tool-loop",
   "proof_refs": ["raw/ast-audit.json", "raw/ast-followup.json"]
  },
  {
   "id": "SD1-EVD-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "one collector used by both paths: the same DiagnosticCollector instance is passed through DI (handlers/checkup.py:212) and consumed by the tool loop (services/tool_router.py:6686); no second collect_for_checkup definition in product code",
   "proof_refs": ["raw/ast-followup.json"]
  },
  {
   "id": "SD1-D7-04",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "documentary: independent review artifacts exist (evidence/final/review-final-454727ed.md, review-final-fixes-dae6ffea.md, binding-final-454727ed…md); production checks are this pass; no re-reading of the accepted reviews beyond presence/lineage",
   "proof_refs": ["raw/live-probe-1.json"]
  },
  {
   "id": "SD1-D7-05",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "hygiene: host TMP_LEFT=0 and git dirty_tracked=0 after every SSH session; the pass removed its own /var/tmp files inside the same command; local scratch (deployed tree, payload snapshots) is closed with the run",
   "proof_refs": ["raw/probe-1-transcript.txt", "raw/live-probe-3.txt"]
  },
  {
   "id": "SD1-D7-06",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "plans/workflow_state.md keeps the owner-facing fields (Status, Last completed, Active feature, Next unlocks, Production 2.58.257 with a plain sentence and an evidence reference); the 2.58.257 deploy report carries its own `not_verified` list — referenced, not retold",
   "proof_refs": ["raw/live-probe-1.json"]
  }
 ],
 "d6_19_golden_run": {
  "command": "venv/bin/python -m scripts.record_self_diag_golden",
  "captured_utc": "2026-11-27T09:30:06Z",
  "rc": 0,
  "seconds": 8.7,
  "cases": 37,
  "passed": 37,
  "failed": 0,
  "skipped": 0,
  "error": 0,
  "false_diagnosis": 0,
  "code_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "dirty": false,
  "runner": "pytest",
  "event_written": {
   "id": 638042,
   "ts": 1795771814,
   "event_name": "self_diag_golden_run",
   "component": "self_diag",
   "stage": "golden",
   "level": "INFO",
   "outcome": "success",
   "duration_ms": 5842
  },
  "events_created": 1,
  "readback": {
   "golden_eval_measured": true,
   "golden_code_matches_deployed": true,
   "observed_measured": false,
   "observed_reason": "no_diagnostic_runs_in_window",
   "code_checks_measured": false,
   "code_checks_reason": "no_reads_in_window"
  },
  "hygiene": {
   "tmp_golden_dirs_left": 0,
   "pytest_cache_unchanged": true,
   "prompt_revisions_unchanged": 4,
   "service_restarted": false
  }
 },
 "rows_verified_candidate": 14,
 "rows_partial": 2,
 "map_ready_for_live_rows_total": 24,
 "live_only_unreachable": 21,
 "live_only_note": "24 map rows are READY_FOR_LIVE: 21 need a real Telegram user message / live LLM reply; SD1-D6-19 stays PARTIAL by contract (golden leg now recorded on 257; observed/code-checks need a real diagnostic run; hypothesis has no producer); SD1-AMX-06 stays PARTIAL (authorised settings write + restart); SD1-AC-24 is closable by this artifact (status is changed by Orchestrator/PM, not by the executor)"
}
```

## 2. Identity — три источника совпали, без «почти»

| Источник | Значение |
|---|---|
| `.deploy/release.json` | `9516c912554bb1062f62a63b6689f418c1cb5425`, version `2.58.257`, previous `c974d3b81…`/`2.58.256`, `deployed_at 2026-11-27T07:30:30.822619Z`, `dirty_tracked=false`, `effect=deploy` |
| git HEAD выложенного checkout | `9516c9125…`, tree `1aa0ebd24a35e3b5c950027075e3949e073dbee4`, detached, `git status --porcelain -uno` пусто |
| `/healthz` | loopback `200 {"status":"ok","version":"2.58.257"}`; публичный HTTPS `200`, тот же body, `Cache-Control: no-store` |

Сервис: `active/running`, `NRestarts=0`, `ExecMainStatus=0`, MainPID `861259`, один процесс `bot.py`,
`ActiveEnterTimestamp 2026-11-27 07:30:32 UTC`.

**Аудитировался именно выложенный код:** локальное дерево собрано `git archive 9516c9125` и сверено
побайтово — **10 937 / 10 937 файлов идентичны** коммиту (0 mismatched / 0 missing / 0 extra,
`raw/verify-tree.txt`). Дополнительно 21 файл-носитель на диске прода побайтово равен blob'у этого же
коммита (`raw/live-probe-1.json` → `identity.carrier_files[*].byte_identical=true`), в том числе
`web/api/routes.py` sha256 `6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30`
(это же значение запинено в `tests/test_round1025_f8_registry.py` как `ROUTES_SHA256_F11`).

## 3. Что изменилось со времени прошлого прохода

| Релиз | Что принёс | Отношение к строкам |
|---|---|---|
| 2.58.253 (`54546ab5b`) | AC-11 (глобальный `/api/config` подчиняется ресурсной матрице для текста промпта) + типизированный uptime | `SD1-AC-11`, `SD1-D6-12` (оба `NOT_SATISFIED` в postdeploy-2) |
| 2.58.255 (`aa4e9098a`) | аналитика D6-19/D6-20 + `self_diag_samples` v49 | `SD1-D6-19`, `SD1-D6-20` (в postdeploy-2 «пробел») |
| 2.58.256 / 2.58.257 (`9516c9125`) | FCT-S2 target trace, VMQ MEM-07; для self-diag носителей не меняли | все строки перепроверены на 257; golden-прогон на 257 записан 2026-11-27T09:30Z (§6.1) |

Проверено кодом на 257: `web/api/routes.py` не менялся с 2.58.255 (blob пин `6b5391e5…`),
`web/api/prompt_access.py`, `services/diagnostic_collector.py`, `services/output_projection.py`,
`services/diagnostic_policy.py`, `services/prompt_readback.py`, `services/checkup_prompts.py`,
`services/evidence_bundle.py`, `services/runtime_probes.py`, `services/source_reader.py`,
`services/deploy_identity.py`, `services/self_diag_samples.py`, `handlers/checkup.py` — побайтово те же,
что в 2.58.255 (diff 255→257 затрагивает только `services/status_service.py` (+61, блок `random.field`),
`web/app.js` (+68, поле квантов), `web/index.html` (+13, тот же блок)).

## 4. `SD1-AC-11` — дефект F-PD2-1 закрыт, проверено живым API и RED-контролем

Код на 257 (`web/api/routes.py:730-747`): глобальная ветка `/api/config` отфильтровывает ключи
текста промпта через `prompt_access.global_resources(ctx, db_overrides).visible(key)` —
одно правило с чатовой веткой, без второго ACL.

| Роль | items | `prompts.*` | subject `prompts.checkup_system_prompt` | удержано vs admin | необъяснённых |
|---|---|---|---|---|---|
| admin (global) | 631 | 27 | **есть**, 4 596 симв., sha12 `258b12daf94a` | — | — |
| moderator (global) | 582 | **0** | **нет** | 49 = 22 secret + 27 prompt-text | 0 |
| user (global) | 578 | **0** | **нет** | 53 = 22 secret + 31 prompt-text | 0 |
| moderator (чат) | 568 | **0** | **нет** | 4 контент-ключа (`character.*`, `style.policy`) видны по дефолтной матрице | 0 |
| user (чат) | — | — | **403 «нет доступа к чату»** | — | — |
| admin (чат) | 631 | 27 | есть | — | — |

Отдельно проверены negative-legs: без initData / битая подпись / просроченный `auth_date` → **401**
(`missing / invalid / expired`); `/api/prompts/<key>/versions` admin **200** / moderator **403**;
`/api/speech/block/factcheck.base.single` admin **200** / moderator **403**;
`/api/access/diagnostic_policy` admin **200** / moderator и user **403**.

Дискриминирующая сила: `tests/test_selfdiag_ac11_config_uptime.py` — **7 passed** на выложенных байтах;
RED-контроль (снят guard и типизированный uptime) → падают ровно три контрактных проверки
(member, moderator, uptime), остальные четыре проходят. Скриншоты UI не содержат ни текста промптов,
ни секретных маркеров (`raw/ui-report.json` → `secret_markers`, все 0).

Остаток, который этим проходом не закрывается и не выдаётся за проверенный: legs «через tool result /
cache / metadata / prompt injection» требуют живого LLM-вызова в чате (см. §7).

## 5. `SD1-D6-12` — uptime снова число, «Обзор» показывает реальные факты

| Показатель | Значение на 257 |
|---|---|
| `runtime.uptime_seconds` (снимок) | **4859** (`int`) |
| Парная выборка: `/api/status` → self-diagnosis → `/api/status` | **5894.0 → 5894 (int) → 5894.6** |
| `started_at` | `2026-11-27T07:30:35.223977+00:00` — идентичен в обоих эндпоинтах |
| PID | `861259` == systemd `MainPID` |
| `deployed_sha` / `checkout_sha` | `9516c9125…` (совпадают), `dirty=false` |
| Источники | 26 (все `not_checked`, `declared`), `observed=0`, `missing_evidence.count=26` — честно, потому что чекап в окне не запускался |
| `code_check` | `provider=github`, `source_read_enabled=true`, `repo=Henry-Case-dev/adminbot` |
| UI «Обзор» 1440/390 | «Версия: 2.58.257 · PID: 861259 · uptime: 4859 c · runtime: python», sha, «лог-бэкенд: github · source read: включён»; 0 console/page errors |

Код: `web/api/routes.py:5040-5057` берёт типизированное значение через
`services/status_service.py:62-121` (`_parse_started_at` + `started_at_dt()`), а не вычитает ISO-строку.
RED-контроль подтверждает, что тест ловит именно этот класс ошибки (uptime = `None` → падение).

## 6. `SD1-D6-19` / `SD1-D6-20` — что реально измерено

**D6-20 — закрыто на 257.** Таблица `self_diag_samples` (v49) живая: 87 срезов за 24 ч, ровно 300-секундная
кадентность (7 подряд идущих промежутков по 300 с), `sample_source=maintenance_tick`; срезы разделены по
процессам корректно — 3 сегмента (`753466`/2.58.255, `813709`/2.58.256, `861259`/2.58.257), последний
совпадает с `MainPID`. Дельты БД/WAL/свободного места и глубина очереди измерены
(`db +72 519 680 B`, `WAL +6 530 200 B`, `free +6 364 000 256 B`, `queue 0`), ретенция 30 дней,
окно ограничено 288 точками. UI печатает «БД +69.2 МБ, WAL +6.2 МБ, свободно +5.93 ГБ · срезов: 87 ·
сегментов процессов: 3». Код: `services/self_diag_samples.py:32-36,39-63,264-318`,
тикает из существующего планировщика `services/memory_maintenance.py:179,521-526,580-590`.

**D6-19 — partial, и это не «ждём live», а честный парк.** Инциденты измерены (3 активных, 5 в окне,
разрез по 3 подсистемам, отдельная ось `errors_by_component`, `scope=job_watchdog`).

**6.1. Golden-eval на выложенном SHA выполнен (единственный штатный прогон).**
Запуск: `venv/bin/python -m scripts.record_self_diag_golden` в `/var/www/admin_bot` (тот же путь, что
в 2.58.255; новый скрипт не создавался, конфиг не менялся), один прогон под `timeout`, без рестарта и
сообщений в Telegram.

| Показатель | Значение |
|---|---|
| rc | **0** |
| длительность | **8.7 с** (в событии `duration_ms=5842`) |
| кейсы | **37/37**, failed 0, skipped 0, error 0 |
| `false_diagnosis` | **0** (список пуст) |
| `code_sha` / `dirty` | `9516c912554bb1062f62a63b6689f418c1cb5425` / `false` — **совпадает с выложенным** |
| `by_category` | known_cause 16, irrelevant_commit 3, insufficient_data 5, wrong_role 4, secret 3, negative 3, style 3 |
| Записи `mca_events` | **ровно 1**: `id=638042`, `ts=1795771814`, `self_diag_golden_run`, `component=self_diag`, `stage=golden`, `level=INFO`, `outcome=success`, `duration_ms=5842`; до прогона 638040 строк / 1 golden-событие, после — 638041 / 2 |
| Read-back из живого процесса | `golden_eval.available=true, measured=true, run_ts=1795771814, code_sha=9516c9125…`, `golden_code_matches_deployed=true`; до прогона в окне был только прогон 2.58.255 (`aa4e9098…`) |

**6.2. Что осталось и почему.** `code_checks` — `available=true, measured=false, reason=no_reads_in_window`
(в окне нет `read_source_*`: golden — это pytest-прогон, он не вызывает `read_source_code`).
`observed_vs_hypothesis` — `available=true, measured=false, runs=0, reason=no_diagnostic_runs_in_window`
(golden не порождает claims; их пишут только `checkup_triggered`/`inspect_runtime_called` с непустыми
`claims`). Гипотеза — `hypothesis_available=false`, `no_hypothesis_producer` (парк по утверждённому
контракту `evidence/d6-19-d6-20-contract-2026-11-27.md` §2.3/§7). Ноль нигде не подставляется.

**Итог по строке:** golden-лег на deployed 2.58.257 **закрыт** (это и было единственным недостающим
артефактом этой строки на 257); инциденты измерены; observed-share и code-checks остаются честно
`unknown` до первого реального диагностического прогона (чекап/inspect_runtime — отдельная продуктовая
запись, в это задание не входила), а hypothesis не имеет источника по контракту. Поэтому `SD1-D6-19`
остаётся **PARTIAL** (4/5 подметрик, парк на hypothesis) — это соответствует утверждённому контракту,
а не отсутствию доказательств.

## 7. Оставшиеся `READY_FOR_LIVE` строки и почему их нельзя закрыть агентскими средствами

Проверено фактически, а не «на слово»:

| Проверка | Результат |
|---|---|
| MTProto/user-клиент в зависимостях | **нет**: единственный Telegram-клиент в `requirements.txt` — `aiogram` (Bot API); в venv нет ни `telethon`, ни `pyrogram`, ни `tdlib` |
| Поиск harness'а user-сессии по репозиторию | **нет** ни `TelegramClient`, ни `session_string`, ни `user_session`; единственное совпадение — исторический экспорт `migrate_history/2026.json` |
| Тестовый/песочный бот | **нет** ключей `TEST_BOT`/`STAGING`/`SANDBOX` в `.env`; отдельного staging-контура нет |
| In-process harness | **есть**, но другой природы: 6 тестов строят `aiogram.Update` и вызывают `feed_update` — это детерминированные пути обработчиков, не реальный входящий апдейт от человека |
| Telegram WebApp | подменяется Playwright-шимом (как и в прошлом проходе): UI-строки закрываются агентом, «живой WebView» — нет |

Следствие: бот не может писать боту, Bot API не отправляет сообщения от имени пользователя, а собственные
сообщения бота не приходят ему как апдейты. Поэтому строки, требующие реального входящего сообщения /
живого LLM-ответа, технически недоступны агенту и не выдаются за проверенные:

`SD1-AC-01`, `SD1-AC-02`, `SD1-AC-03`, `SD1-AC-09` (стилевая часть), `SD1-AC-10`, `SD1-AC-12`,
`SD1-AC-13`, `SD1-AC-14`, `SD1-AC-17`, `SD1-AC-22` (живое плечо доставки), `SD1-D5-05`, `SD1-D6-02`,
`SD1-D6-04`, `SD1-D6-06`, `SD1-D6-19` (observed-share и code-checks — нужен реальный диагностический
прогон; golden на 257 уже записан, см. §6.1), `SD1-D7-02`, `SD1-D7-03`,
`SD1-AMX-08`, `SD1-COR-LIVE-TELEGRAM`, `SD1-COR-AC-A`, `SD1-SEM-08`, `SD1-GRAL-06`.

Отдельно, не «Telegram», а другой тип недоступности:

| Строка | Что именно мешает |
|---|---|
| `SD1-AMX-06` | рендер и объяснение allow/deny проверены; «сохраняется / применяется к реальным tool calls / переживает рестарт» требует авторизованной записи настроек и рестарта сервиса |
| `SD1-D6-19` | golden-лег на 257 закрыт (§6.1). Остаток: observed-share и code-checks требуют реального диагностического прогона (чекап/inspect_runtime с claims и `read_source_*`), который пишет `mca_events`; hypothesis — парк по контракту (нет продюсера) |
| `SD1-D7-03` | требует реальных внешних отказов (права journald, Telegram admin, секрет конфигурации) и точного действия владельца |
| `SD1-AC-24` | закрывается этим артефактом по существу (read-only аудит прода + known limitations), но статус строки меняет Orchestrator/PM, не исполнитель |

## 8. Наблюдения (не блокируют строки, кандидаты в бэклог)

1. `runtime.identity_source` в живом payload пустой, а `commits_since_deploy=null`, хотя
   `local_source_verification=verified_deployed`. Причина в коде, а не в выкладке:
   `services/deploy_identity.py:1072-1079` возвращает `code` + `sources[]`, а `web/api/routes.py:5085`
   читает `identity.get("source")`. Файл `deploy_identity.py` не менялся с 2.58.252 — это pre-existing
   косметика, не регрессия 2.58.257.
2. Golden-прогон на 257 выполнен 2026-11-27T09:30:06Z и показал `code_sha=9516c9125…` (см. §6.1);
   прежнее расхождение (`aa4e9098…`) закрыто. Повторять прогон на этом же SHA не требуется: набор и код
   не менялись, а каждый прогон создаёт ещё одну запись `mca_events`.
3. Инструмент журнала в probe#3 посчитал `tracebacks` по ошибочному условию (truthy-строка) → 7167;
   показатель отброшен как дефект инструмента. По существу: 3 строки `ERROR` с момента деплоя
   (`mca_events INCIDENT` для vision-job и две базовые ошибки `anticliche_worker`), 0 `CRITICAL`,
   0 `5xx`, 0 `PromptTextDenied→500`, 0 `scope degraded`; deploy-evidence 2.58.257 фиксирует 0 traceback
   в окне деплоя.

## 9. Ограничения прохода

1. Живой чекап не запускался: `checkup_triggered=0` в окне, поэтому 26 источников честно `not_checked`,
   а observed-share/код-проверки — `measured=false`. Запускался только штатный golden-прогон (§6.1), он
   пишет одно событие `self_diag_golden_run` и не порождает claims/`read_source_*`.
2. Рестарт не выполнялся (правило задания) — restart-leg `SD1-AMX-06` остаётся.
3. Роль `user` проверена реальным участником из окружения (id не публикуется), moderator — существующим
   модератором; запись прав и «применение к реальным tool calls» не проверялись.
4. UI-скриншоты — локальный рендер выложенных байтов с реальными payload'ами прода, а не живой Telegram
   WebView; живой WebView остаётся в естественной эксплуатации (не гейт).
5. `known_secret_values()` на сервере дал 21 значение, локально (тот же `.env`) — 20; контроль
   позитивный/негативный выполнен на локальном полном наборе, сам скан payload'а — на серверном.
6. Публичный HTTP-срез `fetch_local.py` в артефакт не вошёл: ответы приходят gzip, а авторизованные
   вызовы через публичный контур стабильно медленнее loopback; все данные взяты loopback-пробами.
7. Продуктовые данные и рабочие чаты не изменялись; единственная запись в БД — стандартное событие
   golden-прогона (§6.1); на сервере не осталось ни одного файла (`TMP_LEFT=0`, `/tmp/self_diag_golden_*`
   — 0, `.pytest_cache` не изменён: mtime 2026-11-27T01:28:59Z).

## 10. Артефакты (sha256)

| Файл | Байт | sha256 |
|---|---|---|
| `raw/ast-audit.json` | 5871 | см. `sha256sums.txt` |
| `raw/ast-followup.json` | 9851 | см. `sha256sums.txt` |
| `raw/live-analysis.json` | 11042 | см. `sha256sums.txt` |
| `raw/live-probe-1.json` | 18464 | см. `sha256sums.txt` |
| `raw/live-probe-2.json` | 6837 | см. `sha256sums.txt` |
| `raw/live-probe-3.txt` | 1493 | см. `sha256sums.txt` |
| `raw/policy-summary.json` | 5065 | см. `sha256sums.txt` |
| `raw/probe-1-transcript.txt` | 17877 | см. `sha256sums.txt` |
| `raw/selfdiag-derived.json` | 6071 | см. `sha256sums.txt` |
| `raw/secret-control.json` | 721 | см. `sha256sums.txt` |
| `raw/tests-suite-332.log` | 1908 | см. `sha256sums.txt` |
| `raw/tests-validation-14.log` | 204 | см. `sha256sums.txt` |
| `raw/red-green-ac11-uptime.log` | 15550 | см. `sha256sums.txt` |
| `raw/red-green-ac21.log` | 5264 | см. `sha256sums.txt` |
| `raw/ui-access-1440.png` | 362719 | см. `sha256sums.txt` |
| `raw/ui-access-390.png` | 189483 | см. `sha256sums.txt` |
| `raw/ui-status-1440.png` | 465486 | см. `sha256sums.txt` |
| `raw/ui-status-390.png` | 196637 | см. `sha256sums.txt` |
| `raw/ui-report.json` | 11527 | см. `sha256sums.txt` |
| `raw/golden-run-2.58.257.json` | см. `sha256sums.txt` | см. `sha256sums.txt` |
| `raw/golden-run-transcript.txt` | см. `sha256sums.txt` | см. `sha256sums.txt` |
| `raw/golden-post-check.txt` | см. `sha256sums.txt` | см. `sha256sums.txt` |
| `raw/verify-tree.txt` | 188 | см. `sha256sums.txt` |
| `raw/scripts/*.py` (11 файлов) | 92 000+ | см. `sha256sums.txt` |

Полные хеши — `sha256sums.txt` рядом с этим файлом (включая сам `index.md`); таблица выше не дублирует
хеши, чтобы не расходиться с манифестом.

Команды срезов (повторяемые, read-only):
`ssh -i <key> root@<prod> bash -s < sd3_remote.sh` (probe#1), `sd3_remote2.sh` (probe#2),
`sd3_remote3.sh` (probe#3) — каждый сам удаляет свои `/var/tmp/sd3_*` и печатает `TMP_LEFT`/`GIT_DIRTY`;
локально — `git archive 9516c9125`, `pytest` на этом дереве, `ui_render.py` (Playwright/Chromium),
`ast_audit.py`, `secret_control.py`, `verify_tree.py`.

Golden-прогон (единственная продуктовая запись, штатный путь):
`ssh -i <key> root@<prod> bash -s < d619_remote.sh` → внутри `cd /var/www/admin_bot` и
`venv/bin/python -m scripts.record_self_diag_golden` (без аргументов, `PYTHONIOENCODING=utf-8`,
`PYTHONDONTWRITEBYTECODE=1`, `timeout 1200`); повторный read-only чек — `post_check_remote.sh`.

## 11. Гигиена

- На сервере после каждого сеанса: `TMP_LEFT=0`, `git status --porcelain -uno` = 0; тяжёлых операций нет
  (свободно ~44 GB), `disk audit/cleanup` не требовались — новых артефактов проход не создавал.
- После golden-прогона: `/tmp/self_diag_golden_*` — **0** (скрипт удаляет свой junit в `finally`),
  `.pytest_cache` 28K с mtime `2026-11-27T01:28:59Z` (не изменён этим прогоном), фоновых процессов
  `pytest`/`record_self_diag_golden` нет, сервис `active/running`, `NRestarts=0`, MainPID `861259`
  (без рестарта), `/healthz` 200 `2.58.257`; ревизии промпта не изменились (4, новейшая 2026-11-17,
  active `rev:5430d85134ed`).
- Локальный scratch (`tree/` 864 МБ, снапшоты payload'ов) закрывается вместе с run после сборки артефакта;
  в evidence попали только производные файлы без текстов промптов и значений секретов (проверено
  `secret_control.py`/scrub: 0 вхождений). Литералы шаблонов сканера (URI БД, заголовок авторизации,
  блок приватного ключа, URL Bot API, метка промпта) присутствуют только в коде harness'а
  `raw/scripts/ui_render.py`; счётчики совпадений по ним в `raw/ui-report.json` нулевые.
