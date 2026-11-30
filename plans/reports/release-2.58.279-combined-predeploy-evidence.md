# Release 2.58.279 — combined local predeploy evidence

- Status: locally assembled and checked; no push, no tag, no deployment, no SSH/recon, no restart, no production read/write, no live Telegram/provider call.
- Branch: `release/2.58.279`.
- Exact assembly base: `e07b5955a53e957f15b3f924be0fdca303a14f29` (deployed production 2.58.278), tree `b9999e3f6fdd12522da9e629525d2dea728a2fa6`, parent `4c0c13a3204b98d7d49a77d94a1dd6f7be359857`.
- Both approved inputs have the same parent `e07b5955a`, so the union is a clean fast-forward-style stack; no product code was rewritten at assembly time.
- Rollback target for a future deployment: `e07b5955a53e957f15b3f924be0fdca303a14f29` (2.58.278).

## Inputs and independent reviews (referenced, not copied)

| Input | Candidate commit | Review commit | Review artifact | SHA-256 | Verdict |
| --- | --- | --- | --- | --- | --- |
| LP-12-A SOCIAL-CORE-DVACH (dvach adapter + 2ch `fetch_article` branch) | `76596c8aa7717d78788927459f220f69862b9790` | `d7a1089c60626e578a9420c5ea4395fb188e3355` | `plans/features/epic-living-personality/evidence/lp-12-a-review-r1.md` | `3459d73a23247108d95d7d97880e7a860c0a9d13fdb7bba764ce7af853fc8683` | `APPROVED_FOR_RELEASE_PREPARATION` |
| POST-DEPLOY-TEST-CHAT-01 registry (data + guard test only) | `f3a916b56f25abe695b0b88e47065d9d206f49eb` | `c7134e9a5` | `plans/features/epic-living-personality/evidence/test-chat-registry-review-r1.md` | `ef1ee6cd327f3febde483b5ac85d6152f48351a2ac6361ab37b54e7ee57ae58e` | `APPROVED_FOR_RELEASE_PREPARATION` |

- Both review SHA-256 values were recomputed from the exact blobs via `git cat-file blob <review-commit>:<path>` in a byte-preserving subprocess (not a PowerShell text pipeline). They match the values recorded for review.
- The test-chat candidate commit also touched `AGENTS.md`. **Only** `config/test_environment.py` and `tests/test_test_environment_registry.py` were taken. The candidate `AGENTS.md` was deliberately **not** applied: the canonical planning `AGENTS.md` is already updated and the reviewer explicitly warned against applying the candidate file on this product line.

## Commits applied (base → assembly)

| # | Commit | Content |
| - | --- | --- |
| 1 | `a440f668abce29009084d7b2d043ddef905093ed` | Cherry-pick of `76596c8aa` (LP-12-A). Tree `236c2d5e0832f046ca3e48c480132fcbdaea345d` is identical to `76596c8aa`'s tree. |
| 2 | (working-tree staging) | `git checkout f3a916b56 -- config/test_environment.py tests/test_test_environment_registry.py` |
| 3 | (working-tree staging) | Version bump `2.58.278` → `2.58.279` (5 files / 9 occurrences) |
| 4 | this commit | This evidence file |

The cherry-pick carried the original 12-file LP-12-A delta (`+2142/−1`); the exact final tip/tree is the commit containing this file and is reported by the release-assembly command output.

## Version identity

- Canonical single source: `config/settings.py` → `APP_VERSION = "2.58.279"`.
- Only the literal changed in `config/settings.py` (diff `1 1`); the long APP_VERSION comment/history line is byte-identical after substituting the version back.
- Version-only change set follows the established convention (5 files / 9 replacements): `config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1).
- For every one of the five files, replacing `2.58.279` back with `2.58.278` reproduces the base blob exactly — no settings value, comment, border or unrelated token changed.
- Runtime probe (project venv, worktree first on `sys.path`): `APP_VERSION= 2.58.279`.
- Historical `2.58.278` strings remain only in the previous release record `plans/reports/release-2.58.278-combined-predeploy-evidence.md`.

## Assembly identity proofs

| Proof | Result |
| --- | --- |
| `git diff e07b5955a <assembly> -- services/social_sources services/web_content_extractor.py` vs `git diff e07b5955a 76596c8aa -- <same>` | byte-identical, SHA-256 `f7ce41b19ed156d170c0179e60ab17611dac517446eeab84ff74697a39861127`, 58 089 bytes each |
| `git diff 76596c8aa <assembly> -- services/social_sources services/web_content_extractor.py` | empty |
| Cherry-pick tree vs `76596c8aa` tree | both `236c2d5e0832f046ca3e48c480132fcbdaea345d` |
| `config/test_environment.py` blob vs `f3a916b56:config/test_environment.py` | both `92da9c189de0b98a9e422a3ad3d1422ff763032e` |
| `tests/test_test_environment_registry.py` blob vs `f3a916b56:tests/test_test_environment_registry.py` | both `c5aa0afc9837263081934b48991f3d5c21fc9114` |
| `git diff e07b5955a <assembly> -- AGENTS.md` | empty (candidate `AGENTS.md` not applied) |
| `git diff e07b5955a <assembly> -- prompts media` | empty (no prompt/media change) |
| `git diff e07b5955a <assembly> -- config/settings.py` | `1 1` — only the APP_VERSION literal |
| `services/param_catalog.py` blob, base vs assembly | both `d14365bd507f537e198cb2de89d486d4d2bdccc2`; no diff in the two 668-pin tests |

## Changed files (base → assembly, `git diff --numstat`)

```
39	0	services/social_sources/__init__.py
214	0	services/social_sources/contract.py
924	0	services/social_sources/dvach.py
52	1	services/web_content_extractor.py
29	0	tests/fixtures/social_sources/boards_trimmed.json
29	0	tests/fixtures/social_sources/catalog_excerpt.json
38	0	tests/fixtures/social_sources/index_excerpt.json
57	0	tests/fixtures/social_sources/thread_299474.json
8	0	tests/fixtures/social_sources/thread_info.json
34	0	tests/fixtures/social_sources/thread_invalid_post.json
546	0	tests/test_social_sources_dvach.py
172	0	tests/test_social_sources_fetch_article.py
25	0	config/test_environment.py
58	0	tests/test_test_environment_registry.py
1	1	config/settings.py
1	1	plans/docs/param-registry-round1025.meta.md
3	3	tests/test_q07_field_stats.py
3	3	tools/ui_mod_acl_m4b2_status_e2e.py
1	1	tools/ui_mod_acl_m4b3_status_e2e.py
+	this evidence file (new)
```

The LP-12-A portion is exactly `+2142/−1` across 12 files; the test-chat portion is exactly `+83/−0` across 2 files; the version bump is exactly `+9/−9` across 5 files; this evidence file is the only other addition.

## Verification (real counts)

Runner: `uv run --offline pytest -q`, from this worktree, on the assembled tree.

| Run | Result |
| --- | --- |
| `tests/test_social_sources_dvach.py` | **37 passed** (4.59 s) |
| `tests/test_social_sources_fetch_article.py` | **6 passed** (5.21 s) |
| `tests/test_web_content_extractor.py` | **25 passed** (5.40 s) |
| `tests/test_test_environment_registry.py` | **3 passed** (5.29 s) |
| Four files together | **71 passed** |
| Focused combined batch: social sources (2 files) + `test_web_content_extractor` + `test_test_environment_registry` + `test_tool_router` + `test_tool_schemas` | **134 passed** (8.45 s) |
| `python -m compileall -q services web config tests handlers` | exit 0 |
| `git diff --check` | exit 0 |
| Runtime version probe | `APP_VERSION= 2.58.279` |

### Known pre-existing 668/674 param-catalog failures (classified, not edited)

- On the assembly: `pytest tests/test_tool_chains_round1026.py tests/test_memory_lookup_round1026.py -q` → **2 failed / 92 passed**; both failures are `assert len(pc.REGISTRY) == 668` with actual **674**.
- Reproduced on a fresh detached worktree of the exact base `e07b5955a` (created via `workflow_housekeeping.py worktree-path`, registered, removed cleanly afterwards without `--force`): **2 failed / 92 passed**, same `674 == 668`.
- `services/param_catalog.py` blob is identical at base and assembly (`d14365bd…`), and neither pin test nor `param_catalog.py` appears in this delta. Conclusion: pre-existing test debt unrelated to LP-12-A or the test-chat registry; the stale `668` asserts were intentionally **not** edited at assembly time.

## Scope and non-claims

- No DDL/schema/migration, flag default, settings value, prompt, media asset, provider, quota, fallback, credential or unrelated route changed by this assembly; embedding identity (`gemini-embedding-001`, 3072) and stored vectors untouched.
- The LP-12-A delta keeps every reviewed behavior (additive social contract, SafeFetcher-only dvach adapter, unknown ≠ 0, no script/style leak, `extract_document()` host hook covering both `extract()` and `fetch_article`); the test-chat delta is data-only registry plus guard test.
- Non-blocking LP-12-A review findings (unused `field` import; `read_post` thread inference limited to OP; self-closing `<script/>`; attachments `0 → None`) remain recorded in the review and are not changed here.
- Not claimed: combined 2.58.279 delta review, push/tag/deploy, production identity/effective-state, live behavior, live readiness of `2ch.su` from the target Linux host, or any post-deploy check. The assembly stops for the bounded combined review before delivery.
