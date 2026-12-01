# LP-12-B (SOCIAL-SELECTION) — independent review r1

**Вердикт: NEEDS_FIXES** (продуктовое поведение в порядке; блокирует незакрытый хвост тестовых пин-ов после подъёма L1-канона).
Кандидат (продукт): `e77f9b23bc812845131af98b3fbc1af35162b557`.
Кандидат с evidence: `d0df53cdbc0ca29da914df87322023718a144f00` (tree `0b72187ef21964f57273786fa0f011ce538a80db`).
База: `307ec25354357c8e000f79caa5f242596db0cf8f` (2.58.283).
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\lp-12-b-social-selection-bbfdc187fa5b-23fe7efe`, ветка `feat/lp-12-b-social-selection`.
Вход: `plans/features/epic-living-personality/lp-12-b-coordination.md` (commit `244043016`, SHA-256 `6B8A4CC498C1872E2E4FDE3F52A62DB3884D19ED91BAF9F2F1FD27A403FCEB66`) и `plan-sections-11-12.md` §LP-12-B.
Ревью read-only; продуктовые файлы/тесты не менялись. Ниже — только измеренные факты и собственные проверки.

## 1. Итог по существу (что подтверждено)

1. **Состав.** `307ec2535..d0df53cdb` = 85 файлов, +1728/−329 (продуктовый `e77f9b23b`: 84 файла, +1610/−329; evidence-коммит: 1 файл +118). Запрещённых файлов нет: не изменены `services/direct_chat_service.py`, `web/app.js`, `web/index.html`, `web/static/app.css`, `services/search_aggregator.py`, `services/search_service.py`, `services/evidence_policy.py`, factcheck-канон, memory-flow. Новых pip-зависимостей нет. Новых/ужесточённых продуктовых квот нет (добавлены только 2 bool-флага; лимиты не вводились). Второго диспетчера/классификатора нет: один registry-entry в `services/tool_router.py` (`"search_social_sources": self._search_social_sources`, :2287), плюс тонкий резолвер гейтов `services/social_sources/gates.py` (115 строк, без сети/ключей/своего реестра).
2. **Канон 18 → 19.** `TOOL_CALLING_TOOLS` = 19; первые 18 словарей **байт-в-байт** равны базовым (сравнение импортом base-модуля, не по именам); 19-я и последняя — `search_social_sources`. Схема типизирована (`platform` enum `["dvach"]`, `operation` enum `search|read|browse`, `source` enum `index|catalog`, `url/board/thread/num/query`), `required=["platform","operation"]`, `additionalProperties: false`, нет shell/CLI/`chat_id`. Все count/tail/order-проверки в изменённых файлах обновлены согласованно (`tests/test_tool_schemas.py`, `test_memory_lookup_round1026.py`, `test_asap5_image_admin.py`, `test_asap5_integration_w3.py`, `test_checkup_contract.py`, `test_diagnostic_probes.py`, `test_mca19_block_g_round1043.py`, `test_image_context_memory_round1026.py`, `test_agentic_ai_round1020.py` и др.). Ослаблений нет: добавлено 325 `assert`-строк против 234 удалённых, новых `skip`/`xfail` — 0.
3. **L1-промпт: изменено ровно правило 4.** Самостоятельный diff активного промпта против базы — **один hunk, 27 строк diff**, целиком внутри правила 4 (5 смысловых приоритетов §12.1); участие/уточнения/продолжение/цель/медиа/EVR1–EVR6/схема/диагностическая вставка — байт-в-байт. `PREV_DIRECT_L1_PLANNER_SC0` == активные байты базы (SHA-256 `64a80fb8c4ff...`), активный канон SHA-256 = `8e6536a6226d...` (совпадает с печатью реестра). Один блок `ПРАВИЛА`, правила 1…9, JSON на 9; второго раздела приоритетов нет. Миграции: первый forward-шаг `(SC0 → активный)`, первый rollback `(активный → SC0)`, дублей source нет, цепочка ниже не тронута. `FACTORY_REVISION_LABELS["direct.base.l1_planner"] = "l1-planner-social-selection"`, `FACTORY_REVISION_SEALS` = `("l1-planner-social-selection","8e6536a6226d")`, `seal_integrity() == {}`, `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == "25c48d093c8e"`, `factory_text(...) == DIRECT_L1_PLANNER_SYSTEM_PROMPT`. JSON-схема плана не менялась.
4. **Capability/гейт (проверено на реальном резолвере, не только на моках).** Мой собственный прогон `feature_gates`/`chat_params` без подмен: all-on → effective True, инструмент анонсирован, capability `ready`, vocabulary содержит `social_sources`; master off → `disabled/master_disabled`, инструмента и vocabulary нет; **per-chat override секции** → `disabled/section_disabled` для этого чата и `ready` для другого (изоляция); dvach-ось off → substate `disabled/platform_disabled`, top-level `unsupported/no_active_platform`, инструмента нет. 7 платформ — `unsupported/no_backend`, dvach — единственная реальная ось; ключи/сеть не читаются. `record_outcome("social_sources:dvach", ok=False, code="timeout")` → `temporarily_unavailable` внутри окна и `ready` после `OUTCOME_COOLDOWN_SECONDS`; кеш инвалидируется (в `_TOKEN_KEYS` добавлены 3 ключа, `invalidate` по outcome). Handler: `search` → `unsupported/no_native_search` без сети; gate off (stale call) → `{"status":"disabled",...,"stage":"retrieve"}` без создания адаптера/fetcher; неизвестные platform/operation/поле, `num` без `thread`, `file://`, не-dvach URL → `invalid_arguments` без сети; `read` url/board+thread/num и `browse` board/catalog идут через существующий LP-12-A адаптер (`DvachAdapter`, safe_fetch), окно `search` + `evidence_limits`. Partial сохранён: мой fake-adapter `STATUS_PARTIAL` → `status="partial"`, hits на месте, `completeness=partial`, `errors` сохранены; error → `status=error/social_source_error/retryable`. Планировщик не видит выключенную capability (`available_capabilities(announced)`).
5. **Настройки.** Ровно 2 параметра `flags.social_sources_enabled` / `flags.social_source_dvach_enabled` в новой группе `flags_social_sources`, группа в **существующей** вкладке `TAB_MOD_SEARCH` (TAB_RULES остаётся 23, новых вкладок/мастера нет), `per_chat=True`, `secret=False`; заводской default ON через `config_cache._PG_ONLY_BOOL_DEFAULTS`, явный выбор владельца/чата важнее; существующий мастер `flags.search_enabled` сохранён. Реестр: `len(REGISTRY)=676`, `GROUPS=123`, `_TAB_BY_GROUP=121`, `TAB_RULES=23` (база 674/122/120/23; дельта +2/+1 — как в координации), `tools/gen_param_registry_round1025.py --check` → `CHECK OK ... 676 == REGISTRY`, EXIT 0; `compileall -q services tests` EXIT 0; `git diff --check` EXIT 0.
6. **Тесты (мои прогоны).** 18 новых: `18 passed`. A9-набор: `151 passed` (+18 = 169, как заявлено). Набор всех 71 изменённых test-файлов: **66 failed / 2259 passed**; на базе тот же набор: **113 failed / 2194 passed**; `set(candidate) - set(base) = 0`, закрыто **47** — заявление Builder для **этого** набора подтверждено. Предсуществующие падения воспроизведены на базе: nostalgia-provenance, `test_tool_download_quality` callbacks, `test_mca20` run-recording, checkup telemetry, `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines` (устаревший `lore_worker.py:709`, файл не менялся), статические webapp/JS-mirror проверки.

## 2. Блокирующее замечание

### F1. 23 новых падения тестов вне «изменённого набора»: не обновлены пины активного L1-канона и счётчиков реестра

Заявление evidence «новых падений 0, 47 закрыто механическим обновлением счётчиков» верно только для 71 изменённого файла. Вне этого набора кандидат добавляет **23 новых падения** (все — устаревшие ожидаемые значения; продуктовый код корректен). Измерено: 47 файлов промпт/реестр-пинов — candidate `54 failed / 968 passed / 1 skipped` против base `37 failed / 967 passed / 1 skipped` → 21 новое; плюс `test_webapp_f9_round1025.py` и `test_webapp_round109_ui.py` (2 новых). Ожидаемое/фактическое:

| Файл:строка | Ожидается в тесте | Факт |
|---|---|---|
| `tests/test_p0_goal_media_2026_11_25.py:86` | `_sha12(active) == "64a80fb8c4ff"` | `8e6536a6226d` |
| `tests/test_post_asap5_w1_writer_core.py:363` | то же | `8e6536a6226d` |
| `tests/test_speech_p0_corrective_l1_route.py:204` | то же | `8e6536a6226d` |
| `tests/test_evol_evidence_routing.py:2240` | то же | `8e6536a6226d` |
| `tests/test_p0_prompts_core.py:189` | `FACTORY_SET_SHA256_12 == "1c03efc3e98b"` | `25c48d093c8e` |
| `tests/test_expression_isolation_followup.py:236` | то же | `25c48d093c8e` |
| `tests/test_asap2_clar_contract.py:198`, `test_evol_evidence_routing.py:2235`, `test_evol_w17_small_canon_reqs.py:183`, `test_asap_fc_voice_l1_decision_profile.py:680`, `test_post_asap5_w1_writer_core.py:411` | метка `l1-planner-delivery-scope` | `l1-planner-social-selection` |
| `tests/test_p0_goal_media_2026_11_25.py:288`, `test_post_asap5_w1_writer_core.py:298,376`, `test_evol_w17_small_canon_reqs.py:149,328`, `test_asap_fc_voice_l1_decision_profile.py:625,666`, `test_speech_p0_corrective_l1_route.py:61`, `test_direct_l1_corrective_r1.py:147`, `test_speech_p0_core_serious.py:319` | композиция канона/`count(rules)` от P0GM без SC12 | активный канон содержит замену P0GM→SC12; ожидаемая композиция должна идти через `PREV_DIRECT_L1_PLANNER_SC0` |
| `tests/test_webapp_f9_round1025.py:164-165`, `tests/test_webapp_round109_ui.py:239-240`, `tests/test_param_catalog.py:558,731` | `REGISTRY==674`, `GROUPS==122`, `flags: 109` | `676`, `123`, `111` |
| `tests/test_round1025_f8_registry.py:256,335` | `secret_rows==46`, `"668" in meta` | `48`, meta содержит `676` |

Примечание: tests/test_round1025_f8_registry.py:217,239 (`rows==668`, `delta==267`) красные и на базе — это предсуществующий пин, не новое падение.

Impact: релиз-кандидат увеличивает число красных тестов на 23; A7 «canon consistency» фактически неполон; evidence-утверждение о 0 новых падений некорректно вне изменённого набора. Продуктовый дефект отсутствует — правка механическая (только `tests/`), продуктовый кандидат можно не менять. Блокирует именно приёмку как есть, а не функциональность.

## 3. Неблокирующие замечания

1. **Незаявленный добор в `capability_registry.resolve`.** Ветки `source_code`/`deep_diagnostics` (`services/capability_registry.py:1028-1040`) не входят в координацию LP-12-B, но нужны, чтобы A9-файл `test_soul1_capability_registry.py::test_every_l1_capability_is_known_to_registry` стал зелёным (на базе он красный: `['source_code','deep_diagnostics']`). Поведение аддитивное и низкорисковое, но evidence описывает все 47 закрытий как «механическое обновление счётчиков» — неточно.
2. **A3-тест частично тавтологичен.** `tests/test_lp12b_social_selection.py:425-443`: кейсы 1–2 проверяют маппинг `resolve_capabilities(requested, ACTIVE)`, кейс 3 (`[],[]`) — тривиален; планировщик и фиксированные планы для внешних утверждений/мнений не строились. По BOUNDED ACCEPTANCE поведение модели не является детерминированным контрактом, поэтому не блокер, но «пять L1-случаев покрыто» звучит сильнее фактического.
3. **Устаревшие комментарии:** первый forward-шаг миграции (`services/prompt_migrations.py:275-279`) комментирован как «…ведут на ревизию R4», хотя цель — SC12; в `tests/test_asap5_integration_w3.py:1565` комментарий SELF-DIAG D5/D6 привязан к `search_social_sources`.
4. **`_fit_social_payload`** (`services/tool_router.py:1572-1611`): `fixed = total - sum(len(text))` не учитывает JSON-экранирование, поэтому для текста с кавычками/переводами строк фактическая длина может превысить окно на величину escape-оверхеда (JSON остаётся валидным, структура не режется). Наблюдаемый предел — существующее окно `search`, не новая продуктовая квота.
5. **Fail-open только для анонса:** `_social_sources_tool_enabled()` возвращает True при ошибке импорта гейтов; исполнение защищено fail-closed `feature_gates.module_enabled`/handler. Приемлемый defence in depth, но стоит знать.
6. **Регенерация реестра** заодно втянула 6 ранее недокументированных ключей (`keys.service_*`, `models.service_*`) и одно описание `limits.direct_l1_max_output_tokens`; счётчики при этом честные (674→676).
7. `tests/test_cfg03_param_audit.py:535` по-прежнему пиннит TSV==668 при фактических 676 — предсуществующее красное, не новое; удобно поправить в том же проходе.

## 4. Честные пробелы

- Полный `pytest tests` не прогонялся (у Builder не завершился за 45 мин; в ревью — изменённый набор, промпт/реестр-выборка из 47 файлов и точечные файлы). Точное общесуммарное число новых падений не измерено; я перечислил grep-ом все оставшиеся пины `REGISTRY/GROUPS/_TAB_BY_GROUP` и L1-канона и проверил их на candidate/base — найденные 23 и есть хвост.
- Live-проба 2ch не запускалась (не требуется; весь прогон без сети).
- LP-12-B не меняет UI-файлы; новая секция настроек рендерится существующим data-driven каталогом, отдельная Playwright/Browser Use проверка отрендеренной секции в этом ревью не выполнялась (UI-карточки/проба — LP-12-C). Это фактический пробел, а не подтверждённый успех.
- Деплой/effective-state не проверялись (вне задачи ревью).

## 5. Команды и результаты (мои)

```
py -3 -m pytest -q tests/test_lp12b_social_selection.py                      # 18 passed
py -3 -m pytest -q <A9 files>                                                # 151 passed
py -3 -m pytest -q --tb=no -p no:cacheprovider <71 changed test files>       # 66 failed, 2259 passed
  # base 307ec2535, те же файлы: 113 failed, 2194 passed; NEW=0, CLOSED=47
py -3 -m pytest -q --tb=no -p no:cacheprovider <47 prompt/registry files>    # 54 failed, 968 passed, 1 skipped
  # base: 37 failed, 967 passed, 1 skipped → 21 new; +2 new в test_webapp_f9/round109
py -3 tools/gen_param_registry_round1025.py --check                          # CHECK OK, 676 == REGISTRY, EXIT 0
py -3 -m compileall -q services tests                                        # EXIT 0
git diff --check                                                              # EXIT 0
# собственные прогоны: реальный feature_gates/chat_params (master/section/platform,
# per-chat изоляция), cooldown+recovery, partial/error payload, truncation ≤ окна,
# запрет не-dvach URL, disabled без сети; diff активного промпта = 1 hunk (правило 4)
```

Окружение ревью: отдельный base-worktree на `307ec2535` создан и удалён после проверки; продуктовые файлы и тесты не редактировались.

---

## Re-review r2 — F1 corrective (2026-12-01)

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION.** F1 закрыт; продуктовый кандидат не менялся; новых падений относительно базы нет.

- Новый HEAD (corrective + evidence): `f10878d5a341ea20f909089cd5ede5ae2725b3f2` (tree `c1f5eecb397f2b55b5abc9a058b5b4e4f4d375fb`).
- Продуктовый tip: `e77f9b23bc812845131af98b3fbc1af35162b557` (не изменён, является предком HEAD). База: `307ec25354357c8e000f79caa5f242596db0cf8f`.
- Corrective-only diff `d0df53cdb..f10878d5`: **19 файлов, +164/−99** — 18 test-файлов + evidence; ровно как заявлено.
- `git diff --name-only e77f9b23 f10878d5 -- . ':(exclude)tests' ':(exclude)plans'` — **пусто**: все продуктовые пути (включая `services/`, `config/`, `tools/`, `web/`) байт-идентичны; subtree `services` совпадает (`ae35cad5da…`). Правка test/evidence-only.

### Тестовые наборы (мои прогоны, `-p no:cacheprovider`)

| Набор | Candidate | Base | NEW | Закрыто |
|---|---|---|---|---|
| 71 файл продуктового коммита | **65 failed / 2260 passed** | **113 failed / 2194 passed** | **0** | **48** |
| 86 test-файлов `base..f10878d5` (вкл. все corrective-файлы) | 74 failed / 2616 passed | 127 failed / 2545 passed | **0** | 53 |
| 47 prompt/registry-файлов | 30 failed / 992 passed / 1 skipped | 37 failed / 967 passed / 1 skipped | **0** | 7 |

- Все **23** ранее новых test-id проходят по именам: **23 passed** (включая `test_webapp_f9`, `test_webapp_round109`, `param_catalog`, `round1025_f8`, все L1-пины).
- Собрано тестов +18 ровно за счёт нового `tests/test_lp12b_social_selection.py`; тесты не удалялись (число `def test_` в каждом corrective-файле не изменилось). Новых `skip`/`xfail` — **0**; добавлено 58 `assert` против удалённых 46 (все удалённые заменены эквивалентными/усиленными; две легитимные точечные правки: сравнение правил 5–6 при изменившемся правиле 4 и живая дельта 275 вместо исторического литерала 267 при сохранённом `new_rows == delta`).
- Оставшиеся падения — предсуществующие/средовые (speech i-matrix, outgoing-guard, fewshot dumps, composer parity, soul1 line-pointer, webapp UI/JS-mirror, summary_l1_clusterizer, nostalgia/download/mca20, checkup telemetry): все они есть в base-наборе, NEW=0 по ID.

### Grep-контроль stale-пинов (tests/)

`1c03efc3e98b` — 0; `l1-planner-delivery-scope` — 0; `REGISTRY == 674|668` — только `test_webapp_parity_smoke.py:69` (предсуществующее красное, не связано с LP-12-B); `GROUPS == 121|122` — 0; `_TAB_BY_GROUP == 119|120` — 0; `"flags": 109` — 0; `count(..._DIRECT_L1_PLANNER_RULES_P0GM)` — 0. `64a80fb8c4ff` встречается только в комментариях и в легитимном пине `PREV_DIRECT_L1_PLANNER_SC0` (`test_post_asap5_w2_tech_reasoning.py:333`). Исторический fixture round1025 (668/267) не переписывался; его `TestFrozenInvariants`-потребители остаются предсуществующими red, `test_delta_explicit` теперь проверяет живую дельту 275 и `new_rows == delta`.

### Runtime/source-проверка и инструменты

- Активный SHA канона = `8e6536a6226d`, `PREV_SC0` = `64a80fb8c4ff`; `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == 25c48d093c8e`; label `l1-planner-social-selection`, `factory_revision = fac:8e6536a6226d(...)`; счётчики `676/123/121/23`, `flags=111`, `categorized=650` — исправленные литералы равны фактическим runtime-значениям, а не просто «проходят».
- `py -3 tools/gen_param_registry_round1025.py --check` → `CHECK OK … 676 == REGISTRY`, EXIT 0; `compileall -q services tests` EXIT 0; `git diff --check` EXIT 0.

### Замечания (не блокирующие)

- Evidence заявляет для 47-файлового набора «candidate 26 failed / закрыто 11»; у меня **30 failed / закрыто 7** (NEW=0 в обоих случаях). Расхождение — средовые предсуществующие red-тесты (speech/outgoing/fewshot/composer, в base тоже красные), не регрессия; числовой overclaim в evidence стоит поправить при следующей правке документа, продукт/приёмку не блокирует.
- Прочие non-blocking пункты r1 (незаявленные ветки `source_code`/`deep_diagnostics`, тавтологичный кейс A3, устаревшие комментарии, escape-оверхед `_fit_social_payload`, fail-open анонса) остаются как есть; замечание r1 про `test_cfg03:535` (TSV 668) закрыто попутно (теперь 676, тест зелёный).

### Честные пробелы

Полный `pytest tests` по-прежнему не прогонялся (оценка — по 71/86/47 наборам с контролем NEW=0); отрендеренная UI-секция настроек и production effective-state не проверялись (вне scope ревью; деплой — DevOps).
