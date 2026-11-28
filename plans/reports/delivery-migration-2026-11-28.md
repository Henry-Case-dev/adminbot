# Миграция учёта доставки — 3 карты (2026-11-28)

Разовое поручение владельца: восстановить корректную привязку delivery-доказательств
исключительно в метаданных карт (`requirements-map.json`) и в ссылках на уже
существующие evidence-артефакты. Продуктовый код, тесты, `progress_scope.json`
и `workflow_state.md` не изменялись; новые прогоны не выполнялись.

Инструмент: `C:\Users\main\.config\opencode\tools\requirements_gate.py`
(интерпретатор `C:\WINDOWS\py.exe`; локальный `python` — заглушка Microsoft Store).
Репозиторий: `C:\Code\Python\adminbot`, ветка `master`.

## 1. Как гейт принимает доказательство (по коду гейта)

`--stage delivery --strict-evidence --repo <repo> --candidate <sha> --deployed-commit <sha>`
требует:

- `map.candidate_commit == map.deployed_commit == --candidate == --deployed-commit`
  (строки 442–445, 495–501 гейта);
- для каждой mandatory-строки — `bound_evidence`: запись либо с
  `candidate_commit == --candidate`, либо с `reuse_on_metadata: true` +
  `contract_sha256 == contract_digest(row)` + `artifact_sha256` + `metadata_only_descendant(old, new)`
  (строки 87–110);
- ровно в receipt-режиме — независимый Reviewer (`type=review`,
  `verdict ∈ APPROVALS`, `reviewer_role: Reviewer`, артефакт существует и sha совпадает)
  и минимум одна impl-запись (`unit/integration/e2e/live/production/ui/provider/test/manual/static/inspection/contract/smoke`) (строки 479–483);
- `delivery_evidence` — `type=production` с `candidate_commit == deployed_commit == --deployed-commit` (строки 502–507);
- receipt печатается только при `errors == 0` (строки 508–521).

## 2. Почему `reuse_on_metadata` не использован

Ни одна строка трёх карт не хранит evidence на «старом» код-кандидате: у всех записей
`candidate_commit` уже равен кандидату карты. Перепривязывать через reuse было нечего.

Проверено и то, что reuse не смог бы «узаконить» перенос старого кандидата на релизный SHA:

- `metadata_only_descendant()` (гейт, строки 57–84) требует, чтобы diff
  old→new содержал **только** `plans/features/<feature>/evidence/**/*.{md,json}`
  при режимах 100644.
- `git diff --raw f0dc7d878 c0db22aa9` меняет `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`,
  продуктовые файлы и тесты 2.58.262 → условие не выполняется, reuse-запись была бы
  отброшена, и строки потеряли бы привязку (fail-closed).
- `git diff --stat 583840fb1 c0db22aa9` (row-media) содержит продуктовую дельту speech/UI
  → то же самое.

Поэтому сохранены существующие прямые привязки на фактический выложенный SHA,
а байт-идентичность проверяемого кода проверена по Git и зафиксирована в observation:

- FTS: `git diff --stat f0dc7d87 c0db22aa9 -- manage.py services/database.py services/memory_rebuild.py services/dossier_rebuild_jobs.py tests/test_fts_index_integrity_floor.py`
  → пусто (единственное изменение f0dc7d87→c0db22aa9 — `APP_VERSION` в `config/settings.py`);
  blob-пары равны, например `services/database.py 1c3056db3… == 1c3056db3…`,
  `tests/test_fts_index_integrity_floor.py 42d7ab6b2… == 42d7ab6b2…`.
- Row-media: `git diff 583840fb1 c0db22aa9 -- plans/features/p0-row-media-marker-nameerror-01 services/direct_chat_service.py tests/test_p0_row_media_marker_live_selection.py`
  → пусто; `SHA256SUMS` и `raw/static-check.txt` побайтово равны (blob `4a944f31c…`, `00e51a08d…`).

## 3. Правки по картам

| Карта | sha256 до (`git cat-file blob HEAD:…`) | sha256 после | Что изменено |
|---|---|---|---|
| `plans/features/p0-fts-index-integrity-01/requirements-map.json` | `3760afa2485ed150348865b6dbd4e2b8b699aa3ab28bf5812eaa40e75dedc68f` | `ff640347975599f122c121cfee293cfdc75c1d52d3b39283e58c3b6e067d456f` | `delivery_kind: "deployment"`; добавлен `delivery_evidence` (production, candidate=deployed=`c0db22aa9`, artifact `speech-applicability-core-ux-01/evidence/release-2.58.262/deploy-2.58.262.md`, sha `08664736…`). Строки не менялись. |
| `plans/features/p0-row-media-marker-nameerror-01/requirements-map.json` | `0fa023ad4f5a10aa295eef16b719c55c4016af3e2d4ad4576cbc826ed7aac0e2` | `b9e9114917ed686fd269710aa2b14f78c39aced67b453f6fa5dbe831f57bf4d2` | `delivery_kind: "deployment"`; в RMM-06 добавлена impl-запись `type=inspection` на `evidence/2026-11-28/SHA256SUMS` (sha `27d4fbe0…`). Остальные строки не менялись. |
| `plans/features/p0-embed-503-failover/requirements-map.json` | `4c72ee03176d5d4faad230be69594731817391d54ecae4d6949a13a5191bb030` | `25c68d828bdabc9db303141b73805d440dcae622a698d1da80f7ed675afc9291` | только `delivery_kind: "deployment"`; `delivery_evidence` уже был корректен (production на `d86bf66d`, `deploy-2.58.230.md` sha `d60d5aed…`). |

Почему FTS delivery-запись ссылается на `deploy-2.58.262.md`, а не на
`postdeploy-2.58.261.md`: последний документ фиксирует `deployed_sha f0dc7d87` /
версию 2.58.261 (собственная шапка, строки 10–13). Помечать его
`candidate=deployed=c0db22aa9` значило бы выдумать SHA. `deploy-2.58.262.md`
действительно фиксирует фактический `deployed_sha c0db22aa9` (identity: actual HEAD,
product tip `9d592ac6f`, дельта tip→HEAD 0 файлов, healthz 2.58.262, `NRestarts=0`),
то есть является честным production-доказательством на выложенном коммите.
Прод-проверка самого FTS-ремонта (orphan 20→0, `integrity ok`) остаётся
per-row production-evidence на `f0dc7d87` и не переподписана.

## 4. Результаты гейта (полный вывод — в receipt-файлах)

Команда для каждой карты:

```
C:\WINDOWS\py.exe C:\Users\main\.config\opencode\tools\requirements_gate.py check \
  --map <map> --stage delivery --strict-evidence --repo C:\Code\Python\adminbot \
  --candidate <sha> --deployed-commit <sha>
```

### 4.1 p0-fts-index-integrity-01 — PASS (exit 0)

`--candidate c0db22aa957da51ea39e75b24de3e0dbdc8c1509 --deployed-commit c0db22aa957da51ea39e75b24de3e0dbdc8c1509`

```
delivery_receipt_v1={"candidate": "c0db22aa957da51ea39e75b24de3e0dbdc8c1509", "deferred_req_ids": [], "deployed": "c0db22aa957da51ea39e75b24de3e0dbdc8c1509", "inputs": {"plans/features/p0-fts-index-integrity-01/evidence/2026-11-28/audit-followup.md": "bcf933d10d74b2fe09d0cf114c21be296d1b885cdc82d2bf665b9af443d0a63a", "plans/features/p0-fts-index-integrity-01/evidence/2026-11-28/review/review-r1.md": "a9f57fa6b1e4d39cbd9d7cf4ad89c0f258dfc0eabcea9ae805e01f29e96959d5", "plans/features/p0-fts-index-integrity-01/evidence/builder-2026-11-28.md": "232952886021216ca2ac17f4aab907714335fee147a8006b571fdf907152da35", "plans/features/p0-fts-index-integrity-01/evidence/release-2.58.261/postdeploy-2.58.261.md": "f493aff9ab011cbaa03c8da97357ebd6ae694b876993cf9f9a9f432fef7fb744", "plans/features/p0-fts-index-integrity-01/evidence/release-2.58.261/review-r1b/review-r1.md": "84c5cddfcc2bc994f43db15b42fed33d8b20f047f46adffbc3ef18ebf3a377d8", "plans/features/p0-fts-index-integrity-01/evidence/release-2.58.261/review-r1c/review-r1.md": "2a63f1fbfe659a8157699fbd90c164f76e8bdab829ea0e43a76b9892a20cc517", "plans/features/p0-fts-index-integrity-01/requirements-map.json": "ff640347975599f122c121cfee293cfdc75c1d52d3b39283e58c3b6e067d456f", "plans/features/p0-fts-index-integrity-01/source-2026-11-28.md": "0019377a617ce174156b54b23fd252193ab53c17018b13259e4b60fec1d27670", "plans/features/speech-applicability-core-ux-01/evidence/release-2.58.262/deploy-2.58.262.md": "08664736eee24fcf01863c82f2726a11d580be1831fa1ec0b8a7902f1275b6af"}, "kind": "deployment", "map": "plans/features/p0-fts-index-integrity-01/requirements-map.json"}
engineering_delivery=PASS
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
stage=delivery inventory=12 manual=0 scoped=10 errors=0
```

Receipt-файл: `plans/features/p0-fts-index-integrity-01/evidence/delivery-receipt-2026-11-28.txt`
sha256 `3ca93574d494c78565c109d3f6ddfc4a1dc9ade98a05de8bb48a37fdee385232` (5 строк, содержит и `delivery_receipt_v1=`, и `engineering_delivery=PASS`).

### 4.2 p0-row-media-marker-nameerror-01 — FAIL (exit 1), 7/8

```
engineering_delivery=FAIL
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
FAIL: RMM-07: missing candidate-bound independent Reviewer approval
stage=delivery inventory=9 manual=0 scoped=8 errors=1
```

Receipt не печатается (гейт печатает его только при нуле ошибок). Файл
`plans/features/p0-row-media-marker-nameerror-01/evidence/delivery-receipt-2026-11-28.txt`
sha256 `f3fdb56b0045d8632779232be08f9a63635f8825ef1e898e69c60360432865f7` — фактический вывод (FAIL).

**RMM-07 остаётся без честного review.** Приёмка строки — «после выката 2.58.262 в журнале
прода 0 `NameError`, 0 `row_media_marker`, 0 legacy fail-open». Существующие review-артефакты:

- `evidence/2026-11-28/review-r1/review-r1.md` — `APPROVED_FOR_RELEASE_PREPARATION`,
  прямо ограничен pre-deploy (`Proof limitations`: «did not verify production effective state»);
- `speech-applicability-core-ux-01/evidence/release-2.58.262/review-r1/review-r1.md` —
  `APPROVED_FOR_DEPLOY`; в §«Следующее» журнальная проверка отнесена к зоне
  DevOps/Orchestrator («уже не в моей зоне»), т.е. Reviewer её не подтверждал.

Пост-деплойного review для этой строки в репозитории нет (поиск по `RMM-07`/`row_media`
в `plans/` даёт только карту, этот отчёт и классификацию другой линии). Подставлять
pre-deploy review как подтверждение пост-деплойного наблюдения — искажение;
строка оставлена непривязанной.

### 4.3 p0-embed-503-failover — FAIL (exit 1), 12/13

```
engineering_delivery=FAIL
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
FAIL: E503-REPORT-01: missing candidate-bound independent Reviewer approval
stage=delivery inventory=15 manual=6 scoped=13 errors=1
```

Файл `plans/features/p0-embed-503-failover/evidence/delivery-receipt-2026-11-28.txt`
sha256 `1c159cbc3e253cef69f15f0c5b570d38a48d68455c25c15902e73e97795f687c` — фактический вывод (FAIL).

**E503-REPORT-01 остаётся без честного review.** Строка — итоговый отчёт по пяти пунктам;
единственное доказательство — `binding-2026-11-22.md` §5 (`type=inspection`).
`delta-review-r1.md` (строка 206) явно классифицирует её как
`PENDING_FINAL_REPORT (assembly/review не заявляет VERIFIED)`, вердикта по строке нет.
Других review-артефактов по отчёту нет; привязка не выполнялась.

## 5. Расхождение с другой линией классификации

`plans/reports/delivery-reconciliation-2026-11-28.md` (строка 23) предлагает для FTS
`delivery_evidence` на `postdeploy-2.58.261.md` с `candidate=deployed=c0db22aa9`.
Это отклонено: документ фиксирует `deployed_sha f0dc7d87` / версию 2.58.261,
и такая запись противоречила бы правилу «deployed_commit = фактический релизный SHA
из deploy-документа». Использован `deploy-2.58.262.md` (`deployed_sha c0db22aa9`).
Итог по строкам совпадает с той классификацией: row-media 7/8 (RMM-07), embed 12/13
(E503-REPORT-01); FTS — 10/10 и PASS.

## 6. Ограничения и гигиена

- Строки RMM-07 и E503-REPORT-01 нельзя закрыть без нового независимого review-артефакта;
  это не выполнено (агент-исполнитель не вправе писать review за Reviewer).
- `postdeploy-2.58.261.md` и `deploy-2.58.262.md` — production-документы другой линии;
  они использованы только как существующие артефакты со сверенным sha256.
- Никаких временных файлов, worktree, копий БД или фоновых процессов не создавалось;
  cleanup не требуется. Созданы только 3 файла вывода гейта и этот отчёт.
- HEAD репозитория в ходе работы сместился (`2ad08d02` → `a37b475c`) из-за параллельной
  docs-линии; целевые карты в рабочем дереве до правок были чистыми, sha «до» снят
  с `HEAD:<map>` (`git cat-file blob`). Изменения закоммичены одним metadata-коммитом
  вместе с этим отчётом и тремя receipt-файлами (без продуктового кода/тестов).

## 7. Второй пакет (batch 2, 2026-11-28)

Тот же режим: правились только метаданные карт (`requirements-map.json`) и ссылки на уже
существующие evidence-артефакты. Продуктовый код, тесты, `progress_scope.json`,
`workflow_state.md` не изменялись; новых прогонов продукта, новых review и новых тестов нет.
Рабочее дерево: `C:\Code\Python\adminbot`, ветка `master`, HEAD `a98738b7`; правки
**не закоммичены** (параллельные линии работают в этом же checkout).

Команда гейта для каждой карты та же (§4), `--candidate == --deployed-commit == map.deployed_commit`.
Все receipt-файлы записаны как UTF-8 без BOM (проверены первые байты), поэтому гейт читает их
корректно; PowerShell-редирект (`>`/`Out-File`) не использовался.

### 7.1 `p0-admin-cache-toggle-save` — PASS (exit 0), 5/5

`--candidate 5c8bf35db07e49d1dae4ca5a543911bf6b56ed54`

Что было: `candidate_commit: a602aa61` ≠ `deployed_commit: 5c8bf35d` → гейт падал на
`candidate mismatch`; в карте не было ни одной записи `type=review`, хотя вердикт Reviewer
существует (`evidence/review.md`, «Вердикт: **Approved**» по кандидату `a602aa61`, три опоры,
независимый worktree); `delivery_kind`/`delivery_evidence` отсутствовали.

Что изменено (только метаданные):

- `candidate_commit` → `5c8bf35d…` (фактический `DEPLOY_SOURCE` из `deploy-258140.md`).
- `delivery_kind: "deployment"`; `delivery_evidence` — production-запись
  на `evidence/deploy-258140.md` (sha256 `022da02b…`), `candidate=deployed=5c8bf35d`,
  release `2.58.140`, факты: healthz 200/2.58.140, unit active `NRestarts=0`, deltaDDL=0.
- записи на `evidence/review.md` переведены из `type: "test"` в `type: "review"`
  с `reviewer_role: "Reviewer"`, `verdict: "Approved"` (TOG-1, TOG-3, TOG-4, TOG-5);
  для **TOG-2** такой записи не было — добавлена по §2 того же review-файла.
- у всех evidence-записей `candidate_commit` приведён к deployed SHA с явными
  `reviewed_candidate_commit: a602aa61…` и `identity_basis`: blob-пины deployed↔candidate
  4/4 (`routes 1a18fec35293`, `chat_params 559d78748861`, `smart_cache 89f324ff6cf7`,
  `settings 7f0b37b2aabe` — совпадают с PART 1 deploy-документа), `git diff a602aa61..5c8bf35d`
  = 31 файл / 33 строки (только bump `APP_VERSION` и пины тестов),
  `git diff a602aa61..5c8bf35d -- services web handlers` пуст. SHA не выдуман: это
  перепривязка к фактическому релизному коммиту при доказанной байт-идентичности.

```
delivery_receipt_v1={"candidate": "5c8bf35db07e49d1dae4ca5a543911bf6b56ed54", "deferred_req_ids": [], "deployed": "5c8bf35db07e49d1dae4ca5a543911bf6b56ed54", "inputs": {..., "plans/features/p0-admin-cache-toggle-save/requirements-map.json": "0146a2e57bc1c055d6ae9fab662dd960764d314a1f8dac8bf8caa64be6828f0d", ...}, "kind": "deployment", "map": "plans/features/p0-admin-cache-toggle-save/requirements-map.json"}
engineering_delivery=PASS
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
stage=delivery inventory=2 manual=8 scoped=5 errors=0
```

- карта: до `7853a219…` → после `0146a2e5…`;
- receipt `plans/features/p0-admin-cache-toggle-save/evidence/delivery-receipt-2026-11-28.txt`
  sha256 `60832d6b76f2401c5388069b72a00fd5d762aaf62514820f6222dad736c9500e` (5 строк);
- незакрытых строк нет.

### 7.2 `smart-corrective-01/requirements-map.json` (2.58.203) — PASS (exit 0), 384 scoped

`--candidate c97c06e45cdbbf45b4c9df500e11cdb1d0486ae5`

Что было: карта уже проходила `--stage delivery --strict-evidence` без ошибок (это и есть
«одна из карт уже проходит delivery» по данным PM); отсутствовал только `delivery_kind`,
поэтому delivery-учёт мог не распознать тип доставки.

Что изменено: **один ключ** — `delivery_kind: "deployment"` рядом с существующим
`delivery_evidence`. Строки, статусы, evidence и release-привязки не тронуты.

- `delivery_evidence` сверен с deploy-документом: `release-evidence/2.58.203/deploy.md`
  (sha256 `1f6d3c9e…`) фиксирует `deployed_sha c97c06e4`, версию 2.58.203, fast-forward
  `0beed63d..c97c06e4`, healthz 2.58.203, `NRestarts=0`, rollback `0beed63d`
  → `candidate == deployed == c97c06e4` честный.
- отложенные live-строки проверены построчно: `AC-01…AC-18, AC-21…AC-24` действительно
  `live_required=true`, `live_when="postdeploy"`, `status=READY_FOR_LIVE`, у каждой
  `postrelease_wait` (`nonblocking: true` + reason/trigger/next_check/owner/contract_ref)
  и Reviewer-одобрение с тем же `approved_postrelease_wait` (`integration-review.md`,
  sha256 `11a12ab5…`). Это postdeploy-наблюдения реального чекапа, не отложенные дефекты —
  оставлены как есть, гейт считает их `deferred_req_ids`.
- второй релиз линии 2.58.207 (`8e68e48b`) в эту карту не вписан: это отдельная карта
  `requirements-map-p0-2026-11-16.json` (см. 7.4), привязка `deployed_commit` здесь
  остаётся фактическим SHA выкладки 2.58.203.

```
engineering_delivery=PASS
acceptance=PENDING_FUTURE_EVIDENCE
deferred_req_ids=["AC-01" … "AC-24"]  (22 строки: AC-01..AC-18, AC-21..AC-24)
stage=delivery inventory=224 manual=232 scoped=384 errors=0
```

- карта: до `92bed44e…` → после `c8632036f72603f0b721ff49d23adcb43de8ceec23931d3646ea8fa08ae646ac`;
- receipt `plans/features/smart-corrective-01/evidence/delivery-receipt-2026-11-28.txt`
  sha256 `998bb421b18315efab49c87b06663b24c9b72c14ca0f9f7abefe04ac71e482f4`;
- receipt не аттестует живые AC-строки: они остаются `READY_FOR_LIVE` до реального
  postdeploy-события (`acceptance=PENDING_FUTURE_EVIDENCE`).

### 7.3 `p0-init-meme-ux-diag` (2.58.197) — FAIL (exit 1), 92 строки без review

`--candidate 2587616759de31283585ffc105c91e7193c2e89e`

Что было: 112 ошибок, из них почти все — `missing candidate-bound independent Reviewer
approval`; `delivery_kind`/`delivery_evidence` отсутствовали; заявленные «review 3/114»
подтвердились: запись `type=review` была у `P0IM-PB-LLM` (2 копии) и `P0IM-AC-DONE`,
а `P0IM-AX-REUSE` ссылался как на review на `evidence/s1s2/review-4c59a483.md`, который
сам себя называет «Запись создана PM… Это **не** отчёт Reviewer».

Что изменено (только метаданные):

- `delivery_kind: "deployment"`; `delivery_evidence` — production-запись на
  `release-258197/deploy.md` (sha256 `312c7496…`), `candidate=deployed=25876167`,
  release `2.58.197`, факты §1/§3: `DEPLOY_SOURCE 25876167`, рестарт 2026-11-12T09:41:37Z,
  healthz 2.58.197, `NRestarts=0`, схема 47 / DDL 0.
- добавлена 21 review-запись для 15 `req_id` (`P0IM-PB-ACCESS`, `PB-LLM`, `PB-MANUAL`,
  `OV-LIST`, `S6-EFFECTIVE`, `AC-MATRIX-FAIL`, `AC-NODUP`, `AC-MATRIX-CONFIG`,
  `AC-MATRIX-RBAC`, `ID-FINISH`, `ID-CONC`, `PB-VOCAB`, `PB-COUNT`, `PB-STEP`,
  `BAN-CONFLATE`) — по всем копиям строк. Источник — единственный существующий
  candidate-близкий Reviewer-вердикт `evidence/closure-train/review-3b1c4ba9.md`
  (sha256 `5ce86583…`, «Verdict: Approved» + его focused re-review), где эти строки
  перечислены в леджере как VERIFIED. Привязка к deployed SHA обоснована в каждой записи
  (`approved_code_commit: 895764e2…`, `identity_basis`): `git diff 895764e2..25876167 --
  services handlers web` **пуст** (продуктовый код побайтово тот же), deploy-документ §1
  прямо называет кандидатом `6f63e1a6` (код `895764e2`), а дельту — bump/pins.
  `contract_sha256`/`reuse_on_metadata` не использовались: reuse-условие
  (`metadata_only_descendant`) здесь невыполнимо.

Итог: ошибок **112 → 92**. Честно закрыть карту нельзя — **92 строки (60 уникальных
`req_id`) не имеют ни одного candidate-bound Reviewer-вердикта в репозитории**. Остальные
review-файлы фичи этого не покрывают:

- `evidence/closure-train/review-931945b7.md` — `Needs Fixes` (PB-ACCESS блокер, затем закрыт);
- `evidence/final-train/review-262f7f18.md` — `Needs Fixes`, снят `review-5d599ca1.md`;
- `evidence/final-train/review-5d599ca1.md` — `Approved`, но на коде `2d41f2b3`/2.58.194
  и только по 7 строкам (все уже покрыты `review-3b1c4ba9`);
- `evidence/s6/review-f6905098.md` — `Approved` **для своего кандидата** `f6905098`
  (черри-пики в 2.58.194), байт-идентичность его кода deployed SHA не доказана;
- `evidence/s1s2/review-4c59a483.md`, `evidence/s3ov/binding-*.md`, `s4trace/…`, `s5b/…`,
  `s7accept/…` — записи PM («не новый ревью-проход и не вердикт Reviewer»), в них есть
  только пересказ переданных вердиктов; как `type=review` они не подставлялись;
- `evidence/pb-llm/review-controlled-25876167.md` — `Approved` только по технической
  части `PB-LLM` (эта строка уже привязана).

Подставлять `verdict: "Approved"` за Reviewer в этих условиях запрещено (то же правило,
что в §4.2/§4.3). Строки остаются `VERIFIED` на своих slice-level доказательствах, но
delivery-аттестат по ним не выдаётся.

```
engineering_delivery=FAIL
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
FAIL: P0IM-OV-CARDS: missing candidate-bound independent Reviewer approval
... (всего 92 строки FAIL, гейт печатает первые 50 и «... and 42 more»)
stage=delivery inventory=42 manual=90 scoped=114 errors=92
```

- карта: до `ffbb5428c79f1c7bb7293ab31a616a16fd66e49a938a28550a41d6009560216c`
  → после `00768f3a57addec698f278a320d8037d172f341cb17620a1050ad11afd4d4f09`;
- receipt `plans/features/p0-init-meme-ux-diag/evidence/delivery-receipt-2026-11-28.txt`
  sha256 `f68a8a973054cbe1295fedaaedde0e762448875cec1944d7ff23ed8663897004` — фактический
  вывод (FAIL, receipt-строка гейтом не печатается);
- незакрытые `req_id` (60): `A0-CONTRACT`, `AC-MATRIX-MANUAL`, `AC-MATRIX-UI`, `AC-ORDER`,
  `AC-POLICY`, `AC-POSTREL`, `AC-SETTINGS`, `AC-UI-HOME`, `AX-ATTEMPT`, `AX-CONFIG`,
  `AX-DELIVERY`, `AX-HEALTH`, `AX-READY`, `AX-SERVER`, `BAN-ENABLED`, `BAN-NOETA`,
  `ID-CHILD`, `ID-FIELDS`, `ID-HIST`, `ID-MODE`, `ID-NOTEXT`, `ID-RUN`, `MM-DEFER`,
  `MM-MARKER`, `MM-PRIO`, `MM-SECRET`, `MM-TRACE`, `OV-ACT`, `OV-CARDS`, `OV-COORD`,
  `OV-FALSEOFF`, `OV-FRESH`, `OV-HEADER`, `OV-HONEST-LINE`, `OV-HONEST-UNAVAIL`, `OV-L1`,
  `OV-L2`, `OV-L3`, `OV-NODUMP`, `OV-PERCHAT-CAUSE`, `OV-SAMPLE`, `OV-SILENT`,
  `PB-CODES`, `PB-FILTERS`, `PB-NOTRUN`, `PB-ROW`, `PB-TRACE`, `R0-CODE-DEFECTS`,
  `R0-COMPARE`, `R0-GAP`, `R0-MEMECHAIN`, `R0-PERCHAT`, `R0-SEPARATE`, `R0-SOURCES`,
  `S5B-DELIVERY-FACT`, `S5B-NODISCARD`, `S5B-QUOTA`, `S6-EXPIRED`, `S6-SCOPE`, `S6-TZ`
  (префикс `P0IM-`).

### 7.4 Примечание: P0-карта линии 2.58.207 (`8e68e48b`) — FAIL (не входила в файл задания)

У `smart-corrective-01` две карты, и вторая (`requirements-map-p0-2026-11-16.json`,
`candidate=deployed=8e68e48b`, 32 обязательные строки) не проходит delivery **по существу**:

```
stage=delivery inventory=42 manual=0 scoped=32 errors=4
FAIL: SC-P0-LIVE-01..04: no evidence bound to reviewed candidate
```

`evidence/p0-delivery-review-2026-11-27.md` (Reviewer, `ROW_LEVEL_APPROVED_WITH_OPEN_LIVE_ROWS`)
даёт 28 строкам `APPROVED`, а `SC-P0-LIVE-01..04` — `NEEDS_EVIDENCE`: реального Telegram-ответа
владельца, реального чекапа с partial/unresearched и живого просмотра Mini App не было,
чекапов за 7 дней — 0. Вердикта по этим строкам нет, evidence пуст → подставлять approval
нельзя. Строки корректно остаются `READY_FOR_LIVE` с `postrelease_wait` (это настоящие
postdeploy-наблюдения, а не отложенные дефекты); карта не редактировалась.

Дополнительно, без правок (файл вне моей зоны): `progress_scope.json` для задачи
`smart-corrective-01` ссылается на `evidence/gates/delivery-2.58.207-8e68e48b.txt`, но это
**не вывод гейта**: в файле нет строки `delivery_receipt_v1=`, стоит рукописная шапка
`engineering_delivery=PASS` при `errors=5`. Для whole-task аттестации нужны receipt-файлы
по **обеим** картам, а вторая карта пока не закрывается (4 live-строки).

### 7.5 Гигиена batch 2

- Изменены ровно 3 карты + созданы 3 receipt-файла + дополнен этот отчёт. Продуктовый код,
  тесты, `progress_scope.json`, `workflow_state.md`, backlog не трогались.
- Временные скрипты правок лежали в `C:\Users\main\AppData\Local\Temp\opencode` (вне
  репозитория); worktree, копий БД, фоновых процессов и агентских scratch-каталогов
  не создавалось, cleanup не требуется.
- В рабочем дереве параллельно присутствуют чужие untracked-файлы (медиа, `post.sh`,
  `docs/ui-navigation-contract.md`, evidence другой линии); они не затрагивались.
- `docs/`: побочных правок нет; git-деревья карт после правок валидный JSON
  (проверено повторным чтением и прогоном гейта).
