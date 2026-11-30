# Release 2.58.279 — combined delta review r1

Status: **APPROVED_FOR_RELEASE_PREPARATION**

Candidate: `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` (tree `41d35c9fe00e84041204f2910cce341d9eacd863`, branch `release/2.58.279`, parent `a440f668abce29009084d7b2d043ddef905093ed`)
Base / deployed production / rollback: `e07b5955a53e957f15b3f924be0fdca303a14f29` (2.58.278, tree `b9999e3f6fdd12522da9e629525d2dea728a2fa6`, parent `4c0c13a3204b98d7d49a77d94a1dd6f7be359857`)
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-279-b84917ab5ee9-bf31c438` (clean, HEAD = candidate)

Ancestry: `merge-base --is-ancestor e07b5955a 0824c9ddd` = 0; `e07b5955a..0824c9ddd` contains exactly two commits (`a440f668a` LP-12-A cherry-pick, `0824c9ddd` assembly). No push, tag, deploy, SSH, restart, production read/write or live provider call was performed. All probes were read-only; product, test and shared plan files were not edited.

## Composition (`git diff --name-status e07b5955a 0824c9ddd`)

**20 paths**, exactly as expected:

| Group | Files | +/− |
| --- | --- | --- |
| LP-12-A (SOCIAL-CORE-DVACH) | 12 (3 `services/social_sources/*`, `services/web_content_extractor.py`, 6 fixtures, 2 test modules) | +2142 / −1 |
| Test-chat registry | 2 (`config/test_environment.py`, `tests/test_test_environment_registry.py`) | +83 / −0 |
| Version bump | 5 convention files | +9 / −9 |
| Predeploy evidence | 1 (`plans/reports/release-2.58.279-combined-predeploy-evidence.md`) | +107 / −0 |

Totals from git: `20 files changed, 2341 insertions(+), 10 deletions(-)` = 2142+83+9+107 and 1+0+9+0. `AGENTS.md` diff is empty. No `prompts/`, `media/`, `requirements.txt`, `pyproject.toml`, `uv.lock`, `docker-compose.yml` or `docs/` path appears in the delta; no path matching `migrat|schema|alembic|*.sql`.

## Byte identity of approved inputs

| Proof | Measured |
| --- | --- |
| `git diff 76596c8aa 0824c9ddd -- <12 LP paths>` | empty (exit 0) |
| All 12 LP blobs, assembly vs `76596c8aa` | `git rev-parse` equal for every path (no mismatch printed) |
| `git diff e07b5955a 0824c9ddd -- services/social_sources services/web_content_extractor.py` | SHA-256 `f7ce41b19ed156d170c0179e60ab17611dac517446eeab84ff74697a39861127`, 58089 bytes |
| `git diff e07b5955a 76596c8aa -- <same subset>` | same SHA-256 `f7ce41b1…`, 58089 bytes |
| `git diff e07b5955a <assembly> -- <12 LP paths>` | SHA-256 `058b500e930b7cf9e1c3b2ee582eb6607ee0bac7edc61e67adfe725a273c71b0`, 119621 bytes; identical for the base→`76596c8aa` diff |
| Cherry-pick tree vs `76596c8aa` tree | both `236c2d5e0832f046ca3e48c480132fcbdaea345d` |
| `config/test_environment.py` blob | `92da9c189de0b98a9e422a3ad3d1422ff763032e` = `f3a916b56:config/test_environment.py` |
| `tests/test_test_environment_registry.py` blob | `c5aa0afc9837263081934b48991f3d5c21fc9114` = `f3a916b56:tests/...` |
| `git diff f3a916b56 0824c9ddd -- config/test_environment.py tests/test_test_environment_registry.py` | empty (exit 0) |

## Version identity 2.58.278 → 2.58.279

- `config/settings.py:3618` `APP_VERSION = "2.58.279"`; `git diff --numstat` = `1 1` and the only changed line is that literal (the long APP_VERSION history comment is intact).
- Occurrences of `2.58.279` per convention file: `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md` 1, `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1 = **5 files / 9 occurrences**.
- Reverse proof: replacing `2.58.279` with `2.58.278` in each of the five committed blobs reproduces the base blob byte-for-byte (`True` for all five).
- Runtime probes on the committed tree (project venv, worktree first on `sys.path`): `config.settings.APP_VERSION = 2.58.279`; `services.deploy_identity._runtime_app_version() = 2.58.279`.
- `2.58.278` remains only in the two release evidence reports (`release-2.58.278-...` and the new one that records the base version); no product code or test pin keeps the old literal.

## Deployment safety

- No migration/DDL/schema: no changed path and no added diff line contains `CREATE TABLE`/`ALTER TABLE`/`CREATE INDEX`/`schema_version`/`migration` (the sole match is the evidence file's explicit non-claim sentence). `services/param_catalog.py` blob is identical at base and assembly (`d14365bd507f537e198cb2de89d486d4d2bdccc2`).
- No settings value, flag default, prompt, media, embedding identity or provider/quota change: the five version files differ only by the literal; `prompts`/`media` diff empty.
- No new pip dependency: `requirements.txt`/`pyproject.toml`/`uv.lock` unchanged; the new package imports only stdlib (`asyncio/html/json/logging/re/time/dataclasses/datetime/html.parser/typing/urllib.parse`) plus `services.safe_fetch` and its own contract. No `httpx`, `subprocess` or shell use in `services/social_sources/`.
- Rollback exists and is an ancestor: `e07b5955a` (2.58.278), verified above.
- Deployment path is a systemd git checkout (`git pull --ff-only`); there is no Dockerfile/file-list that enumerates package directories, so the new `services/social_sources/` package ships with the checkout. `py_compile` of both changed tools = exit 0.
- Evidence artifact references (`plans/features/.../lp-12-a-review-r1.md`, `test-chat-registry-review-r1.md`, `test-chat-identity-2026-12-01.md`) are **not** copied into the release tree (`git cat-file -e` = 128 for each), exactly as the evidence states ("referenced, not copied"). The registry docstring path is likewise absent from this branch (planning commit `ff4585fad` is not in the release branch) — accepted non-blocking docs gap (test-chat review R1-F3), no runtime reader.

## Tests run by the reviewer on the committed tree

Runner: `C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest -q`, cwd = release worktree.

| Run | Result |
| --- | --- |
| `tests/test_social_sources_dvach.py` | **37 passed** |
| `tests/test_social_sources_fetch_article.py` | **6 passed** |
| `tests/test_web_content_extractor.py` | **25 passed** |
| `tests/test_test_environment_registry.py` | **3 passed** |
| four files together | **71 passed** (7.58 s) |
| `tests/test_tool_router.py` + `tests/test_tool_schemas.py` | **63 passed** (6.31 s) |
| six files together (focused batch) | **134 passed** (7.37 s) |
| `tests/test_q07_field_stats.py` | **10 passed** |
| `tests/test_release_manifest.py` + `tests/test_deploy_identity.py` (version/bump sanity) | **58 passed** |
| `python -m compileall -q services web config tests handlers` | exit 0 |
| `git diff --check e07b5955a 0824c9ddd` | exit 0 |

## Pre-existing 668/674 failures reproduced on the exact base

- Assembly: `pytest tests/test_tool_chains_round1026.py tests/test_memory_lookup_round1026.py -q` → **2 failed / 92 passed**; both `assert len(pc.REGISTRY) == 668`, actual **674**.
- Base: same run in the registered worktree whose HEAD is exactly `e07b5955a` (`release-2-58-275-assembly-...`, only three unrelated modified PNG evidence files) → **2 failed / 92 passed**, same `674 == 668`.
- `services/param_catalog.py` blob identical at base and assembly; neither pin test nor `param_catalog.py` is in this delta. The failure is pre-existing test debt, unrelated to LP-12-A or the registry, and was intentionally not "fixed" here. Non-blocking.

## Validity of the two approved review verdicts (no drift)

| Input | Review artifact at review commit | SHA-256 measured | Verdict |
| --- | --- | --- | --- |
| LP-12-A `76596c8aa` | `d7a1089c60626e578a9420c5ea4395fb188e3355:plans/features/epic-living-personality/evidence/lp-12-a-review-r1.md` | `3459d73a23247108d95d7d97880e7a860c0a9d13fdb7bba764ce7af853fc8683` (14977 bytes) | `APPROVED_FOR_RELEASE_PREPARATION`, 4 non-blocking findings (unused `field`; `read_post` thread inference for nested replies, unreachable in this slice; self-closing `<script/>`; `0` attachments → `None`) |
| Test-chat registry `f3a916b56` | `c7134e9a5:plans/features/epic-living-personality/evidence/test-chat-registry-review-r1.md` (also present at `d7a1089c6`) | `ef1ee6cd327f3febde483b5ac85d6152f48351a2ac6361ab37b54e7ee57ae58e` (10531 bytes) | `APPROVED_FOR_RELEASE_PREPARATION`, R1-F1 integration (avoided here), R1-F2 guard scope, R1-F3 dangling evidence path — all non-blocking |

Both artifact hashes equal the values recorded for the reviews, and the reviewed candidate blobs are byte-identical in this assembly (section above), so both verdicts transfer to the exact assembled content without re-binding or drift. The test-chat review's integration instruction was followed literally: product+test blobs taken from `f3a916b56`, `AGENTS.md` not applied (base blob preserved).

## Independent boundary / counterexample checks

- URL classifier rejects look-alikes and non-HTTP schemes: `evil2ch.hk`, `2ch.hk.evil.com`, `2ch.su@evil.com`, `file://2ch.hk/...` → `False`/`None`; legitimate thread/board URLs parse correctly (`#fragment` → `focus_num`, OP fragment dropped). `sub.2ch.su` and `https://2ch.su:8443/...` are accepted, with the non-standard port dropped from the canonical URL — non-blocking cosmetic edge, all HTTP still goes through `SafeFetcher(trusted=False)` with the existing SSRF/destination guard.
- Read path is unchanged in contract: the extractor hook sits at the top of `extract_document()`, which both `extract()` and `tool_router.fetch_article` use; `services/tool_router.py`, tool schemas and param catalog are untouched; 2ch links no longer reach trafilatura/Tavily/Exa (deliberate reviewed design).
- Tests are hermetic: `FakeFetcher` stubs only, fixtures under `tests/fixtures/social_sources/`, no live HTTP; no token/password/secret strings in the new modules (`tav`/`exa` literals are dummy constructor keys in a test).
- Registry is data-only: `git grep test_environment` finds only the guard test; production modules do not import it, no flag/ACL/payment bypass.

## Findings

None blocking. Carried pre-existing non-blocking items remain as recorded in the two review artifacts (LP-12-A F1–F4; test-chat R1-F2/R1-F3). The 668→674 pin debt is pre-existing on the base and explicitly out of this release's scope.

## Non-claims

No deployment, push, tag, production identity/effective-state, health, live behavior or post-deploy check is claimed. Live reachability of `2ch.su` from the target Linux host remains unverified (documented in the combined evidence); the registry has no production consumer yet. This verdict covers only the exact assembled commit `0824c9ddd` and is bounded pre-deployment preparation approval.
