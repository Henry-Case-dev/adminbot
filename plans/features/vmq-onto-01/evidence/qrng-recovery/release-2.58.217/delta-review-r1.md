# 2.58.217 - независимое delta-ревью (deploy gate), r1

**Дата:** 19.11.2026
**Роль:** независимый Reviewer (deploy gate). Продукт/тесты/планы не редактировал; артефакт - только этот файл. Деплой не выполнялся, production не затрагивался.
**Кандидат:** ветка `release/qrng-2.58.217`, tip `f68e7631dede326995b985bf8c3849d62def1bcb` (docs/evidence), content tip `b6c9bb0bdec0f26ee72a3b7ab54c0a19f26610a0`, bump `dc3d666b8732bce661f86d36a6e01119eaff50f2` (`APP_VERSION = 2.58.217`).
**База/откат:** `5046090c7c3a9cdc59a37a0082a5effbdda9f1c7` (2.58.216, content `faa2125c7`, схема 47).
**Окружение:** чистый worktree `WorkspaceData/worktrees/.../qrng-2-58-217-review-...` на точном tip; отдельный чистый worktree базы `.../qrng-2-58-217-base-repro-...` на `5046090c7`; Python 3.12.0 (системный, pytest 9.1.1, не builder-venv), Node v24.16.0, Windows/PowerShell. Production не контактировался; единственный внешний запрос - публичный LfDR GET (без ключа, length=2).

## Вердикт

**Approved for deploy.** Блокеров нет. Одно неблокирующее in-scope замечание (F-01, provenance self-check активации), два backlog-наблюдения (F-02/F-03) и одна принятая/задокументированная ограниченность (F-04, LfDR check-кнопка). Все обязательные гейтовые проверки выполнены самостоятельно; заявления кандидата воспроизведены, кроме заранее известных pre-existing рядов, которые воспроизведены и на базе.

## 1. Lineage и объём

```
$ git log --oneline --first-parent -8 f68e7631d
f68e7631d docs(qrng): assemble 2.58.217 release evidence (REVIEW)
b6c9bb0bd fix(qrng): align assembled webapp with P4 tab move and provider-group order (2.58.217)
a63fe4b18 test(qrng): reconcile TAB_RULES/NAV/TITLES, hidden and routes pins for 2.58.217 train
dc3d666b8 chore(release): 2.58.217 - bump APP_VERSION and version pins (QRNG-RECOVERY-01)
d5eff3073 Merge commit '7f0e50ac...' (P4)
1c5266756 Merge commit '81372732...' (P3 docs/N1)
28f980092 Merge commit '6cf4c32c...' (P3)
ed05dcdb0 Merge commit '84abc2e5...' (P2)
aed8e5eae Merge commit '2e4c11cf...' (P1)
5046090c7 docs(release): restore LF endings in F8 meta (2.58.216 evidence)
```

- Ровно один merge на стадию, скрытых коммитов на first-parent нет, лишних merge нет.
- `git diff --shortstat 5046090c7 b6c9bb0b` => **164 files, +12523/-693**; по статусам 107 M / 57 A / **0 D** (удалённых/переименованных нет). Полный tip `f68e7631d` => 170 files, +12911/-693 (+6 evidence-файлов, +388 строк, docs-only; `git show --stat f68e7631d` - 6 файлов release-2.58.217).
- Продуктовый срез (вне tests/plans): `config/settings.py`, `services/{config_cache,database,mca_gates,mca_random_source,module_registry,param_catalog,status_service}.py`, `web/api/routes.py`, `web/app.js`, `web/index.html`, `tools/{_qrng_p3_reissue_f8,_qrng_p4_reissue_f8,ui_qrng_p4_e2e}.py`. Второго RandomSource/store/планировщика/keys-API нет: число `@api_router`-маршрутов 76 на базе и 76 в кандидате; новых таблиц нет (v48 - только 2 nullable-колонки).
- Байт-идентичность deployed-зоны (git rev-parse blob): `bot.py` `5ddbe4c4…`, `services/media_download.py` `d0ace7eb…`, `services/local_bot_api.py` `880116ff…`, `services/pg_db.py` `00c64133…`, `tools/release_manifest.py` `32ae7d32…` - совпадают с `5046090c7`. Следовательно Vision/voice/L1/scheduler файлы не менялись (их нет в diff вообще).
- Строки Lizaonair: в runtime-файлах только комментарий-исключение (`services/param_catalog.py:4919`) и проверка отсутствия в harness (`tools/ui_qrng_p4_e2e.py`); в `web/app.js`/`web/index.html` - **0** вхождений; в `services/mca_random_source.py` - **0**. Оплаченных IBM job-путей нет: IBM в реестре без адаптера (`fetch is None`), код только упоминает отсутствие IAM/instance/CRN.
- Merge-конфликты (P3 `28f980092`, P4 `d5eff3073`) проверены через `git show --cc`: разрешены по заявленным правилам (F8 fixture/meta переэмит на deployed-базе + QRNG-строки; `WORKSPACE_TABS.mod_random` оставлен один - B3-строка, дубликат P4 удалён; `HISTORY_MODULES` - B3-вариант с `mod_random`). Evil-merge следов нет: комбинированный diff меняет только эти файлы.
## 2. Инварианты каталога/вкладок/схемы (фактическое дерево)

| Инвариант | Значение | Проверка |
|---|---|---|
| `REGISTRY` | 648 | импорт `services.param_catalog` |
| `GROUPS` | 121 | там же |
| `_TAB_BY_GROUP` | 119 | там же |
| `TAB_RULES` | 23 | там же |
| hidden ParamSpec | 17 | `len([s for s in pc.REGISTRY.values() if s.hidden])` |
| `Settings`-поля | 472 | `tests/test_param_catalog.py` (69 passed вместе с f8) |
| APP_VERSION | 2.58.217 | `config.settings` |
| schema | 48 | см. §5 |

- `py -3 tools/gen_param_registry_round1025.py --check` => `CHECK OK: реестр 648 == REGISTRY…`, exit 0.
- `node --check web/app.js` => exit 0; `git diff --check 5046090c7 b6c9bb0b -- . ':(exclude)plans'` => exit 0 (whitespace только в унаследованных evidence `.txt/.md`, как и заявлено).
- `keys.random_quantum_provider` скрыт (`hidden=True`), в `/api/config` и `params-meta` отсутствует, запись => 422 (тест P3). Строка/значение в БД не удаляются.
- P4-перенос: `memory_random` => `mod_random` (на `mod_sleep` её больше нет), `keys_random` => `mod_random` (на `llm_providers` нет); `module_registry.config_tab=mod_random`; `WORKSPACE_TABS.mod_random=['overview','settings','history']`, `MODULE_MODEL_BLOCKS.mod_random=[]`; generic-сетка для `mod_random` отключена (`web/app.js:8678`), дублей полей нет.
- `HISTORY_SOURCES['oversight:random.uses']` (B3) на месте (`web/app.js:946`), т.е. «История» на странице рендерится при наличии строк.

## 3. P1: контракт изоляции/честности (код + тесты + мой probe)

Код: `services/mca_random_source.py` (реестр `PROVIDERS` 3 id; `config_matches`; `_fingerprint_clause` strict; `_provider_clause`; `insert_batch`; `reserve_draw/chunk`; `_run_check`; `_confirm_activation`; `activate`; `status_snapshot`), `services/database.py:1861-1884,3188-3196,3785-3818`.

- `/api/random/test` - `Depends(requires_global_admin())` (`web/api/routes.py:4578-4585`); право `can_view_key_value` операцию больше не открывает (тест `test_view_right_does_not_open_random_test`: 403 и провайдер не вызывается). Запись/удаление 9 ключей `keys.random_quantum_*` в `POST /api/config` требует `user_is_global_admin` (`routes.py:3009-3013,3027-3036`).
- Draft-check изолирован: `_run_check` при `key != stored` делает запрос и квоту, но не пишет партию; `deposited=false` (`mca_random_source.py:2957-2999`). Тест `TestDraftKeyIsolation` проверяет **0 строк** в `mca_random_batches` (не только флаг).
- Saved-key check => `activate()`: ровно один `insert_batch` с `config_fingerprint=sha256(key)[:12]`, self-check, `activated_at`; тест `test_saved_key_check_deposits_with_fingerprint`.
- Ротация A=>B и удаление ключа: партии A не расходуются; пустой current допускает только NULL (F4 strict); `config_matches=false`, quarantined = весь остаток A (тесты `TestFingerprintScope` + мой probe ниже).
- `/api/status`: `last_batch` собирается по allowlist (`batch_id/provider/data_type/length/reserved_upto/consumed_upto/created_at/external_ref` + `provider_id` + `config_matches`); `config_fingerprint`/`key_fingerprint` в ответ не попадают (`services/status_service.py:554-615`; тест `test_api_status_has_no_key_fingerprint` ищет и хэш значения, и подстроку `fingerprint`).
- Cooldown ручных проверок: окно `MCA_RANDOM_MANUAL_CHECK_COOLDOWN_SECONDS=10`, singleflight сохранён (`test_connection`, `_recent_checks`); `TestManualCheckCooldown` 4 passed.

Мой независимый cross-version probe (не из evidence кандидата):
1. Кодом базы 2.58.216 создана БД: `BASE version 47 has_fp False cols 9`, вставлена одна легаси-партия `values_json=[5,6,7]` (NULL-провинанс).
2. Кодом кандидата на этой же БД: `CAND version 48`, колонки `config_fingerprint TEXT notnull=0`, `external_ref TEXT`; `rows 1`, `fp_all_null True`, `values_ok [5,6,7]`; strict-empty резерв `3 -> draw 5 -> 2`; **второй запуск** - `version 48`, `rows 1`, `reserve 2 -> draw 6 -> 1` (идемпотентно, строки не переписаны).
3. Частичное состояние: удалена только `external_ref`, `user_version=47` => кандидат добавляет только её, `rows 1`, `version 48` (существующая колонка/строки не тронуты).
4. PostgreSQL: `services/pg_db.py` blob-идентичен базе => DDL 0 (по исходникам; живой PG не запускался).

## 4. P2: LfDR-адаптер

- Origin-guard: только `https`, host `lfdr.de`, path `/qrng_api/qrng`, без userinfo/порта/query/fragment, иначе `invalid_url/scheme_not_allowed` до запроса (`mca_random_source.py:896-925`); тест `test_rejects_arbitrary_endpoint` (parametrized) + `test_guard_runs_before_any_request`.
- Валидация: `length` 1..1024, declared length <=12 цифр **до** `int()` (защита от 4301-значной строки), `qrn` ровно 2*length hex, HEX=>uint8; тесты `test_declared_length_digit_bomb_is_validation_failed` (fails=1, sent=True), `test_invalid_payload_is_validation_failed`, границы до запроса.
- Отдельный breaker/min-interval: собственное состояние `LfdrClient` (`_fails/_open_until/_next_allowed_at`), test `test_breaker_state_is_not_shared_with_anu` (ANU-клиент продолжает работать).
- Общий клиент: `_get_lfdr_client()` один на сервис; `lfdr_fetch(client=...)`; реестровая точка входа без клиента создаёт одноразовый (только для проверок/тестов) - предупреждение в docstring, сервис всегда передаёт общий клиент (`_fetch_batch`).
- Ключа нет: `requires_key=False`, заголовков авторизации нет, поля ключа в каталоге/UI нет (тесты `test_no_lfdr_api_key_setting_or_header`).
- **Живой GET на точном дереве (мой прогон):** `lfdr_fetch(length=2)` => `OK lfdr 2 2 1547` (200, 2 uint8, ~1.5 c, без ключа). Блок LfdrClient байт-идентичен P2 (sha256 сегмента `64127ecbdfc2ac2a` на `84abc2e5` и `b6c9bb0b`), прежний live-probe `p2/live-probe-2026-11-17.json` (200, 2 значения, 1078 мс) применим.
- Нет «configured-зелени»: `provider_configured(LFDR)=True` означает лишь отсутствие ключа/наличие адаптера; health - `state=unverified/active/degraded`, в UI «не проверен», в статусе `lfdr_state`.
## 5. P3: селектор/failover/PRNG

- Селектор глобальный: 3 ParamSpec `global_only=True`, `per_chat=False`; chat-scope GET скрывает их для non-admin (`routes.py:681-691`), chat-scope POST => 422 «нельзя переносить на уровень чата» (`routes.py:985`; тест на все три ключа). Кросс-полевой guard `primary not in fallback_order` - 422 до записи (`routes.py:6864-6910`; тест).
- Детерминированный порядок: `build_effective_order` primary плюс хвост, дубли/сам primary исключаются, fallback OFF оставляет только primary; снятое значение (`requires_resolution`) не действует, raw сохраняется, применяется канонический IBM=>ANU=>LfDR; `primary_setting_raw/_state` отдаются как есть (`mca_random_source.py:344-425,2269-2336`).
- Failover: `refill_if_needed` - один проход по порядку, каждый провайдер не более 1 попытки, skip по breaker/постоянному блокеру (auth/quota), `completed` только при реально зачисленной партии; `attempts` с причиной (`mca_random_source.py:3061-3162`). Тесты `TestRefillFailover` (401/429/500 => LfDR, все упали => failed, fallback OFF => вторичный не вызывается, повторного вызова нет) на инжектированном HTTP.
- Расход: `reserve_draw/chunk` фильтруют по fingerprint **и** каноническому provider id (исторические написания ANU сохранены) (`_provider_clause`). LfDR вставляется NULL-fingerprint (секрета нет) и расходуем; ANU-партии привязаны к ключу.
- Нет скрытого PRNG: `DEFAULT_FALLBACK=False`, `Settings.RANDOM_FALLBACK_TO_PSEUDORANDOM=False`, `config_cache` не перезаписывает сохранённое; при недоступности всех и fallback OFF - `deferred` (тесты `test_fallback_disabled_only_primary_then_deferred`, `test_all_unavailable_deferred_not_prng`); pseudorandom всегда помечен `pseudorandom`/`python-random`, `entropy_class=None`.
- Runtime сам селектор не пишет (`test_selector_settings_are_never_written_by_runtime`: raw `lizaonair` остаётся, новые ключи не появляются).

## 6. P4: UI «Модули => Случайность»

Код: `web/index.html:7175-7578` (блоки A-D), `web/app.js:89-115` (константы/подсказка), `30300-31000` (view-model и write-path), `services/status_service.py` (DTO).

- Ровно 3 карточки/3 опции: `ibm_quantum`, `anu`, `lfdr`; IBM honest «не подключён - P5», без полей/зелени; ANU - ключ/проверка/«Дополнительно»; LfDR - «ключ не требуется», состояние/резерв/карантин.
- Селектор пишет реальный provider id; при выборе id, бывшего в хвосте, порядок чистится тем же атомарным POST; guard на сервере. Fallback-строки: чекбокс/up/down, primary исключён, дублей нет; у первой строки up disabled, у последней down disabled (проверено в DOM).
- Draft-подсказка: «Проверка черновым ключом расходует квоту провайдера; значения не зачисляются в рабочий запас. Сохранённый ключ при проверке активируется.» - совпадает с поведением `deposited=false` (P1).
- «Активность» - только `/api/status`; при PRNG бейдж warn «псевдослучайный откат (не квантовый)», не green; effective/primary раздельно; `config_matches=false` => «не расходуется (другая конфигурация)».
- В бандле/HTML нет `config_fingerprint`/`key_fingerprint`/`lizaonair` (0 вхождений); ключ показывается существующей маской `last4`.
- LLM-01: на `#/ai/llm` 0 `[data-cfg-key^="keys.random"]`; «Время ответа и защита» - последняя тематическая группа, 180/360 на месте (e2e `llm_policy_last=true`, `llm_timeouts=true`).

### Playwright (детерминированный контур)

- `py -3 tools/ui_qrng_p4_e2e.py` => exit 0, `checks=35`, `all_true=True`, `ok=true`, `page_errors=[]`, `requests=187`; mobile 390: `scrollW=390`, 320: `scrollW=320`, одна колонка, шрифт >=12, CSS применён.
- `py -3 tools/ui_mod_acl_m4_catalog_e2e.py` (M4A W2a/W2b, temp shots dir) => `M4A-CATALOG-E2E OK | failures=0`.

### Browser Use (человеческий визуальный контур, реальные ассеты)

Стенд `tools/ui_qrng_p4_e2e.py --serve` (реальные `index.html/app.js/CSS`, `/api` - детерминированные стабы). Осмотрено:

- desktop 1707x932, laptop 1280x800, mobile 390x844; `scrollWidth` 390/390 и 1265/1280 - горизонтального overflow нет; карточки в одну колонку на 390.
- A: select, fallback-переключатель, список с чекбоксами и стрелками; смена primary на ANU через нативный select => один POST-батч, сводка «Основной (настройка): ANU Quantum Numbers», хвост автоматически очищен до `["lfdr","ibm_quantum"]`, бейдж «квантовый источник: ANU Quantum Numbers».
- ANU-карточка: маска ключа, «Проверить подключение», draft-подсказка, «Дополнительно» (plan/batch/type); LfDR: «Проверить подключение» **disabled** с честной причиной (см. F-04); IBM: «не подключён», docs.
- B: применения - существующие `memory.random_uses_*`, тумблеры, «Что это?».
- C: фактический провайдер, класс энтропии, последнее получение, PRNG-подпись, решения quantum/PRNG, per-provider остаток/карантин; нет fake green.
- D: режим источника/PRNG-откат/вероятности/технические поля с `tech-key`; на десктопе 2 колонки, на мобильном - одна.
- Замечания только pre-existing визуального класса (F-03).

## 7. Тесты на точном дереве (самостоятельные прогоны)

| # | Команда (сокращённо) | Результат |
|---|---|---|
| 1 | `pytest tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q` | **143 passed** (29+63+51) |
| 2 | random/QND 13 файлов (P1 + block_a..e + asap5 + goodmorning + qnd_* + js_round1037) | **196 passed** |
| 3 | schema/apps 8 файлов (block_a..d_round1041 + evol014 + mca14 + f8 + mca23) | **197 passed** |
| 4 | mandatory 24 файла (набор release-2.58.210, batch[0]) | **386 passed** |
| 5 | count-affected 4 файла (help/decision/image-context/budget) | **244 passed** |
| 6 | `pytest tests/test_round1025_f8_registry.py tests/test_cfg03_param_audit.py -q` | **45 passed, 1 failed** (cfg03 - база идентично) |
| 7 | `pytest tests/test_param_catalog.py tests/test_round1025_f8_registry.py -q` | **69 passed** |
| 8 | webapp: все 64 `tests/test_webapp_*.py`, `--tb=no` | **1454 passed, 34 failed** |
| 9 | JS: все `tests/js/*.js` кроме `module_fixture.js` (122 файла) | **118 passed, 4 failed** |
| 10 | `py -3 tools/ui_qrng_p4_e2e.py` | **35/35 checks, ok=true** |
| 11 | `py -3 tools/ui_mod_acl_m4_catalog_e2e.py` | **failures=0** |

Расширенный набор 310 = #1 (143) + #2 (196) минус P1 (29, входит в оба) = 310; состав сходится.

### Воспроизведение pre-existing на базе `5046090c7` (мой отдельный worktree)

- Webapp: те же 64 файла => **1454 passed / 34 failed**; машинальное сравнение множеств node id: `cand=34 base=34`, `SETS IDENTICAL`, порядок совпадает (`order-identical=True`). Примеры причин - устаревшие литералы, отсутствующие в deployed-дереве: `var MODULES = [`, `m.routeSlug = ...`, `setModuleScopeState(...)` (тесты `test_webapp_nav_disclosure_ui`, `test_webapp_f5_round1025`), а не QRNG-код. Кандидатских падений нет.
- JS: база 121 файл => **117 passed / 4 failed**, ровно те же 4: `asap6_wave2_ux_tabs_test.js`, `evol_cog_scene_test.js`, `round1025_ia_routing_test.js`, `ur_ui_settings_test.js`. Кандидат +1 файл (P4) => 118/4.
- `test_cfg03_param_audit::test_visible_dead_knobs_are_exactly_documented` - **1 failed на базе и на кандидате** (тот же node id/причина), задокументировано в `plans/backlog.md:558-562`.
- Старое ожидание «1455/33» на базе сегодня не воспроизводится; это устаревшая запись унаследованного evidence, не регрессия поезда.

## 8. Мои независимые мутации (дискриминация тестов)

Каждая - правка `services/mca_random_source.py`, целевой прогон, восстановление `git checkout --`, sha256 до/после.

| ID | Мутация | Результат |
|---|---|---|
| M1 | failover отключён: `build_effective_order` возвращает только `primary` | `tests/test_qrng_p3_selector.py` => **12 failed, 39 passed** (TestRefillFailover, fallback-матрица) |
| M2 | draft-check принудительно зачисляет партию (`insert_batch(...)` и `deposited=True`) | `tests/test_qrng_p1_isolation.py` => **2 failed, 27 passed** (TestDraftKeyIsolation::test_draft_check_zero_rows_deposited_false; cooldown) |
| M3 | `config_fingerprint` добавлен в public_fields `last_batch` | `tests/test_qrng_p1_isolation.py` => **2 failed, 27 passed** (test_api_status_has_no_key_fingerprint; rotation-status) |

Восстановлено: `sha256(services/mca_random_source.py)=48ace4b68a24b8dfdf2069537da57337ea1f2f582f15660949e92f790b47526d` (совпадает с заявленным в assembly), `git status --porcelain` пуст.
## 9. Evidence / manifest / runbook / rollback

- `manifest-dry-run.json`: `deployed_sha=b6c9bb0b`, `previous_sha=5046090c7`, `previous_version=2.58.216`, `version=2.58.217`, `dirty_tracked=false`, `release_branch=release/qrng-2.58.217`; прямо оговорено, что реальный деплой пересоберёт манифест на фактическом HEAD (docs-коммит evidence). Соответствует проверенному дереву; production-файл не читался - честно указано.
- `rollback.json`: цель `5046090c7`, schema 48, DDL 0; добавлений данных нет. Проверено по коду: раннер применяет только `version > current` (`services/database.py:3229,3272`), поэтому при `user_version=48` код 2.58.216 не имеет pending-шагов и не падает; v48 не делает UPDATE/DELETE (только `ALTER TABLE ADD COLUMN` под guard). Мой cross-version probe подтверждает совместимость данных/версии.
- Runbook 2.58.217 соответствует коду/фактам: user_version 48, две nullable-колонки, 3 id, strict reserve/`config_matches`, LfDR GET через адаптер, draft `deposited=false` = 0 строк, PRNG-подпись, пины/настройки. Пункт §5.11 ожидает сохранённый в проде `memory.random_fallback_to_pseudorandom=true` - код меняет только заводской дефолт (`DEFAULT_FALLBACK=False`, `Settings=False`), сохранённую строку не перезаписывает (сид не трогали); фактическое значение в проде не проверялось (нет production-доступа) - честный gap.
- Секреты/токены/file_id в evidence: `git grep -niE '(bot[0-9]{6,}:|sk-…|Bearer …|api_key=…|AQE…|file_id)'` по `evidence/qrng-recovery` - совпадений нет (exit 1). В UI/бандле отпечатков и Lizaonair нет.
- Production не затрагивался; коммитов/пушей не делал.

## 10. Findings

### F-01 - self-check активации может расходовать партию другого провайдера (IN_SCOPE, minor, **не блокер**)

- Где: `services/mca_random_source.py:2740-2748` (`_confirm_activation`), вызывается из `activate()` (`:2853`) и `_do_refill` ANU (`:3205`).
- Воспроизведение (мой probe, временная SQLite): вставить более старую LfDR-партию (NULL fingerprint), затем `activate()` с валидным ANU-ответом (8 uint16). Фактический вывод:
  - `activated True deposited True activation_batch bf9db3f9…` (ANU);
  - строки: LfDR `reserved_upto=1`, ANU `reserved_upto=0`;
  - журнал draw: `provider=lfdr`, `purpose=activation_selfcheck`, `batch_id=<LfDR>`.
- Ожидалось (по смыслу `activation_batch_id`): self-check расходует значение из только что полученной ANU-партии.
- Фактически: `reserve_chunk(1, config_fingerprint=…)` без `provider_ids` берёт самую старую совместимую партию (NULL-легаси/LfDR), поэтому ANU-партия остаётся нерасходованной, а state ссылается на неё.
- Влияние: несогласованность provenance (`activation_batch_id` не равен фактически потреблённой партии). Не является подменой на PRNG/фикцией: ANU-партия прошла полную валидацию клиента и зачислена, self-check рисует реальное квантовое значение (LfDR). Ложного «quantum» статуса нет. Severity: low.
- Минимальная коррекция (рекомендация, вне текущего гейта): в `_confirm_activation` ограничить выборку `provider_ids=ANU_PROVIDER_IDS` (или резервировать строго по `batch_id` полученной партии) плюс смешанный тест «старая LfDR-партия + активация ANU». Пока - follow-up/backlog; деплой не блокирует.

### F-02 - pre-existing падения webapp/JS (BACKLOG_ONLY)

- 34 webapp + 4 JS падения воспроизведены на базе с **идентичным набором**; причины - устаревшие литералы тестов против deployed-дерева (`var MODULES`, `m.routeSlug`, `setModuleScopeState`, `data.tabs.length=28` и т.п.), не QRNG. Требуется отдельное test-maintenance; унаследованное ожидание «1455/33» нужно исправить в старом evidence/плане (не в кандидате).

### F-03 - дублирование префиксов в шапке модуля (BACKLOG_ONLY, pre-existing)

- На странице видны «Готовность: Готовность не проверяется» и «Измерение: Измерение не подтверждено». Оба литерала есть в `web/app.js` базы `5046090c7` (grep), кандидат их не менял. Косметика вне контракта QRNG.

### F-04 - LfDR «Проверить подключение» disabled (IN_SCOPE, принятая ограниченность, **не блокер**)

- `web/index.html:7423-7431`, `web/app.js:30905-30908`: кнопка выключена с подписью «Проверка LfDR появится вместе с отдельным backend-маршрутом (сейчас доступно состояние из /api/status)». Owner §5.7 просил кнопку проверки; P4 implementation §2.2 осознанно отложил (новые endpoint'ы были вне рамок P4), prior P4 review это принял. Состояние/резерв/карантин показываются честно; сам адаптер живой (см. §4). Рекомендация: backlog-запись «read-only LfDR probe route + включить кнопку» (кандидат в P5), не блокирует выкат.

## 11. Ответы на открытые вопросы сборщика

1. **P4-перестановка `prov_policy` последней - допустима.** Источник: `plans/owner_inputs/2026-11-17-qrng-recovery.md:756-771` - владелец прямо требует «Основные модели и подключения» первыми, «Время ответа и защита» - расширенной последней, 180/360 сохранить, транспорт не менять. Тест обновлён на санкционированный порядок; e2e `llm_policy_last=true`, `llm_timeouts=true`; `prov_policy` - последняя тематическая группа (перед `technical`), поля/значения не менялись. Это не ослабление, а приведение к owner-требованию.
2. **Predeploy живой LfDR GET не обязателен как отдельный гейт, но фактически выполнен.** Клиентский блок байт-идентичен P2, где live-probe уже был; я дополнительно сделал GET на точном дереве: 200, 2 uint8, ~1.5 c, без ключа. Postdeploy-проверка остаётся в runbook, поскольку доступность внешнего сервиса транзиентна.
3. **34 webapp-падения приемлемы.** Идентичный набор на базе (мой прогон), кандидатских падений нет; это test-debt, не регрессия. Рекомендуется backlog test-maintenance и исправление устаревшей цифры «1455/33» в старом evidence.
4. **Отдельная backlog-запись по `flags.dig_pre_gate_enabled` не нужна.** Флаг существует и на базе, и в кандидате (`config/settings.py:3294` комментарий; каталог), P4 его не вводил (в `settings.py` от P4 только APP_VERSION/PRNG-дефолт/cooldown). Падение cfg03 воспроизведено на `5046090c7`; запись уже есть - `plans/backlog.md:558-562`.

## 12. Honest gaps (что не доказано)

- Нет production: effective-state, фактический selector/резерв/`config_matches`, вид страницы на реальных данных и сохранённые настройки владельца проверяются только postdeploy (runbook), не заявляются.
- Живой ANU/IBM: не вызывались (квота/ключи не расходовались); IBM остаётся `external_wait`, paid jobs = 0 по отсутствию кода, не по наблюдению в проде.
- LfDR: один успешный GET; транзиентная недоступность/ratelimit не моделировались вживую (только инъекцией в тестах).
- Откат вживую не упражнялся; вывод основан на аддитивности v48, раннере `version > current` и cross-version probe.
- PostgreSQL DDL 0 - по идентичности исходника и SQLite-only шагу; живая PG-миграция не запускалась.
- Webapp/Playwright/Browser Use - реальные ассеты против детерминированных стабов `/api`, не production-бэкенд.
- Полный pytest (около 950 файлов) не гонялся; прогнаны заявленные партии плюс целевые проверки.
- `git diff --check` полного поезда не равен 0 только из-за унаследованных evidence `.txt/.md` (код/тесты/инструменты - 0).
- Визуальный осмотр покрывал desktop/laptop/mobile и ключевые состояния (quantum/PRNG-подпись/disabled LfDR), не все комбинации (loading/empty/error) на всех вьюпортах.

## 13. Гигиена

- Временные артефакты (probe-скрипты, temp SQLite, скриншоты, M4A shots) - в `%TEMP%\opencode`, удалены после проверки; production-файлов не создавал.
- Оба моих worktree (review/base-repro) чистые; после ревью закрыты штатным `git worktree remove` (без force), ветки/коммиты не трогались.