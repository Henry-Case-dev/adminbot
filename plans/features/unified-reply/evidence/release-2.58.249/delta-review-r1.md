# Delta-ревью релиза 2.58.249 (UR-F) — r1

Независимое ревью дельты релизного кандидата **до выкладки**. Production не
затрагивался: deploy, merge, push и restart не выполнялись; дерево релиза
использовалось только для чтения (единственный записанный файл — этот документ,
untracked evidence).

```json verdict
{
  "schema": "openworkflow-review-v1",
  "reviewer_session": "ses_debf03b69ffeuQ20oq8nk65J57",
  "verdict": "APPROVED_FOR_DEPLOY",
  "postdeploy_gate_required": true,
  "deployable_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
  "tree": "870b44ae6d6e162c761bc19151496e2a6fbe9089",
  "base": {"sha": "b01138b556572e55802755960cf4437eb3ff3b06", "version": "2.58.248"},
  "version": "2.58.249",
  "branch": "release/ur-f-2.58.249",
  "remote_ref": "origin/release/ur-f-2.58.249 == af8de2ac6 (git ls-remote подтвердил)",
  "commits": {"count": 8, "merges": 0, "linear": true,
              "list": ["12deb932f", "c094b727a", "d5cfb7d40", "faaab5b3b",
                       "2789c4247", "0def456fc", "d0255693e", "af8de2ac6"]},
  "slice_identity": {
    "slice_tip": "55cd1b4b3c084d24119a6d0bb7a794c292047b2a",
    "tree_equal": "2789c4247^{tree} == 55cd1b4b3^{tree} == 884da3631bf0cc6e1e631452af7f79569407dc0e",
    "files_checked": 34, "files_equal": 34, "diffs": [],
    "text_files": 9, "visual_files": 25
  },
  "derived_artifact_judgement": {
    "correction_commit": "d0255693e4aed5c1f3f04e38938221d3bc893471",
    "verdict": "CORRECT_RE_DERIVATION (стандартный генератор, не ручная правка); блокером не является",
    "real_catalog_delta": true,
    "generator_check": "python tools/gen_param_registry_round1025.py --check -> exit 0 ('реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны')",
    "tsv_changed_rows": 2, "screen_map_changed_rows": 2, "meta_changed_lines": 2,
    "pin_recomputed_from_bytes": true,
    "catalog_sha256_head": "8e64374a7ed10bed0194b7a34f26b088aa2c13ea5044eda5f38269e274794100",
    "catalog_sha256_base": "c7cb2bdbd76879018df2e7e2595a8421ae102566a50ba939f312b421df0fb6ae",
    "hidden_before": 17, "hidden_after": 19, "hidden_added": ["limits.chat_context_fill_ratio", "limits.chat_current_question_max_chars"], "hidden_removed": [],
    "hand_tuning": false, "widened_assertion": false
  },
  "bump": {"files": 32, "lines_inserted": 35, "lines_deleted": 35,
           "reverse_byte_identical": "31/32 + config/settings.py (1 строка: значение версии и релизная заметка)",
           "bom_preserved": "32/32", "eol_preserved": "32/32",
           "catalog_in_bump": false, "stale_pins_outside_prior_notes": 0,
           "web_literal_version_strings": 0, "web_index_uses_APP_VERSION_placeholder": 18},
  "manifest": {"dry_run_tip": {"version": "2.58.249", "deployed_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
                               "effect": "deploy", "dirty_tracked": false, "schema": 1,
                               "release_branch": "release/ur-f-2.58.249",
                               "previous_sha": null, "previous_version": null},
               "previous_null_reason": "в worktree нет .deploy/release.json (локально previous_* честно null; на сервере берётся из выложенного манифеста b01138b55/2.58.248)",
               "ddl": 0, "migrations": 0, "new_flags": 0, "new_endpoints": 0,
               "rollback": {"effect": "rollback", "to": "b01138b556572e55802755960cf4437eb3ff3b06", "version": "2.58.248", "dry_run_ok": true}},
  "tests": {"ur_ui_effective_config": "36 passed", "param_set_7_files": "201 passed, 1 failed (base-red)",
            "webapp_inspector_ur_e": "233 passed, 1 failed (base-red)",
            "version_pins_24_py": "855 passed, 5 failed (base-red)",
            "f8_registry_alone": "29 passed",
            "js_harnesses": "UR-F-UI-OK, UNIFIED-UI21-OK",
            "js_catalog": "131 passed, 7 failed (те же 7 base-red)",
            "node_check": "3/3 rc 0", "git_diff_check": "rc 0"},
  "base_red": {"reproduced_on_base": 7, "new_failures_vs_base": 0,
               "ids": ["test_cfg03_param_audit::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented",
                       "test_ur_f_inspector_step1::test_identical_quotes_credit_only_the_surviving_item",
                       "test_tool_coordinator_round1026::TestBounds::test_forbidden_paths_out_of_diff",
                       "test_tool_coordinator_round1026::TestBounds::test_canon_twelve_tools",
                       "test_unified_image_request_round1026::TestToolDescriptionU21::test_canon_unchanged",
                       "test_unified_image_request_round1026::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline",
                       "test_webapp_f9_round1025::TestInvariants::test_secrets_count_28"],
               "js_ids": ["evol_cog_scene_test.js", "mod_acl_ux_m4a_w2b_history_test.js", "round1024_image_key_test.js",
                          "round1025_f7_permsoc_local_test.js", "round1025_ia_routing_test.js", "round1025_save_state_test.js", "routing_test.js"],
               "base_f8_registry": "29/29 зелёные (дефект §4 был кандидат-специфичным)"},
  "probes": {
    "hidden_keys_not_editable": "PASS: GET /api/config и /api/config/params-meta пропускают spec.hidden (routes.py:700, 1232); POST /api/config на hidden -> 422 (routes.py:1005); independent import: hidden_specs 19, оба ключа hidden=True, effective_meta readonly=True/no_op",
    "web_blobs_equal_reviewed_tip": "PASS: git-блобы web/app.js c1d1fa6cbe6f, web/index.html 39e740eeef09, tests/js/*, tools/ui_urf_visual_e2e.py равны 55cd1b4b3",
    "f8_artifact_matches_catalog_bytes": "PASS: --check exit 0 + sha256 файла == пину; TSV 659 строк / 23 колонки, hidden 19",
    "registry_counters": "PASS: REGISTRY 659 / GROUPS 121 / TAB_RULES 23; Settings 477 (dataclass fields)",
    "protected_paths": "PASS: migrations/, models*, services/pg_db.py, services/database.py, prompts/, web/api/routes.py не тронуты",
    "secrets": "PASS: секрет-паттернов в diff не найдено",
    "pre_fix_red_proof": "PASS: на 2789c4247 catalog sha256 = 8e64374a, а пин = c7cb2bdb -> frozen-assert и --check не могли пройти"
  },
  "blocking_findings": [],
  "nonblocking_findings": ["R249-DR-N1", "R249-DR-N2", "R249-DR-N3", "R249-DR-N4"],
  "required_postdeploy": [
    "GET /healthz -> 200 {\"status\":\"ok\",\"version\":\"2.58.249\"}, Cache-Control: no-store",
    "prod git HEAD == af8de2ac6, git status clean, .deploy/release.json: effect deploy, version 2.58.249, deployed_sha af8de2ac6, previous_sha b01138b55 / previous_version 2.58.248",
    "/api/status identity: deployed SHA == release, схема v48, DDL 0, миграций 0",
    "systemctl: unit active, NRestarts не вырос (объяснить любой рост), журнал без новых ERROR/Traceback",
    "served /web/app.js побайтово == disk web/app.js; served index: 18 x ?v=2.58.249, ни одного __APP_VERSION__; Cache-Control как спроектировано",
    "/api/config и /api/config/params-meta не содержат limits.chat_context_fill_ratio и limits.chat_current_question_max_chars; POST /api/config по ним -> 422; значения по PG-ключу по-прежнему читаются",
    "каунтеры: Settings 477, каталог REGISTRY 659 / GROUPS 121 / TAB_RULES 23; F8 TSV/meta на сервере == disk",
    "промпт-канон/пользовательские правки промптов не изменились (prompts-файлов в diff нет)",
    "embedding не затронут: модель/пространство/размерность/ACTIVE-строка/MSI те же, перестройка не запущена",
    "секретов в ответах/логах нет (healthz отдаёт только status/version)",
    "диск: python manage.py disk audit + disk cleanup --apply (deploy-пул keep=2), свободное место, временные артефакты удалены",
    "функциональный смоук Mini App: группа «Ответы в чате» — 5 групп, мёртвых полей нет, чип режима совпадает со строкой карточки (URF-R1-F1) на 1440 и 390"
  ]
}
```

## 1. Линия и побайтовая идентичность среза

- 8 коммитов над `b01138b55`, merge-коммитов **0** (`git rev-list --merges` пуст),
  интеграция линейная; `origin/release/ur-f-2.58.249` указывает на `af8de2ac6`.
- Дерево среза совпадает: `2789c4247^{tree}` == `55cd1b4b3^{tree}` ==
  `884da3631bf0cc6e1e631452af7f79569407dc0e`. Коммиты `0def456fc` (волна версии),
  `d0255693e` (производная синхронизация) и `af8de2ac6` (assembly) идут после.
- Проверено лично (git-блобы, не отчёт сборки): 9 текстовых файлов среза и 25
  файлов `visual/**` — **34/34 побайтово равны** tip'у среза, расхождений 0.
  Например: `services/param_catalog.py` `2ffce87a15d9`, `web/app.js`
  `c1d1fa6cbe6f`, `web/index.html` `39e740eeef09`, `tests/js/ur_ui_settings_test.js`
  `cbc243e7f7ef`, `tools/ui_urf_visual_e2e.py` `a87b9fd8abaf`,
  `ur-f-params-2026-11-26.md` `cb1521a3449b` — те же блобы у `55cd1b4b3`.
- Полный список изменений `b01138b55..af8de2ac6`: 69 файлов, +1635/−122 —
  ровно срез (код/тесты/evidence), волна версии, 3 производных артефакта и
  assembly. Никакого неожиданного продуктового кода.

## 2. Суждение о `d0255693e` (критический пункт)

**Дефект был реальным, исправление корректное, ручной подгонки нет.**

1. Срез действительно меняет `services/param_catalog.py` (−9/+49): подписи и
   честные причины `CHAT_CONTEXT_FILL_RATIO` / `CHAT_CURRENT_QUESTION_MAX_CHARS`,
   оба ключа добавлены в `_UR_F_WITHOUT_RUNTIME_READER` (hidden) и в новую ось
   `_EFFECTIVE_READONLY` (readonly), плюс `effective_meta()["readonly"]`. Это
   метаданные, новых `ParamSpec`/GROUPS/ключей нет.
2. Значит производные F8-артефакты и frozen-hash обязаны были измениться —
   без этого тесты падали. Доказательство «до правки было красным» получено без
   checkout: на `2789c4247` sha256 каталога уже `8e64374a…`, а пин в тесте ещё
   `c7cb2bdb…`; TSV/map в тот момент были базовыми → и `test_param_catalog_unchanged`,
   и `--check` не могли пройти. Это не выдумка сборки.
3. Переэмиссия — штатная, не ручная: `python tools/gen_param_registry_round1025.py
   --check` на точном кандидате даёт **exit 0** («реестр 659 == REGISTRY, карта
   полна, R17-чисто, TSV/map идемпотентны»). Ручная правка TSV этот тест
   уронила бы.
4. Диффа ровно столько, сколько требует дельта: TSV 2/2 строки, screen-map 2/2,
   meta 2/2 (APP_VERSION от волны версии + `HEAD (short)`); изменённых строк TSV —
   4 (2 строки), изменённые ключи — ровно два.
5. Пин пересчитан из фактических байт: `certutil -hashfile services/param_catalog.py`
   на checkout'е `af8de2ac6` = `8e64374a7ed10bed0194b7a34f26b088aa2c13ea5044eda5f38269e274794100`
   — совпадает с `PARAM_CATALOG_SHA256_FOLLOWUP`; на `b01138b55` = `c7cb2bdb…`
   — совпадает с прежним пином. Подмена/подгонка исключена.
6. `len(hidden) == 19` верно: в базе 17, добавлены ровно два ключа, ни один не
   убран; проверено двумя независимыми путями — по TSV (19) и импортом каталога
   (`hidden_specs` — те же 19). Утверждение не расширено: остаётся строгое
   равенство множества плюс точный перечень; в тот же проверочный набор добавлены
   оба ключа.
7. Санкционированность дельты: `UR-21`/`UR-22` = PASS в r1 и r2 среза
   (r2 sha256 `238d60e0…` воспроизведён), r1 явно фиксировал «оба ключа
   отсутствуют в `/api/config` и params-meta, запись в REGISTRY сохранена».
   Пере-pin — штатный механизм L-F11S-1 (тот же, что применялся в предыдущих
   релизах), а не обход.

Счётчики каталога не сдвинулись: **REGISTRY 659 / GROUPS 121 / TAB_RULES 23**
(совпадает с fixture и с базой), `Settings` 477.

## 3. Волна версии

32 файла / 35 строк (`git diff --numstat 0def456fc~1..0def456fc` = 32 строки
numstat, сумма 70 = 35+35). Обратная замена токена (включая экранированную форму
`2\.58\.249` в JS-пинах) даёт блоб родителя для **31/32** файлов. Единственное
исключение — `config/settings.py` (1 изменённая строка: значение `APP_VERSION` и
добавленная релизная заметка «Prior (25.11.2026): 2.58.248 …», что и заявлено).
BOM и счётчики CRLF/LF сохранены 32/32. `services/param_catalog.py` в волну не
входил. Устаревших литералов `2.58.248` вне исторических заметок `settings.py`
нет; в `web/` литералов версии 0 — `index.html` использует `?v=__APP_VERSION__`
во всех 18 ссылках.

## 4. Manifest и откат

Dry-run на точном tip'е: `2.58.249` / `af8de2ac6` / effect `deploy` /
`dirty_tracked false` / `release_branch release/ur-f-2.58.249` / schema 1.
`previous_sha` и `previous_version` — `null`, потому что в worktree нет
`.deploy/release.json`; это честное локальное состояние, на сервере поле берётся
из выложенного манифеста (`b01138b55` / `2.58.248`) — см. N1 и postdeploy-пункт.
DDL 0, миграций 0, новых флагов 0, новых endpoint'ов 0 (`web/api/routes.py` не
тронут). Откат — только код, на `b01138b55`: rollback dry-run на базовом
checkout'е даёт `effect rollback`, `version 2.58.248`.

## 5. Тесты (личный прогон на точном кандидате)

| набор | результат |
|---|---|
| `tests/test_ur_ui_effective_config.py` | **36 passed** |
| 7-файловый param/catalog | **201 passed, 1 failed** (base-red) |
| `test_webapp_api + test_ur_f_inspector_step1 + test_ur_e_speech` | **233 passed, 1 failed** (base-red) |
| пины версии (24 py-файла) | **855 passed, 5 failed** (base-red) |
| `test_round1025_f8_registry.py` отдельно | **29 passed** |
| `node tests/js/ur_ui_settings_test.js` / `unified_ui21_test.js` | `UR-F-UI-OK` / `UNIFIED-UI21-OK` |
| JS-каталог (`tests/js/*_test.js`, 138 файлов) | **131 passed, 7 failed** |
| `node --check` (app.js, 2 JS-теста) | 3/3 rc 0 |
| `git diff --check` | rc 0 |

Падения **воспроизведены на базе** `b01138b55` тем же интерпретатором — все 7
(включая оба `unified_image`, а также `tool_coordinator` ×2, `cfg03` dead-knobs,
`FakeDB` в `ur_f_inspector`, счётчик секретов `webapp_f9`); `test_round1025_f8_registry`
на базе **29/29 зелёный**. Новых падений относительно базы нет, ни один пин не
подогнан, падения не маскировались.

## 6. Независимые контрпримеры

- **(a) Скрытые ключи не редактируются.** GET `/api/config` и
  `/api/config/params-meta` пропускают `spec.hidden` (routes.py:700 и 1232), POST
  `/api/config` по hidden-ключу даёт **422** (routes.py:1005). Импорт каталога:
  `spec.hidden=True` у обоих, `effective_meta` → `status=no_op`, честная причина,
  `readonly=True`; набор скрытых — 19. В реестре они задокументированы как
  скрытые: TSV `read_api/write_api = «нет API (hidden)»`, `hidden=true`,
  `ui_visibility=hidden`, `permissions=«UI: скрыт; реестр/права: сохранён»`;
  screen-map `ui_visibility=hidden | secret=false | hidden=true`.
- **(b) Панель не изменилась сборкой.** `web/app.js`, `web/index.html`,
  `tests/js/*`, `tools/ui_urf_visual_e2e.py` побайтово равны ревьюированному
  tip'у среза; волна версии их не касалась. Визуальный отчёт среза
  (`urf-visual-report.json`) на этих же блобах: `ok:true`, `deadFound:[]`,
  `hScroll:false`, 1440/390 — доказательство среза применимо к кандидату.
- **(c) F8-артефакт соответствует байтам каталога.** `--check` exit 0 +
  совпадение sha256; TSV 659 строк / 23 колонки.

## 7. Находки

**Блокирующих нет.**

| id | важность | класс | суть | статус |
|---|---|---|---|---|
| R249-DR-N1 | low | non-blocking | Локальный dry-run даёт `previous_sha/previous_version = null` (нет `.deploy/release.json`). На сервере значения придут из выложенного манифеста. | Не блокер; обязательный postdeploy-пункт: проверить `previous_sha == b01138b55`, иначе rollback-провенанс потерян. |
| R249-DR-N2 | info | non-blocking | `param-registry-round1025.meta.md`: `HEAD (short) = 0def456fc` (коммит генерации), а не tip релиза. | Провенанс честный (фиксирует момент генерации), тестом не проверяется. Действий не требует. |
| R249-DR-N3 | info | non-blocking | `assembly.md` §5 озаглавлен «на точном кандидате `d0255693e`», хотя прогон относится к более позднему tip'у (код после `d0255693e` не менялся). | Формулировка evidence-документа; фактическим числам не противоречит. |
| R249-DR-N4 | low | BACKLOG_ONLY | Предсуществующий долг базы: устаревшие канон-пины `tool_coordinator`/`unified_image_request` (4), `FakeDB` в `ur_f_inspector_step1`, счётчик секретов `webapp_f9` (34 против пина 32), 4 невидимых ключа в `test_visible_dead_knobs_are_exactly_documented`, 7 красных JS-тестов базы. | Идентично базе, кандидатом не создано и не ухудшено. Отдельная задолженность, не контракт этого релиза. |

Прилегающие дефекты в той же поверхности (панель «Ответы в чате», реестр
параметров) при просмотре не обнаружены: мёртвых видимых полей нет, скрытые
помечены, счётчики совпадают.

## 8. Ограничения доказательств

- Production не затрагивался: effective-state (версия `/healthz`, схема,
  identity, диск, реальные ответы `/api/config`) **мной не проверен** — это
  обязательный postdeploy-гейт DevOps (список в verdict).
- Визуальный слой: Playwright/Browser Use **не перезапускались** — UI-блобы
  побайтово равны уже проверенному tip'у среза, а волна версии их не касалась;
  повторный прогон на неизменённых байтах не дал бы новой информации.
- Полного `pytest` по репозиторию нет (не практика проекта); наборы выбраны по
  затронутым контурам, остаточные падения сведены к доказанным base-pre-existing.

## 9. Вывод

`af8de2ac6` **пригоден к выкладке с обязательным postdeploy-гейтом**. Дельта
каталога санкционирована (UR-21/22, r1+r2 среза), производное исправление
`d0255693e` сделано штатным генератором с пересчётом пина из фактических байт,
блокеров нет.