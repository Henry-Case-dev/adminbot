# plans/archive/ — INDEX

Журнал реорганизации plans/ от 2026-10-15 (lane CLEAN-1) + указатель исторических слепков.
Принцип: ничего не удалено безвозвратно — tracked-файлы перемещены `git mv` (история коммитов
сохранена, `git log --follow` работает), untracked — перемещены как есть. Старый плоский архив
фич (≈200 каталогов `plans/archive/<slug>-roundNNNN/`) не тронут; новая волна — в подпапках
`features/` и `reports/`.

## Перемещения 2026-10-15

### Фичи: plans/features/<имя>/ → plans/archive/features/<имя>/ (15 каталогов)

Завершённые эпики; имена сохранены. admin-debug-webview, asap6-current-task-closure (включая
33 untracked evidence-скриншота), asap7-cognitive-direct-pipeline (включая untracked
deploy-w4-evidence.md, sweep-fix-report.md), asap8-reliability-truthfulness, config-read-path-audit,
frontend-admin-bugfixes, mca-10c-game-stub, mca-19-image-understanding, mca-20-temporal-factcheck,
mca-21-guides, mca-asap-summary-hotfix, mca-release (untracked: disk_diagnosis.md D1-disk-diag),
post-deploy-admin-minors, scam-incident-security-followup, user-aliases-admin.

Остались в plans/features/ (намеренно): asap8-v6-remediation (базовые доказательства v6, нужны
v6.3 для B10/reconciliation), asap8-v6-3-live-correction (активная фича).

⚠️ Цитаты старых путей в docstring-ах кода/тестов (например
«plans/features/asap8-reliability-truthfulness/architecture.md» в
tests/test_asap8_f3_style_preservation.py, test_asap8_f8_embeddings.py,
tests/test_asap7_direct_settings.py, plans/features/asap8-v6-remediation/ledger-{c,d}.md,
wc-direct-report.md) — исторические ссылки на контракт; файлы теперь в
plans/archive/features/… (сам код/тесты вне plans/ не менялся).

### Отчёты: plans/reports/<файл> → plans/archive/reports/<файл> (160 файлов)

Вся историческая переписка сканера/ревьюера/манифест-обзоры раундов 10.4–asap5.
ОСТАВЛЕНЫ в plans/reports/ (пinned активными потребителями, перемещение ломало бы их):
- `round1025_f8_config_diff.md` — читается tests/test_round1025_f8_registry.py:423 (+ фиксация в tests/fixtures/round1025/f8_baseline.json);
- `round1025_hotfix6_contrast.md`, `round1025_hotfix7_contrast.md`, `round1025_hotfix8_contrast.md` — assert exists() в tests/test_webapp_hotfix{6,7,8}_round1025.py;
- `round10.16_audit.md`, `round10.16_security_scan.md` — ссылки из README.md (вне write-scope cleanup);
- `round1025_f10_shots/` — gitignored-скриншоты (8 шт.), упомянуты раунд-отчётом 10.25-F10.
`mca20_wth_manifest_review.txt` перемещён вместе с незакоммиченными правками (git mv).

### Корневые файлы plans/

- `round1025-architecture.md` → `plans/archive/round1025-architecture.md` (сентябрьская ступень-карта раунда 10.25; упоминания в ARCHITECTURE.md §40-§46 — исторические, слепок найдётся по этому пути).
- `metrics.md` → `plans/archive/metrics-2026-10-15.md` (append-only журнал эпик-метрик 10.13–ASAP 5); на старом месте — указатель `plans/metrics.md`.
- `MEMORY.md` — полный слепок прежнего содержимого → `plans/archive/MEMORY-full-snapshot-2026-10-15.md`; сам файл переписан в компактный индекс (16 КБ, ≤60 КБ цели).
- `backlog.md` — полный слепок → `plans/archive/backlog-history-2026-10-15.md`; файл переписан: только открытые хвосты/owner-гейты + осознанные остатки v6 (116 КБ из 866 КБ).

### Оставлено без изменений (и почему)

- `plans/ARCHITECTURE.md` — на 2026-10-15 оставлен как исторический слепок (1.9 МБ), т.к. читался
  `tests/test_avatars_round1017.py:347` и служил provenance-источником для пинов промптов.
  **Обновлено 2026-12-06:** старый дневник перемещён в
  `plans/archive/ARCHITECTURE-journal-to-2026-10-07.md`, на его месте — компактная актуальная
  карта; тестовые строки (`WONTFIX`/`zstd`/`brotli`) сохранены в новой карте, тест не менялся.
- `plans/verification_cache.json` — **удалён 2026-12-06** как устаревший воспроизводимый кеш
  (актуальное evidence живёт в `plans/features/**/evidence` и `plans/reports/`).
- `plans/project.md`, `plans/docs/**` (включая canon/ и mca-round1027-plan.md) — действующие
  справочники/канон, активные ссылки из фич и тестов → оставлены.
- `plans/current_task.md`, `plans/workflow_state.md`, `plans/runtime_task.md` — user/Orchestrator-owned, не тронуты.

## Восстановление

Любой старый путь `plans/features/X/…` → `plans/archive/features/X/…`;
`plans/reports/F` → `plans/archive/reports/F` (кроме списка pinned выше);
`plans/metrics.md` (история) → `plans/archive/metrics-2026-10-15.md`.
Git-история перемещений: коммиты `chore(plans)` от 2026-10-15 (`git log --follow <path>`).

## Перемещения 2026-10-28 (PLANS-AUDIT)

- `plans/features/expression-bisect-2026-10-21-results/` → `plans/archive/features/expression-bisect-2026-10-21-results/` (19 файлов, `git mv`). Живые карты и `owner_inputs` на каталог не ссылались. Отчёт `plans/features/expression-bisect-2026-10-21.md` оставлен: его путь цитируют `current_task.md` и карта `asap-speech-arch`. Две относительные ссылки в этом отчёте переведены на архивный путь.

## Перемещения 2026-12-06 (PROJECT-DOCS-REORG-01)

- `plans/ARCHITECTURE.md` (1.9 МБ, дневник 03.09–07.10.2026) → `plans/archive/ARCHITECTURE-journal-to-2026-10-07.md`;
  на его месте — компактная карта `plans/ARCHITECTURE.md`; карты подсистем — `plans/docs/architecture/`.
- `README.md` (300 КБ, накопительный changelog) → `plans/archive/README-full-2026-12-06.md`;
  уникальные разделы вынесены в `docs/environment.md` и `docs/content-and-media.md`,
  новый README — актуальная карта/быстрый старт/эксплуатация.
- `UI_AUDIT_REPORT.md` → `plans/archive/reports/UI_AUDIT_REPORT-round1021.md`;
  в корне остался короткий указатель для совместимости.
- Удалены устаревшие копии workflow-реестров: `plans/archive/registries-2026-12-03/`
  (`progress_scope.json`, `workflow_state.md`), `plans/archive/legacy-exec-state-2026-12-03/`
  (`backlog.md`, `metrics.md`, `owner_live_checks.md`, `runtime_task.md`),
  `plans/archive/verification_cache-2026-10-23.json`; каноническое состояние — `plans/workflow.db`.
- Удалены точные дубликаты evidence в `plans/features/soul-1/evidence/glass-tiera/`
  (`_rev2_*`/`_strong_*`/`tma-android-*` копии) и `app-base2.js`; идентичные файлы
  сохранены под основными именами. Уникальные evidence и карты требований не тронуты.
