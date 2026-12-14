# Merges and release branch composition — 2.58.349

## Integration already present at branch start

`release/2.58.349-lp-fixes` создана из `2fecfc8a9`; вся интеграция уже
находится в линейке `574df719d` (merge commit) с evidence/review-коммитами
`15edcd8ef` и `2fecfc8a9`. Новых merge/rebase/force-push в этой задаче не
было.

| Срез | Ветка / tip | В integration |
|---|---|---|
| Media-scope | `fix/moderation-media-scope-2026-12-14` @ `c846a2e5b` | `9b25333a9` + `ae9d681db` влиты merge-коммитом `574df719d` |
| Numeric-target | `fix/moderation-numeric-target-2026-12-14` @ `e9f3517c1` | `47c75fefd` влит merge-коммитом `149f85fab` |
| Avatar tier first-confirm | `fix/shop-avatar-tier-confirm-2026-12-14` @ `303bc920c` | `19aa819fb` влит merge-коммитом `b58305294` |
| Ops retention | `ops/prod-disk-cleanup-2026-12-14` @ `fa8b1bfac` | `40553fdcc` влит merge-коммитом `6c8a4bd01` |
| Visual evidence 349 | `evidence/moderation-release-integration-349` @ `2fecfc8a9` | package `15edcd8ef`, review `2fecfc8a9` |

Конфликтов при сборке релиза не было: release-коммиты только добавляют
version bump и evidence поверх уже собранного кандидата.

## Release commits on `release/2.58.349-lp-fixes`

1. `a25d9d65b` — `release(2.58.349): moderation fixes, retention lifecycle and version bump`.
   Изменены только `config/settings.py`,
   `plans/docs/param-registry-round1025.meta.md`, `README.md`, `CHANGELOG.md`.
2. Evidence commit `evidence/epic-lp-release-349-01/**` (этот пакет;
   SHA будет в handoff/remote ref).

## Filenames unchanged

`git diff --name-status 574df719d..a25d9d65b -- . ':!evidence/**'` содержит
ровно четыре файла version bump. Никакие handlers/services/web/tests не
менялись относительно проверенного `574df719d`.
