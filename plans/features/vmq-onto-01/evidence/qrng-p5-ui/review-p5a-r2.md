# QRNG P5A r2 - независимое ревью после F01-F04

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 11:00 +12:00.
- Режим: read-only product/tests; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM. Живых IBM credentials/QPU не было.
- Reviewed r1 base: 038ff5c3097525ccfeef0d305ffadb4eeb16c197. Tip: c4392dd8cbd886b45ea465f001e10f1e7af60e4d. Product: 6fe26b9ee. Branch fix/qrng-p5a-2026-11-24, remote совпадает, worktree clean.
- Previous verdict: eab59907c NEEDS_FIXES (F01 async SDK, F02 late/uncertain result, F03 real usage schema, F04 smoke caps/durable).
- Source: plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md sha256 9386ecca7fa5259d8ad52d06699ccbe7d638f53cab7149721984dc016410b1cb; map QAN-REC-IBM-01/02/03; evidence p5a-2026-11-24.md (r2).

## JSON verdict

{
  "review": "QRNG P5A r2 - corrective F01-F04",
  "verdict": "NEEDS_FIXES",
  "verdict_scope": "Implementation candidate only. F01 and F04 are closed; F03 core mapping is closed; F02 remains partially open in the production path. No live QPU/account proof, no deploy/release. IBM rows stay PENDING.",
  "base": "038ff5c3097525ccfeef0d305ffadb4eeb16c197",
  "tip": "c4392dd8cbd886b45ea465f001e10f1e7af60e4d",
  "candidate_product": "6fe26b9ee",
  "branch": "fix/qrng-p5a-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "resolved": ["P5A-R1-F01", "P5A-R1-F04"],
  "partially_resolved": ["P5A-R1-F02", "P5A-R1-F03"],
  "recommended_row_status": {
    "QAN-REC-IBM-01": "PENDING",
    "QAN-REC-IBM-02": "PENDING",
    "QAN-REC-IBM-03": "PENDING"
  },
  "blockers": [
    {
      "id": "P5A-R1-F02",
      "severity": "P1",
      "class": "IN_SCOPE",
      "status": "OPEN_PARTIAL",
      "title": "Recovery failed/expired не запускается в рабочем refill-пути и не fencing-ует новый платный job; max_inflight=1 обходится",
      "source_refs": [
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-03: поздний результат в durable-пул; не создавать лишние оплачиваемые задания; max_inflight/лимиты",
        "intake-2026-11-24.md §4: поздний результат - в durable-пул; no duplicate paid jobs"
      ],
      "expected": "После timeout/local expired строка с сохранённым IBM job ID или job_tag автоматически попадает в recovery в рабочем цикле (не только на старте процесса); пока идёт recovery, новый IBM submit запрещён (max_inflight=1), а поздний DONE зачисляется ровно один раз.",
      "actual": "_recover_ibm_jobs теперь включает queued/running/interrupted/failed/expired (5464-5484), но вызывается только из startup (5626) и из _ibm_skip_reason при наличии active interrupted (5020). В refill_if_needed/периодическом пути вызова нет. _ibm_active_jobs (5344-5348) и job_store.active() (TaskJobStore, queued/running) не считают failed/expired; _ibm_recovering не проверяется в _ibm_skip_reason/_run_durable. Поэтому recovery-задача может опрашивать старый job, а следующий refill в это же время отправляет новый платный job.",
      "repro": "Temp probe: failed/expired row LATE1 (IBM job RUNNING), _recover_ibm_jobs() -> started=1, _ibm_recovering=[LATE1]; затем refill_if_needed(force=True) -> provider=ibm_quantum, status=completed, sampler_calls=1, new batch=1; rows: LATE1 failed + NEW1 completed. То есть два IBM job при max_inflight=1, старый поздний результат не зачислен. Второй probe без ручного recovery: refill после failed-row сразу отправляет новый IBM job, batches старого = 0.",
      "disposition": "Блокер IBM-03. (1) вызывать recovery из refill/фонового цикла; (2) при старте recovery помечать строку как active/claim или включать _ibm_recovering/незавершённые failed/expired в fence max_inflight; (3) тест: recovery + параллельный refill -> 0 новых sampler.run; поздний DONE -> один batch; max_inflight=1."
    }
  ],
  "nonblocking": [
    {
      "id": "P5A-R2-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "Status RU/seconds теряется после успешного refill/smoke: полный usage замещается только usage_seconds",
      "repro": "_ibm_check_access сохраняет full usage (590 RU); затем _do_ibm_refill/_run_ibm_smoke вызывает _note_ibm_success(usage={'usage_seconds':...}) (5282, 4946), а _note_ibm_success ставит usage вместо старого (3878). status_service.py:614-620 читает snap['ibm_usage']; после refill там нет usage_remaining_ru -> ibm_usage_remaining_ru=None.",
      "expected": "Последний известный usage/RU сохраняется или мержится; status не теряет остаток RU после обычного refill/smoke.",
      "actual": "После check status полный; после refill/smoke только usage_seconds, flat RU None. Check можно повторить, но обычный статус теряет значение.",
      "disposition": "F03 core mapping закрыт; это status-retention residual. Исправить merge или отдельный last_usage; не блокирует live read-only check."
    },
    {
      "id": "P5A-R1-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "F8 provenance note по-прежнему содержит Settings 472->924",
      "repro": "tests/fixtures/round1025/f8_baseline.json и catalog_baseline.json; фактически Settings 477, тест пин 477. F8 counts 659/121/119/23/delta 258 верны.",
      "expected": "Note: Settings 472->477.",
      "actual": "924 не выводится из кода; doc-only.",
      "disposition": "Doc reissue; не влияет на runtime."
    },
    {
      "id": "P5A-R1-N02",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Evidence r2 смешивает старые 23/23, 395/395 с новыми 34/367",
      "repro": "p5a-2026-11-24.md §2: 34/367; §3 RED/GREEN: 23/23, 395/395. Фактически file 34 tests; независимо 34 passed.",
      "expected": "Одно актуальное число.",
      "actual": "Doc-only inconsistency; на выводы не влияет.",
      "disposition": "Doc fix."
    },
    {
      "id": "P5A-R1-N03",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "instance/region/channel остаются SECRET_VALUE из-за категории keys",
      "repro": "services/param_catalog.py IBM-поля; ParamSpec.resolved_sensitivity -> SECRET_VALUE; settings_view protected -> value_exposed=False. UI-07 должен читать defaults/check DTO или менять семантику.",
      "expected": "Владелец видит instance/region/channel; key/CRN - маска.",
      "actual": "Backend P5A не ломается; UI-07 constraint.",
      "disposition": "UI-07/backlog."
    },
    {
      "id": "P5A-R1-N04",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "test_no_prng_in_tract всё ещё не различает IBM-тракт",
      "repro": "tests/test_qrng_p5_ibm_adapter.py monkeypatch random.Random; IBM-секция не использует random/secrets/numpy. Тест проходит без реального запрета.",
      "expected": "Трап на добавление random/secrets/seed-expansion в extraction.",
      "actual": "Слабый trap; отдельного дефекта нет.",
      "disposition": "Усилить при следующем касании."
    }
  ],
  "not_verified": [
    "Нет живых IBM credentials/QPU: read-only check, bounded smoke, реальные bits, usage/RU, refill->pool->draw, restart/no-resubmit, late result, fallback IBM->ANU не проверены.",
    "qiskit-ibm-runtime==0.52.1 не установлен локально; официальные сигнатуры 0.52 проверены по source (service/backends/instances/usage/job_tags/job.backend); production import/install не проверены.",
    "Production/deploy/SSH не выполнялись; deployed SHA/effective config не проверялись.",
    "UI-06/UI-07 не входят в P5A; web/UI не менялись, visual gate неприменим.",
    "Заявленные 34/367/29: независимо 34 P5, 212 F8/param/p1/p2/p3, 29 F8; 367 полностью не перезапускался. Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base и tip (нет var MODULES = в web/app.js; web не менялся).",
    "F8 counts: REGISTRY 659, GROUPS 121, TAB_BY_GROUP 119, TAB_RULES 23, delta 258, Settings 477; gen_param_registry --check OK."
  ],
  "scope": {
    "product_files": ["services/mca_random_source.py", "services/status_service.py"],
    "test_files": ["tests/test_qrng_p5_ibm_adapter.py"],
    "evidence_files": ["plans/features/vmq-onto-01/evidence/qrng-p5-ui/p5a-2026-11-24.md"],
    "no_ddl_migrations": true,
    "no_web_ui_changes": true,
    "no_new_qrng_service_scheduler_reserve": true,
    "unified_reply_untouched": true
  },
  "commands": [
    {"cmd": "git rev-parse HEAD / origin / status", "result": "c4392dd8c == origin/fix/qrng-p5a-2026-11-24; clean"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "34 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py -q", "result": "29 passed"},
    {"cmd": "py_compile changed files", "result": "rc 0"},
    {"cmd": "git diff --check 038ff5c30..c4392dd8c", "result": "rc 0"},
    {"cmd": "gen_param_registry_round1025.py --check", "result": "CHECK OK 659"},
    {"cmd": "temp probe F01 check_access slow backends 0.35 c", "result": "max heartbeat gap 0.02 c; F01 closed"},
    {"cmd": "temp probe F02 recovery+refill", "result": "_ibm_recovering=[LATE1]; refill submitted NEW1, sampler_calls=1, two IBM jobs at max_inflight=1; old LATE1 still failed"},
    {"cmd": "temp probe F02 refill without recovery", "result": "new IBM job submitted, old batch 0"},
    {"cmd": "temp probe F03 usage retention", "result": "after check full usage 590 RU; after _note_ibm_success(usage_seconds) only usage_seconds; flat RU would be None"}
  ],
  "live_blockers": [
    "Owner: API key + full CRN через защищённые поля; не писать в evidence.",
    "Production venv/образ: qiskit-ibm-runtime==0.52.1 install + import/version/latency; без пакета dependency_missing.",
    "Read-only live check: key/CRN/instance/region/backends/queue/usage/RU, ноль job, paid-job count неизменен.",
    "Bounded hardware smoke: реальные bits, job ID/backend/time/shots/usage, deposited=false.",
    "Live refill -> durable IBM batch -> reserve/draw; ANU/LfDR не перезаписаны; provenance/usage.",
    "Restart mid-job: attach/poll no resubmit; late result once; F02 fence: recovery + refill -> no second paid job, max_inflight=1.",
    "Fallback IBM->ANU quota/no-QPU/limit; no hidden PRNG.",
    "UI-07: real IBM card, read-only check/smoke, usage/jobs states, mobile; UI-06 approved separately."
  ],
  "rfl": [
    "RFL-P5A2-1: F01 closed (all SDK paths async); F04 closed (smoke durable/caps/singleflight); F03 core usage mapping closed, status retention residual N01.",
    "RFL-P5A2-2: F02 partial: recovery function covers failed/expired and job_tag, but production refill does not call it and recovery is not fenced; max_inflight can be exceeded while late recovery is polling.",
    "RFL-P5A2-3: no live account/QPU; no VERIFIED on fake/simulation.",
    "RFL-P5A2-4: F8/param counts unchanged; only 4 files in diff.",
    "RFL-P5A2-5: pre-existing IA test failure is base-bound; not P5A."
  ],
  "next_action": "Fix F02 fence/trigger (call recovery from refill/background; claim failed/expired rows; include recovering in max_inflight) and add a test that recovery + refill yields zero new sampler.run; then re-review only the F02 seam. Optionally merge usage retention. IBM rows remain PENDING; after fix may be REVIEW, VERIFIED only after live evidence."
}
## 1. Что закрыто

- F01: все qiskit-вызовы в adapter переведены на async `_service`/`_instances`/`_backends`/`_backend_infos` и `_call`/`asyncio.to_thread`; probe check_access со slow backends 0.35 c дал max heartbeat gap 0.02 c. Sync SDK в async-путях не найдено; `_extract_bitstrings`/debias/pack остаются CPU-работой (не ожидание IBM).
- F04: smoke идёт через `_run_durable`/task_jobs с purpose=smoke, deposit=None; daily jobs/QPU, max_inflight, cooldown/singleflight; 34 tests включают cap block, durable row no batch, concurrent one sampler, cooldown. Direct-client smoke без job_store остаётся тестовым путём; production service передаёт TaskJobStore.
- F03 core: `_ibm_usage_public` читает реальные 0.52.1 поля seconds/RU/usage_limit_reached; `status_service` отдаёт flat RU/seconds/limit_reached; real-shape test 590 RU. Остаток: status retention N01.

## 2. F02 - остаточный блокер

- Recovery-функция действительно теперь смотрит queued/running/interrupted/failed/expired и умеет attach по job ID и tag; тесты expired->DONE, submit_uncertain by ID/tag, no resubmit проходят.
- Но рабочих триггеров только два: `startup` (5626) и `_ibm_skip_reason` при active interrupted (5020). В `refill_if_needed` recovery не вызывается; периодического фонового recovery нет. После timeout в долго живущем процессе поздний job не будет опрошен.
- Fence: `_ibm_active_jobs` (5344-5348) и `job_store.active()` считают только queued/running; failed/expired и `_ibm_recovering` не входят. Пока recovery-задача опрашивает LATE1, `refill_if_needed(force=True)` отправил NEW1; sampler_calls=1, batches=1, max_inflight=1 нарушен, LATE1 остался failed. Это прямой риск второго платного job.
- Тесты r2 вызывают `_recover_ibm_jobs()` напрямую и не проверяют автоматический trigger/fence; live timeout test переводит job в DONE до recovery, а не после того, как recovery уже идёт.

## 3. F03 status retention (nonblocking)

- После `ibm_check_access` health usage полный (remaining_ru=590); после `_do_ibm_refill`/`_run_ibm_smoke` `_note_ibm_success(usage={'usage_seconds':...})` замещает usage, поэтому `status_service` flat `ibm_usage_remaining_ru` становится None (status_service.py:614-620).
- Read-only check сам возвращает RU; это не ломает F03 mapping, но обычный статус после refill теряет остаток. Исправить merge/отдельный last_usage.

## 4. Проверки и границы

- 34 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8 passed; py_compile/diff rc 0; F8 659/121/119/23; Settings 477.
- Pre-existing `test_ia_inventory::test_no_orphan_tabs` падает на base и tip из-за отсутствия `var MODULES = ` в web/app.js; web не менялся. Не регрессия P5A.
- Live IBM credentials/QPU/package отсутствуют; production/deploy/SSH/LLM не применялись. Visual gate не применялся: web/UI в diff нет.
- Temp probes вне repo удалены; artifact - только этот файл.

## 5. Row status / next

- QAN-REC-IBM-01/02/03 остаются PENDING. F01/F04 закрыты; F03 core закрыт; F02 не закрыт, поэтому IBM-03 (и общий paid-job fence) нельзя переводить в REVIEW. IBM-01/02 близки к REVIEW после исправления F02, но текущий кандидат содержит общий lifecycle-дефект.
- После fix: повторный review только F02 seam (trigger+fence), затем REVIEW для IBM-01/02/03; VERIFIED только после live check, bounded smoke, refill->pool->draw, restart/no-resubmit, late result, fallback, package install. Никакого VERIFIED по fake/симуляции.
