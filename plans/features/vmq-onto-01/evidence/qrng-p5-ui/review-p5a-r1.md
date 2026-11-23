# QRNG P5A - независимое ревью r1 (IBM Quantum Platform adapter)

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 10:48 +12:00.
- Режим: product/tests не редактировались; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM; живых IBM credentials/QPU не было.
- Кандидат: branch fix/qrng-p5a-2026-11-24, base b81ec52aa4834896c8e901269e69058612ae81bf (2.58.238), tip 038ff5c3097525ccfeef0d305ffadb4eeb16c197; product candidate 4158185e9e4641185fa2c159baabd1bdf27dac12, first feature 03bdf9ad6; remote branch совпадает, worktree clean.
- Product worktree: C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-b2ad4f66.
- Source: owner input plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md sha256 9386ecca7fa5259d8ad52d06699ccbe7d638f53cab7149721984dc016410b1cb; PM map rows QAN-REC-IBM-01/02/03, intake plans/features/vmq-onto-01/evidence/qrng-p5-ui/intake-2026-11-24.md (commit 28aa92bd0); Builder evidence p5a-2026-11-24.md.

## JSON verdict

{
  "review": "QRNG P5A - IBM Quantum Platform adapter inside existing RandomSourceService / task_jobs",
  "verdict": "NEEDS_FIXES",
  "verdict_scope": "Implementation candidate only. No live QPU/account check, no deploy/release. QAN-REC-IBM-01/02/03 stay PENDING; not a VERIFIED/REVIEW binding and not a production approval.",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "tip": "038ff5c3097525ccfeef0d305ffadb4eeb16c197",
  "candidate_product": "4158185e9e4641185fa2c159baabd1bdf27dac12",
  "first_feature": "03bdf9ad6",
  "branch": "fix/qrng-p5a-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "recommended_row_status": {
    "QAN-REC-IBM-01": "PENDING",
    "QAN-REC-IBM-02": "PENDING",
    "QAN-REC-IBM-03": "PENDING"
  },
  "blockers": [
    {
      "id": "P5A-R1-F01",
      "severity": "P1",
      "class": "IN_SCOPE",
      "title": "Синхронные IAM/service/instances/backends/usage вызовы блокируют event loop (Telegram)",
      "source_refs": [
        "plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md §2 строки 49-51",
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-03 acceptance: job не блокирует обработку Telegram",
        "evidence p5a-2026-11-24.md §1: Blocking SDK-вызовы уходят в asyncio.to_thread"
      ],
      "expected": "Создание QiskitRuntimeService, instances()/backends()/usage(), job lookup и smoke не выполняются в общем asyncio loop; Telegram-обработчик не останавливается даже при медленном или зависшем IBM API.",
      "actual": "В async-методах SDK вызывается напрямую: check_access (services/mca_random_source.py:1903-1907 service, 1936 backends, 1941 usage), fetch без job_store (2078-2082), _submit_and_wait (2176-2180 service/backends), resume (2473 service). _call оборачивает только sampler.run/status/result/backend/usage, не service/instances/backends/usage. Официальный QiskitRuntimeService при instance-name резолвит CRN через list_instances() в конструкторе (source 0.52), т.е. это сетевой вызов.",
      "repro": "Temp probe (вне repo): FakeService.backends() спит 0.35 c; IbmQuantumRuntimeClient.check_access вызывается при активном heartbeat 10 ms. Результат: elapsed 0.350 c, max heartbeat gap 0.350 c, 1 gap > 100 ms. На реальном зависшем API пауза ограничена не http_timeout (10 c), а default timeout SDK/requests и может быть существенно дольше.",
      "disposition": "Блокер IBM-03. Перенести service construction, instances(), backends(), usage(), service.job() и smoke в asyncio.to_thread/anyio worker с bounded timeout; добавить тест heartbeat/no-loop-block. После фикса - re-review этого же seam-а."
    },
    {
      "id": "P5A-R1-F02",
      "severity": "P1",
      "class": "IN_SCOPE",
      "title": "Поздний результат после job_max_age и unknown job ID не попадает в durable-пул; unknown статус не разрешается запросом к IBM",
      "source_refs": [
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-03 acceptance: поздний результат попадает в durable-пул; неопределённый статус разрешается запросом к IBM, а не вторым платным job",
        "intake-2026-11-24.md §4: Поздний результат - в durable-пул / тест late->pool"
      ],
      "expected": "Если job пережил job_max_age или локальный таймаут и завершился позже, его результат один раз зачисляется в durable-пул; unknown job ID разрешается запросом к IBM (jobs/instance/time), без второго платного submit; уже принятый draw не переписывается.",
      "actual": "_wait_job при возрасте >= job_max_age ставит cursor state=expired и бросает timeout (2289-2299); TaskSupervisor закрывает durable-строку status=failed (task_supervisor.py:331-336). _recover_ibm_jobs выбирает только queued/running/interrupted (5283-5284), _ibm_skip_reason поднимает recovery только для interrupted (4820-4829). Строка failed/expired больше никогда не опрашивается. При отсутствии job ID _recover_ibm_jobs сразу закрывает строку failed/submit_uncertain (5289-5293) и не делает запрос к IBM; test_recovery_without_job_id_is_submit_uncertain (607-626) фиксирует отказ, а не разрешение статуса.",
      "repro": "Temp probe: fetch IBM с job_max_age=0.25 c и всегда-RUNNING FakeJob; row status=failed, cursor state=expired, batches=0. Затем FakeJob переведён в DONE; _recover_ibm_jobs() вернул 0, batches осталось 0, row осталась failed. Платная работа выполнена, результат потерян.",
      "disposition": "Блокер IBM-03. Добавить late-collector для terminal failed/expired строк с job ID (и без batch) + bounded запрос service.jobs для submit_uncertain; тест late->pool + no-duplicate/no-rewrite."
    },
    {
      "id": "P5A-R1-F03",
      "severity": "P1",
      "class": "IN_SCOPE",
      "title": "Реальный usage/RU-остаток QiskitRuntimeService 0.52.1 не извлекается; read-only check показывает usage=null",
      "source_refs": [
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-02 acceptance: read-only текущая очередь/остаток RU",
        "QAN-REC-IBM-03 acceptance: RU/расход-лимит",
        "plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md §2 строки 49-51"
      ],
      "expected": "Read-only проверка отдаёт фактический usage/RU из ответа IBM: limit/consumed/remaining seconds и RU, usage_limit_reached, plan; статус и IBM-карточка видят остаток RU.",
      "actual": "_ibm_usage_public (1489-1522) извлекает только legacy-ключи usage/used/used_seconds/limit/limit_seconds/remaining/remaining_seconds/period/plan. Официальный QiskitRuntimeService.usage() 0.52.1 возвращает usage_limit_seconds, usage_consumed_seconds, usage_remaining_seconds, usage_limit_ru, usage_consumed_ru, usage_remaining_ru, usage_limit_reached (официальный qiskit_runtime_service.py 0.52). Поэтому реальный dict не даёт ни одного поля, результат null. Тест test_check_access_is_read_only_and_selects_hardware (294-307) использует синтетический dict с ключами usage и limit и не проверяет контракт 0.52.1.",
      "repro": "Temp probe: _ibm_usage_public(FakeService(usage=real_0_52_shape)) -> null; client.check_access(real_shape) -> usage=null, plan=Open. Это не live-данные, а точная форма ответа официального SDK 0.52.1; live-подтверждение всё равно требуется.",
      "disposition": "Блокер IBM-02 (и cost-control IBM-03). Поддержать 0.52-ключи seconds/RU + usage_limit_reached; добавить тест на real-shape; отдавать remaining RU/seconds в check/status; не маскировать отсутствие usage зелёным."
    },
    {
      "id": "P5A-R1-F04",
      "severity": "P1",
      "class": "IN_SCOPE",
      "title": "hardware_smoke обходит daily job cap, max_inflight и durable lifecycle",
      "source_refs": [
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-03 acceptance: лимит RU/расхода и числа job на период; новые задания не создаются бесконечно",
        "QAN-REC-IBM-02 acceptance: отдельный ограниченный hardware smoke с предупреждением",
        "plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md §2 строки 49-51"
      ],
      "expected": "Платный smoke учитывается в дневном лимите job/QPU и в max_inflight (или имеет явно одобренное владельцем исключение с cooldown/singleflight), фиксируется durable-строкой и переживает рестарт; два клика не создают два QPU job.",
      "actual": "ibm_hardware_smoke (4733-4764) вызывает client.hardware_smoke без проверки _ibm_skip_reason/_ibm_jobs_today/_ibm_active_jobs; job не пишется в task_jobs (нет recovery/лимита/учёта usage). Нет cooldown/singleflight: повторный клик запускает ещё один платный job.",
      "repro": "Temp probe: max_jobs_per_day=1, max_inflight=1, одна completed IBM-строка за сегодня; _ibm_skip_reason()=daily_job_limit; ibm_hardware_smoke(shots=256) всё равно вернул healthy=true с job_id=SMOKE1 (реальный вызов sampler.run в фейке). Durable-строки для smoke нет.",
      "disposition": "Блокер IBM-03 (cost/idempotency). Записывать smoke в task_jobs (kind random.ibm_smoke или отдельный cursor) либо как минимум проверять daily cap/inflight, singleflight/cooldown и учитывать usage; явное предупреждение и bounded shots сохранить; тест cap/fence/restart."
    }
  ],
  "nonblocking": [
    {
      "id": "P5A-R1-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "F8 provenance note содержит неверный Settings 472->924",
      "repro": "tests/fixtures/round1025/f8_baseline.json и catalog_baseline.json _provenance_note: Settings 472->924; фактически len(dataclasses.fields(Settings))=477, тест test_param_catalog.py пин 477.",
      "expected": "Note и evidence §1 совпадают: Settings 472->477.",
      "actual": "Число 924 не выводится ни из фактического Settings, ни из пайплайна; count-пины REGISTRY 659/delta 258/GROUPS 121/TAB 119/23 при этом верны.",
      "disposition": "Doc-only reissue note; не влияет на runtime/acceptance. Исправить при следующем F8 reissue."
    },
    {
      "id": "P5A-R1-N02",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Evidence §3 говорит 23/23 новых теста, фактически 25",
      "repro": "p5a-2026-11-24.md §2: 25 passed; §3 RED/GREEN: 23/23. Файл tests/test_qrng_p5_ibm_adapter.py содержит 25 тестов; независимый прогон 25 passed.",
      "expected": "Одно число во всём evidence.",
      "actual": "Расхождение 23 vs 25; на выводы не влияет.",
      "disposition": "Doc-only."
    },
    {
      "id": "P5A-R1-N03",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "instance/region/channel каталога классифицированы SECRET_VALUE из-за категории keys",
      "repro": "services/param_catalog.py:3966-3991 задают sensitivity=SENSITIVITY_SECRET для всех пяти IBM keys-полей; ParamSpec.resolved_sensitivity -> SECRET_VALUE; services/settings_view.py:175-193 для protected делает value_exposed=False. Тест test_param_catalog проверяет только spec.secret=False, но не resolved_sensitivity/settings_view.",
      "expected": "UI-07 показывает владельцу действующие instance/region/channel (не секреты), а key/CRN - маской.",
      "actual": "Фактические значения instance/region/channel не экспонируются generic settings view как value; secret-строки F8 41->46 считают их секретами. Для P5A это не ломает backend, но UI-07 придётся читать defaults/check DTO или менять категорию/семантику.",
      "disposition": "UI-07 constraint/backlog; не блокер P5A, т.к. web/UI в кандидате не менялись."
    },
    {
      "id": "P5A-R1-N04",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "PRNG-trap тест не различает тракт",
      "repro": "tests/test_qrng_p5_ibm_adapter.py:444-454 monkeypatch mrs.random.Random; IBM-секция mca_random_source.py не использует random/secrets/numpy (grep по 1219-2600: только строка random.ibm.job). Тест проходит и без реального запрета PRNG.",
      "expected": "Трап, который падает при добавлении random/secrets/seed-expansion в IBM extraction.",
      "actual": "Слабый статический trap; отдельного дефекта нет.",
      "disposition": "Усилить тест при следующем касании; не блокер."
    }
  ],
  "not_verified": [
    "Нет живых IBM credentials/QPU: read-only check, hardware smoke, реальные bits, usage/RU, refill->batch->draw, restart attach, fallback IBM->ANU не проверены.",
    "qiskit-ibm-runtime==0.52.1 не установлен в локальном Python; API/Sampler/signatures сверены по официальному исходнику 0.52 (QiskitRuntimeService.backends(instance=...), instances() dict crn/name/plan, usage() keys, RuntimeJobV2.backend() Backend|None, SamplerV2.run(shots=)), но production import/install/размер образа не проверены.",
    "Production/deploy/SSH не выполнялись; deployed SHA/effective config/статус в проде не проверялись.",
    "UI-06/UI-07 и TMA не входят в P5A; web/UI не менялись, поэтому Playwright/Browser Use visual gate к этому кандидату неприменим. Реальная IBM-карточка/состояния - P5B/UI-07.",
    "286/395/29 заявленные прогоны полностью не воспроизводились; независимо прогнаны 25 P5, 212 по F8/param/p1/p2/p3 и 27/28 webapp/IA. Pre-existing test_ia_inventory::test_no_orphan_tabs падает и на base b81ec52aa: в web/app.js нет var MODULES = (base и tip 0 вхождений), web не менялся; это не регрессия P5A.",
    "F8 counts проверены точечно: REGISTRY 659, GROUPS 121, _TAB_BY_GROUP 119, TAB_RULES 23, delta 258, Settings 477, secret_setting_specs 46; gen_param_registry --check OK."
  ],
  "scope": {
    "product_files": [
      "services/mca_random_source.py",
      "services/param_catalog.py",
      "services/status_service.py",
      "services/output_projection.py",
      "config/settings.py",
      "requirements.txt"
    ],
    "test_files": [
      "tests/test_qrng_p5_ibm_adapter.py (+25)",
      "count/F8/param/status fixtures and pins (no weakened assertions found in sampled diffs)"
    ],
    "tooling": ["tools/_qrng_p5_reissue_f8.py (F8 reissue helper)"],
    "no_ddl_migrations": true,
    "no_web_ui_changes": true,
    "no_new_qrng_service_scheduler_reserve": true,
    "unified_reply_untouched": true,
    "owner_values_history": "candidate does not rewrite owner values; no new writes outside existing random reserve/task_jobs"
  },
  "commands": [
    {"cmd": "git rev-parse HEAD / origin branch / status", "result": "038ff5c30 == origin/fix/qrng-p5a-2026-11-24; worktree clean"},
    {"cmd": "py -3 -m py_compile <changed product/test/tool files>", "result": "rc 0"},
    {"cmd": "git diff --check b81ec52aa..038ff5c30", "result": "rc 0"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "25 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_webapp_api.py::TestParamPermissionFlagsApi tests/test_webapp_parity_smoke.py tests/test_ia_inventory_round1025.py -q", "result": "27 passed, 1 failed - pre-existing test_no_orphan_tabs (no var MODULES = in base and tip; web unchanged)"},
    {"cmd": "py -3 tools/gen_param_registry_round1025.py --check", "result": "CHECK OK: реестр 659 == REGISTRY, TSV/map идемпотентны"},
    {"cmd": "counts probe", "result": "REGISTRY 659 / GROUPS 121 / TAB_BY_GROUP 119 / TAB_RULES 23 / delta 258 / Settings 477 / secret_setting_specs 46"},
    {"cmd": "temp probe: real 0.52 usage shape through _ibm_usage_public/check_access", "result": "usage=null on real-shape keys; plan=Open"},
    {"cmd": "temp probe: job timeout then late DONE", "result": "row failed/expired, batches 0; _recover_ibm_jobs()=0 after DONE; batches still 0"},
    {"cmd": "temp probe: slow sync backends during check_access", "result": "max heartbeat gap 0.350 c for 0.350 c sync call"},
    {"cmd": "temp probe: daily cap reached, then ibm_hardware_smoke", "result": "_ibm_skip_reason=daily_job_limit; smoke healthy=true job_id=SMOKE1"}
  ],
  "live_blockers": [
    "Владелец: выдать API key и полный CRN через защищённые серверные поля (global admin) после их появления; пароль/ключ в evidence не писать.",
    "Production venv/образ: установить qiskit-ibm-runtime==0.52.1, проверить import/version/latency; до установки IBM честно dependency_missing.",
    "Read-only live check на реальном аккаунте: key/CRN/instance/region/backends/queue/usage/RU, ноль job, неизменный paid-job count.",
    "Один bounded hardware smoke: реальные measurement bits, job ID/backend/time/shots/usage; deposited=false; предупреждение о расходе.",
    "Live refill -> durable IBM batch -> существующий reserve/draw; ANU/LfDR запас и настройки не перезаписаны; provenance/usage записаны.",
    "Рестарт в середине job: attach/poll по ID, без повторного submit, ровно одна batch; поздний результат после timeout - в пул.",
    "Fallback IBM->ANU при quota/no-QPU/лимите; отсутствие скрытого PRNG; active job fence; дневные лимиты и smoke-учёт.",
    "UI-07 (вне P5A): реальная IBM-карточка, read-only check/smoke, состояния/job-ы/usage, mobile; UI-06 уже APPROVED отдельно."
  ],
  "rfl": [
    "RFL-P5A-1: no live IBM account/QPU in this review; all row live criteria remain external.",
    "RFL-P5A-2: local package absent; official 0.52.1 source/docs used for signatures; production install is a release prerequisite.",
    "RFL-P5A-3: F8 note Settings 924 and evidence 23/25 are doc-only residuals; actual counts/pins are consistent.",
    "RFL-P5A-4: pre-existing IA test failure is base-bound and unrelated; do not attribute to P5A.",
    "RFL-P5A-5: no new QRNG service/scheduler/reserve/DDL; adapter lives in existing mca_random_source + task_jobs, web/UR untouched.",
    "RFL-P5A-6: P5A does not close UI-06/UI-07 or the QRNG epic; IBM rows remain PENDING until fixes + live proof."
  ],
  "next_action": "Return to Builder with blockers P5A-R1-F01..F04; re-review exact changed seams + new regression tests (usage real-shape, late/unknown result, event-loop non-blocking, smoke cap/durable). Only after that may PM bind IBM-01/02 to REVIEW (live still pending) and IBM-03 to REVIEW after F02/F04; VERIFIED requires live account check + real QPU smoke/refill/restart/fallback. No review-to-VERIFIED on fake/simulation."
}

## 1. Что проверено

- Scope: изменения только в существующем QRNG-контуре (mca_random_source.py), существующих settings/param/status/output_projection, requirements и тестах/F8-фикстурах. Нового QRNG-сервиса/планировщика/store, DDL/миграций, web/UI, Unified Reply нет. git diff --name-status b81ec52aa..038ff5c30 не содержит pg_db.py, migrations, web/.
- Адаптер: канал ibm_quantum_platform, instance open-instance/CRN, region us-east, раздельные key/CRN; auto-QPU из фактического списка backend-ов; SamplerV2(mode=backend) + ISA transpile + batch shots (job/batch, не session); отказ simulator/quasi_dists/counts/statevector; структурная проверка bitstrings; cross-shot von Neumann debias с bias-статистикой; provenance с job/backend/shots/bits/usage/is_simulator=false; lazy import с dependency_missing.
- Async/idempotency: существующий TaskJobStore/task_jobs kind random.ibm_job, состояния pending/submitted/queued/running/completed/failed/cancelled/expired в cursor; restart attach/poll по ID; active job fence; поздний результат - дефект F02; дневные лимиты (job/QPU/inflight) для refill есть, smoke обходит F04; quota/no-QPU -> существующая ANU/LfDR цепочка; ANU/LfDR reserve не перезаписывается; auth blocker снимается при смене key/CRN (fingerprint).
- Security: key/CRN зарегистрированы в output_projection; status/provenance не содержат key/CRN (CRN fingerprint); _clean_error_text + log_ring.sanitize маскируют CRN в ошибке (независимый probe: CRN заменён на ***); RBAC существующего POST /api/random/test; GET /api/status не отдаёт секретов.
- Tests: 25 новых прочитаны построчно; assertions не ослаблены; fake-only честно не заявляет live QPU, но F03 показывает fake-схему usage, не совпадающую с 0.52.1. F8 count-пины/фикстуры обновлены; sampled diffs - только count/hash, без ослабления.
- F8/registry: 659/121/119/23, delta 258, Settings 477, secret-строк 46; gen_param_registry --check OK. Заметка с 924 - N01.

## 2. Blockers (детали)

### P5A-R1-F01 - event-loop blocking
См. JSON. Ключевое: _call оборачивает не всё; check_access и fetch вызывают service/instances/backends/usage синхронно. Официальный QiskitRuntimeService.__init__ при instance-name делает list_instances() (сеть), т.е. block начинается уже в конструкторе. Для Telegram это прямой запрет из owner input §2; evidence §1 утверждает обратное. Temp probe: 0.35 c SDK -> 0.35 c heartbeat gap. Исправление - to_thread/anyio + тест; не менять семантику read-only.

### P5A-R1-F02 - late/unknown result
См. JSON. _recover_ibm_jobs не смотрит terminal failed/expired; submit_uncertain сразу закрывается без запроса к IBM. Это ровно те acceptance-клаузы, которые не покрыты тестами; intake §6 требует late->pool. Temp probe воспроизвёл потерю paid job: timeout -> row failed, DONE позже -> recovery 0, batch 0.

### P5A-R1-F03 - usage/RU
Официальный 0.52.1 source: usage() возвращает usage_limit_seconds/usage_consumed_seconds/usage_remaining_seconds/usage_limit_ru/usage_consumed_ru/usage_remaining_ru/usage_limit_reached; _ibm_usage_public их не знает. Temp probe: real-shape -> null; check_access usage null. Тест использует искусственный dict с usage и limit. Без этого read-only проверка не выполняет IBM-02 остаток RU.

### P5A-R1-F04 - smoke вне лимитов
См. JSON. ibm_hardware_smoke - платный QPU job, но не проходит _ibm_skip_reason, не пишется в task_jobs, не учитывается в usage и не имеет singleflight/cooldown. Temp probe: cap уже достигнут (daily_job_limit), smoke всё равно healthy/job SMOKE1. Это нарушает IBM-03 число job на период / без бесконечных повторных заданий и лишает restart-recovery.

## 3. Nonblocking / backlog

- N01: F8 note Settings 472->924; фактически 477; runtime не затронут.
- N02: evidence 23/23 vs 25; doc-only.
- N03: instance/region/channel под категорией keys получают SECRET_VALUE; generic settings view не покажет значения; UI-07 должен использовать defaults/check DTO или изменить семантику. P5A backend не блокирует.
- N04: test_no_prng_in_tract monkeypatch random.Random не различает IBM-тракт (в нём нет random/secrets/numpy); слабый trap, не дефект.
- Pre-existing: test_ia_inventory_round1025.py::TestIaMapCoverage::test_no_orphan_tabs падает на base и tip из-за отсутствия var MODULES = в web/app.js; web не менялся; не регрессия P5A. Evidence §3 уже фиксирует это.

## 4. Row status / что осталось

- QAN-REC-IBM-01: PENDING. Ядро адаптера/Sampler/provenance/debias реализовано, но live account/QPU proof отсутствует; F01/F04 - cross-cutting; после фиксов можно REVIEW, VERIFIED только после live.
- QAN-REC-IBM-02: PENDING. F03 (usage/RU) должен быть исправлен; live read-only check + bounded smoke; UI-07 отдельно.
- QAN-REC-IBM-03: PENDING. F01/F02/F04; live restart/no-resubmit, late result, caps/fallback.
- QAN-REC-UI-06: отдельное APPROVED (review-ui06-r1.md), P5A его не переоткрывает; UI-07 PENDING.
- VERIFIED сейчас невозможен ни по одной IBM-строке; REVIEW - только после исправления блокеров и повторного review этого seam-а, не по текущему кандидату.

### Live evidence remaining (exact)
1. qiskit-ibm-runtime==0.52.1 установлен в production venv/образ; import/version/latency; без пакета - честный dependency_missing, ANU/LfDR работают.
2. Owner key/CRN внесены через защищённые поля (global admin); effective config = PG, env только fallback; значения не перезаписаны.
3. Read-only check реального аккаунта: key/CRN/instance/region/backends/queue/usage/RU; ноль созданных job; paid-job count до/после совпадает.
4. Один bounded hardware smoke: реальные bits, job ID/backend/time/shots/usage, deposited=false; предупреждение о расходе; shot cap.
5. Live refill IBM -> mca_random_batches (provider IBM, external_ref) -> существующий reserve/draw; ANU/LfDR запас/настройки не перезаписаны; provenance/usage.
6. Рестарт в середине QPU job: attach/poll по ID, no resubmit, ровно одна batch; поздний результат после timeout -> durable pool, без rewrite draw.
7. Квота/лимит/no-QPU -> fallback ANU/LfDR; active job fence; smoke учитывается в лимитах; скрытого PRNG нет.
8. UI-07: реальная IBM-карточка, read-only check/smoke, job/usage состояния, mobile; UI-06 уже APPROVED. P5A не заявляет UI.

## 5. Границы

- Никаких SSH/deploy/prod/LLM/release; production и реальный IBM аккаунт не трогались. Все temp probes - вне repo, удалены; в артефакте только команды/результаты.
- Visual gate не применялся: web/UI в diff отсутствуют. UI-06/07 - отдельные лейны.
- Этот artifact - verdict, не изменение карты; row statuses остаются PM/Orchestrator.

## 6. Итог

NEEDS_FIXES. Кандидат содержит рабочий каркас IBM-адаптера внутри существующего контура (SamplerV2, structural validation, debias, provenance, durable task_jobs, failover, secret hygiene), но четыре IN_SCOPE дефекта не позволяют перевести IBM-строки в REVIEW: блокировка event loop (F01), потеря позднего/unknown результата (F02), неверный usage/RU (F03), smoke вне лимитов/durable (F04). После их исправления и повторного review этого seam-а - REVIEW для IBM-01/02, затем IBM-03; VERIFIED только по live evidence выше. Никакого VERIFIED по симуляции/fake.
