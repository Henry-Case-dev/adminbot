# LP-12-B — SOCIAL-SELECTION: tool + capability + settings + L1 priority

**Статус: реализация кандидата (не ревью, не деплой).** Ветка
`feat/lp-12-b-social-selection`, база `307ec25354357c8e000f79caa5f242596db0cf8f`
(production 2.58.283, LP-11-A/B/C). Продуктовый коммит
`e77f9b23bc812845131af98b3fbc1af35162b557`; этот файл — отдельный
evidence-коммит, без push/deploy.

## Что сделано

| Зона | Файл | Изменение |
|---|---|---|
| Tool canon | `services/tool_schemas.py` | `search_social_sources` — 19-я и последняя запись, первые 18 имён байт-в-байт; типизированные `platform/operation/query/url/board/thread/num/source`, `additionalProperties:false`, нет shell/CLI/chat_id |
| Tool path | `services/tool_router.py` | один registry-entry + handler: `unsupported/no_native_search`, `disabled` при выключенном гейте (defence in depth), валидация до сети, `read/browse` через LP-12-A адаптер, существующее окно `search` + `evidence_limits` |
| Capability | `services/capability_registry.py` | `social_sources` + 8 per-platform substates: dvach `ready/disabled/temporarily_unavailable`, остальные 7 — `unsupported/no_backend`; cooldown через `record_outcome`; без ключей и сети |
| Capability vocabulary | `services/direct_capabilities.py` | `CAPABILITY_TOOLS["social_sources"]` + человеческая метка; `_SEARCH_MARKERS`/intent-таблицы не менялись |
| L1 prompt | `services/chat_prompts.py`, `services/prompt_migrations.py`, `services/prompt_registry.py` | ревизия SC12: только правило 4 ПРАВИЛ с пятью §12.1-приоритетами; `PREV_DIRECT_L1_PLANNER_SC0` — прежние байты 2.58.283; ступень миграции и rollback первыми; метка/печать/fingerprint обновлены |
| Settings | `services/param_catalog.py`, `services/config_cache.py` | `flags_social_sources` в существующей вкладке `mod_search`; ровно 2 bool-оси `flags.social_sources_enabled`/`flags.social_source_dvach_enabled`; заводской default ON (PET_PROJECT); нового мастера нет |
| Generated registry | `plans/docs/param-registry-round1025.*`, `screen-map-*` | REGISTRY **676** / GROUPS **123** / `_TAB_BY_GROUP` **121** / TAB_RULES **23**; `--check` EXIT 0 |

Гейт effective = существующий `flags.search_enabled` AND секция
`flags.social_sources_enabled` AND platform-ось
`flags.social_source_dvach_enabled`; per-chat override/ACL наследуются
штатным `feature_gates`/`chat_params`.

## Acceptance A1–A9

- **A1 canon contract — покрыто.** Новый `tests/test_lp12b_social_selection.py`
  проверяет: 19 имён, append-only, типизированную схему, отсутствие
  shell-поверхности; в SC12 каждая из пяти §12.1-опор ровно 1 раз, все прежние
  `PA5W2`-якоря сохранены, одна `ПРАВИЛА`, правила 1…9, JSON на 9;
  `_SEARCH_MARKERS` не расширены.
- **A2 byte-freeze — покрыто.** `PREV_DIRECT_L1_PLANNER_SC0` = R4-байты
  2.58.283; активный канон = SC0 с единственной заменой правил P0GM→SC12;
  секции участия/цели/медиа/EVR/памяти — `count == 1`; tool-phase/Verbalizer
  не менялись (существующие тесты `test_direct_chat_prompts`,
  `TestOwnerRulesExactlyOnce` остаются зелёными в общем прогоне).
- **A3 пять L1-случаев — покрыто на produced capability set.** Fixed plans:
  внешнее утверждение → `execute_web_search` (+ social при объявлении);
  мнение/опыт → только `search_social_sources`; приветствие/локальная
  реакция → ∅; запрет → ∅ и `search_expected=False`; silent → ∅,
  `execution_mode=none`. Сама формулировка модели не проверяется (см. gap 1).
- **A4 truth table — покрыто.** `resolve("social_sources")`: all-on →
  ready + 8 substates; master off → disabled/master_disabled; section off →
  disabled/section_disabled; dvach off → substate disabled/platform_disabled,
  top-level unsupported/no_active_platform; simulated timeout →
  temporarily_unavailable с cooldown и recovery после окна. Ключи/сеть не
  читаются.
- **A5 announcement/gate parity — покрыто.** Gate ON → tool в
  `active_tools_for_chat` и capability в `available_capabilities`; OFF → нет
  обоих; stale dispatch возвращает ровно
  `{"status":"disabled","error":"disabled","reason":"disabled","retryable":false,"stage":"retrieve"}`
  без создания adapter/SafeFetcher (test double считает конструкторы).
- **A6 tool validation — покрыто.** Неизвестные platform/operation/поле,
  отсутствие board/thread, `file://`/не-dvach URL, `num` без thread, browse с
  thread, неверный source → `invalid_arguments` без адаптера; `search` →
  `unsupported/no_native_search` без сети; read thread/post и browse
  board/catalog возвращают typed payload с ids/url/датами через fake adapter.
- **A7 canon consistency — покрыто.** Единственное объявление имени/счётчика;
  все `len(TOOL_CALLING_TOOLS)`/tail/order проверки обновлены; registry
  snapshot перегенерирован, `tools/gen_param_registry_round1025.py --check`
  EXIT 0.
- **A8 no network dependence — покрыто.** Все тесты используют fixture/fake
  adapter; live-проба не запускалась (optional). Сетевые вызовы в тестах = 0.
- **A9 regression scope — покрыто.** A9-набор:
  `test_tool_schemas.py test_direct_l1_l1d_contract.py
  test_asap_speech_r3b_canon.py test_post_asap5_w2_tech_reasoning.py
  test_prompt_migrations.py test_soul1_capability_registry.py
  test_ur_search_first.py test_lp11c_topic_consumers.py` — **169 passed**
  (включая новый LP-12-B файл). Прогон всех изменённых test-файлов:
  **65 failed / 2260 passed**; на базе `307ec2535` тот же набор (без нового
  файла) даёт **113 failed** — новых падений **0**, 48 предсуществующих
  закрыто механическим обновлением устаревших счётчиков. После corrective
  F1 отдельно проверены 47 prompt/registry-файлов: candidate **26 failed**
  против base **37 failed**, новых **0**, закрыто **11**; все 23 ранее новых
  теста проходят `23 passed`; два webapp-файла — `2 passed` для исправленных
  count-пинов.

## Команды и результаты

```
py -3 -m pytest -q tests/test_lp12b_social_selection.py                 # 18 passed
py -3 -m pytest -q <A9 files + LP-12-B>                                # 169 passed
py -3 -m pytest -q --tb=no <все изменённые test-файлы>                 # 66 failed, 2237 passed
  # база 307ec2535, тот же набор: 113 failed; set(новые failures) - set(база) = 0
py -3 tools/gen_param_registry_round1025.py --check                       # CHECK OK, EXIT 0
py -3 -m compileall -q services tests                                     # EXIT 0
git diff --check                                                          # EXIT 0
```

Полный `pytest tests` в фоне не завершился за отведённое время (сборный
прогон содержит pre-existing долгие/сетевые кейсы); решение по срезу
опирается на A9 + сравнение изменённого набора с базой.

## Предсуществующие падения (не регрессия LP-12-B, воспроизведены на базе)

Подтверждены на `307ec2535` в отдельных кейсах:
`test_asap5_integration_w3.py::TestNostalgiaProvenance::*`,
`test_tool_download_quality_round1017.py::TestToolQualityCallback::*`,
`test_mca20_integration_round1045.py::TestRunRecording::test_record_and_read_roundtrip`,
`test_checkup_contract.py::TestB1PromptTelemetry::test_hash_matches_final_system_and_default_source`.
Также вне LP-12-B: `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
(устаревший line-pointer `lore_worker.py:709` в базовом `prompt_registry.py`;
файл `lore_worker.py` не менялся).

## Честные ограничения

1. **Семантическая эффективность §12.1 — поведение модели, а не
   детерминированный контракт.** Fixed-plan тесты доказывают routing/gating и
   наличие инструкции ровно один раз; они не доказывают, что живая модель
   всегда классифицирует фразу одинаково. Это не блокер (BOUNDED ACCEPTANCE).
2. **dvach topical search недоступен** (нативный API отсутствует, live 404
   LP-12-A). Пять случаев для топического поиска используют `web_search` +
   чтение; `social_sources` даёт read/browse.
3. **Семь из восьми платформ без адаптера** — честный
   `unsupported/no_backend`; ключи/auth/сессии не вводились; UI-карточки —
   LP-12-C.
4. `read` по URL с `#post` читает тред целиком (focus-маркер адаптера не
   превращается в отдельный hit); одиночный пост доступен через
   `board+thread+num`.
5. Live-проба 2ch не запускалась (A8 optional); production-деплой и
   effective-state проверяет DevOps после ревью.

## Corrective F1 (review r1, commit 99af7022)

Продуктовый кандидат не менялся: `e77f9b23b` остаётся tip продукта; правки
только в 18 test-файлах. Обновлены все 23 stale-пина вне 71-файлового набора:
активный SHA канона `8e6536a6226d`, `FACTORY_SET_SHA256_12 = 25c48d093c8e`,
метка `l1-planner-social-selection`, композиции/rollback через
`PREV_DIRECT_L1_PLANNER_SC0` и `_DIRECT_L1_PLANNER_RULES_SC12`, registry
`676/123/121`, `flags: 111`, secret rows `48`, meta `676/411/275`.
Тесты не ослаблены: проверки по-прежнему сравнивают точные байты/счётчики;
исторический fixture `round1025` (`668/267`) не переписывался.

Проверки corrective:
```
pytest -q <23 ранее новых test-id>                       # 23 passed
pytest -q <47 prompt/registry файлов>                    # 26 failed, base 37, new 0
pytest -q <71 изменённый test-файл>                      # 65 failed, base 113, new 0, closed 48
pytest -q <A9 + LP-12-B>                                 # 169 passed
python tools/gen_param_registry_round1025.py --check     # CHECK OK, EXIT 0
python -m compileall -q services tests                   # EXIT 0
git diff --check                                         # EXIT 0
```
Целевой grep по `l1-planner-delivery-scope`, `1c03efc3e98b`, active
`64a80fb8c4ff`-пинам, `count(..._RULES_P0GM)`, `674/122/flags:109`,
`secret_rows==46`, `"668" in meta` — **0 совпадений**; оставшиеся `64a80…`
относятся только к легитимному слепку `PREV_DIRECT_L1_PLANNER_SC0`.

