# r1 hash addendum: W3-F1-R1-EVID-01 re-check

Роль: Reviewer (subagent). Модель: DeepSeek V4.1 Flash 1017. Дата: 2026-11-20, локальное время 18:15 +12:00.
Кандидат: fix/mod-acl-w3-503 @ afe9beb2478fb19f435319cb07e0aa3264b2bb87 (docs-only tip после 35c832996).
Режим: read-only; записан только этот addendum (untracked, без коммита). Полный product suite не перезапускался.

```json
{
  "review": "W3/F-1 evidence hash addendum",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "afe9beb2478fb19f435319cb07e0aa3264b2bb87",
  "previous_candidate": "35c8329963fd22cc5d3730f3b6412ceb36e63429",
  "functional_commit": "0a8571acc9f3bfff3fcf5f6f8ce8b53a0c2ff8c8",
  "base": "26b8880c64283457434fdbec58f65e0dd3eafd25",
  "blocker": "W3-F1-R1-EVID-01",
  "blocker_status": "RESOLVED",
  "product_unchanged": true,
  "evidence_diff_only": "35c832996..afe9beb24: only implementation.md",
  "product_diff_since_functional": "0a8571acc..afe9beb24 -- web tests tools: empty",
  "checkout_hashes": {
    "web/app.js": "108f440f245a46d0a8dee0e4fc58947d47a563c5769af55fa027744bef5f32ea",
    "web/index.html": "c3ceb1b5f619ee25c8a19eea0a1ccf2d28534e956a79bc6058836d5a9b610418"
  },
  "blob_hashes": {
    "0a8571acc": {"web/app.js": "108f440f...", "web/index.html": "c3ceb1b5..."},
    "afe9beb24": {"web/app.js": "108f440f...", "web/index.html": "c3ceb1b5..."}
  },
  "worktree_hashes": {
    "method": "Get-FileHash -Algorithm SHA256",
    "web/app.js": "108F440F245A46D0A8DEE0E4FC58947D47A563C5769AF55FA027744BEF5F32EA",
    "web/index.html": "C3CEB1B5F619EE25C8A19EEA0A1CCF2D28534E956A79BC6058836D5A9B610418"
  },
  "line_endings": {"web/app.js": {"crlf": 0, "lf": 45504}, "web/index.html": {"crlf": 0, "lf": 19278}},
  "old_false_hashes": {
    "6d30c659": "PowerShell pipeline artifact: git show piped to py transformed LF to CRLF (45504 CRLF, len 2507882)",
    "77467507": "same artifact for index.html (19278 CRLF, len 1451117)",
    "present_in_implementation_md": false
  },
  "review_r1_sha256": "7168897934FB400CC6DD3EB7EEAD17EBACDB1385ECC6DBCB9EADB3240CD02619",
  "review_r1_unchanged": true,
  "non_blocking": ["W3-F1-R1-EVID-01-N01: implementation.md line 46 calls the checkout/deployed bytes CRLF; the actual worktree and blob are LF (0 CRLF). Correct wording: LF checkout/deployed bytes. The values 108f/c3ce are correct and usable; CRLF conversion yields 6d30/7746 and must not be used."],
  "residual": "MAC-S10-16 remains not VERIFIED; deployed-byte live matrix 0/403/503/409/disabled and Browser Use remain W3 live.",
  "next_action": "Release preparation may use 108f440f/c3ceb1b5 as the exact candidate bytes; fix the CRLF wording at the next docs touch (non-blocking)."
}
```

## 1. Exact diff and identity

| Проверка | Команда | Результат |
|---|---|---|
| tip lineage | `git log --oneline -5 afe9beb24` | afe9 docs-only -> 8ebaf5 docs-only -> 35c docs-only -> 0a fix -> 26b base |
| docs-only tip | `git diff --name-status 35c832996..afe9beb24` | only `plans/features/mod-acl-ux-01/evidence/m4a/w3-503-fix/implementation.md` |
| product unchanged | `git diff 0a8571acc..afe9beb24 -- web tests tools` | empty |
| candidate worktree | `git rev-parse HEAD`, `git status --porcelain` | afe9beb2478fb19f435319cb07e0aa3264b2bb87; clean |

## 2. Hash evidence (worktree, not git show)

| Проверка | Команда | Результат |
|---|---|---|
| app.js checkout | `Get-FileHash -Algorithm SHA256 web/app.js` | 108F440F245A46D0A8DEE0E4FC58947D47A563C5769AF55FA027744BEF5F32EA |
| index.html checkout | `Get-FileHash -Algorithm SHA256 web/index.html` | C3CEB1B5F619EE25C8A19EEA0A1CCF2D28534E956A79BC6058836D5A9B610418 |
| app.js blob at 0a/afe9/35c | raw `git show <sha>:web/app.js` + sha256 | 108f440f... для всех трех |
| index.html blob at 0a/afe9/35c | raw `git show <sha>:web/index.html` + sha256 | c3ceb1b5... для всех трех |
| line endings | raw byte scan worktree | app.js CRLF 0 / LF 45504; index.html CRLF 0 / LF 19278 |

Вывод: 108f440f/c3ceb1b5 - это **LF checkout/deployed bytes**, а не CRLF. Старые 6d30c659/77467507 воспроизводятся только при PowerShell-пайпе `git show ... | py` (LF превращается в CRLF: 45504 и 19278 CRLF соответственно), то есть это артефакт пайпа, а не байты worktree/deployed. В implementation.md line 46 стоит неверная пометка "(CRLF)"; значения при этом правильные и совпадают с worktree и блобами.

## 3. Blocker status

`W3-F1-R1-EVID-01` RESOLVED: implementation.md @ afe9beb24 содержит 108f440f.../c3ceb1b5..., старых 6d30c659.../77467507... в файле нет; product-блобы 0a8571acc, afe9beb24 и worktree совпадают. Продукт не менялся; r1 product verdict остается в силе.

Non-blocking precision note: пометку "(CRLF)" на line 46 следует заменить на "LF checkout/deployed bytes" при следующем касании docs. На использование хешей это не влияет.

## 4. r1 artifact unchanged

`review-r1.md` в main checkout: sha256 `7168897934FB400CC6DD3EB7EEAD17EBACDB1385ECC6DBCB9EADB3240CD02619`, размер 23746, mtime 2026-11-20 18:07:34; содержимое r1 (NEEDS_FIXES, W3-F1-R1-EVID-01) не менялось. r1 закоммичен в c0a012a9a; candidate worktree его не содержит; addendum - отдельный файл.

## 5. W3 live remains

`MAC-S10-16` не VERIFIED: нужен deploy точного candidate/release, deployed SHA + served bytes sha256, живая матрица 0/403/503/409/disabled на deployed поверхности, реальная non-editor сессия для 403 (MAC-S2-84), Browser Use desktop/390. Только затем binding.

## Verdict

**APPROVED_FOR_RELEASE_PREPARATION.** Blocker W3-F1-R1-EVID-01 закрыт: hash-значения исправлены и подтверждены `Get-FileHash` по worktree и raw-блобам 0a8571acc/afe9beb24; product не изменен с 0a8571acc. Единственное замечание - неверная пометка "(CRLF)" (фактически LF), non-blocking; значения использовать как есть.
