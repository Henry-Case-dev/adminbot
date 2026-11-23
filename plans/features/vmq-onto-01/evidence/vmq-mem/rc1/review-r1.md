# VMQ-MEM-RC1 (B1) - независимое ревью facade-кандидата a0858eea4

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC1 (B1) facade",
  "verdict": "NEEDS_FIXES",
  "candidate": "a0858eea48fd2ab1a8c28f470ad5fb565d8c6e6a",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "scope": {
    "product_files": ["services/mca_episodes.py"],
    "tests": ["tests/test_vmq_mem_rc1_episode_facade.py"],
    "evidence": ["plans/features/vmq-onto-01/evidence/vmq-mem/rc1/"],
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "map_or_progress_touched": false
  },
  "tests": {
    "focused": "8 passed",
    "affected": "160 passed",
    "py_compile": 0,
    "diff_check": 0,
    "snapshot_probe": "reproduced read-only: before 200/192/{9..16}; after 200/188/{5..16}; rejected 3/4 absent"
  },
  "blocking": [
    {
      "id": "RC1-R1-01",
      "severity": "blocker",
      "summary": "redirect source in top limit consumes legacy capacity; >limit active legacy under-reserved",
      "repro": "205 active legacy 1000..1204 (updated_at 1000+sid), redirect old_id=1000 with updated_at=5000, 50 new, limit=200 -> 199 legacy 1006..1204 + 1 new; expected 200 legacy 1005..1204, no new",
      "expected": "newest limit ACTIVE legacy; redirect source not counted in reserved capacity",
      "actual": "legacy query LIMIT 200 includes redirect 1000; after redirect filter 199 legacy; code fills remaining with new and misses active 1005",
      "fix": "exclude redirects in legacy SQL before LIMIT (NOT EXISTS/LEFT JOIN), or fetch enough/iterate; add >limit+redirect test",
      "contract": "08851280e §3.2 active legacy + §3.2.4 redirect sources; current tests cover 12-legacy redirect and 205-legacy no-redirect, not the combination"
    }
  ],
  "nonblocking": [
    "RC1-R1-02",
    "RC1-R1-03",
    "RC1-R1-04",
    "RC1-R1-05",
    "RC1-R1-06"
  ],
  "rows": {
    "VMQ-MEM-02": "REVIEW",
    "VMQ-MEM-03": "REVIEW",
    "VMQ-MEM-04": "REVIEW"
  },
  "rc1_bound": false,
  "b_closure": false,
  "rfl": [
    "RC1 is pool-level only; downstream _episode_candidates top_k/scoring unchanged; 3/14 may persist",
    "<Old_Episode> episode channel and legacy message-refs = RC7/RFL; no B closure",
    "vector/L1/Writer and snapshot age 2.58.225 vs deployed 2.58.238",
    "snapshot probe before algorithm is a local replica, not the live 2.58.238 process",
    "no MEM-02/03/04 VERIFIED; no whole-VMQ"
  ],
  "next_action": "Builder fixes redirect-before-limit + adds >limit+redirect (and id-dupe) test; re-review; PM may bind RC1 as increment after that, without VERIFIED for MEM-02/03/04."
}
```

## 1. Scope / lineage

- Candidate `a0858eea4` (tree `e495001e5ff3d3ebc2c1a6c04fbd9f58fa3b1ad3`), base `b81ec52aa` (2.58.238, tree `caf6ae38641a82d289424b40cdc4dc539225b71c`), contract `08851280e`.
- Diff: `services/mca_episodes.py` +66/-22; `tests/test_vmq_mem_rc1_episode_facade.py` +247; evidence rc1 5 files. Других product-файлов, DDL/ACL/UI/embedding, map/progress/workflow нет.
- Product file only `services/mca_episodes.py::list_stories_for_retrieval`; scoring `_episode_candidates`, `mca_retrieval_context.py`, `direct_chat_service.py`, `database.py` не менялись.

## 2. Logic и blocker

Код:
1. `legacy_rows` = `lore_stories` + predicate + `mapped` filter, `ORDER BY updated_at DESC, id DESC LIMIT limit`.
2. Redirect-источники фильтруются **после** `LIMIT`; если `len(legacy_rows) >= limit`, возвращаются только legacy.
3. Иначе новые `repo.list_stories(limit=limit)` + прежние фильтры/redirect + удаление id-дублей; `remaining = limit - len(legacy_rows)`; merge; sort `(-updated_at, str(id))`; `out[:limit]`.

**RC1-R1-01 (blocker, code edge):** redirect-источник в top-`limit` съедает ёмкость legacy. Если active legacy больше limit и redirect новее active legacy, после фильтра остаётся `limit-1` legacy; код добирает новую историю и теряет следующую active legacy. Это нарушает contract 3.2 "active legacy (не больше limit)" + 3.2.4 redirect.

Repro (не входит в 8 тестов):
- 205 active legacy ID 1000..1204, `updated_at=1000+sid`; redirect `old_id=1000` с `updated_at=5000`; 50 new; limit 200.
- Ожидание: 200 legacy 1005..1204, new 0.
- Факт: 199 legacy 1006..1204 + 1 new; missing 1005.
- Fix: исключить redirect в legacy SQL до `LIMIT` (`NOT EXISTS`/`LEFT JOIN`) или добрать/итерировать; добавить тест больше-limit + redirect.

Прочие проверки: mapped/excluded/rejected исключены в SQL до `LIMIT`; id-дубли новых удаляются по `legacy_ids`; tie-break `updated_at DESC/id ASC` стабилен (string id); output не больше limit; фильтры/scoring не изменены. Отдельного id-dupe теста нет (nonblocking test gap).

## 3. Tests / snapshot

- Focused: `pytest tests/test_vmq_mem_rc1_episode_facade.py -q` -> **8 passed**.
- Affected: `pytest tests/test_vmq_mem_rc1_episode_facade.py tests/test_mca05_episodes_stories_round1027.py tests/test_mca07_retrieval_context_round1027.py tests/test_p0_old_lore_quarantine.py tests/test_vmq_m1_episode_contract.py -q` -> **160 passed**.
- `py_compile` 0; `git diff --check` 0.
- Snapshot probe read-only (independent run): before total 200/new 192/legacy 9..16; after total 200/new 188/legacy 5..16; rejected 3/4 absent. Совпадает с `snapshot-before-after.json`.
- 8 тестов покрывают before/after, repo-honors-limit, mapped/excluded/redirect, legacy больше limit без redirect, no-new, determinism. Комбинация больше-limit + redirect не покрыта и падает по counterexample.

## 4. RFL / rows

- RC1 - **pool-level**, не B closure: downstream `_episode_candidates` top_k/scoring не менялся; 3/14 может сохраняться; нужен downstream замер.
- `<Old_Episode>` episode channel и legacy message-refs 5..16 = RC7/RFL; no B closure.
- Vector/L1/Writer/latency и snapshot 2.58.225 vs deployed 2.58.238 = RFL; snapshot probe - локальный replica, не live 2.58.238.
- Rows: `VMQ-MEM-02/03/04` -> **REVIEW**, VERIFIED не добавляется; RC1 evidence **NEEDS_FIXES**, `rc1_bound=false`, `b_closure=false`.
- PM может привязать RC1 как инкремент только после fix+re-review; сейчас нельзя.

## 5. Команды / evidence

```powershell
cd C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-mem-rc1-a13843763f4d-daea29ec
python -m pytest tests/test_vmq_mem_rc1_episode_facade.py -q
python -m pytest tests/test_vmq_mem_rc1_episode_facade.py tests/test_mca05_episodes_stories_round1027.py tests/test_mca07_retrieval_context_round1027.py tests/test_p0_old_lore_quarantine.py tests/test_vmq_m1_episode_contract.py -q
python -m py_compile services/mca_episodes.py tests/test_vmq_mem_rc1_episode_facade.py
git diff --check b81ec52aa..a0858eea4
python plans/features/vmq-onto-01/evidence/vmq-mem/rc1/snapshot_probe.py
```

- Candidate `a0858eea4` tree `e495001e5ff3d3ebc2c1a6c04fbd9f58fa3b1ad3`; base `b81ec52aa` tree `caf6ae38641a82d289424b40cdc4dc539225b71c`; diff hash `64000ca23b86cdea6890789dbda7084fde498486`.
- Service sha256 `fdb3cede75de639d32fb029ecb7e4e768f653af4bfd3c5a8403a093cff1cc308`; test `46a5ae866b521f7014297fe08690ef40d4ceb4b1835c506e5f509a9985c81c83`; implementation `470fd8bb5fedcf8101816a4c72a94a4a5c821a4cf5339ba90d04a46e2c2f3239`; snapshot JSON `8426b07893d8de0a49ddd561ff916d517e255736fa327cf927dd8bd321a3dcc4`; probe `bfdf32dca713f4d09c8782ef1edd0481c563851fe560809dde6b5c9d99e90329`; tests.txt `763dd214b450445bc18a7fd1b9c2dc22cb76ffa2d914bc8ab0525dba021fb99f`; candidate.diff `5630ac93827437565186fa81c9a75a127b2ae53d72b31978b1d43dc7d8e83775`.