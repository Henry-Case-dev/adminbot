# Release 2.58.228 — delta-review r1 (MOD-ACL-UX-01 M4B B3)

- Дата: 2026-11-21 (локальное время машины +12:00). Роль: независимый Reviewer (delta-review релиза перед деплоем).
- Reviewed tip: `374dc60609986a9250170a34a48c93bf2ba85e29`; content/bump tip: `ff8a596367dc2e576e7034b980f27cddfcbb4014`; base/rollback: `c8cf54c1ad92e8039928c531efe70efe141704bd` (2.58.227).
- Reviewed candidate (B3): `237bf6103d03cb603ca6e02b634c374431ef8654` (`feat/mod-acl-m4b3`), review `d5b5cfa78` + addendum `8e719c2ca` (`APPROVED_FOR_RELEASE_PREPARATION`).
- Артефакт написан на master; продукт/тесты/карта/`progress_scope.json`/`workflow_state.md` не редактировались; deploy/SSH/прод/БД/LLM не вызывались; новый worktree не создавался (использован существующий release-worktree, read-only + тесты).

## Вердикт (JSON)

```json
{
  "schema": "release-delta-review-r1",
  "release": "2.58.228",
  "feature": "MOD-ACL-UX-01 M4B B3",
  "verdict": "APPROVED_FOR_DEPLOY",
  "reviewed_tip": "374dc60609986a9250170a34a48c93bf2ba85e29",
  "content_bump_tip": "ff8a596367dc2e576e7034b980f27cddfcbb4014",
  "base_rollback": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "reviewed_candidate": "237bf6103d03cb603ca6e02b634c374431ef8654",
  "authorized_deploy_sha": "374dc60609986a9250170a34a48c93bf2ba85e29",
  "deploy_sha_note": "374dc6060 = content tip + docs-only evidence; ff8a59636 equally byte-identical for product paths. The manifest must be written after the checkout (runbook step 6), because deployed_sha == git HEAD by construction.",
  "product_bytes": {
    "web_identical_to_reviewed_candidate": true,
    "b3_files_compared": 12,
    "b3_files_byte_identical": 11,
    "only_difference": "tools/ui_mod_acl_m4b3_status_e2e.py: PROD_VERSION 2.58.226 -> 2.58.228 (release pin, expected)",
    "served_sha256": {
      "app.js": "37fd2f0ccdcd120447bb59b4c8e95872bd1c82c20022f2187ea8f3c470db58c5",
      "index.html": "d3e3d2b04e37ff4a192d360d90c1c5eb5263f93cc15601a5f04f41a25aba65db",
      "app.css": "b6675a106df226c0468c7cda3bd3a70ce31dcbabca4b02d53738382731eb1a10"
    }
  },
  "version": "2.58.228",
  "schema": 48,
  "ddl": 0,
  "commits": 7,
  "merges": 0,
  "cherry_pick_patch_ids_equal": true,
  "blockers": [],
  "findings": [
    {"id": "REL228-DR-01", "severity": "nonblocking", "class": "evidence accuracy (docs-only)", "status": "open-correction", "summary": "assembly.md sec.1 claims `git diff 237bf6103..ff8a59636 -- services handlers database.py migrations prompts` is empty; it is not: services/model_capacity.py differs 72/19 (2.58.227 content present on the base, absent from the B3 branch). The independent base->tip check `git diff c8cf54c1a..HEAD -- services handlers database.py migrations prompts` IS empty, so deployed services remain byte-identical to base 2.58.227."},
    {"id": "REL228-DR-02", "severity": "nonblocking", "class": "evidence reproducibility", "status": "accepted", "summary": "manifest-dry-run.json is bound to ff8a59636 (content tip, before the docs-only commit); a fresh --dry-run on 374dc6060 reports deployed_sha=374dc6060 and previous_*=null because the .deploy input was a seeded local file. Runbook correctly writes the manifest after checkout and compares HEAD == manifest exactly."},
    {"id": "REL228-DR-03", "severity": "nonblocking", "class": "tooling/report hygiene", "status": "backlog (already NB-4)", "summary": "tools/ui_mod_acl_m4b3_status_e2e.py lists b3-lessons-empty-ok.png with a hardcoded repo-relative path instead of the actual SHOTS dir; with MOD_ACL_M4B3_SHOTS overridden the report path does not exist. Cosmetic; no product effect."},
    {"id": "REL228-DR-04", "severity": "nonblocking", "class": "pre-existing UX (already B3-R1-NB3)", "status": "backlog", "summary": "Feed-row detail opens the existing #record window and shows irrelevant graph_facts fields as «нет данных» plus raw applied/scope context. Full row text is visible («Полный текст»). Not caused by 2.58.228."},
    {"id": "REL228-DR-05", "severity": "nonblocking", "class": "documented residual (B3-R1-NB1)", "status": "backlog", "summary": "At 390/360 the «Последнее обновление» value is visually truncated (14.10.2026, 01:5…); the full value is available in title/aria (EB-1 verified in a real Chrome run)."}
  ],
  "row_disposition": {
    "verified_now": [],
    "candidate_bound_review": 14,
    "ready_for_live_rfl": ["MAC-S6-SCN-01"],
    "pending_d2": ["MAC-S6-345", "MAC-AC-15"],
    "rfl_untouched": ["MAC-S6-307", "MAC-S15-03", "MAC-S6-FEED-03", "MAC-S6-346"],
    "verified_claims_in_evidence": false,
    "map_binding_note": "requirements-map.json on master has no B3 REVIEW binding block: 13 of the referenced rows are mapped (10 PENDING, 3 READY_FOR_LIVE) and 8 IDs are absent (MEM-01, REST-01, FEED-01..04, SCN-01, S6-FEED-03); binding + B1/B2 re-evidence is the post-deploy Orchestrator/PM step (b3-scope sec.5.9). No VERIFIED is claimed anywhere in this release."
  },
  "limitations": [
    "No SSH/production/DB/LLM calls: the base 2.58.227 deployment (c8cf54c1a) is taken from plans/workflow_state.md, not independently re-probed.",
    "35 of the 40 broad-sweep failures were not re-run individually on the base; 5/40 were, identical.",
    "B3/B1/B2 e2e used candidate served bytes with deterministic synthetic API stubs and a TMA stub; no live TMA session and no production-derived snapshot.",
    "Browser Use ran against a local harness (real Chrome) with the same release bytes and deterministic stubs; it is a visual/behavioral check, not a live production observation.",
    "No schema/downgrade or data action was exercised (DDL 0 / schema 48 by static range diff and existing deploy record)."
  ]
}
```

## 1. Lineage и состав (проверено)

| Проверка | Команда | Факт |
|---|---|---|
| base — предок tip | `git merge-base --is-ancestor c8cf54c1a HEAD` | rc=0 |
| 0 merges | `git rev-list --merges c8cf54c1a..HEAD` | 0 |
| коммутов | `git rev-list --count c8cf54c1a..HEAD` | 7 |
| backend-дельта base→tip | `git diff --stat c8cf54c1a..HEAD -- services config handlers database.py migrations prompts` | только `config/settings.py` 1/1 |
| продукт = кандидату | `git diff --stat 237bf6103..ff8a59636 -- web` | пусто |
| cherry-pick эквивалентность | `git patch-id --stable` по 5 исходным и 5 релизным коммитам | 5/5 patch-id совпадают |
| B3-файлы | blob `237bf6103:<file>` vs `ff8a59636:<file>`, 12 файлов | 11 идентичны; отличается только `tools/ui_mod_acl_m4b3_status_e2e.py` (пин 2.58.226→2.58.228) |
| DDL/migrations/prompts/memory_agi | `git diff c8cf54c1a..HEAD -- migrations prompts web/api/memory_agi.py` + grep CREATE/ALTER/DROP TABLE, ENABLE_, add_argument | пусто |
| новые маршруты/записи | added-строки `web/api` (@router, app.get/post) и `web/app.js` (method POST/PUT/DELETE) | пусто |
| ACL не тронут | `git diff --name-only c8cf54c1a..HEAD -- services/access.py services/permissions.py web/api/access.py web/api/memory_agi.py` | пусто |
| docs-only коммит | `git diff --name-only ff8a59636..HEAD` | 15 файлов, только `plans/features/**` |
| APP_VERSION | AST/строка `config/settings.py` | `2.58.228` |

## 2. Bump 2.58.227 → 2.58.228

- `ff8a59636`: **32 файла / 35 вставок / 35 удалений**. Состав: 24 Python-пина (25 строк), 4 escaped JS-пина (`round1025_hotfix7/8/9/10`), `plans/docs/param-registry-round1025.meta.md`, `tools/ui_mod_acl_m4b2_status_e2e.py` (3 строки), `tools/ui_mod_acl_m4b3_status_e2e.py` (`PROD_VERSION`), `config/settings.py`.
- Проверка «каждый не-settings diff — только версия»: все добавленные/удалённые строки содержат `2.58.227`/`2.58.228` либо это `-PROD_VERSION = "2.58.226"` (stale-пин нового B3-инструмента, рождённого до волны 2.58.227). Иных изменений нет.
- `config/settings.py`: BOM `EF BB BF` присутствует, 3645 CRLF + 1 bare LF — совпадает с base; `git diff --check` rc=0; `node --check web/app.js` rc=0.
- Живых пинов `2.58.227` вне `plans/` нет (единственное совпадение — историческая строка changelog в `settings.py`). Живых `2.58.226` вне `plans/` тоже нет.

## 3. Тесты (мои прогоны на tip `374dc6060`)

| Набор | Команда/условие | Результат |
|---|---|---|
| Node (12 файлов) | `node tests/js/<12 файлов>` | **12/12 rc=0**, маркеры B1/B2/B3/W3/evol совпали |
| Focused pytest | 6 файлов (`memory_overview_api`, `evol020_ui`, `asap8_v63_b03_memory`, `mca16_block_e`, `oversight_api`, `oversight`) | **65 passed**, 1 warning |
| Pin-guard tip | 24 Python-пина | **856 passed / 4 failed** (те же 4 node-id, что заявлены) |
| Pin-guard base `c8cf54c1a` | те же 24 файла | **856 / 4**, те же 4 node-id → pre-existing, не pass |
| Broad sweep tip | 135 файлов, маска oversight/memory/asap8_v63/evol020/mca16/mca17c/mod_acl/webapp | **3033 passed / 40 failed** (315 с) |
| Broad sweep base (выборка) | 5 из 40 | **5 failed** идентично (version-readme / jargon / nav-snapshot / module-title) |
| B1 served-bytes e2e | `tools/ui_mod_acl_m4b_status_e2e.py` | **138 checks / 0 failures**, `M4B-STATUS-E2E-OK` |
| B2 served-bytes e2e | `tools/ui_mod_acl_m4b2_status_e2e.py` | **92 / 0**, `M4B-B2-STATUS-E2E-OK` |
| B3 served-bytes e2e | `tools/ui_mod_acl_m4b3_status_e2e.py` | **131/131**, `M4B-B3-STATUS-E2E-OK`, 8 скриншотов, console clean |
| Синтаксис | `node --check app.js`, `py_compile` B3-файлов | rc=0 |

Побочный эффект sweep воспроизведён: W10-тесты перезаписывают 28 tracked PNG/JSON в `plans/features/evol/audit/evidence/`; я вернул их из HEAD сразу после прогона (`git status` чист). В релиз не входят.

## 4. Визуальная проверка (две линзы, релизные байты)

**Playwright** — мой собственный прогон трёх e2e-инструментов на tip (таблица выше). B3-отчёт: `candidate_served_bytes` совпал с моими `sha256` файлов (`37fd2f0c…`, `d3e3d2b0…`, `b6675a10…`); `lesson_503=unavailable`, `lesson_loading=loading`, `lesson_empty=empty`, `lesson_after_ok=unavailable + последний успех`; chain 8/8; scope 6 строк; console clean.

**Browser Use** — реальный Chrome (CDP), те же served-байты, TMA stub инъекцией `Page.addScriptToEvaluateOnNewDocument`, детерминированные API-стабы на локальном порту:

| Состояние | 1920 | 1440 | 390 | 360 |
|---|---|---|---|---|
| h-скролл страницы | нет | нет | нет | нет |
| окно ленты | 144 px, без h-скролла | 144 px | 144 px | 144 px |
| вложенных скроллов (лента/память) | 0 / 0 | 0 / 0 | 0 / 0 | 1 / 1 (≤1) |
| строки ленты | 6 (2 опыт + 4 урока) | 6 | 6 | 6 |
| 5 индикаторов памяти | `42 · 24ч: 6 · 7д: 19`, `3`, `7`, `4`, дата | + | + | + |
| техсчётчики в `<details>` (закрыт) | да | да | да | да |
| правой «ведомости чисел» | нет | нет | нет | нет |
| QRNG | «последний квантовый батч», kind=batch | + | + | + |
| 5 ключевых стадий + «Развернуть цепочку →» (`#/modules/experience`) | да | да | да | да |
| полная цепочка в аналитике «Опыта» | 8 стадий, ровно 1 блок, без h-скролла (после клика) | — | — | — |
| порядок сон → last call → бюджеты | 2348 < 2717 < 2828; высоты 353 vs 95 | — | — | — |
| одиночность блоков (опыт/случайность/просрочено/логи/лента) | 1/1/1/1/1, chain=0 на «Статусе» | + | + | + |

Примечание по фикстуре: B3-стаб не наполняет facts/dossier, поэтому в Browser Use видны 3 непустые ленты (beliefs/paradigms/traits) и пустые состояния facts/dossier; пять лент на одном контроллере подтверждены B1-e2e 138/0 (полная фикстура) и тестом `evol001_005_widgets_test.js`; «1» вложенный скролл на 360 = внешний `scroll-area`, не третий вложенный.

Независимый контрпример (реальная UI-сессия, не replay e2e): серверный режим `lesson503` → «Состояние уроков неизвестно — уроки недоступны (temporarily unavailable) · успешных ответов … ещё не было — это не «уроков нет»»; реальная задержка 2.5 с → «Уроки загружаются…»; успешный пустой ответ → «Уроков пока нет … это не ошибка» только там; после успешной загрузки и последующего 503 → «последний успешный ответ ленты уроков: 21.11.2026, 22:31:40», ложного «нет уроков» нет (ровно тот seam B3-R1-01, который был блокером). EB-1 на 360: `aria-label` карточки = «Последнее обновление: 14.10.2026, 01:55:00», `title` значения — полный timestamp; визуальная обрезка подтверждена и остаётся NB-1.

JS-тесты прочитаны на дискриминативность: заголовки состояний проверяются по значениям (`kindOf/title/reason`), есть мутационная защита (`title(unavailable) !== 'Уроков пока нет'`), QRNG `label.indexOf('успех') === -1` при откате, `0` vs `—` для памяти, `SFeed.step` не изменён, лоадер уроков без POST/PUT, `data-experience-feed`/chain ровно один. Тестовые правки W3/evol001/evol020/mca16/memory_overview **не ослабляют** инварианты: старые якоря сохранены, добавлены проверки `<details>`/5 индикаторов/8-стадийного серверного порядка/scoping S15-07/fail-open null.

## 5. Manifest и runbook

- `manifest-dry-run.json` (в релизном evidence): version 2.58.228, `previous_sha=c8cf54c1a`, `previous_version=2.58.227`, `dirty_tracked=false`, `release_branch=release/mod-acl-m4b3-2.58.228`, `deployed_sha=ff8a59636`.
- Мой независимый `python tools/release_manifest.py --dry-run` на tip: `deployed_sha=374dc6060`, version 2.58.228, `dirty_tracked=false`, `release_branch` тот же, `previous_*=null` (в worktree нет `.deploy/release.json`; в evidence previous получен из локально посеянного git-ignored входа). `schema: 1` в манифесте — версия формата манифеста, не DB user_version.
- Расхождение `deployed_sha=ff8a59636` vs tip `374dc6060` объяснимо и не дефект: evidence-коммит после content tip — docs-only; runbook пишет манифест **после** checkout, и postdeploy-проверка сравнивает `git rev-parse HEAD` с манифестом строковым равенством. Проверка «развёрнутые байты = принятые» (`git diff <content-tip>..HEAD -- web services config handlers database.py migrations prompts` = пусто) выполняется для обоих SHA.
- Runbook проверен по пунктам: preflight disk; fetch/pull или checkout; пустой `status --porcelain --untracked-files=no`; `APP_VERSION=2.58.228`; backup штатным механизмом; манифест до restart; `systemctl restart`; local + public `/healthz`; `rev-parse HEAD == deployed_sha`; identity `verified_deployed` (иные коды честно фиксируются); schema 48 / `schema_migrations` 48 / DDL 0; `NRestarts`; journal без новых fatal/traceback; неизменность settings/prompts-дайджестов pre==post; read-only memory API; `disk audit` + `disk cleanup --apply` (keep=2); удаление временных проб; rollback `reset --hard c8cf54c1a` + `--effect rollback` + restart + version 2.58.227; запрет live-chat/LLM-проверок; 402 назван внешним ограничением. Замечаний к безопасности/данным нет: DDL 0, schema 48, данных не касается.

## 6. Честность строк

- В evidence нет ни одной строки VERIFIED: `verified_now: []`, «no row is VERIFIED before an actual deploy».
- 14 строк заявлены candidate-bound REVIEW (S6-308, S6-MEM-01, S6-REST-01, S7-FEED-01…04, AC-18, S6-310, S6-311, S15-04, S15-05, S15-07, S15-11); SCN-01 — READY_FOR_LIVE/RFL; D2 (S6-345, AC-15) PENDING и не в релизе; 4 RFL (S6-307, S15-03, S6-FEED-03, S6-346) не тронуты.
- Канонический `requirements-map.json` на master не содержит B3 REVIEW-привязки: из упомянутых строк в карте 13 (10 PENDING + 3 READY_FOR_LIVE), а 8 идентификаторов (MEM-01, REST-01, FEED-01…04, SCN-01, S6-FEED-03) отсутствуют в карте (они из slice-scope). Привязка и re-evidence B1/B2 — пост-деплойный шаг Orchestrator/PM (`b3-scope` sec.5.9), не часть этого артефакта. Ложных VERIFIED нет.

## 7. Риск регрессии (B1/B2, D6, W3/evol)

- B1 (5 лент, досье, «не 1:1», provenance, даты, 6 viewport) — **138/0** на релизных байтах; B2 (обзор без псевдо-воронки, топ-5, ledger, last call, mock/real) — **92/0**; W3 node — OK.
- `SFeed`-ядро не изменено (хунки диффа вне 45448—45867; тест `evol001_005_widgets_test.js` удерживает «пять лент на одном контроллере» + шестая лента опыта, `SFeed.step` — тот же).
- D6: `web/api/memory_overview.py` — только аддитивные `facts_*` в существующем read-only `GET /api/memory/expired-overview`; `_require_global_admin` сохранён, `chat_id` биндится параметром, SQL — только COUNT/MAX, fail-open `null` на исключении; `facts_* = null` → «—» с причиной, не 0 (проверено тестом и e2e empty-режимом).
- W3/evol/test-only правки — расширяющие; ослаблений нет (sec.4).

## 8. Findings

Блокеров нет. Nonblocking (детали и ожидаемое/фактическое — в JSON выше):

| ID | Класс | Диспозиция |
|---|---|---|
| REL228-DR-01 | неточность evidence (assembly sec.1, диапазон `237bf6103..ff8a59636` по `services`) | исправить формулировку в assembly/deploy-записи; на деплой не влияет (base→tip services пусто — доказано) |
| REL228-DR-02 | воспроизводимость manifest dry-run (content tip vs docs tip; seeded previous) | принято; манифест пишется после checkout (runbook) |
| REL228-DR-03 | жёсткий путь скриншота в B3 e2e-отчёте | backlog (NB-4) |
| REL228-DR-04 | generic #record для строк ленты (нет данных, raw applied) | backlog (B3-R1-NB3), pre-existing |
| REL228-DR-05 | визуальная обрезка «Последнее обновление» 390/360 при полном title/aria | backlog (B3-R1-NB1) |

Ранее открытый B3-R1-01 — **resolved** (перепроверен независимо в реальном Chrome, sec.4); NB-1 закрыт частично (title/aria), NB-2/3/4/5 остаются backlog.

## 9. Ограничения

- Нет SSH/прод/БД/LLM: факт деплоя базы `c8cf54c1a`/2.58.227 взят из `plans/workflow_state.md` и не перепроверялся на хосте.
- 35 из 40 падений sweep не перепроверялись поштучно на базе; 5/40 — идентичны.
- B3 e2e и Browser Use — served-байты + детерминированные стабы + TMA stub; живой TMA и натуральный 503 не создавались; production-derived snapshot не снимался (SCN-01 остаётся RFL).
- Схема/DDL проверены статически (range diff) и по записи предыдущего деплоя; downgrade/данные не трогались.

## 10. Решение

`APPROVED_FOR_DEPLOY` для `374dc6060` (или эквивалентного content tip `ff8a59636`; байты продукта идентичны). Деплой допустим после штатной predeploy-проверки гейта; манифест — после checkout, обязательные postdeploy-проверки runbook — без live-chat/LLM. REL228-DR-01 исправить в evidence как docs-only правку; остальные findings — backlog.
