# EPIC-LP-RELEASE-01 — 2.58.347 release candidate identity

| Роль | Commit | Tree |
|---|---|---|
| База (2.58.346) | `255a8d143cc13b577590b9c6b2e68048c35c23a0` | `9cbfeee4714e0618afab65b8c645c86826d53c1a` |
| Fix 1 — moderation r3 | `74fcbadcfcdce7e44f12365b5391d519288b764e` | `43e547f67eee9dfbaaa246c6c73717255cc95e18` |
| Fix 2 — shortfall R11-F1 | `95f95842e5173b2e4ea58767e6c14b481a744361` | `c0e8678d994a421b69746246e18fce70c2b1608f` |
| Fix 3 — shop UI M1–M4 + CSS | `8b55a0d18367d730f13b9151cc6e78a6ce99c33f` | `262afbad12185b0bcbf3b54eaf403f504563a392` |
| Merge 1 (base + fix 1) | `bc7b458294d04be773f0ebbb3fc0ca9c938f5b85` | `43e547f67eee9dfbaaa246c6c73717255cc95e18` |
| Merge 2 (+ fix 2) | `cc986e870da9a96061272719e8ba015f6b83a8e0` | `bb58e8b0d32a4e282ce09393939dc6b4ad93c3e8` |
| Merge 3 (+ fix 3) | `776e634e8ce96e1ea091941c769b78b66e72da46` | `d8e9aff454599d495ff16ac1707f6d7ed1e7a173` |
| **Code candidate (version bump)** | **`7a0694942b888d6afa876ab0eab13f7244017632`** | **`4534099541956190bd58813ab6a6f5c97fc91a04`** |
| Release candidate (code + evidence) | `HEAD` этого worktree (`git rev-parse HEAD`) | см. `README.md` |

`Merge 1` tree равен tree fix 1: на чистой базе merge только этого среза
ничего не добавляет к самому fix-коммиту. Это прямая проверка, что срез
перенесён без изменений.

## Ancestry

```
255a8d14 (base 2.58.346)
├── 74fcbadc (fix 1 tip; chain be0b0648 → 5eab319c → d08e8853 → 74fcbadc)
├── 95f95842 (fix 2 tip; parent = base)
└── 8b55a0d1 (fix 3 tip; chain 1f977c19 → 8b55a0d1; base = parent of 1f977c19)
```

`git merge-base` каждого fix с базой = `255a8d14`. Ни один fix не является
ancestor базы. Ни один commit не подменён: tree каждого сверен с заявленным.

## Version / schema

- `config/settings.py::APP_VERSION` = `2.58.347` (runtime import проверен).
- `plans/docs/param-registry-round1025.meta.md` pin = `2.58.347`.
- Global migration head `PRAGMA user_version` = **63** (`services/database.py::
  _SCHEMA_VERSION_OBLIGATION_EFFECTS = 63`), не менялся.
- Shop schema revision = **55** (`services/shop_store.py::SHOP_SCHEMA_VERSION`),
  не менялся.
- Новых DDL/миграций нет: bump-коммит меняет 2 файла (settings + meta).

## Worktree / environment

| | |
|---|---|
| Worktree | `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-01-d2dcad687a27-4ec44b07` |
| Branch | `release/2.58.347-lp-fixes` |
| Base worktree (red-proof) | `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-01-base-oracle` (detached at `255a8d14`, tree `9cbfeee4`, clean) |
| Python | `/scratch/oc-abvenv312/bin/python` 3.12.16, pytest 9.2.0 |
| Node | v22.24.0 |
| Git | 2.39.5 |

`git status --porcelain` чист на code candidate `7a06949` (до добавления
этого evidence-каталога).
