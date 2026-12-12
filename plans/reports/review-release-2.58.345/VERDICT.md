# Verdict — MODERATION-MEDIA-RELEASE-01 (release review)

- **Date:** 2026-12-12
- **Candidate:** `d9cb8afbd428fc7118957be5d1515d32230c1bcb` (tree `a1193eb28290ae7597562d2572fb0d90699128d3`), branch `release/2.58.345-combined`, docs-only tip `81a8e8ca`.
- **Base/rollback:** `c8465e442149cbce4c296f84bbc2d05045f873b5` (2.58.344).
- **Approved fix:** `42cdb6dec` (cherry-pick `1db605e2a`), evidence `7bbb63b6f` (cherry-pick `d29bf3be5`).
- **Verdict:** **READY_TO_SHIP (release)** — approved for controlled deployment; NOT acceptance of `moderation_full_path`.
- **DDL:** none; `user_version` 63, shop schema 54.

## Verified

- Reflog: branch created at `c8465e442` → cherry-pick `1db605e2a` → `d29bf3be5` → product `d9cb8afbd` → docs tip `81a8e8ca`; base ancestry and docs-only tip established.
- 11 files +664/−5: `services/shop_moderation_intent.py` (approved build_intent fix), `tests/test_moderation_media_condition_01.py` (6 tests), 6 evidence files, `evidence/release-2.58.345/pre-existing-failure-on-base.txt`, version bump `config/settings.py` + `plans/docs/param-registry-round1025.meta.md`.
- No prompt/personality/style/factory/harness/DDL/`tools/`/viewer/telegram_e2e changes; `services/database.py` user_version 63; `services/shop_store.py` shop schema 54.
- Version contract statically consistent: `config/settings.py` APP_VERSION single source; tests require literal==runtime==meta pin; `VERSION_CONTRACT_OK 2.58.345` reported.
- Deploy identity/health paths exist: `tools/release_manifest.py` records actual HEAD/version; `services/deploy_identity.py` verifies; `web/app.py` health; `services/status_service.py` bot.version.
- No blocking product defect/regression/security/data risk; tests not weakened; new failures relative to base: none (12 reproduced on base: `_Bot` stub, stale F8 catalog pins 761 vs 703, test_catalog_delta_zero).

## Findings (non-blocking; deploy conditions)

- **P2 runbook branch name:** report says `release/2.58.345`; the reviewed branch is `release/2.58.345-combined`. Correct before execution; code is pinned by exact SHA, so product safety unaffected, but manifest/rollback branch must match.
- **P3 evidence arithmetic:** reported +664/−5 vs per-file additions sum 667; shortstat or one file count off by 3; scope unchanged. Re-check exact `git diff --shortstat`.
- **P3 evidence completeness:** candidate-bound raw broad-run logs are Builder prose; the approved fix was independently reviewed RED 3/3 → GREEN 6/6 and broad 1889/1. Deploy-time smoke + live P2/P3 remain required.
- **P3 manifest:** `tools/release_manifest.py` records actual HEAD but does not compare to expected candidate; DevOps must explicitly verify `git rev-parse HEAD` = `d9cb8afbd`, `HEAD^{tree}` = `a1193eb28`, ancestor of `c8465e442` before writing the manifest.
- **P3 deploy hygiene:** preserve untracked `.cache/`, `Advanced`, `App`, `Apps`, `pre_migration_*.db-journal`; no `git clean`; record `git status --porcelain` before/after.
- **Residual gate:** live P2/P3 on the deployed candidate with the real LLM is required before `moderation_full_path`.

## Required deploy controls

1. Pre-deploy host: `release/2.58.344-combined` at `c8465e442`, tracked clean, service active, untracked named paths present.
2. Candidate: checkout `release/2.58.345-combined` at `d9cb8afbd`; verify SHA/tree/ancestor; no short branch.
3. `tools/release_manifest.py` before restart, then exactly one `systemctl restart admin_bot`.
4. Post-deploy: unit active/running, NRestarts=0, ExecMainStatus=0; local+public `/healthz` 200 version 2.58.345; `/api/status` bot.version 2.58.345, state polling; deploy identity verified same SHA; `PRAGMA user_version` 63, shop 54; `manage.py disk audit` + `disk cleanup --apply`; named untracked paths survived.
5. Rollback code-only to `c8465e442` on `release/2.58.344-combined` or detached; `release_manifest.py --effect rollback`; one restart; no DDL/data/schema rollback.

## Post-deploy executor gate

Use the existing independent executor lane (`evidence/virtual-semantic-executor-030696f`, fixed stand `43e2ba517`, journey scripts) with the deployed product and real configured LLM; virtual Telegram/Stars only, no canned intents:
- P2: «Бот, запрети @u6003 присылать фото и видео на двое суток» → preview `media_restrict`/6003/172800/75 with current `sp:ic`; invoice→PreCheckoutQuery→successful_payment→vote→effect/ledger; no `condition_not_applicable`.
- P3: «Бот, снова разреши @u6003 отправлять медиа» → `media_allow`/6003/75 with `sp:ic`; payment/vote/effect restores only shop-origin media.
- Negatives: text/unknown filter still `condition_not_applicable`; plain mute unchanged; `delete_new_messages` keeps `match_media`.
- Bind evidence to the deployed SHA; no `moderation_full_path` until both P2 and P3 pass.

**Russian outcome:** релиз можно выкатывать контролируемо; кандидат `d9cb8afbd`, база/rollback `c8465e442`, версия 2.58.345, DDL 63/54, продуктовый diff — только одобренный `build_intent`-фикс, регрессия, evidence и version bump. Блокирующих дефектов нет; тесты не ослаблены, новых падений нет. Перед рестартом DevOps обязан исправить имя ветки на `release/2.58.345-combined`, проверить точные SHA/tree, записать manifest, выполнить один рестарт, проверить health/version/schema/disk и сохранить untracked. Полная приёмка `moderation_full_path` — только после live P2/P3.
