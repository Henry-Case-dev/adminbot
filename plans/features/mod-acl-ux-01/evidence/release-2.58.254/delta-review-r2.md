# 2.58.254 — подтверждение evidence-фикса REL254-R1-F01/F04 (r2)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4`.
**Кандидат:** `10f389d74674edb7b743384e0a0695e825189f43` (ветка `release/mod-acl-egress-2.58.254`, запушена; tree `b3f750594`), предыдущий tip `fb3f2d221` (r1 NEEDS_FIXES), код-тип `de5f6cd0f`, база `54546ab5b`.
**R1-артефакт:** `release-2.58.254/delta-review-r1.md` sha256 `71d357f6…281b`.

## Вердикт: APPROVED_FOR_DEPLOY

Оба пункта r1 закрыты evidence-only правкой: старый `manifest-dry-run-final-tip.txt` удалён, вместо него
`manifest-dry-run.txt` с явным заголовком «executed at HEAD=fb3f2d221»; §7 assembly переписан в
структурную формулировку (deploy target — head ветки на момент деплоя, `deployed_sha` берётся из
`git rev-parse HEAD` выложенного checkout, поэтому файл внутри коммита не может содержать SHA
собственного коммита). `60684c0dd` упоминается только как удалённый pre-evidence снимок, а не
«итоговый tip». Продуктовых/тестовых/версионных изменений между код-типом и новым tip нет; блобы
по-прежнему равны срезу `443a1eb76`; `git diff --check` чист, trailing whitespace в evidence — 0.
Деплой может таргетить **10f389d74**; манифест на нём (мой dry-run) даёт `deployed_sha 10f389d74`,
previous `54546ab5b`/2.58.253, version 2.58.254, dirty false.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/release-2.58.254/delta-review-r2.md",
  "verdict": "APPROVED_FOR_DEPLOY",
  "candidate": "10f389d74674edb7b743384e0a0695e825189f43",
  "tree": "b3f750594762d58d49a03a8283ec4ba6935bbbfe",
  "base": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
  "code_type": "de5f6cd0fdb74f81a3a45236670d2f0300180fc0",
  "previous_tip": "fb3f2d2216da829dc0bef3cfdc5a6cb17686fdb1",
  "r1_f01_closure": {
    "status": "CLOSED",
    "old_file": "test-output/manifest-dry-run-final-tip.txt deleted (was 60684c0dd labelled final tip)",
    "new_file": "test-output/manifest-dry-run.txt, header 'executed at HEAD=fb3f2d221… (branch head at assembly-corrective time; deploy target rule and self-reference limit: assembly section 7)'",
    "assembly": "§7 now states: deploy target = branch head at deploy time; no frozen deploy SHA; deployed_sha = git rev-parse HEAD of the deployed checkout (structural property); the fb3f2d221 snapshot is a time-of-edit snapshot, not a frozen target; postdeploy gate requires deployed_sha == actual deployed SHA, previous 54546ab5b/2.58.253, version 2.58.254, dirty false",
    "no_stale_claim": "60684c0dd appears only as the explicitly removed pre-evidence snapshot; no text calls it the final tip"
  },
  "r1_f04_closure": {
    "status": "CLOSED",
    "git_diff_check": "git diff --check 54546ab5b..HEAD rc 0",
    "evidence_scan": "0 trailing-whitespace lines under release-2.58.254/",
    "stripped": "base-36files.txt, base-knownred-4files.txt, candidate-37files.txt, candidate-knownred-4files.txt, js-pins-node.txt"
  },
  "evidence_honesty": {
    "recorded_run": "values match my own r1 dry-run at fb3f2d221: deployed_sha fb3f2d221, previous 54546ab5b/2.58.253, version 2.58.254, dirty false, branch release/mod-acl-egress-2.58.254",
    "self_reference": "confirmed structurally: a file inside a commit cannot contain that commit's own SHA; release_manifest.head_sha = git rev-parse HEAD; dry-run at the new tip 10f389d74 yields deployed_sha 10f389d74 (verified)",
    "not_misleading": "assembly explicitly labels the recorded snapshot as time-of-edit, not the deploy target"
  },
  "no_code_change": {
    "diff_code_type_to_head_excluding_plans": "empty",
    "blobs_equal_slice": {"services/telegram_send.py": "2759d2ac2681", "services/direct_chat_service.py": "2af124d1cbd3", "tests/test_outgoing_guard_round1022.py": "171b36da2744", "tests/test_mod_acl_ux_01_s4_172_egress.py": "b4c9f32372b7"},
    "routes": "0 diff, sha256 677bef0b… = ROUTES_SHA256_F11",
    "version": "APP_VERSION 2.58.254 unchanged"
  },
  "deployable_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "deploy_target_formulation": "ACCEPTED with freeze: deploy the reviewed branch head 10f389d74; the manifest written on that checkout must give deployed_sha 10f389d74, previous 54546ab5b/2.58.253, version 2.58.254, dirty false. A later head would need re-confirmation (docs-only delta can be re-approved quickly). The structural 'no frozen SHA' rule is correct and cannot be replaced by embedding the shipping SHA in the same commit.",
  "findings": {
    "blocking": [],
    "backlog": []
  },
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4"
}
```

## 1. Код не менялся

`git diff --name-status de5f6cd0f HEAD -- . ":(exclude)plans"` пуст; 4 продуктовых/тестовых blob'а
равны `443a1eb76`; `web/api/routes.py` — 0 diff, sha256 `677bef0b…`; `APP_VERSION` — 2.58.254.
Новый коммит `10f389d74` — только docs/evidence (assembly, manifest-файл, пять whitespace-файлов,
r1-артефакт).

## 2. Evidence честный

Заголовок нового файла прямо фиксирует checkout `fb3f2d221`; значения совпадают с моим
собственным dry-run на `fb3f2d221` из r1. §7 объясняет self-reference структурно и требует
записи манифеста на выложенном checkout; `60684c0dd` упомянут только как удалённый pre-evidence
снимок. Мой dry-run на новом tip `10f389d74` даёт `deployed_sha 10f389d74`, previous
`54546ab5b`/2.58.253 — то есть формулировка работает и на фактическом head.

## 3. Whitespace

`git diff --check 54546ab5b..HEAD` rc 0; сканирование evidence — 0 строк с trailing whitespace;
пять файлов `test-output/*.txt` очищены.

## 4. Deploy gate

Деплой — на `10f389d74` (reviewed head). После деплоя: манифест на выложенном checkout
(`deployed_sha 10f389d74`, previous `54546ab5b`/2.58.253, version 2.58.254, dirty false);
read-only `_maybe_sanitize` (маска `sk-…`, обычная строка байт-в-байт); fake-bot resume probe
(маска, один send); `_bare_sites(direct_chat_service)` пуст; served blobs
`telegram_send.py 81b4cbfe…`/`direct_chat_service.py 35f04dc2…`; healthz/version/schema/DDL;
prompt canon/settings digests; disk keep=2; откат code-only `54546ab5b`.

## 5. Гигиена

Read-only; seed `.deploy/release.json` создавался только для dry-run и удалён; временный
`%TEMP%\opencode\rel254r2` удалён.
