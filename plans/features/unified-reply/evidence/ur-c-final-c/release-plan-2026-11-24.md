# UR-C — release plan (PM, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 19:05 +12:00 (2026-11-24 07:05Z).
Режим: планирование/rebind/deploy-binding; продукт/тесты/конфиг не менялись.
Assembly выполнен Builder, delta review APPROVED; **deploy 2.58.239 выполнен DevOps**.

Вход: binding `ur_c_final_c_bind_2026_11_24` (`a2624fe4f`, review `b80d7d961`, UR-23.6
`ac8ceb703`), карта **262 = 209 V / 53 P**, UR-C **66 = 66 V / 0 P**, PARTIAL **0**;
UR-A **15 V / 6 P**. Production **2.58.238 @ `b81ec52aa`**.

**Update 2026-11-24 (после UR-A binding):** `UR-01.7` VERIFIED (`0de3036a3`), 5 UR-A-строк
перепривязаны (`d39a0ed1c`, amendment `ur_a_dependency_scope_2026_11_24`): `UR-RES-01`,
`UR-30.1`, `UR-INTEG-MERGE` → UR-G; `UR-02.7`, `UR-PKG-PARALLEL` → UR-D. UR-A **16/16**,
карта **262 = 210 V / 52 P**. Dependency-блокер UR-C снят; release по-прежнему требует
assembly/rebind/deploy. См. §9.

**Update 2026-11-24 (RC rebind):** RC **`6123a1469`** (bump 2.58.239), evidence tip
`8bccc274`; delta review `b8e510290` **APPROVED** (version-only 32 файла/35 пинов,
merge-proof clean). 66 UR-C строк привязаны к actual RC; map `candidate_commit=6123a1469`.
Гейты: `plan 0`, `review 0`, `deploy 0`; `release 1` — только `deployed_commit` (deploy
не выполнялся). Deploy готов к predeploy approval на exact RC. См. §10.

**Update 2026-11-24 (deployed):** выложен **exact `6123a1469` / 2.58.239**; deploy evidence
`998e5c6ca` (`deploy-2026-11-25.md`, sha `05f548d0…`). Health 200 local+public, NRestarts 0,
SQLite 48/DDL 0, флаги ON; probe `output_reserve_source=ratio_fallback` (нет provider
max-output — не дефект). Map `deployed_commit=6123a1469`, `deployed_release=2.58.239`;
release gate **0**. Живой Direct-turn/`context-diagnostics` — natural-turn observation,
не release blocker. См. §11.

```json
{
  "decision": "ur_c_release_plan",
  "recorded_at": "2026-11-24",
  "release_allowed_now": true,
  "blocking": [],
  "status": "DEPLOYED",
  "deployed_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
  "deployed_version": "2.58.239",
  "deploy_evidence": {
    "commit": "998e5c6ca",
    "path": "plans/features/unified-reply/evidence/release-2.58.239/deploy-2026-11-25.md",
    "sha256": "05f548d03afff1a5d14157d754ea5190930c107c3b7d323ca7544c2ec09d2384",
    "verdict": "DEPLOY_OK"
  },
  "postdeploy_observation": {
    "live_direct_turn": false,
    "context_diagnostics_available": "unobserved",
    "reason_code_repetition": "unobserved",
    "status": "natural_turn_pending",
    "release_blocker": false
  },
  "ur_a_dependency_resolved": true,
  "ur_a_after": {"total": 16, "VERIFIED": 16, "PENDING": 0},
  "ur_a_scope_amendment": "ur_a_dependency_scope_2026_11_24",
  "ur_01_7_review": "0de3036a3",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "base_version": "2.58.238",
  "candidate_functional": "a2624fe4f0dbd0fed8fafffd77593e7c671037a2",
  "candidate_evidence": "9c6bfd0a40949dd390be38175d341c704521111f",
  "rc": "6123a1469bbfe1019d0a1ecdb65c383988444655",
  "rc_evidence_tip": "8bccc27414d95551d908fa423bcb5aca43b0cf04",
  "delta_review": {
    "commit": "b8e510290",
    "path": "plans/features/unified-reply/evidence/release-2.58.239/delta-review-r1.md",
    "sha256": "22ba7b69ceb5a5cb8b6f22aeae0afdbf816f263993d7562911247b4accd9a9ce",
    "verdict": "APPROVED"
  },
  "rebind_done": true,
  "gates": {"plan": 0, "review_UR_C": 0, "deploy_UR_C": 0, "release_UR_C": 0},
  "proposed_version": "2.58.239",
  "release_branch": "release/unified-reply-ur-c-2.58.239",
  "ddl": 0,
  "sqlite_schema": 48,
  "pg_ddl": 0,
  "qrng_ui_included": ["QAN-REC-UI-06", "QAN-REC-UI-07"],
  "qrng_ibm_p5b_included": false,
  "delivery_applicable": false,
  "deploy_ready": true,
  "deployed": true,
  "new_gates": 0,
  "owner_qa": false
}
```

## 1. Base / candidate / ancestry

| Роль | SHA | Проверка |
|---|---|---|
| Production base / rollback | `b81ec52aa` (2.58.238) | deployed; previous `f40402660` (2.58.237) |
| UR-A fix | `b9b9317c7` (+ evidence `1e9168ea8`) | предок `a2624fe4f`; review `79bd2f0ef` |
| UR-B fix | `462cf1b22` (+ evidence `33d6b0974`) | предок `a2624fe4f` |
| UR-13/13.8 | `8919a7c2e`; merge `61d54788f` | предок `a2624fe4f`; review `fe254f1d` |
| UI-21 | `8cf500325` | предок `a2624fe4f`; review `9076cf085` |
| Cluster C | `a2624fe4f`, evidence `9c6bfd0a4` | review `b80d7d961` APPROVED |
| QRNG UI-06/07 | `b52c4cec9`, `8097c0b9e` | VERIFIED preprod (QRNG map); only web/tests/evidence |

Обязательные проверки перед сборкой:

```bash
git merge-base --is-ancestor b81ec52aa a2624fe4f   # 0
git merge-base --is-ancestor b9b9317c7 a2624fe4f   # 0
git merge-base --is-ancestor 462cf1b22 a2624fe4f   # 0
git merge-base --is-ancestor 8919a7c2e a2624fe4f   # 0
git merge-base --is-ancestor 8cf500325 a2624fe4f   # 0
git diff --stat b81ec52aa..a2624fe4f               # только UR + QRNG UI, без QRNG backend
git rev-list --merges b81ec52aa..a2624fe4f         # merge-коммиты только UR-линии
```

Ветку `release/unified-reply-ur-c-2.58.239` резать от `b81ec52aa` и свести
`a2624fe4f` (ff-only допустим, base — предок). Master-линия планирования не является
release-линией: не вбирать её в кандидат целиком, переносить только явно необходимые
docs/planning-коммиты (продуктовый diff кандидата — `b81ec52aa..a2624fe4f`).

## 2. Version / content / bump (без assembly)

- **Версия: 2.58.239**, content tip `a2624fe4f`, evidence `9c6bfd0a4`; bump — отдельный
  коммит поверх release-ветки.
- `APP_VERSION="2.58.239"` + комментарий: UNIFIED-REPLY UR-C — model-aware Direct reserve,
  read-only repetition diagnostics, legacy reason card; UR-A/B/C integration; Prior 2.58.238.
- Version-pin wave — тем же способом, что 2.58.238 (≈32 файла: Python/JS pins, param-registry
  meta); **не** хардкодить версию в несвязанные тесты. `git grep 2.58.238` — только
  historical evidence/previous-version ссылки.
- DDL/схема: **0**; SQLite schema **48**, PostgreSQL DDL **0**. Новых таблиц/колонок нет.
- QRNG backend/IBM в candidate отсутствует: diff содержит только `web/app.js`,
  `web/index.html`, `tests/js/qrng_*` и evidence UI-06/07.
- Manifest dry-run: `.deploy/release.json` production checkout не трогать; dry-run на
  временном previous-manifest, удалить после; `dirty_tracked=false`.

## 3. Gate commands (после сборки actual SHA)

```bash
G=C:/Users/main/.config/opencode/tools/requirements_gate.py
M=plans/features/unified-reply/requirements-map.json
RC=<release-candidate-sha>
DEP=<actual-deployed-sha>

python $G check --map $M --stage plan --repo <release-root>
python $G check --map $M --stage review --slice UR-C --candidate $RC --repo <release-root>
python $G check --map $M --stage deploy --slice UR-C --candidate $RC --repo <release-root>
python $G check --map $M --stage release --slice UR-C \
  --candidate $RC --deployed-commit $DEP --repo <release-root>
```

Ожидание после UR-A binding: plan `0`; dependency-ошибок **0**; review/deploy/release
остаются красными только на исторической привязке 62 строк к старым кандидатам
(`no evidence bound to reviewed candidate`). Для release нужен rebind 66 UR-C строк на
actual release SHA: только `reuse_on_metadata: true` с `contract_sha256` при доказанной
metadata-only применимости; иначе точечное ре-ревью. Не ослаблять acceptance.

## 4. Mandatory evidence / checks

1. Independent Reviewer delta review version bump/pins и release candidate (включая
   применимость QA evidence к effective config).
2. Cluster C evidence: `test_ur_21_18_reserve.py` **18**, node `UNIFIED-UI21-OK`,
   регрессия review §2 (107/74/176/525/37; 2 pre-existing падения с base-identical
   доказательством), `py_compile`/`diff --check` **0**.
3. QRNG UI-06/07: node UI07/UI06/P4/round1037 OK, pytest 48 — независимо уже проверено;
   в UR-C review не переоткрывать, но включить в release smoke.
4. Schema/DB: SQLite 48, PG DDL 0; predeploy backup keep=2; `disk audit`/`cleanup --apply`
   deploy-пул keep=2 после выката.
5. Deploy: health 200 local+public, identity `verified_deployed`, version 2.58.239,
   exact deployed SHA, NRestarts 0, один процесс.
6. Rollback runbook и backup проверены до выката; секреты/тексты в evidence не писать.

## 5. Postdeploy / live proof (не row-acceptance)

- Один реальный Direct-ход (агентский, без owner QA): `AUTO_CONTEXT_BUDGET`/
  `CONTEXT_CAPACITY` показывают `output_reserve_source` (`model_capability` при known
  max-output, иначе честно `ratio_fallback`), `model_max_output_tokens`,
  `reserve_target_tokens`; `/api/direct/context-diagnostics` отдаёт `repetition`
  (window/cap/ttl/ngram/source) и `reason_code`.
- UI: legacy-карточка «Причина сокращения» и inspector reserve source на production TMA
  (агентский браузер); QRNG UI-06/07 smoke — блок источников и статусы.
- Если LLM-ход недоступен (баланс/провайдер) — `not_observed` с причиной; строки
  `live_required=false`, это не блокирует release, но и не заявляется VERIFIED-live.
- Логи: без новых исключений; существующие semantic partial/counters не трактовать как
  регрессию без сравнения с base.

## 6. Rollback

- Code-only: вернуть `b81ec52aa` (2.58.238), restart. DDL/миграций нет, данные не
  откатываются.
- Мягкий rollback reserve: `DIRECT_RESERVE_MODEL_AWARE_ENABLED=0` (env-only) —
  byte-parity прежней ratio-формулы; значение/override `limits.chat_budget_reserve_ratio`
  не сбрасывать.
- SQLite: predeploy backup keep=2; PG DDL 0, PG backup не требуется.
- QRNG UI-06/07 — только web; rollback вместе с кодом, настройки/ключи не удалять.

## 7. QRNG separation

- В candidate входят **только** QRNG UI-06/07 (web/tests/evidence), оба **VERIFIED
  preprod** в QRNG-карте (`QAN-REC-UI-06`, `QAN-REC-UI-07`); backend/API/DB QRNG не менялись.
- QRNG-карта остаётся **23 V / 4 REVIEW / 9 READY_FOR_LIVE / 0 P**: `QAN-REC-IBM-01..03`
  REVIEW (`live_required=true`, postdeploy), 9 READY_FOR_LIVE postdeploy.
- **IBM P5B / package/key/CRN/QPU — внешний трек; в UR-C release не входит и не блокирует
  его.** QRNG release остаётся отдельным и не заявляется DONE.
- Не смешивать QRNG IBM live-проверки с UR-C gate; не добавлять QRNG-строки в UR-C map.

## 8. Release next action

1. **Dependency закрыт**: UR-A **16/16**; `UR-01.7` VERIFIED (`0de3036a3`), 5 строк
   перепривязаны (`d39a0ed1c`). UR-C не ждёт UR-D/E/G.
2. Собрать release-ветку от `b81ec52aa`, свести `a2624fe4f`, бамп **2.58.239**;
   провести delta review на фактическом SHA. Точные inputs — §9.
3. Rebind 66 UR-C строк на actual release SHA (metadata-only только при применимости),
   прогнать plan/review/deploy gate; выкатить exact SHA; снять postdeploy evidence;
   release gate.
4. Merge-proof для `UR-INTEG-MERGE` (теперь UR-G) — обязательный release-check на сборке;
   PM может привязать строку досрочно этим артефактом, это не блокирует UR-C.
5. QRNG IBM/P5B — отдельно; owner QA не назначать.

## 9. Exact assembly inputs (post-rehome, без assembly)

**База/кандидат:** `b81ec52aa` (2.58.238) → `a2624fe4f` (functional) / `9c6bfd0a4`
(evidence). Release-ветка `release/unified-reply-ur-c-2.58.239` от `b81ec52aa`, затем
`git merge --ff-only a2624fe4f` (или merge с сохранением истории); бамп и docs — отдельными
коммитами.

**Что обязано быть в release-ветке (ancestry уже в `a2624fe4f`):**

| Компонент | Commit | Проверка |
|---|---|---|
| UR-A F3/F4 | `b9b9317c7` (+ `1e9168ea8`) | `git merge-base --is-ancestor`; тесты `test_ur_turn_engine.py` 19 |
| UR-B tool evidence | `462cf1b22` (+ `33d6b0974`) | ancestry; UR-B regression |
| UR-13/13.8 | `8919a7c2e`, merge `61d54788f` | ancestry; review `fe254f1d` |
| UI-21 | `8cf500325` | ancestry; review `9076cf085` |
| Cluster C | `a2624fe4f`, evidence `9c6bfd0a4` | review `b80d7d961` |
| QRNG UI-06/07 | `b52c4cec9`, `8097c0b9e` | только web/tests/evidence; QRNG backend/IBM отсутствует |

**Не должно быть в ветке:** QRNG backend/IBM/P5B, `requirements-map.json`/`progress_scope.json`/
`workflow_state.md` из planning-линии, несвязанные master-docs коммиты, откаты чужих
изменений.

**Merge-proof (UR-G / `UR-INTEG-MERGE`, обязателен на сборке):**
ancestry `b81ec52aa → RC`; `git diff --stat b81ec52aa..RC` — только UR + QRNG UI; отсутствие
revert чужих изменений; byte-identity owner-файлов (`plans/current_task.md`, owner input
snapshots); Reviewer подтверждает артефакт в delta review. Артефакт:
`plans/features/unified-reply/evidence/ur-c-final-c/merge-proof-2.58.239.md` (создать на
assembly, не сейчас).

**Gate commands:** §3 (plan/review/deploy/release с actual RC/DEP). После rehome ожидается
`0` dependency; до rebind — 62 historical no-bound.

**Mandatory evidence на assembly:** delta review bump/pins/RC; merge-proof; 66 UR-C
candidate-bound entries на RC; UR-A regression `test_ur_turn_engine.py`; QRNG UI node/pytest
smoke; schema 48/DDL 0; deploy health/identity/backup; postdeploy reserve/repetition/reason;
rollback runbook. Delivery не применим.


## 10. RC rebind result (2026-11-24, no deploy)

- **RC:** `6123a1469` (bump 2.58.239; base `b81ec52aa`; functional `a2624fe4f`);
  evidence tip `8bccc274` (docs-only, RC ancestor).
- **Delta review:** `b8e510290`, `release-2.58.239/delta-review-r1.md`, sha256
  `22ba7b69ceb5a5cb8b6f22aeae0afdbf816f263993d7562911247b4accd9a9ce`, **APPROVED**;
  version-only 32 files/35 pins, merge-proof clean, tests 856/4 base-identical.
- **Merge-proof:** `ur-c-final-c/merge-proof-2.58.239.md` (branch `8bccc274`),
  sha256 `1fa8eb827c6a3c8e2eba4702eae5f8dfed763221bb49f14084f31913f6e5b836`.
- **Map:** `candidate_commit=6123a1469`; все 66 UR-C строк имеют candidate-bound review +
  delta-applicability evidence; статусы/acceptance не менялись (210 V/52 P, UR-C 66/66).
- **Gates:** `plan 0`; `review --slice UR-C --candidate 6123a1469` **0**;
  `deploy` **0**; `release` **1** — `map deployed_commit does not match actual
  deployment` (deploy не выполнялся). `gates_waived=0`.
- **Deploy readiness:** engineering/deploy gates чистые; нужен predeploy approval и выкат
  **exact RC `6123a1469`** (не evidence tip `8bccc274`), backup keep=2, health/identity/
  version/NRestarts/effective flag postdeploy.
- **Stale pending_reason:** в канонической master-карте у `UR-RES-03`/`UR-23.6` полей
  `pending_reason` нет; REL239-NB-01 относится к старому release-tree snapshot
  (`5d8c8598`), не к canonical map.
- **QRNG:** UI-06 review `196447979`, UI-07 `3cd6270f3`; QRNG backend/IBM/P5B не входит,
  QRNG release отдельный, не UR-C blocker.

Дальше: Orchestrator — predeploy approval → deploy exact `6123a1469` → postdeploy evidence →
release gate. Delivery не применим.


## 11. Deployed result 2.58.239 (2026-11-24, exact RC)

- **Deployed:** `6123a1469` / **2.58.239**, base/rollback `b81ec52aa` (2.58.238);
  deploy evidence `998e5c6ca`, `release-2.58.239/deploy-2026-11-25.md`,
  sha256 `05f548d03afff1a5d14157d754ea5190930c107c3b7d323ca7544c2ec09d2384`,
  verdict **DEPLOY_OK**.
- **Health/identity:** `/healthz` 200 local+public, version 2.58.239; service active,
  NRestarts 0, 1 процесс; served bytes == git == HTTP; `APP_VERSION=2.58.239`.
- **Schema/DDL:** SQLite 48, `pending=[]`, DDL 0, PG DDL 0; pre-deploy backup
  `predeploy-258239-20261124T061843Z.db`, sha256 `f88fc8e0…`, `quick_check=ok`.
- **Flags:** `DIRECT_RESERVE_MODEL_AWARE_ENABLED=ON`, `AUTO_BUDGET_RESOLVER_ENABLED=ON`,
  `MODEL_CAPACITY_RESOLVER_ENABLED=ON`; env overrides 0; settings/chat overrides не сбрасывались.
- **Probe:** `output_reserve_source=ratio_fallback`, `model_max_output_tokens=null`
  (провайдер не отдаёт max-output) — честная деградация по контракту, не дефект.
- **Map:** `deployed_commit=6123a1469`, `deployed_release=2.58.239`; release gate **0**.
- **Postdeploy observation:** живой Direct-turn не выполнялся (LLM запрещён в задаче);
  `context-diagnostics.available`, live `reason_code`/`repetition` — natural-turn pending,
  не release blocker, не заявляются проверенными.
- **Disk:** free 54 956 621 824 B; deploy pool keep=2; cleanup freed 5 245 775 872 B.
- **Rollback:** не выполнялся; готовность code-only `b81ec52aa`, env
  `DIRECT_RESERVE_MODEL_AWARE_ENABLED=0`, DDL 0.

Дальше: наблюдение первого естественного Direct-turn (агентское, без owner QA); при
появлении данных — compact postdeploy update. Новых гейтов/задач/очередей нет.
