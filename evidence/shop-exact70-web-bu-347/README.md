# SHOP-EXACT70-WEB-BU-01 r347 — evidence index

Точный кандидат: `6bc4810a8fa164d9918e99126fc8a754851b3302`
(tree `56cd7ecb35c98f3dc3435561d2e9572242d0a715`), product code
`7a0694942b888d6afa876ab0eab13f7244017632`
(tree `4534099541956190bd58813ab6a6f5c97fc91a04`) на ветке
`release/2.58.347-lp-fixes`, версия `2.58.347`.

**Итог: FAIL** — подтверждён дефект: Escape не закрывает shop checkout
(полный web и compact). Ложный boot access-тост исчез; витрина, цены, модалки,
admin-вкладки, editor save/reopen и served-файлы PASS.

Подробный разбор, PASS/FAIL по пунктам, exact file/line и минимальный fix:
**[RESULT.md](RESULT.md)**.

## Что здесь лежит

- `RESULT.md` — вердикт и доказательства по пунктам.
- `identity.json` — candidate/tree/branch/version/identities/стенд/драйверы.
- `served-files.json` — сверка served index/app.js/app.css и product source
  с commit 6bc (полная версия: `json/served-files-verify.json`).
- `json/` — сырые Playwright/Browser Use прогоны, API-oracle, мета стенда,
  сверка served-файлов.
- `png/` — отрисованные скриншоты Playwright и Browser Use (member 390/320
  main+compact, avatar/task/personality/final; owner 1280 admin 7 вкладок,
  editor before/after/reopen/restored; owner 320).
- `scripts/` — launcher изолированного стенда, Playwright/Browser Use
  сценарии, API snapshot, verify served.
- `logs/` — логи прогонов, стенда и сверки.
- `html/`, `source/` — фактические served bytes (index/shop, app.js/app.css).
- `fixtures/` — baseline avatar для стенда.
- `SHA256SUMS` — контрольные суммы всех evidence-файлов.

## Как воспроизвести

```bash
# 1. Точный кандидат в отдельном worktree
git -C /workspace/adminbot worktree add --detach /tmp/wt-6bc \
  6bc4810a8fa164d9918e99126fc8a754851b3302

# 2. Изолированный стенд (реальный app/routers/stores; внешние границы
#    Telegram/Stars/LLM/chat_params симулированы, БД — throw-away)
cd <worktree>
/scratch/oc-abvenv312/bin/python \
  /workspace/adminbot/evidence/shop-exact70-web-bu-347/scripts/launch_stand.py \
  --worktree <worktree> --root /tmp/run-6bc --port 47951

# 3. Playwright + независимый Browser Use
/scratch/oc-abvenv312/bin/python .../scripts/pw_scenario.py
# Browser Use: browser_exec(exec(compile(open(.../scripts/bu_member.py).read(), ...)))
#              browser_exec(exec(compile(open(.../scripts/bu_owner.py).read(), ...)))

# 4. Served-файлы
/scratch/oc-abvenv312/bin/python .../scripts/verify_served.py \
  <worktree> 6bc4810a8fa164d9918e99126fc8a754851b3302 \
  http://127.0.0.1:47951 .
```

Стенд — evidence tooling, не product код. Production data/secrets, real
Telegram/Stars, release worktree, queue, `.env`, SSH, push/deploy не
использовались.
