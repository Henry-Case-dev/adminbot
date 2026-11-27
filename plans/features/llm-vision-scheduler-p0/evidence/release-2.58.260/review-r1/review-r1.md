# Release 2.58.260 — независимое дельта-ревью перед деплоем (review r1)

**Роль:** Reviewer (independent) · **Дата:** 2026-11-28 · **Режим:** read-only (продукт/тесты/ledger не редактировались)

## Вердикт

**APPROVED_FOR_DEPLOY** — дельта `1defb4e05..e967d1d08` полностью состоит из двух независимо одобренных срезов (F-STALL-01 watchdog, MOD-ACL-UX-01 corrective card fix) и version-only bump; reviewed-байты идентичны; обязательные прогоны и отрицательные контроли подтверждают заявленное поведение; предметных блокеров нет.
Финальный `VERIFIED` — только после фактического деплоя с записью реального deployed SHA (см. ограничения).

## Кандидат

| Поле | Значение |
|---|---|
| Ветка | `release/2.58.260` |
| Product tip | `e967d1d0831c2a72af001d1a43a95a46d7ea9c36`, tree `842d302de6b69af6d6049819858157251e121804` |
| Evidence tip / HEAD | `7b68bd25d6f35df23695090c9a049c1173210987`, tree `9fe06905c6a83cc8c1ba7b40b345ba6850f9c7be` (parent = product tip) |
| База (2.58.259) | `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` |
| Worktree | `...\worktrees\c742e4de9e92c489\release-2-58-260-5285b86a1bee-6d4b924e` |
| Tracked-состояние | чисто (`git status --porcelain --untracked-files=no` пусто) |

Покрытые ID: **F-STALL-01** (loop-lag watchdog), **MOD-ACL-UX-01** (corrective: card 132–164 / 44 px, D1/D2/D4/D5, F1 scope), **release bump 2.58.260**, assembly-evidence `3302a1ad`.

## 1. Идентичность и состав дельты

- `git diff e967d1d08..7b68bd25 -- services tests web bot.py config tools` — **пусто**: evidence-коммит не меняет продуктовых байтов.
- `git diff --name-status 1defb4e05..e967d1d08` — **42 файла**, полная атрибуция:
  - F-STALL-01: `bot.py` (+17/−1), `services/loop_lag_watchdog.py` (новый), `tests/test_loop_lag_watchdog.py` (новый) + evidence `.../loop-lag-watchdog-2026-11-28/index.md`;
  - MOD-ACL corrective: `web/static/app.css`, `web/app.js`, `web/index.html`, `tests/test_mod_acl_ux_m5c_corrective_e2e.py`, `tests/js/mod_acl_ux_m5c_corrective_test.js` + 4 JS-харнесса;
  - bump: 29 файлов (config/settings.py, param-registry meta, 25 test-пинов, 2 tools).
- Посторонних продуктовых файлов нет: 3 + 1 + 9 + 29 = 42. `web/api/routes.py`, `services/database.py`, `services/pg_db.py`, `migrations/` — не менялись.

Байтовая идентичность reviewed-кандидатам (независимо, git-blob/диффом):

| Срез | Кандидат | Проверка |
|---|---|---|
| F-STALL-01 (3 файла) | `79f25158` | `git diff --name-only 79f25158 e967d1d08 -- <3 файла>` = пусто |
| MOD-ACL corrective (9 файлов) | `d51b1afc` | `git diff --name-only d51b1afc e967d1d08 -- <9 файлов>` = пусто |
| `tools/ui_mod_acl_m4_catalog_e2e.py` | base | blob `4fc9fe0e…` = `1defb4e05` = `9516c9125` (в деле не участвует) |

Ревью-записи срезов проверены по хешу: watchdog r1 `a5c172e5b4a1…` = **APPROVED_FOR_RELEASE_PREPARATION**; MOD-ACL r4 `5663d2edbaf3…` = **APPROVED_FOR_RELEASE_PREPARATION**. Assembly `assembly.md` = `3302a1ad…`; `raw/SHA256SUMS` — **24/24 хеша совпали**, состав ровно 24 записи.

## 2. Bump 2.58.260

- 29 файлов / 34 вхождения; для **каждого** файла попарное сравнение base↔tip с нормализацией версии даёт **побайтное равенство** ⇒ 0 не-версионных правок.
- `config/settings.py`: `APP_VERSION = "2.58.260"`, CRLF 3665 / bare LF 0 — идентично базе; остальные 28 файлов LF (как в базе).
- В дереве tip: `2.58.260` — ровно 34 вхождения в 29 файлах; `2.58.261` — **0 файлов**; набор пинов не расширен (все 25 pin-файлов — `M`, новых нет).

## 3. Routes-пин и каталог

- `sha256(web/api/routes.py)` tip = base = `6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30`.
- `ROUTES_SHA256_F11` (AST из `tests/test_round1025_f8_registry.py`) = тот же хеш ⇒ re-pin не нужен.
- `TestFrozenInvariants::test_routes_file_unchanged` — **PASS**; `tools/gen_param_registry_round1025.py --check` — **CHECK OK, 659 == REGISTRY**, exit 0.

## 4. DDL и откат

- `git diff --name-only 1defb4e05..e967d1d08 -- services/database.py services/pg_db.py migrations/` = **[]** ⇒ DDL Δ = 0, rollback **code-only**.
- `services/loop_lag_watchdog.py` не содержит SQL/DDL; снимок стеков идёт в RAM (`memfd_create` на Linux, `TemporaryFile` на Windows) — файловых артефактов на проде нет (P0-PROD-DISK-01 не нарушается).

## 5. Manifest / ancestry

- `manifest-deploy.json`: `deployed_sha=e967d1d08`, `previous_sha=bca5563be…`, `previous_version=2.58.259`, `dirty_tracked=false`; `manifest-rollback.json`: `effect=rollback`, previous 2.58.259.
- Ancestry проверена: **и `bca5563be`, и `1defb4e05` — предки tip** ⇒ `git pull --ff-only` безопасен из фактического prod-HEAD; `bca5563be..1defb4e05` = только docs/evidence 2.58.259 (продуктовые файлы идентичны), поэтому code-only откат корректен на любой из двух.
- Замечание: присутствуют два «dry-run» манифеста (`previous_sha=1defb4e05` — производный, получен после правки локального `.deploy/release.json`); см. findings F2.

## 6. Прогоны на кандидате (мои собственные, `.venv` хоста, cwd = worktree)

| Набор | Результат |
|---|---|
| `tests/test_loop_lag_watchdog.py` | **7 passed** |
| `tests/test_mod_acl_ux_m5c_corrective_e2e.py` (Playwright/Chromium) | **5 passed** |
| `tests/js/mod_acl_ux_m5c_corrective_test.js` | **54 checks OK** |
| `tests/js/mod_acl_ux_m4_catalog_test.js` | **207 проверок OK** |
| `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | **142 проверки OK** |
| `tests/js/round1025_f4_module_store_test.js` | **MODULE-STORE-OK** |
| m5b_shared_review + asap8_f5_module_truth | **30 passed** |
| m4_catalog + m3_module_routes + m4_module_params | **18 passed, 1 pre-existing failed** (`test_js_fixture_matches_live_contract`) |
| 25 pin-файлов | **864 passed, 6 pre-existing failed** (список ниже) |
| startup smoke (10 файлов) | **81 passed** |
| `test_round106_ia_smoke.py` | **42 passed, 3 pre-existing failed** |

## 7. Предсуществующие red-ы воспроизведены на базе (мой отдельный чистый worktree `1defb4e05`)

- pins: **6 failed / 864 passed**, ровно те же node id: `test_no_ddl_catalog_ks_tools_delta`, `TestBounds::test_forbidden_paths_out_of_diff`, `TestBounds::test_canon_twelve_tools`, `TestToolDescriptionU21::test_canon_unchanged`, `TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline`, `test_secrets_count_28`.
- m4: **1 failed / 18 passed** — тот же `test_js_fixture_matches_live_contract`.
- round106: **3 failed / 42 passed** — те же `test_youtube_gate_only_summary`, `test_modules_exactly_11`, `test_access_windows`.
- Новые тесты на базе красные (дискриминация подтверждена): watchdog → `ImportError: loop_lag_watchdog`; e2e → **3 failed / 2 passed** (в т.ч. `chat scope: ожидался total 544, получено 'уроков: 3 / implemented'`); JS-unit → exit 1.

## 8. Независимый counterexample (свой, не тест Builder'а)

**Watchdog:** env-матрица (`0`→off; `abc`/`-1`/`nan`/`inf`/пусто→`5.0`; `0.25`→`0.25`); `start_from_env()` при `LOOP_LAG_WARN_S=0` → `None`, потоков не прибавилось; `start()` вне loop → `False` (fail-open, без исключения); реальная блокировка loop 1.0 s при пороге 0.25 → **ровно одна** WARNING `event=loop_lag`, в снимке присутствует кадр `blocker` (то есть снимается именно блокирующий кадр, а не «после разблокировки»); антифлуд — 46 подавлений; после `stop()` поток `loop-lag-watchdog` не остаётся.

**Layout (тот же stub-харнесс, реальный Chromium):** 1440×900 tip = base (`cardH 162.06`, padding `10px 12px`, tri-state 24 px, кнопка 22 px) ⇒ mobile-правка desktop не трогает; 390/320 tip: `cardH 161.69` (контракт 132–164), tri-state/кнопка **44 px**, `scrollWidth == innerWidth` (переполнения нет). Base на 390/320 — 162.06 при 22 px.

**Визуально (свои рендеры 1440/390/320):** иерархия читаема, обрезки/перекрытия текста нет, 44-px контрол не наезжает на «Открыть», состояние «Включено · измерение не подтверждено» и «Проверено: …» на месте; на 320 — только pre-existing ellipsis «Проверено: 17.11.202…» (R4-B2, не блокер).

**Browser Use-слой:** переиспользован отчёт r4 для **тех же байтов** (`app.css/app.js/index.html` идентичны `d51b1afc`): 390/320/1440 → 161/161/160.8, 44 px, без переполнений; собственный повторный прогон Browser Use не выполнялся (см. ограничения).

## 9. Риск объединения срезов

- **(a)** `bot.py` (F-STALL) и MOD-ACL-правки (`web/*`) не пересекаются по файлам; конфликтов нет.
- **(b)** Watchdog не влияет на старт: импорт и запуск внутри `try/except` (fail-open), `start_from_env()` до `DatabaseService`, ошибка не роняет `on_startup`. Shutdown: `await _safe("loop_lag_watchdog", …)` стоит **до** closers, `stop()` идемпотентен, `join ≤ 2 s`, поток daemon ⇒ порядок остановки деплоя не меняется; startup smoke 81 passed.
- **(c)** CSS-правка живёт внутри `@media (pointer: coarse), (max-width: 767px)`; замеры на 1440 побайтно равны базе (см. §8) — desktop-карточки не изменились.
- **(d)** Пересечения с `feat/speech-applicability-core-ux` (`0f59db8e1`) нет: ханки (номер строки базы) не пересекаются — `web/app.js`: release `7647, 15686, 15902, 15969, 18083–18097, 25908–25963, 27538–27555, 31270` / speech `21976, 30102–30169, 38726–41369`; `web/index.html`: release `1174–1178, 1246, 1480, 9393–9396` / speech `13537–14051`; `web/static/app.css`: release `1217, 8025–8040` / speech `6333`. Идентификаторов speech/applicability в релизе нет; `web/api/routes.py` в релизе не менялся (в speech-кандидате — менялся, поэтому его re-pin остаётся задачей того кандидата).

## 10. Findings

| ID | Severity | Классификация | Суть | Disposition |
|---|---|---|---|---|
| F1 | low | BACKLOG_ONLY (housekeeping) | В worktree релиза остались 3 untracked файла от остановленной дублирующей сессии: `plans/features/llm-vision-scheduler-p0/evidence/release-2.58.260/raw/js-m5c-on-base-red.txt`, `.../tests-modacl-e2e-on-base-red.txt`, `.../tests-new-on-base-red.txt`. В `SHA256SUMS`/assembly не входят, в git-дерево не попадут; риск только при `git add -A` | Не блокер. Orchestrator: удалить либо явно сохранить вне raw (я чужие файлы не удаляю) |
| F2 | low | NOTE (deploy bookkeeping) | Два dry-run манифеста: первый (`manifest-deploy.json`) фиксирует `previous_sha=bca5563be`, второй (`-previous-1defb4e05.json`) получен после правки локального `.deploy/release.json`; текст assembly говорит о «подмене deployed_sha», хотя менялся `previous_sha`. Runbook ждёт prod-HEAD `1defb4e05`, фактический может быть `bca5563be` | Не блокер (ancestry и код 2.58.259 идентичны, манифест пересчитывается на сервере). DevOps: зафиксировать **фактический** pre-deploy HEAD и **фактический** deployed SHA (ветка tip = `7b68bd25`, а не `e967d1d08`) в финальном evidence |
| F3 | info | NOTE (postdeploy expectation) | `on_startup` запускает сторож до синхронной инициализации: если старт > `LOOP_LAG_WARN_S=5 s`, первая WARNING `loop_lag` появится уже на старте с кадром инициализации | Ожидаемое поведение, не регресс; не откатывать релиз на одном стартовом `loop_lag`-WARNING |
| F4 | low | BACKLOG_ONLY | В e2e-контракте `CARD_MIN_H = 131` при документированных 132–164 (запас 1 px); фактический замер 161.69 | Не блокер; при следующем касании унифицировать порог с контрактом |

Блокирующих IN_SCOPE/CRITICAL_OUT_OF_SCOPE findings нет.

## 11. Ограничения доказательств

- Реальный production-HEAD напрямую не наблюдался (в ревью нет SSH-доступа); безопасность `--ff-only` доказана ancestry для обоих кандидатов (`bca5563be`, `1defb4e05`).
- Browser Use-слой переиспользован от r4 (идентичные блобы `web/**`); собственный слой — Playwright-замеры + собственные PNG 1440/390/320.
- `tools/ui_mod_acl_m4_catalog_e2e.py` не перезапускался: файл байт-идентичен базе, изменений нет (12 failures = принятый backlog R4-B1).
- Startup-сценарий проверен smoke-набором и чтением кода, без длительного наблюдения за проде (это postdeploy-шаг).

## 12. Evidence

`raw/01-identity.txt`, `raw/02-delta-bump.txt`, `raw/03-routes-ddl.txt`, `raw/04-tests-tip.txt`, `raw/05-tests-base-red.txt`, `raw/06-probe-watchdog.txt`, `raw/07-probe-layout.json`, `raw/08-js-units.txt`, `raw/tip-1440.png`, `raw/tip-390.png`, `raw/tip-320.png`, `raw/SHA256SUMS`.
