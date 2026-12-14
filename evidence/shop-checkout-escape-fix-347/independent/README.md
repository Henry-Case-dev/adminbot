# SHOP-CHECKOUT-ESCAPE-FIX-01 — independent evidence

Targeted independent re-run of the Escape fix on:

- candidate `0b9a2004dab16369a6f8db365929aabf1f60c3b2`
  (tree `fb731455e2fae3081498fa189b98b2ad944b07be`),
- product fix `ec74be9dba162c6e4adab0d2d8b2d309e8238bbd`
  (tree `86ddb3415e822ae554284edfe5700df062193b7d`),
- base release `e190000bc0ab459788bec7780d1e787c75f63ad5`,
- branch `fix/shop-checkout-escape-347`, version `2.58.347`.

**Verdict: PASS.** Both `/web/#/shop` and compact `/web/shop` close checkout on
Escape at 360/390/1280; X/backdrop/«Отмена» close; double Escape is harmless;
no overflow, no shop non-200, no toasts/JS errors. Served `web/app.js` equals
the fix commit; `index/shop/css` are unchanged. See `RESULT.md`.

## Layout

- `RESULT.md` — PASS/FAIL, checks, served/diff evidence, limitations.
- `identity.json` — candidate/fix/base trees, branch, stand, drivers, runs.
- `pw/json/playwright-escape.json`, `pw/png/` — independent Playwright run.
- `bu/json/bu-escape.json`, `bu/png/` — independent Browser Use run.
- `served-verify/` — served bytes, `served-files-verify.json`, product diff.
- `logs/` — stand, Playwright, Browser Use, targeted tests, served verify.
- `scripts/` — launcher, PW/BU scenarios, served verifier.
- `executor_meta.json` — stand runtime metadata (read-only).
- `SHA256SUMS` — checksums.

## Reproduce

```bash
# exact candidate, branch worktree
git -C /workspace/adminbot worktree add /tmp/wt-fix fix/shop-checkout-escape-347

# isolated stand (real app/routers/stores; external boundaries simulated)
cd /tmp/wt-fix
/scratch/oc-abvenv312/bin/python \
  evidence/shop-checkout-escape-fix-347/independent/scripts/launch_stand.py \
  --worktree "$PWD" --root /tmp/run-fix --port 47962

# Playwright (writes pw/json + pw/png)
/scratch/oc-abvenv312/bin/python \
  evidence/shop-checkout-escape-fix-347/independent/scripts/pw_escape_independent.py \
  /tmp/run-fix/executor_meta.json

# Browser Use (executed via browser_exec)
#   exec(compile(open('.../independent/scripts/bu_escape_independent.py').read(), ...))
#
# Served verification
/scratch/oc-abvenv312/bin/python \
  evidence/shop-checkout-escape-fix-347/independent/scripts/verify_served_independent.py \
  "$PWD" 0b9a2004 ec74be9 e190000b http://127.0.0.1:47962 \
  evidence/shop-checkout-escape-fix-347/independent
```

The stand is evidence tooling only; it starts the real product app and shop
services with throw-away SQLite/artifacts. No product code, production data,
Telegram/Stars, queue, release worktree or deployment was touched.
