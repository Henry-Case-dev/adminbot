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
