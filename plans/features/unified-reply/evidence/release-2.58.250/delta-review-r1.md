# Delta-ревью релиза 2.58.250 (UR-G/UR-B) — r1

- **Кандидат:** `release/ur-gb-2.58.250` @ `9b1071bff58a242c02c2d72bf7e21bc7205cd812`
  (tree `c03f90e6d`), база — прод 2.58.249 `af8de2ac6e59f4c0b899c0c839f02258a9e02236`.
- **Срез:** `UR-G/UR-B`, source tip `8929f04cb` (product `6d10d35de` + коррекция F1 `8929f04cb`).
- **Строки под ревью:** `UR-RES-01`, `UR-30.2`, `UR-07.3`, `UR-17.7`, `UR-17.8`.
- **Reviewer session:** `ses_deb565153ffeCOWaX1ipm6hZPs`. Дата: 26.11.2026.
- **Режим:** независимое delta-ревью read-only на релизном дереве; deploy/merge/push/restart не выполнялись.
- **Артефакт:** этот файл (единственный на ревью).

```json
{
  "verdict": "NEEDS_FIXES",
  "deployed_sha": "9b1071bff58a242c02c2d72bf7e21bc7205cd812",
  "base_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
  "release": "2.58.250",
  "base_version": "2.58.249",
  "branch": "release/ur-gb-2.58.250",
  "commits_above_base": 6,
  "merges": 0,
  "linear": true,
  "slice": {
    "source_tip": "8929f04cbc91b02ba1b2b9557b24f92a5af5d304",
    "tree_equal_to_slice": true,
    "trees": {"head_before_wave": "44771697ce5181fc3c6f132dd62e83e2c0c00b5f",
              "slice": "44771697ce5181fc3c6f132dd62e83e2c0c00b5f"},
    "files_checked": 7,
    "files_byte_identical": 7,
    "lost_hunks": 0
  },
  "delta_vs_base": {"files": 40, "insertions": 2006, "deletions": 39},
  "delta_excluding_assembly_doc": {"files": 39, "insertions": 1771, "deletions": 39},
  "product_delta": {
    "judgement": "NEEDS_FIXES",
    "files": ["services/direct_chat_service.py", "services/turn_trace.py"],
    "scope_confined_to_initiative_path": true,
    "direct_delivery_semantics_unchanged": true,
    "false_success_paths": 1,
    "note": "react-ветка пишет delivery success без фактической реакции (F-1); контекст на выходах error/reacted не проходит словарь mca-13 и не эмитится (F-2)"
  },
  "bump": {
    "files": 32, "lines": 35,
    "pure_249_to_250_files": 31,
    "settings_version_plus_release_note": 1,
    "bom_consistent": "32/32",
    "historical_249_comments_untouched": 2,
    "hand_edited_pins": 0,
    "hardcoded_v_in_web": 0,
    "ddl_changes": 0, "migrations": 0, "new_flags": 0,
    "settings_fields": 477
  },
  "derived_artifacts": {
    "param_catalog_blob": "2ffce87a15d9c817c563dd9567c1b04a278d93e5",
    "param_catalog_identical_to_base": true,
    "registry_check": "CHECK OK",
    "counts": {"registry": 659, "groups": 121, "tab_rules": 23},
    "reemission_needed": false
  },
  "manifest": {
    "dry_run_on_tip": "ok",
    "version": "2.58.250",
    "deployed_sha": "9b1071bff58a242c02c2d72bf7e21bc7205cd812",
    "dirty_tracked": false,
    "previous_sha": null,
    "previous_note": "локально .deploy/release.json отсутствует; на production previous = af8de2ac6 / 2.58.249",
    "rollback_dry_run": "ok (effect=rollback, code-only af8de2ac6)"
  },
  "tests": {
    "slice": {"files": ["tests/test_ur_acceptance_trace.py", "tests/test_ur_search_first.py"], "passed": 14, "failed": 0},
    "neighbours_r2": {"passed": 135, "failed": 0},
    "direct_set": {"passed": 602, "failed": 7, "identical_on_base": true},
    "initiative_set": {"passed": 234, "failed": 15, "identical_on_base": true},
    "version_pins_24_files": {"passed": 855, "failed": 5, "identical_on_base": true},
    "evol_subset": {"passed": 368, "failed": 0},
    "node_check": "4/4 rc0 (4 изменённых tests/js)",
    "py_compile": "31/31 rc0",
    "diff_check": "rc0",
    "js_pin_tests": "4/4 OK"
  },
  "base_red": {"expected": 5, "observed": 5,
               "failed": ["TestUrRes01SameStagesOnBothTraces::test_direct_and_initiative_expose_same_stage_sequence",
                          "TestUrRes01SameStagesOnBothTraces::test_initiative_silent_still_visible_without_tools",
                          "TestUrRes01DeliveryStage::test_sent_initiative_turn_has_delivery_true",
                          "TestUrRes01DeliveryStage::test_failed_send_is_not_success_without_delivery",
                          "TestUrRes01DeliveryStage::test_react_branch_has_own_terminal_stage"],
               "passed_on_base": 9, "matches_evidence_claim": true},
  "probes": {
    "a_send_failure_no_success": {"result": "PASS", "observed": "status=error; direct_turn_delivery requested=skipped built=skipped payload.outcome=error; success-события нет"},
    "a_side": {"result": "DEFECT", "observed": "direct_turn_context requested=error built=None -> событие не персистится"},
    "b_l1_silent_no_fabrication": {"result": "PASS", "observed": "context=silent, writer=skipped, delivery=skipped, tools=[], coverage={}"},
    "c_no_web_change": {"result": "PASS", "observed": "0 файлов web/** в diff base..HEAD; Playwright/BrowserUse не применимы"},
    "d_react_false_success": {"result": "DEFECT", "observed": "react_moai='forbidden' -> status=reacted, direct_turn_delivery:success channel=react, stop_outcome=''"}
  },
  "blocking_findings": ["URGB-DR1-F1", "URGB-DR1-F2"],
  "nonblocking_findings": ["URGB-DR1-N1", "URGB-DR1-N2", "URGB-DR1-N3"],
  "required_postdeploy": [
    "health/version/identity/schema/DDL/NRestarts",
    "prompt canon unchanged",
    "served bundle pins = 2.58.250",
    "catalog 659/121/23 + Settings 477",
    "embedding untouched",
    "no secrets in logs/manifest",
    "disk audit + cleanup --apply (keep=2)",
    "initiative trace visible in inspector projection",
    "rollback readiness af8de2ac6"
  ],
  "reviewer_session": "ses_deb565153ffeCOWaX1ipm6hZPs"
}
```

## 1. Линейность и идентичность среза

- `git log --merges af8de2ac6..9b1071bff` — пусто, **0 merge**; 6 коммитов, база — предок
  (`merge-base --is-ancestor` rc 0). Порядок: `b9caf9340` → `f04acd6bc` → `b63b6adf2` →
  `4638fdc4f` → `86dc25755` (version wave) → `9b1071bff` (assembly).
- Дерево до version wave совпадает со срезом:
  `git rev-parse 4638fdc4f^{tree}` = `8929f04cb^{tree}` = `44771697ce51…`.
- Побайтовая сверка 7/7 файлов среза (`git rev-parse <rev>:<path>`):

| файл | blob HEAD | blob 8929f04cb |
|---|---|---|
| `services/direct_chat_service.py` | `70fe332` | `70fe332` |
| `services/turn_trace.py` | `21738e3` | `21738e3` |
| `tests/test_ur_acceptance_trace.py` | `82648e0` | `82648e0` |
| `tests/test_ur_search_first.py` | `7355d54` | `7355d54` |
| `plans/.../ur-gb-rows-2026-11-26.md` | `65bbffc` | `65bbffc` |
| `plans/.../ur-gb-rows-review-r1.md` | `f9e6cdd` | `f9e6cdd` |
| `plans/.../ur-gb-retention-2026-11-26.json` | `29e4ffe` | `29e4ffe` |

Потерянных ханков нет. Диапазон base..HEAD = **40 файлов, +2006/−39**; заявленные
39/+1771/−39 — это состояние до появления `assembly.md` (+235 строк). Единственный
коммит после кодового кандидата — evidence-документ.

## 2. Продуктовый диф (существо ревью)

`services/turn_trace.py` (+18): константа `FLOW_INITIATIVE = "initiative"` и
**read-only** `terminal_state()` (`stop_outcome`/`stop_reason`/`_delivery_emitted`),
fail-open при отсутствии трассы.

`services/direct_chat_service.py` (+171/−5), все точки — только инициативные пути:

- `plan_initiative_decision` (19481–19759): `_initiative_trace_begin` (idempotent
  `begin`), `note_l1` теми же полями, что Direct (план, не речь), контекст для
  L1-завершённых silent/unavailable;
- `generate_initiative_reply` (19759–20857): `_init_raw=None` + `note_tools` с
  реальными `tool_results/rounds/degraded/reason` и coverage доставленного пакета;
  `_init_raw` действительно присваивается в tool-фазе (20163) — пустых «фейковых»
  стадий нет;
- `handle_initiative` (20895+): `_initiative_finish` на **каждом** выходе
  (disabled/disabled-трасса, silent, delivery_not_text, candidate_ready, intent_closed,
  already_answered, direct_pending, l1_unavailable, react, l1_silent, writer_failed ×2,
  recheck_demoted, recheck_cancelled, publish_guard conflict, binding_unavailable,
  target_gone, sent, error) + `finally`-страховка с `terminal_state()`:
  при выходе без доставки и без stop пишется `note_stop("error","unaccounted_exit")`,
  затем `close()`;
- `_initiative_finish`/`_initiative_trace_begin` — два новых helper, оба в
  try/except, ход не рвут.

**Вне инициативы ничего не менялось:** ханки лежат только в
`plan_initiative_decision`/`generate_initiative_reply`/`handle_initiative` и двух
helper'ах; `handle()` и Direct-доставка не затронуты. Подтверждение — полный
direct-набор: 602 passed / 7 failed, список падений **идентичен базе**; initiative-набор
234/15, тоже идентичен базе.

**Семантика Direct-доставки не изменилась** (нет изменений в коде доставки Direct,
нет новых событий в его трассе).

Дефекты в самом продуктовом дифе — F-1 и F-2 ниже.

## 3. Bump 2.58.250

- `86dc25755`: **32 файла / 35 строк**. Побайтовая проверка подстановки
  (`blob_old.replace(b"2.58.249", b"2.58.250") == blob_new`): 31 файл — чистая
  замена; единственное содержательное изменение — строка `APP_VERSION` в
  `config/settings.py` вместе с release-note (стандартный шаблон проекта).
- BOM: состояние BOM совпадает на базе и кандидате во всех **32/32** файлах.
- Исторические комментарии `release 2.58.249` в `tests/test_round1025_f8_registry.py`
  (2 строки) не тронуты — корректно.
- JS-пины: 4 регэкспа `2\.58\.249` → `2\.58\.250`, `node --check` 4/4 rc0.
- В `web/**` нет ни одного литерала `?v=2.58.2xx` — версия подставляется из
  `__APP_VERSION__` (`web/app.py`); ручных правок кэш-бастинга нет.
- DDL 0 / миграций 0 / новых флагов 0: `git diff --name-only base..HEAD --
  */migrations/* *.sql services/schema*` — 0; `Settings` = **477** поля (как на базе).
- Секретоподобных добавлений в дифе нет (sk-/ghp_/AKIA/xoxb-/PRIVATE KEY — 0).

## 4. Производные артефакты

- `services/param_catalog.py` blob `2ffce87a…` **идентичен базе** (0 diff).
- `tests/test_round1025_f8_registry`-производные: `param-registry-round1025.tsv`,
  `screen-map-round1025.md` — 0 diff; `.meta.md` — только строка `APP_VERSION`.
- `py tools/gen_param_registry_round1025.py --check` → **CHECK OK**; счётчики
  REGISTRY **659** / GROUPS **121** / TAB_RULES **23**, `Settings` **477**.
- Переэмиссия/пересчёт frozen-пинов не требуются; устаревших производных нет.

## 5. Manifest и откат

- `py tools/release_manifest.py --repo-root . --effect deploy --dry-run` на точном
  tip: `version=2.58.250`, `deployed_sha=9b1071bff…`, `dirty_tracked=false`,
  `release_branch=release/ur-gb-2.58.250`, `schema=1`.
- `previous_sha/previous_version` локально `null`: в worktree нет
  `.deploy/release.json` (файл живёт на production). Заявленные
  `af8de2ac6`/`2.58.249` получены сборкой через локальный seed — это честно
  описано в `assembly.md`, но локально не воспроизводится; на сервере поле
  заполнится фактическим предыдущим манифестом.
- `--effect rollback --dry-run`: ok, `effect=rollback`, тот же SHA; откат
  **только код** на `af8de2ac6` (2.58.249), DDL/данные не трогаются.

## 6. Тесты (tip `9b1071bff`, Python 3.12, `-p no:cacheprovider`)

| набор | passed | failed | вывод |
|---|---|---|---|
| `test_ur_acceptance_trace.py` + `test_ur_search_first.py` (срез/review-r2) | 14 | 0 | GREEN |
| соседи r2 (8 файлов: `asap8_f6_initiative`, `ur_d_writer`, `ur_e_speech`, `ur_turn_engine`, `ur26_init_fc_payloads`, `ur_b_live_wiring`, `mod_acl_ux_01_m21_gates`, `nostalgia_proactive_recall`) | 135 | 0 | GREEN |
| direct-набор (22 файла) | 602 | 7 | identical base |
| initiative-набор (9 файлов) | 234 | 15 | identical base |
| 24 pin-файла волны | 855 | 5 | identical base |
| evol-подмножество (initiative/evidence/fc/social frame, 10 файлов) | 368 | 0 | GREEN |
| `node --check` (4 изменённых `tests/js/*`) | 4/4 | 0 | rc0 |
| `py_compile` 31 изменённого `.py` | 31/31 | 0 | rc0 |
| `git diff --check` base..HEAD | — | — | rc0 |

Три набора с падениями воспроизведены на базе `af8de2ac6` тем же интерпретатором
и дают **построчно тот же** список FAILED (15/234, 7/602, 5/855). Новых падений
нет, пины не подгонялись. Пять pre-existing падений пинов:
`test_tool_coordinator_round1026::{test_forbidden_paths_out_of_diff,test_canon_twelve_tools}`,
`test_unified_image_request_round1026::{test_canon_unchanged,test_forbidden_paths_out_of_diff_vs_baseline}`,
`test_webapp_f9_round1025::test_secrets_count_28` (**BACKLOG_ONLY**, не контракт релиза).

## 7. Base-red нового среза

Прогон новых тестов на базе `af8de2ac6` (байт-точные копии из `9b1071bff`,
временные, удалены; рабочее дерево базы после прогона чистое):
**5 failed / 9 passed** — ровно `TestUrRes01SameStagesOnBothTraces` (2) и
`TestUrRes01DeliveryStage` (3). Совпадает с заявлением r2 «2 + 3 RED на базе».
`UR-302`-композит и весь `test_ur_search_first` на базе GREEN (механизм был,
доказательства не было) — заявление подтверждено.

## 8. Независимые контрпримеры (реальная эмиссия mca-13, контракт ON, store ON)

Прогон: реальный `handle_initiative` через существующий harness, перехват **реального**
`emit_mca_event` (`requested` vs `built`), inspect `terminal_state`/`trace.delivery`
и durable-буфер `mca_events._pending`.

**(а) Сбой отправки.** `status=error`; `direct_turn_delivery` requested=`skipped`,
**built=`skipped`**, payload `delivery.outcome="error"`, `stop_outcome="error"`;
события с `outcome=success` нет. Успех без доставки **невозможен** — требование
выполнено. Побочно: `direct_turn_context` requested=`error`, **built=`None`** (F-2).

**(б) L1-only/silent.** `status=silent`, `stop=l1_silent`; персистятся
`direct_turn_context:silent`, `direct_turn_writer:skipped`, `direct_turn_delivery:skipped`;
`tools=[]`, `coverage={}`. Writer/evidence не фабрикуются — требование выполнено.

**(в) `web/**`.** 0 изменённых файлов, UI/визуальный контракт не затронут:
Playwright и Browser Use для этого среза не применимы (не «пропущены»).

**(г) Сбой реакции (дополнительный, выявил блокер).** `react_moai` возвращает
реальный код отказа `forbidden` (тот же механизм — `rate_limited`/`unknown`/
`unavailable`): результат `status=reacted`, `stop_outcome=""`, в durable-буфере
`direct_turn_delivery:success`, `trace.delivery={"outcome":"success",
"channel":"react","reason":"l1_react"}`. Трасса заявляет доставленную реакцию,
которой не было. Контроль `react_moai="ok"` даёт тот же success (ожидаемо).

## 9. Findings

### F-1 (BLOCKING, IN_SCOPE) — `URGB-DR1-F1`
**Ветка реакции пишет delivery success даже при фактическом отказе реакции.**
- Контракт: `UR-RES-01` — «реакция — тоже терминальная доставка: исход `reacted`
  … доставка/терминальный исход на КАЖДОМ выходе»; docstring `_initiative_finish`:
  «„success без доставки“ невозможен».
- Причина: `_execute_initiative_react` возвращает `status="reacted"` при валидной
  цели/эмодзи **независимо** от `reaction_outcome` (`REACTION_OK`/`forbidden`/
  `rate_limited`/`unknown`); новый код сравнивает только `status` и передаёт
  `delivery={"outcome":"success"}`.
- Воспроизведение: §8(г) (probe-скрипт “d250_probe”, `_publish_initiative_turn`,
  `dcs.react_moai → "forbidden"`).
- Ожидаемо: при `reaction_outcome != "ok"` — не delivery success, а честный stop
  (`silent`/`failed`) с причиной = код исхода; success только по `REACTION_OK`.
- Фактически: `direct_turn_delivery:success`, `channel=react`, `stop_outcome=""`.
- Приоритет: высокий (это ровно тот класс дефекта, который закрывала коррекция F1).
- Не блокируется ревью r2: тест `test_react_branch_has_own_terminal_stage` подменяет
  `react_moai` на `"ok"` и путь отказа не покрывает.

### F-2 (BLOCKING, IN_SCOPE) — `URGB-DR1-F2`
**Терминальный `direct_turn_context` не эмитится на выходах `error` и `reacted`:
исходы вне словаря mca-13; тесты проверяют запрос, а не принятое событие.**
- Контракт: `UR-RES-01` — «контекст эмитится в конце и совпадает с реальным исходом».
- Причина: `mca_events.ALL_OUTCOMES` = {start, success, silent, skipped, failed,
  cancelled, pending_external, interrupted}; `build_event` при ином outcome
  возвращает `None`; `emit_context` выставляет `_context_emitted=True` **до** эмиссии.
  Итог: на `error`/`reacted` флаг закрыт, событие не создано, повтор невозможен.
- Воспроизведение: §8(а), §8(г): `direct_turn_context requested=error/reacted,
  built=None`; в `mca_events._pending` контекста нет.
- Почему тесты GREEN: `_chain_view` строит проекцию из перехваченных **kwargs**
  (`e.get("outcome")`), не из `built`; `built is None` нигде не проверяется —
  утверждения `view["context"]["outcome"] == "error"/"reacted"` не дискриминируют
  реальный контракт.
- Ожидаемо: контекст на каждом выходе с исходом из словаря (например `failed`
  вместо `error`; для успешной реакции — `success` + `delivery.channel=react`),
  а тест проверяет `built is not None` и persisted-событие.
- Приоритет: средний, но это часть того же F1-контракта и та же зона правки;
  после правки F-1 значение `reacted` уйдёт само.

### Nonblocking
- `URGB-DR1-N1` (BACKLOG_ONLY): `assembly.md` §JSON содержит `commits_above_base: 5`
  и `delta 39/+1771/−39` — устаревшие числа относительно финального tip
  (6 коммитов; 40/+2006/−39). SHA/версии корректны; правка — только текст сборки.
- `URGB-DR1-N2`: docstring `_initiative_finish` утверждает «контекст больше не
  эмитится до отправки», но `plan_initiative_decision` всё ещё эмитит контекст
  заранее для silent/unavailable (исход `skipped` — валидный, ложного успеха нет).
  Расхождение комментария/поведения; после F-2 стоит унифицировать.
- `URGB-DR1-N3`: pre-existing (общий источник с F-1) — `initiative_delivery_manifest`
  в `_execute_initiative_react` фиксирует success при отказе реакции. Вне контракта
  текущего среза, но исправляется тем же условием `reaction_outcome == "ok"`.
- Manifest `previous_*` локально `null` (нет `.deploy/release.json`) — ограничение
  локального прогона, не дефект кандидата.

## 10. Deployability и обязательные post-deploy проверки

Кандидат **технически выкладываем** (`9b1071bff`, DDL 0, миграций 0, новых флагов 0,
откат code-only), но **не одобрен к деплою** до устранения F-1/F-2: иначе после
выката срез заявляет доставленную реакцию без доставки и теряет контекст на двух
терминальных путях.

После исправления (новый кандидат с тем же ревью-циклом) обязательны:
1. **health/version/identity/schema/DDL/NRestarts** — `/healthz` = 2.58.250;
   identity деплоя = SHA выложенного checkout; `schema` v48; DDL 0;
   `systemctl show admin_bot -p NRestarts` без роста после рестарта.
2. **Prompt canon** — канонические файлы промптов не менялись: канон грузится,
   сохранённые пользовательские правки целы.
3. **Served bundle pins** — отрендеренный `index.html` отдаёт `?v=2.58.250`
   на статике; литералов `2.58.249` в выдаче нет.
4. **Каталог параметров** — `gen_param_registry_round1025.py --check` OK,
   REGISTRY 659 / GROUPS 121 / TAB_RULES 23, `Settings` 477.
5. **Embedding не тронут** — модель/identity/env не менялись, effective-config
   совпадает с 2.58.249.
6. **Секреты** — в логах старта/манифесте нет секретоподобных значений (R17).
7. **Диск** — `python manage.py disk audit`, затем
   `python manage.py disk cleanup --apply` (deploy-пул keep=2), свободное место
   зафиксировано; временные артефакты деплоя удалены.
8. **Inspector projection** — реальный инициативный ход виден как одна цепочка
   (`flow=initiative`, L1/tools/delivery/контекст с фактическим исходом), включая
   ветку реакции (после F-1) и путь отказа отправки (после F-2).
9. **Готовность отката** — `af8de2ac6` (2.58.249), `release_manifest.py --effect
   rollback`, код-онли.

## 11. Ограничения доказательств

- Runtime-проверки выполнены на локальном кандидате с тестовыми двойниками
  транспорта; production effective-state (версия/схема/identity/диск/реальная
  доставка) не проверялся — это postdeploy DevOps.
- Manifest `previous_sha/previous_version` локально недоступны (нет
  `.deploy/release.json`); на сервере значения фактические.
- Визуальный гейт не применялся осознанно: `web/**` не изменён.
- Временные файлы ревью (probe-скрипты, байт-точные копии тестов на базе,
  pycache-префикс) удалены; рабочее дерево релиза и базы после ревью чистое.
