# SHOP-EXACT70-WEB-BU-01 r2 — evidence index

Точный кандидат: `5c4d86729ddad27c97e064be6534ef2963542c40`
(tree `82988a57d60faf7227315c468a7a7b78a4876949`), product code
`ec74be9dba162c6e4adab0d2d8b2d309e8238bbd`
(tree `86ddb3415e822ae554284edfe5700df062193b7d`), версия `2.58.347`.

**Итог: PASS** — Escape закрывает checkout в full и compact web на 320/360/390/1280
(Playwright 8/8 и независимый Browser Use 8/8), повторный Esc даёт ровно один
cancel, X/backdrop/«Отмена» сохранены. Витрина, цены, avatar/task/personality,
owner admin 7 вкладок, editor save/reopen/restore, owner 320, отсутствие
boot-тоста, shop 403/503 и overflow — PASS. Машинный oracle: 462/462.

Подробный разбор и таблица проверок: **[RESULT.md](RESULT.md)**.

## Что здесь лежит

- `RESULT.md` — вердикт, матрица, Escape/повторный Esc, прошлые поверхности,
  наблюдение вне области fix, ограничения.
- `identity.json` — candidate/tree/product/diff, стенд, идентичности, драйверы,
  матрица, gaps.
- `served-files.json` / `json/served-files-verify.json` — сверка фактически
  отданных байт с commit кандидата.
- `json/` — сырые PW/BU прогоны, API-oracle, served verify, verdict.
- `png/` — скриншоты Playwright и Browser Use (витрина, модалки,
  esc-before/after, editor, owner admin, 320).
- `scripts/` — `launch_stand.py`, `pw_scenario.py`, `pw_owner_320.py`,
  `bu_member.py`, `bu_owner.py`, `snapshot_api.py`, `verify_served.py`,
  `verdict.py`.
- `logs/` — логи прогонов, стенда, served verify и verdict.
- `html/`, `source/` — фактические served index/shop, app.js/app.css.
- `fixtures/` — baseline avatar для стенда.
- `SHA256SUMS` — контрольные суммы evidence-файлов.

## Как воспроизвести

```bash
WT=/scratch/worktrees/b09e23f3a1543f6e/SHOP-EXACT70-WEB-BU-01-r2
E=$WT/evidence/shop-exact70-web-bu-347-r2
cd "$WT"

# 1. Изолированный стенд (реальные app/routers/stores; внешние границы
#    Telegram/Stars/LLM/chat_params симулированы, БД throw-away)
/scratch/oc-abvenv312/bin/python "$E/scripts/launch_stand.py" \
  --worktree "$WT" --root /tmp/opencode/shop-exact70-r2/run --port 47952

# 2. Playwright (8 member + owner 1280), owner 320, API oracle
/scratch/oc-abvenv312/bin/python "$E/scripts/pw_scenario.py" \
  /tmp/opencode/shop-exact70-r2/run/executor_meta.json
/scratch/oc-abvenv312/bin/python "$E/scripts/pw_owner_320.py" \
  /tmp/opencode/shop-exact70-r2/run/executor_meta.json
/scratch/oc-abvenv312/bin/python "$E/scripts/snapshot_api.py" \
  /tmp/opencode/shop-exact70-r2/run/executor_meta.json

# 3. Независимый Browser Use (browser_exec, свой Chromium)
#    SHOP_BU_PHASE=a -> 390/360; SHOP_BU_PHASE=b -> 320/1280; затем bu_owner.py
#    (команды — в scripts/bu_member.py и scripts/bu_owner.py)

# 4. Served-файлы и машинный verdict
/scratch/oc-abvenv312/bin/python "$E/scripts/verify_served.py" \
  "$WT" 5c4d86729ddad27c97e064be6534ef2963542c40 \
  http://127.0.0.1:47952 "$E"
/scratch/oc-abvenv312/bin/python "$E/scripts/verdict.py"
```

Стенд — evidence tooling, не product код. Production data/secrets, real
Telegram/Stars, release worktree, queue, `.env`, SSH, push/deploy в проверке
не использовались.
