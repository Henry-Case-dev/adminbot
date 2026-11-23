# QRNG P5A r3 - независимое ревью F02 corrective

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 11:12 +12:00.
- Режим: read-only product/tests; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM. Живых IBM credentials/QPU не было.
- Reviewed r2 base: c4392dd8cbd886b45ea465f001e10f1e7af60e4d. Tip: c679d80605d2b06fe0ad738c0fb22191a2d7b61f. Product: 3a828e575. Branch fix/qrng-p5a-2026-11-24, remote совпадает, worktree clean.
- Previous: 5edec2c0a NEEDS_FIXES (F02 recovery trigger/fence; N01 status RU).
- Source: owner input 2026-11-24-qrng-ibm-p5-ui-correction.md; map QAN-REC-IBM-01/02/03; evidence p5a-2026-11-24.md (r3).

## JSON verdict

{
  "review": "QRNG P5A r3 - F02 recovery scheduling and paid-job fence",
  "verdict": "NEEDS_FIXES",
  "verdict_scope": "Implementation candidate only. Recovery trigger is fixed; the paid-job fence is not atomic and over-fences old-config rows. No live QPU/account proof, no deploy/release. IBM rows stay PENDING.",
  "base": "c4392dd8cbd886b45ea465f001e10f1e7af60e4d",
  "tip": "c679d80605d2b06fe0ad738c0fb22191a2d7b61f",
  "candidate_product": "3a828e575",
  "branch": "fix/qrng-p5a-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "resolved": ["P5A-R1-F01", "P5A-R1-F03-core", "P5A-R1-F04", "P5A-R2-N01"],
  "partially_resolved": ["P5A-R1-F02"],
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
      "status": "OPEN",
      "title": "Paid-job fence не атомарен: проверка до sup.run, а не резервирование; два concurrent submit проходят при max_inflight=1",
      "source_refs": [
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-03: max_inflight/лимиты; без лишних оплачиваемых job",
        "intake-2026-11-24.md §4: no duplicate paid jobs"
      ],
      "expected": "Проверка/резервирование IBM-слота и submit атомарны (одна транзакция/уникальный активный слот); при max_inflight=1 второй concurrent submit невозможен, независимо от account/config/coalesce key.",
      "actual": "_run_durable сначала делает active()-guard и fence() (2183-2195), затем вызывает sup.run(), который enqueue/run выполняет уже после проверки. Fence-состояние не резервируется; TaskSupervisor.run допускает разные coalesce_key и max_concurrent=16. Два fetch с разными account_key/config_fp одновременно проходят fence и оба вызывают sampler.run. Fence не находится непосредственно перед paid submit и не защищён DB-локом/unique active-слотом.",
      "repro": "Temp probe с barrier-supervisor (оба вызова проходят fence до coro_factory): два concurrent client.fetch(... job_store, supervisor=barrier, account_key=a/b, config_fp=a/b) -> fetch_results [4,4], sampler_calls=2, samplers=2 при max_inflight=1. В production TaskSupervisor.run также имеет await enqueue/mark до coro_factory; разные coalesce/аккаунты не сериализуются. Recovery+refill fence из r2 проходит; race двух независимых submit остаётся.",
      "disposition": "Блокер IBM-03. Резервировать IBM-слот атомарно (DB unique/partial index или транзакционный claim active row) до sampler.run; проверять fence внутри _job непосредственно перед submit и исключать собственную строку; тест: два concurrent fetch/smoke/refill при max_inflight=1 -> ровно один sampler.run."
    },
    {
      "id": "P5A-R3-F01",
      "severity": "P1",
      "class": "IN_SCOPE",
      "status": "NEW",
      "title": "Unresolved failed/expired строка старой конфигурации fencing-ует новые key/CRN на 24 часа",
      "source_refs": [
        "QAN-REC-IBM-03: recovery/конфигурационная изоляция; credential change не должен блокировать новый конфиг",
        "QAN-REC-IBM-01/03: auth blocker clears after key/CRN change (r1 test)"
      ],
      "expected": "После смены key/CRN старые unresolved/config_changed строки остаются quarantined и не считаются in-flight для нового конфига; новый IBM может пройти check/refill, старый batch не расходуется.",
      "actual": "_ibm_row_unresolved (5372-5384) не сравнивает cursor.config_fp с текущим; _ibm_active_jobs (5386-5402) включает failed/expired строку со state=submitted/expired и job ID, даже если _recover_ibm_jobs пометил её config_changed (5525-5530). _ibm_inflight_count >=1 -> _ibm_skip_reason job_in_progress; строка живёт в since=24h (5531-5540).",
      "repro": "Temp probe: DB row failed reason expired, cursor job LATE1 state=submitted config_fp=old-config-fp; текущий key новый. refill_if_needed(force=True) -> IBM attempt skipped job_in_progress, result completed via lfdr, sampler_calls=0; row после recovery status=failed reason=config_changed, cursor still submitted. Новый IBM недоступен до 24h/ручной очистки.",
      "disposition": "Блокер credential-rotation/IBM-03. В _ibm_active_jobs/_ibm_row_unresolved исключать строки с nonempty cursor.config_fp != current fingerprint (quarantine) или очищать cursor при config_changed; тест: old-config unresolved row + new key -> no job_in_progress, old batch not spent, new submit allowed by policy."
    }
  ],
  "nonblocking": [
    {
      "id": "P5A-R1-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "F8 provenance note Settings 472->924",
      "repro": "tests/fixtures/round1025/f8_baseline.json / catalog_baseline.json; фактически Settings 477. F8 counts 659/121/119/23/delta 258 верны.",
      "expected": "Settings 472->477.",
      "actual": "924 не выводится из кода; doc-only.",
      "disposition": "Doc reissue."
    },
    {
      "id": "P5A-R1-N02",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Evidence r3 всё ещё содержит старые 23/395 наряду с 36/298",
      "repro": "p5a-2026-11-24.md §2: 36/298; RED/GREEN: 23/23, 395/395. Фактически 36 tests.",
      "expected": "Одно актуальное число.",
      "actual": "Doc-only inconsistency.",
      "disposition": "Doc fix."
    },
    {
      "id": "P5A-R1-N03",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "instance/region/channel остаются SECRET_VALUE из-за категории keys",
      "repro": "param_catalog IBM-поля; settings_view protected -> value_exposed=False. UI-07 constraint.",
      "expected": "Владелец видит instance/region/channel; key/CRN маска.",
      "actual": "Backend P5A не ломается; UI-07 должен читать defaults/check DTO.",
      "disposition": "UI-07/backlog."
    },
    {
      "id": "P5A-R1-N04",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "PRNG-trap test слабый",
      "repro": "monkeypatch random.Random; IBM-тракт не использует random/secrets/numpy.",
      "expected": "Трап на добавление PRNG в extraction.",
      "actual": "Тест проходит без реального запрета.",
      "disposition": "Усилить при следующем касании."
    }
  ],
  "not_verified": [
    "Нет живых IBM credentials/QPU: read-only check, smoke, реальные bits, usage/RU, refill->pool->draw, restart/no-resubmit, late result, fallback IBM->ANU не проверены.",
    "qiskit-ibm-runtime==0.52.1 не установлен локально; official signatures 0.52 проверены по source; production import/install не проверены.",
    "Production/deploy/SSH не выполнялись; deployed SHA/effective config не проверялись.",
    "UI-06/UI-07 не входят в P5A; web/UI не менялись; visual gate неприменим.",
    "36 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8 passed; 298 broad не перезапускался полностью. Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip (нет var MODULES = в web/app.js).",
    "F8 counts: 659/121/119/23, delta 258, Settings 477; gen_param_registry --check OK."
  ],
  "scope": {
    "product_files": ["services/mca_random_source.py"],
    "test_files": ["tests/test_qrng_p5_ibm_adapter.py"],
    "evidence_files": ["plans/features/vmq-onto-01/evidence/qrng-p5-ui/p5a-2026-11-24.md"],
    "no_ddl_migrations": true,
    "no_web_ui_changes": true,
    "no_new_qrng_service_scheduler_reserve": true,
    "unified_reply_untouched": true
  },
  "commands": [
    {"cmd": "git rev-parse HEAD / origin / status", "result": "c679d8060 == origin/fix/qrng-p5a-2026-11-24; clean"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "36 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py -q", "result": "29 passed"},
    {"cmd": "py_compile changed files", "result": "rc 0"},
    {"cmd": "git diff --check c4392dd8c..c679d8060", "result": "rc 0"},
    {"cmd": "gen_param_registry_round1025.py --check", "result": "CHECK OK 659"},
    {"cmd": "temp probe concurrent fetch with barrier supervisor at max_inflight=1", "result": "two fetch length=4; sampler_calls=2; samplers=2 -> fence not atomic"},
    {"cmd": "temp probe old-config unresolved row + new key", "result": "IBM skipped job_in_progress; fallback LfDR; old row failed/config_changed with cursor submitted"},
    {"cmd": "temp probe N01 partial usage merge", "result": "usage_remaining_ru=590 preserved after usage_seconds merge"}
  ],
  "live_blockers": [
    "Owner: API key + full CRN через защищённые поля; не писать в evidence.",
    "Production venv/образ: qiskit-ibm-runtime==0.52.1 install + import/version/latency; без пакета dependency_missing.",
    "Read-only live check: key/CRN/instance/region/backends/queue/usage/RU, ноль job, paid-job count неизменен.",
    "Bounded hardware smoke: реальные bits, job ID/backend/time/shots/usage, deposited=false.",
    "Live refill -> durable IBM batch -> reserve/draw; ANU/LfDR не перезаписаны; provenance/usage.",
    "Restart mid-job: attach/poll no resubmit; late result once; config rotation old row not fencing; max_inflight=1 under concurrent refill/smoke.",
    "Fallback IBM->ANU quota/no-QPU/limit; no hidden PRNG.",
    "UI-07: real IBM card/check/smoke/usage/jobs/mobile; UI-06 approved separately."
  ],
  "rfl": [
    "RFL-P5A3-1: F02 trigger fixed: refill_if_needed calls _recover_ibm_jobs; _ibm_skip_reason kicks recovery for failed/expired/submit_uncertain.",
    "RFL-P5A3-2: F02 fence remains: not atomic with sup.run; concurrent different accounts/coalesce can both submit at max_inflight=1.",
    "RFL-P5A3-3: new config rotation regression: old-config unresolved/cursor submitted row fences new key/CRN until 24h; must quarantine by config_fp.",
    "RFL-P5A3-4: F01/F03 core/F04/N01 closed; F03 status RU merge covered by test; no live proof.",
    "RFL-P5A3-5: no live account/QPU/package; no VERIFIED on fake; pre-existing IA test failure not attributable."
  ],
  "next_action": "Fix atomic IBM slot reservation (DB claim/unique active slot; fence inside _job before sampler.run) and exclude non-current config_fp rows from fence/quarantine; add concurrent fetch/smoke test -> exactly one sampler.run and config-rotation test. Then re-review only F02 seam. IBM rows remain PENDING; REVIEW after fix; VERIFIED only after live evidence."
}
## 1. Что проверено

- F02 trigger: refill_if_needed вызывает _recover_ibm_jobs до _refill_plan (5089-5097); _ibm_skip_reason вызывает recovery для active rows со status != queued/running (5024-5033); тесты test_refill_kicks_recovery_and_fences_new_submit и test_submit_uncertain_fences_new_submit проходят: sampler.calls=0, recovery LATE1, после DONE один batch.
- F02 fence: _ibm_active_jobs включает queued/running/interrupted + unresolved failed/expired с job ID/tag; _ibm_inflight_count добавляет _ibm_recovering; _ibm_submit_fence передаётся в client._run_durable/_fetch_batch/hardware_smoke; _do_ibm_refill recheck. Но проверка fence стоит до sup.run (2189-2206), а не атомарно с enqueue/submit; TaskSupervisor.run допускает разные coalesce и max_concurrent=16.
- F02 race probe: barrier-supervisor удерживает оба fetch после fence; оба проходят, sampler_calls=2 при max_inflight=1. В production TaskSupervisor.run также имеет await enqueue/mark до coro_factory; два разных account/coalesce не сериализуются.
- F02 config regression: _ibm_row_unresolved не сверяет cursor.config_fp с текущим; старый failed row config_fp=old, state=submitted/job ID остаётся active. Probe: refill -> IBM skipped job_in_progress, fallback LfDR, old row failed/config_changed, cursor submitted. Новый IBM заблокирован до 24h/ручной очистки.
- N01: _note_ibm_success мержит partial usage; probe usage_remaining_ru=590 preserved; 36 tests включают assertion.
- F01/F03/F04: код не менялся в этих seam-ах; 36 P5 passed; F01 async paths, F03 real-shape usage, F04 smoke durable/caps. F03 status RU merge N01 covered.

## 2. Tests/commands

- 36 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8 passed; py_compile/diff rc 0; F8 659/121/119/23, delta 258, Settings 477.
- 298 broad не перезапускался полностью; evidence claim.
- Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip из-за отсутствия var MODULES = в web/app.js; web не менялся; не регрессия P5A.
- Temp probes вне repo; удалены. Visual gate не применялся: web/UI в diff нет.

## 3. Rows / live

- QAN-REC-IBM-01/02/03 остаются PENDING. F02 trigger fixed, но atomic fence и config-rotation residual блокируют REVIEW; IBM-03 точно, IBM-01/02 близки после F02 atomic/config fix.
- Live remaining: qiskit-ibm-runtime==0.52.1 install/import; owner key/CRN; read-only check (ноль job, usage/RU); bounded smoke real bits; refill->pool->draw; restart/no-resubmit; late DONE once; config rotation old row не блокирует новый ключ; concurrent refill/smoke max_inflight=1; fallback IBM->ANU; UI-07. VERIFIED только после live; никакого VERIFIED по fake/симуляции.

## 4. Итог

F01, F04, F03 core и N01 закрыты. F02 trigger закрыт, но fence не атомарен (два submit при max_inflight=1) и старые config_changed rows fencing-уют новые credentials. Verdict NEEDS_FIXES; после atomic claim/config quarantine и re-review F02 seam можно REVIEW IBM-01/02/03, затем live/VERIFIED.

