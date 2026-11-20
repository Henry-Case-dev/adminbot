# Release 2.58.222 — delta review r1 (W2c + card-height corrective)

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`).
Дата: **2026-11-20, ~16:00 +12:00**. Режим: read-only по продукту/тестам/картам; единственная запись — этот файл в main checkout, **без коммита**.
Проверка — в существующем worktree `WorkspaceData/worktrees/c742e4de9e92c489/mod-acl-ux-01-w2c-2-58-222-8d95fb48cdf8-85e9b5f9` @ `26b8880c`, tracked tree чистый; все временные shots/отчёты вынесены в owned probe `WorkspaceData/runs/.../probe-64a3cc05db`; мутация выполнена в fix-worktree и восстановлена побайтно.
Нет deploy, SSH, production, live TMA и заявления VERIFIED.

```json
{
  "review": "2.58.222 MOD-ACL-UX-01 M4A W2c + postdeploy card-height corrective delta",
  "verdict": "APPROVED_FOR_DEPLOY",
  "release": "2.58.222",
  "tip": "26b8880c64283457434fdbec58f65e0dd3eafd25",
  "tip_tree": "9b91e4ff5dee5d460405ff2b26b964c32c15d4a6",
  "content_bump": "03abd668d76befe8bc36c47c41a8e8666d47e107",
  "content_tree": "e7681a80b3fe83f75a25577c0d755ad82c51a8cd",
  "merge": "a959bb61f582a3005dccf7ac61f7385b1f57c701",
  "merge_tree_equals_fix": true,
  "approved_fix": "51bad063ff47750798b6419456862f83f7db3ca5",
  "product_fix": "80955000806a0f5fc5a855e72a19b1ce1d039dc5",
  "card_review": "dc552b009 / artifact sha256 96438228d80369bd2bd132d1e1abf73eca7c9d9e2fb858be16c5ca7c48a3b1fc / APPROVED_FOR_RELEASE_PREPARATION",
  "base_rollback": "d03027b1bc3811a0614c5a2e38342eb9e77c4ea5",
  "base_version": "2.58.220",
  "base_content": "8e05e9a4d7ae7dafba6ab4efca405149264d5ba5",
  "app_version": "2.58.222",
  "schema": 48,
  "ddl": 0,
  "product_files": ["web/app.js", "web/index.html", "web/static/app.css"],
  "covered_ids": ["MAC-S5-NAV-01", "MAC-S5-LAY-01", "MAC-S5-WF-01", "MAC-S5-CAT-01 (card height 132-164)"],
  "independent_runs": {
    "card_height_long_content_3vp": {"failures": 0, "heights": "162.06 at 1680/1440/320", "titleH": 18, "descH": 32, "labelH": 13, "cards": ["mod_transcribe","mod_video_summary","mod_media_download","mod_images"]},
    "w2c_playwright_6vp": {"failures": 0, "cards": 21, "heights": "162 at 1680/1440/1280; 132/146/162 at 768/390/320", "chips": "16 desktop / 44 at 768/390/320", "split": "1024/1152/1199 one column; 1200/1680 8/4", "overflow": 0, "sidebar": 216},
    "m4a_catalog_e2e": {"failures": 0, "status": "M4A-CATALOG-E2E OK", "viewports": 5},
    "node_7": {"failed": 0, "counts": {"m3": 235, "m4_catalog": 207, "params": 64, "review_fixes": 75, "w2a": 141, "w2b": 356, "w2c": 84}},
    "js_version_pins_4": {"failed": 0},
    "affected_python_15_files": {"passed": 346, "failed": 6, "same_six_on_base_d03027b1": true},
    "version_pins_24_files": {"passed": 856, "failed": 4, "same_four_on_base_d03027b1": true},
    "mutation_title_clamp_removed": {"failures": 24, "height": 179.56, "titleH": 35, "viewports": [1680,1440,320], "restored_blob": "7a45bff015cd623f62b90a8f246f9af241446793"}
  },
  "assembly": {
    "manifest_dry_run": "2.58.222 / deployed_sha=03abd668 / previous d03027b1 / 2.58.220 / dirty_tracked=false / exit 0",
    "rollback": "d03027b1 / 2.58.220 / schema 48 / DDL 0 / no migration-data-settings action",
    "runbook": "health/version/schema/identity/journal/settings/disk + W2c/M4A + Browser Use media row; no S2/S3 TIME-03 probe",
    "plan_gate": "inventory=279 manual=102 scoped=0 errors=0",
    "w2c_rows": "REVIEW (candidate 67ef30cd); no VERIFIED; no 2.58.222 binding claimed",
    "gate_claim": "no fake green: review/deploy acceptance is this Reviewer verdict plus postdeploy evidence, not a green release gate"
  },
  "blocking_findings": [],
  "non_blocking": ["N-1 docs precision (app.css +5/-1, not +6/-1)", "EVID-1", "TEST-1", "EVID-2", "UX-1", "B-1/B-2/B-3"],
  "residual_limits": [
    "No production/deployed-byte run in this review; postdeploy W2c/M4A and Browser Use on the real media row remain mandatory before VERIFIED.",
    "Browser Use was not re-executed in this time-boxed delta; the prior independent Browser Use on byte-identical web files (51bad063) measured 160.76/titleH 17.5 with ellipsis and full :title. The postdeploy runbook keeps the media-row Browser Use step.",
    "Card-height long-content titles are realistic but synthetic; Linux production fonts are covered only postdeploy.",
    "Manifest dry-run captured the content tip 03abd668; the deploy must record the actual checkout SHA (03abd668 or 26b8880c).",
    "Exact composition of the historical 304/6 affected-Python batch is not published; my 15-file set is 346/6 with identical six baseline nodeids."
  ],
  "next_action": "DevOps may deploy the exact release checkout per runbook; after deploy PM binds W2c/card-height rows only on deployed-byte evidence. No VERIFIED before that."
}
```

## 1. Точное дерево и границы (проверено в worktree @ 26b8880c)

| Проверка | Команда | Результат |
|---|---|---|
| tip/родители | `git show -s --format=%H %T %P 26b8880c` | tip `26b8880c`, tree `9b91e4ff`, parent `03abd668` |
| merge tree | `git diff --stat 51bad063..a959bb61f` | **пусто** — merge-дерево байт-в-байт равно одобренному fix `51bad063`; merge-родители `d03027b1` + `51bad063` |
| bump-only | `git diff --numstat a959bb61f..03abd668d` | 30 файлов, все `1/1` кроме `test_webapp_round1026_polygon.py` `2/2`; итого +31/-31 |
| backend/API/DDL/flags/prompts/storage | `git diff --name-status d03027b1..26b8880c -- services handlers web/api config` | только `config/settings.py` — единственная содержательная строка `APP_VERSION = "2.58.222"` (+ длинный changelog); backend/API нет |
| web | `git diff --name-status d03027b1..26b8880c -- web` | ровно `web/app.js`, `web/index.html`, `web/static/app.css` |
| card fix | `git show --stat 809550008` | `app.css` 6 затронутых строк (**5 добавлений / 1 удаление**), `index.html` 1/1 (`:title="m.title"`); `app.js` не менялся |
| plans | `git diff --name-only ... -- plans` | только `plans/docs/param-registry-round1025.meta.md` (версия) и `plans/features/mod-acl-ux-01/evidence/**`; `evol` — 0 файлов |
| схема/DDL | список файлов diff | ни одного файла схемы/миграций; заявленные 48/DDL 0 не противоречат базе 2.58.220 |
| секреты | regex-скан diff (private key, token, api_hash, sk-, ghp_, xoxb-) | 0 совпадений |
| origin | `git rev-parse origin/release/mod-acl-w2c-2.58.222` | `26b8880c` — удалённая ветка совпадает с локальным tip |

Замечание точности: в `assembly.md` указано "app.css +6/-1"; фактически `app.css` +5/-1 (6 затронутых строк). Смысл и байты фикса правильные, это только формулировка (N-1, backlog).

## 2. Независимые прогоны (собственные)

Стенды — существующие e2e-харнессы на реальных `web/index.html` + `web/static/*`, API — фикстуры этих харнессов; production не затрагивался. Все отчёты/скриншоты — в owned probe-каталоге, не в репозитории.

| Батч | Команда | Результат |
|---|---|---|
| Card-height long content | `py tools/ui_mod_acl_w2c_card_height_e2e.py` | **0 failures**; 1680/1440/320: `mod_transcribe/mod_video_summary/mod_media_download/mod_images` = **162.06**, titleH 18, descH 32, labelH 13; полный текст в DOM |
| W2c Playwright | `py tools/ui_mod_acl_m4a_w2c_e2e.py` | **6 viewport / 0 failures**; 21 карточка; 162 на 1680/1440/1280, 132/146/162 на 768/390/320; parent chips 16 px desktop и 44 px на 768/390/320; split 1024/1152/1199 — одна колонка (`mainW==sideW`, `sideTop>mainTop`), 1200/1680 — 8/4 (629/307 и 949/467); doc overflow 0; sidebar 216 |
| M4A catalog e2e | `py tools/ui_mod_acl_m4_catalog_e2e.py` | **M4A-CATALOG-E2E OK / failures=0**, 5 viewport; 409/apply/load, badge, D2, denied, touch — зелёные |
| Node 7 | `node tests/js/<7 files>` | **0 fail**: 235 / 207 / 64 / 75 / 141 / 356 / **84** (W2c) |
| JS version pins 4 | `node round1025_hotfix7/8/9/10...` | 0 fail |
| Affected Python (15 webapp-файлов) | `pytest` 15 файлов | **346 passed / 6 failed**; те же шесть nodeids, что и на базе `d03027b1` (**346/6**), новых падений нет |
| Version pins (24 Python-файла bump) | `pytest` 24 файла | **856 passed / 4 failed**; те же 4 nodeids воспроизводятся на базе `d03027b1` |
| Plan gate | `requirements_gate.py check --stage plan` | `inventory=279 manual=102 scoped=0 errors=0` |

Шесть фоновых падений (не новые): `test_webapp_nav_disclosure_ui` (2), `test_webapp_round1020_ui` (3), `test_webapp_f5_round1025` (1). Они не скрыты и не зачтены как pass.

## 3. Мутация (фальсификация)

В fix-worktree `51bad063` временно удалена ровно строка `white-space: nowrap; overflow: hidden; text-overflow: ellipsis;` из блока `.module-card .module-title` (замена уникального блока, 1 совпадение).

| Мутация | Результат |
|---|---|
| clamp удалён | **KILLED**: **24 failures** (4 карточки x height+title x 3 viewport), все карточки **179.56**, titleH **35** на 1680/1440/320 |
| восстановление | `git checkout -- web/static/app.css`; blob `7a45bff015cd623f62b90a8f246f9af241446793` == `HEAD:web/static/app.css`; `git status --porcelain` пуст |

Это доказывает, что 132–164 достигается именно clamp-ом, а height-ассерт не ослаблен.

## 4. Сборка, манифест, rollback, runbook

- `manifest-dry-run.json`: версия `2.58.222`, `deployed_sha=03abd668`, previous `d03027b1`/2.58.220, `release_branch=release/mod-acl-w2c-2.58.222`, `dirty_tracked=false`, exit 0; честно указано, что dry-run снят на content-tip, а deploy-манифест обязан записать фактический checkout SHA.
- `rollback.json`: target/base `d03027b1` (2.58.220, content `8e05e9a4`), schema 48/DDL 0, migrations none, data/settings action none, команда rollback + manifest/restart/verify; старый VPS не цель.
- `postdeploy-runbook-2.58.222.md`: health/version/schema/identity/journal/settings/disk; W2c NAV/LAY/WF и M4A e2e на deployed checkout; **Browser Use на медиа-ряду** (162.06 target, ellipsis/full `:title`, chat labels не обрезаны, overflow 0); **S2/S3 TIME-03 probe не требуется** — продуктовой дельты TIME-03 нет.
- Карта `requirements-map.json`: `MAC-S5-NAV-01/LAY-01/WF-01` = **REVIEW** (candidate `67ef30cd`), привязки к 2.58.222/VERIFIED нет; top-level deployed `d03027b1`/2.58.220. Это соответствует правилу: строки остаются REVIEW до deployed-byte evidence.
- Зелёный release/deploy gate не заявляется: допуск к deploy — этот Reviewer-вердикт; финальное VERIFIED требует postdeploy-проверок.

## 5. Findings

**Блокирующих продуктовых дефектов нет.**

- **N-1 (BACKLOG_ONLY, документация).** `assembly.md` параграф 2 называет card fix "app.css +6/-1"; фактически `app.css` +5/-1 (6 затронутых строк) + `index.html` +1/-1. Байты и поведение верны; поправить формулировку при следующей правке evidence.
- **EVID-1 (BACKLOG_ONLY, унаследовано).** Закоммиченные `card-height-*.png` сняты сверху страницы, а не на медиа-ряду; основные измерения — `card-height.json`/`green.json`.
- **TEST-1 (BACKLOG_ONLY, унаследовано).** Новый node-ассерт проверяет CSS-clamp, но не `:title`; харнесс читает `textContent`, а не атрибут. Продукт проверен probe-ом; добавить проверку атрибута отдельно.
- **EVID-2 (BACKLOG_ONLY, унаследовано).** Точный состав исторического батча "affected Python 304/6" не опубликован; мой 15-файловый набор даёт 346/6 с теми же шестью падениями, base-identical.
- **UX-1 (BACKLOG_ONLY/UX).** На touch полный длинный заголовок доступен через открытие карточки/workspace; дизайн (параграф 4.1, line 925) это допускает.
- **B-1/B-2/B-3 (BACKLOG_ONLY).** Остаточные пункты W2c, к этой дельте не относятся.
- **Операционное условие (не дефект).** Deploy-манифест должен записать фактически зачекаученный SHA (`03abd668` или `26b8880c`), а не только dry-run значение.

## 6. Ограничения ревью

- Нет production/SSH/deploy/live TMA; deployed-byte W2c/M4A и Browser Use на реальном медиа-ряду остаются обязательными postdeploy-шагами.
- Browser Use в этот time-boxed проход независимо не перезапускался; на байт-идентичных web-файлах (`51bad063`) есть предыдущая независимая Browser Use-проверка (160.76, titleH 17.5, ellipsis, полный `:title`). Это ограничение, а не замена postdeploy-шага.
- Карточные длинные заголовки синтетические (реалистичные), Linux-метрики шрифтов проверяются только postdeploy.
- Полного повторного аудита W2c и всех соседних строк нет — проверены затронутый участок, ассембли и ближайшие риски; W2c-строки остаются REVIEW, VERIFIED не заявляется.
- Временные отчёты/скриншоты и мутация закрыты: probe-каталог `WorkspaceData/runs/c742e4de9e92c489/mod-acl-ux-01-1e46be007668/probe-64a3cc05db` (owned, подлежит unit-close), fix-worktree восстановлен, релизный worktree чист.

## Verdict

**APPROVED FOR DEPLOY.** Точный кандидат `26b8880c` (content/bump `03abd668`, tree `e7681a80`): merge-дерево равно одобренному `51bad063`, продуктовый diff — ровно `web/app.js`, `web/index.html`, `web/static/app.css`, card fix — однострочный clamp + `:title`; backend/API/DDL/flags/prompts/storage/evol не затронуты, секретов нет. Независимо: card-height 0/162.06 на 3 viewport, W2c 6/0, M4A 0, node 7/0 (W2c 84), affected Python 346/6 base-identical, pins 856/4 base-identical, мутация удаления clamp убивает контракт (24/179.56/titleH 35). Assembly/rollback/runbook согласованы; W2c-строки остаются REVIEW.

**Next:** DevOps деплоит точный checkout по runbook; после deploy — deployed-byte W2c/M4A + Browser Use на медиа-ряду, затем PM связывает строки. VERIFIED — только после этого.

