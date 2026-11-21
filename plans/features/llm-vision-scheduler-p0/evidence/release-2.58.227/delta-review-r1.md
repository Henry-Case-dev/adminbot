# Release 2.58.227: независимый delta-review r1 (LVS L1 discovery, перед деплоем)

Роль: Reviewer (subagent), DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash). Дата: 2026-11-21, 20:24 +12:00 (08:24 UTC). Режим: read-only по продукту, тестам и evidence; единственная запись: этот артефакт. SSH, production, БД, LLM/provider и деплой не вызывались.

Проверка: release worktree `.../llm-vision-scheduler-p0-09bee2fc3ea3-a2bf0286` @ `c8cf54c1a` (tracked clean) и base worktree `.../release-p0-hc-2-58-226-c7ff08520e12-3b02cfca` @ `1cc019ad5` (tracked clean). Новых worktree не создавалось.

```json
{
  "review": "release 2.58.227 delta review r1 (LVS L1 discovery: partial NanoGPT catalog card)",
  "verdict": "APPROVED_FOR_DEPLOY",
  "reviewed_tip": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "base": "1cc019ad55bd26f465353ba97588cfc28ead859b",
  "branch": "release/lvs-l1-discovery-2.58.227",
  "product_commit": "77d863eb89c15f8dda27edd1568bf7e7a273896d",
  "bump_commit": "ef204bb8369f4e1d85db8670fb1ce8407a0dfc31",
  "evidence_commit": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "version": "2.58.227",
  "schema": 48,
  "ddl": 0,
  "covered_ids": ["LVS-L1-07", "LVS-L1-08", "LVS-L1-10"],
  "blocking_findings": [],
  "nonblocking_findings": [
    "LVS-L1-R1-N01",
    "LVS-L1-R1-N02",
    "LVS-L1-R1-N03",
    "LVS-L1-R1-N04",
    "REL227-DR-N01",
    "REL227-DR-N02"
  ],
  "independent_runs": {
    "new_file_tip": "7 passed in 4.09s",
    "new_file_base": "2 failed, 5 passed in 3.21s (copied test; None == 4096, None == 2048)",
    "mandatory_10_tip": "339 passed in 62.93s",
    "adjacent_capacity_6_tip": "135 passed in 60.41s",
    "consumers_3_tip": "168 passed in 8.27s",
    "pin_guard_24_tip": "4 failed, 856 passed in 73.81s",
    "pin_guard_24_base": "4 failed, 856 passed in 73.82s (same 4 node IDs)",
    "fallback_file_tip": "5 failed, 3 passed in 14.12s",
    "fallback_file_base": "5 failed, 3 passed in 19.52s (same 5 node IDs)",
    "js_pins_tip": "4/4 OK (HOTFIX7/8/9/10), exit=0",
    "py_compile": "rc=0 (model_capacity.py, settings.py, new test)"
  },
  "own_counterexamples": [
    "output-only partial: 1M estimated_unknown, max_output=4096, max_output_source=provider_catalog",
    "caps-only partial: 1M estimated_unknown, caps=True, max_output=None",
    "empty catalog: estimated_unknown, max_output=None",
    "context-only: 131072 provider_catalog verified, max_output=None",
    "0/None card: honest miss -> estimated_unknown, no 0 leakage",
    "proven 200k + partial: proven_limit 200k verified wins, max_output=None (pre-existing level-0 semantics)",
    "multi-URL partial then full: full card wins (64000 verified), 2 documented URLs queried",
    "cache/repeat: 1 catalog call, identical result incl. max_output_source",
    "legacy _adapter_nanogpt_catalog wrapper on partial -> None (contract preserved)",
    "OFF live + override 64000 + partial: candidate 1M estimated_unknown, base 64000 developer_override (N01 reproduced)",
    "ON + override 64000 + partial: 64000 developer_override on both tip and base",
    "OpenRouter partial without context_length: still 1M estimated, output dropped (N02 unchanged)",
    "OpenRouter full card: 200000 verified, max_output=8192, max_output_source=provider_catalog",
    "field-only partial: estimated window, output_token_field preserved from provider, output=None",
    "full card without output: max_output_source=None (honest)"
  ],
  "manifest_dry_run": {
    "version": "2.58.227",
    "deployed_sha": "ef204bb8369f4e1d85db8670fb1ce8407a0dfc31",
    "previous_sha": "1cc019ad55bd26f465353ba97588cfc28ead859b",
    "previous_version": "2.58.226",
    "dirty_tracked": false,
    "release_branch": "release/lvs-l1-discovery-2.58.227",
    "deploy_dir_present": false
  },
  "limitations": [
    "No SSH/production/DB/LLM run; effective production configuration is not verified here.",
    "Base is the labelled 2.58.226 production commit; its live deployment status is inherited, not re-verified.",
    "Real NanoGPT/OpenRouter responses outside the documented fixture shapes are not covered.",
    "Pre-existing test failures (4 pin guard, 5 fallback recompose) are identical on base and are not counted as passes.",
    "No UI/visual delta: no web/handlers/template files changed; Playwright/Browser Use are not applicable."
  ]
}
```

## 1. Lineage и состав

| Проверка | Команда | Результат |
|---|---|---|
| ancestry | `git merge-base --is-ancestor 1cc019ad5 c8cf54c1` | exit 0 |
| merges | `git rev-list --merges 1cc019ad5..c8cf54c1` | 0 |
| commits | `git log --oneline 1cc019ad5..c8cf54c1` | `77d863eb8` -> `ef204bb83` -> `c8cf54c1` |
| prod paths | `git diff --name-only 1cc019ad5..c8cf54c1 -- services config handlers web` | `services/model_capacity.py`, `config/settings.py` |
| DDL/prompts | `-- database.py migrations prompts chat_prompts.py` | пусто |
| web/handlers | `-- web handlers` | пусто |
| harness/B3 | все изменённые имена | нет B3/P0 harness |
| tip | `rev-parse release/... origin/release/...` | `c8cf54c1a` = `c8cf54c1a` |
| evidence commit | `git show --name-only c8cf54c1` | 5 файлов только под `plans/.../release-2.58.227/` |
| APP_VERSION | blob tip/base | `2.58.227` / `2.58.226` |

Итог по составу: база есть предок tip, 0 merge-коммитов; к продукту относится только `services/model_capacity.py` (+72/-19 по numstat) и новый тест (243 строки), плюс bump и docs-only evidence. B3 (`web/*`), P0 harness, другие задачи, `plans/progress_scope.json` и `plans/workflow_state.md` в кандидате отсутствуют.

## 2. Bump 2.58.226 -> 2.58.227

- `git show --shortstat ef204bb83` = **31 файл, +34/-34**; весь bump есть только замена `2.58.226` -> `2.58.227`:
  - `config/settings.py` 1/1 (только строка 3599 `APP_VERSION` + release note; hunk `@@ -3599 +3599 @@`);
  - `plans/docs/param-registry-round1025.meta.md` 1/1;
  - 24 Python version-pin файла (polygon 2/2, остальные 1/1);
  - 4 escaped JS pins (`/APP_VERSION = "2\.58\.227"/`);
  - `tools/ui_mod_acl_m4b2_status_e2e.py` 3/3.
- Живых пинов `2.58.226` в `tests/` и `tools/` в tip нет (`git grep '2\.58\.226'` = 0); оставшиеся `2.58.226` это historical/`Prior` текст release note.
- `config/settings.py`: UTF-8 BOM сохранён, 3645 CRLF + один прежний bare LF и на базе, и в tip (332 794 -> 333 846 байт; изменение только одной строки).
- `git diff --check 1cc019ad5..c8cf54c1` rc=0; `py_compile` изменённого продукта, настроек и нового теста rc=0.
- JS-пины реально прогоняются и проходят 4/4 (Node v24.16.0).

## 3. Продукт: что реально изменено и что проверено

Кандидат `77d863eb8`: `services/model_capacity.py` +72/-19 и новый `tests/test_lvs_l1_discovery_partial.py`. Второго резолвера, DDL, флагов, hot-config, prompts, модели/ключа или сетевого пути не добавлено.

1. `_adapter_nanogpt_entry` (`:1157-1202`) больше не требует `context_length`. Частичная карточка (`max_output_tokens`/`max_completion_tokens`, capability-флаг или объявленный output-файл) возвращается как `(None, output|None, item)`; карточка без единого машиночитаемого поля остаётся miss. Полная карточка с окном приоритетнее частичной: цикл по документированным URL продолжается до окна. Обёртка `_adapter_nanogpt_catalog` (`:1143-1154`) сохраняет прежний window-only контракт: на partial она возвращает None.
2. `_resolve_uncached` для NanoGPT (`:1927-1968`): при окне в карточке поведение прежнее (T-4808, live/registry/precedence без изменений), добавлен только `max_output_source`. При partial без окна effective = exact registry (`registry`/`verified`) либо `_unknown_window()` 1M (`estimated_unknown`/`estimated`); `declared_context_window` не фабрикуется; `max_output`, capabilities и output-поле карточки сохраняются; `max_output_source=provider_catalog` ставится только когда output реально есть.
3. Precedence не изменена: proven_limit (0) -> override при live (1) -> runtime (2) -> provider catalog (3) -> route metadata 3b (no-op) -> exact registry (5) -> legacy override при OFF (6) -> 1M estimated (7). Partial обрабатывается внутри уровня 3, то есть не может перебить proven/override/runtime.
4. Аддитивное поле `max_output_source` в `CapacityResult`/`ModelCapability` и в `as_window_meta`/`as_event_fields` (`:683,718,1018,1037,1064`). Поле последнее в dataclass, все конструкции `CapacityResult`/`ModelCapability` - keyword-only (единственный `ModelCapability(` на `:1047`), позиционного слома нет. Поле enum-строка, R17-safe (проверено `json.dumps`), иных потребителей `as_window_meta` в продукте нет.
5. `max_output_source` честен: partial+output = `provider_catalog`; full+output = `provider_catalog` (в т.ч. OpenRouter, `:1917`); full без output и все прочие ветки = None.
6. Полные карточки и известные модели: ветка с окном эквивалентна базе (те же effective/registry/live вычисления), отличие только в аддитивном поле. Default-ON поведение для известных моделей и полных карточек не меняется; `MODEL_CAPACITY_RESOLVER_ENABLED` и `SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED` не тронуты.
7. Потребители: L1 (`l1_plan_output_budget` берёт `capability.max_output` как потолок) и Summary (`summary_l1_clusterizer` reserve) теперь видят реальный output частичной карточки вместо отсутствия; окно остаётся точным реестром или честной оценкой. Для известных полных карточек значения прежние.

Свои контрпримеры (probe без сети, monkeypatch `_http_get_json`, кэш/hot config сброшены):

| # | Вход | Наблюдаемый результат (tip) |
|---|---|---|
| P1 | карточка только `max_output_tokens=4096` | окно 1M `estimated_unknown`, output 4096, `max_output_source=provider_catalog`, caps None, `window_estimated=true` |
| P2 | карточка только caps (`reasoning`) | окно 1M estimated, caps True, output None, source None |
| P3 | пустой каталог / модели нет | `estimated_unknown`, 1M, output None |
| P4 | карточка только `context_length=131072` | `provider_catalog`/verified, output None, `max_output_source=None` |
| P5 | `context_length=0`, `max_output_tokens=0`, пустые caps | честный miss -> `estimated_unknown`; нули не протекают |
| P6 | `context_length=None`, `max_output_tokens=None` | честный miss -> `estimated_unknown` |
| P7 | proven 200k + partial 4096 | proven_limit 200k/verified эффективнее, output None (уровень 0 прежний; см. REL227-DR-N02) |
| P8 | первый URL partial 1024, второй URL full 64000/8192 | full побеждает: 64000 verified, output 8192; вызваны оба документированных URL |
| P9 | два вызова partial 2048 | ровно 1 catalog call, второй результат идентичен первому (включая `max_output_source`) |
| P10 | legacy `_adapter_nanogpt_catalog` на partial | None (прежний контракт) |
| P11 | OFF live precedence + override 64000 + partial | tip: 1M `estimated_unknown`; base: 64000 `developer_override` (N01 воспроизведён) |
| P11b | ON + override 64000 + partial | и tip, и base: 64000 `developer_override` (не сломано) |
| P12 | OpenRouter partial без `context_length` | 1M estimated, output потерян (N02 не исправлен, как и заявлено) |
| P12b | OpenRouter full 200000/8192 | 200000 verified, output 8192, `max_output_source=provider_catalog` |
| P13 | `as_event_fields` partial | JSON-сериализуемо, `max_output_source=provider_catalog` |
| P14 | карточка только `output_field=max_completion_tokens` | окно 1M estimated, поле и `output_field_source=provider_catalog` сохранены, output None |
| P15 | full 200000 без output | verified окно, output None, `max_output_source=None` |

Дискриминация теста: новый файл на базе (файл подложен в base worktree и удалён после прогона) даёт **2 failed, 5 passed**; падают именно `test_partial_card_without_window_keeps_output_and_capabilities` (`None == 4096`) и `test_partial_card_without_window_uses_exact_registry` (`None == 2048`). На tip 7/7. Тест не тавтологичен: он проверяет реальные значения каталога и честность provenance, а не только факт вызова.

## 4. Тесты (мой независимый прогон на tip)

| Батч | Результат |
|---|---|
| `tests/test_lvs_l1_discovery_partial.py` | **7 passed** (4.09 s) |
| Mandatory 10 файлов (capacity + L1 + llm client + новый тест) | **339 passed** (62.93 s) |
| Смежные capacity, 6 файлов | **135 passed** (60.41 s) |
| `test_llm_client.py`, `test_asap7_direct_l1.py`, `test_direct_l1_l1d_contract.py` | **168 passed** (8.27 s) |
| Pin guard, 24 Python version-pin файла, tip | **4 failed, 856 passed** (73.81 s) |
| Pin guard, те же 24 файла, base `1cc019ad5` | **4 failed, 856 passed** (73.82 s), те же 4 node ID |
| `test_direct_fallback_recompose_asap32.py`, tip | **5 failed, 3 passed** (14.12 s) |
| тот же файл, base | **5 failed, 3 passed** (19.52 s), те же 5 node ID |
| JS pins (Node) | **4/4 OK** (`HOTFIX7/8/9/10`), exit=0 |

Pre-existing, не вызванные кандидатом (идентичны на базе):
4 pin-guard: `tests/test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff`, `tests/test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools`, `tests/test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged`, `tests/test_unified_image_request_round1026.py::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline`.
5 fallback: `test_chat_recomposed_under_fallback_budget_tools_kept`, `test_chat_no_adapter_primary_sized_payload_fallback`, `test_chat_adapter_failure_loud_oversized_diagnostic`, `test_generate_adapter_error_loud_and_payload_intact`, `test_generate_adapter_invalid_shape_loud`.
Эти 9 падений не засчитаны как прохождения и не блокируют delta.

## 5. Manifest и runbook

`manifest-dry-run.json`: `version=2.58.227`, `deployed_sha=ef204bb8369f4e1d85db8670fb1ce8407a0dfc31`, `previous_sha=1cc019ad55bd26f465353ba97588cfc28ead859b`, `previous_version=2.58.226`, `release_branch=release/lvs-l1-discovery-2.58.227`, `dirty_tracked=false`, `effect=deploy`. В обоих worktree `.deploy/` отсутствует (`Test-Path` = False, ignored-записей нет), то есть подложенный previous-манифест действительно удалён; evidence про это честное.

Нюанс: dry-run `deployed_sha` указывает на content tip `ef204bb83`, а ветка после docs-only evidence имеет tip `c8cf54c1`. Это не выдаётся за подмену: runbook §1/§2 прямо требует сгенерировать manifest на фактическом checkout после pull, а `deployed_sha` брать как `git rev-parse HEAD`; evidence commit docs-only. DevOps при деплое обязан получить `deployed_sha = c8cf54c1` (или фактический HEAD) и сверить его с HEAD и version.

Runbook содержит все обязательные шаги: backup + disk до копии; `fetch`/`pull --ff-only` + чистый status; manifest **до** restart; restart; local и public `/healthz` 200; version 2.58.227; `verified_deployed` (manifest/HEAD/version/process-start); schema `user_version=48` и `schema_migrations` 48; `NRestarts` без новых; journal без новых ERROR/Traceback; digests settings/profiles/prompts pre==post; `disk audit` + `disk cleanup --apply` keep=2; deployed-byte identity (`git diff --name-only <content-tip>..HEAD -- services config handlers web database.py migrations prompts` пусто); rollback на `1cc019ad5`/2.58.226 без downgrade схемы; запрет live-chat/LLM-проб; 402 обозначен как внешнее ограничение, а не pass.

## 6. Findings

**Blocking: нет.** Кандидат соответствует LVS-L1-07/08/10, default-ON поведение известных/полных карточек не меняет, deployed bytes и bump честные.

**Non-blocking, открытые:**

- **LVS-L1-R1-N01** (BACKLOG_ONLY, behavior nuance, не исправлен): при `SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED=false` + override `models.chat_context_window_override=64000` + partial-карточка база даёт `developer_override` 64000, кандидат даёт `estimated_unknown` 1M (partial теперь catalog-hit уровня 3, legacy override - уровень 6). Мой probe подтвердил: tip 1M/estimated_unknown, base 64000/override. Default ON не затронут; OFF-цепочка "catalog -> registry -> override" документирована, поэтому это nuance, а не блокер. Repro: P11 выше.
- **LVS-L1-R1-N02** (BACKLOG_ONLY, provider symmetry, не исправлен): OpenRouter item без `context_length`, но с `top_provider.max_completion_tokens` по-прежнему отбрасывается; output/caps теряются. Мой P12 подтвердил. Для реальной OpenRouter-схемы не доказано как частый случай.
- **LVS-L1-R1-N03** (BACKLOG_ONLY, test quality): `route.max_output_tokens > 1024` и `route.usable is True` в `test_model_without_machine_card_passes_discovery` слабее, чем "не отключается"; содержательные assert-ы (`context_source`, `window_estimated`, `model`) есть. Не исправлено.
- **LVS-L1-R1-N04** (BACKLOG_ONLY, process/evidence): `slice-graph.json` L1 `write_scope` не содержит новый тест; `implementation.md` не уточняет OFF+override nuance. В кандидате не менялось (docs/planning не входят в diff).
- **REL227-DR-N01** (BACKLOG_ONLY, docs accuracy, новый): `assembly.md:31,43` (и review-r1) указывают `services/model_capacity.py (+91/-19)`, фактически **+72/-19** (`git show --numstat 77d863eb8`: 72 + 243 = 315 insertions). Код и deploy bytes не затронуты; рекомендуется docs-only поправка в assembly, чтобы evidence был машинно-проверяемым.
- **REL227-DR-N02** (BACKLOG_ONLY, pre-existing precedence, новый): при recorded proven limit (уровень 0) и developer override (уровень 1) ветки возвращаются до каталога, поэтому `max_output`/caps частичной карточки не переносятся (P7: proven 200k -> output None). База ведёт себя так же; это следствие существующего precedence, а не регрессия кандидата. Если продукту нужен output при proven, это отдельная задача.

## 7. Ограничения

- SSH, production, БД и реальные LLM/provider-вызовы не выполнялись; effective production config и deployed bytes здесь не проверены.
- Статус базы как production 2.58.226 принят из постановки Orchestrator-а; отдельно не перепроверялся.
- Реальные ответы NanoGPT/OpenRouter вне документированных fixture-форм не покрыты.
- 4 pin-guard и 5 fallback падений pre-existing (идентичны базе), не засчитаны как pass.
- Визуального/UI-дельта нет: `web/*`, handlers и шаблоны не менялись, поэтому Playwright/Browser Use неприменимы. Это backend capacity discovery.

## 8. Ключевые команды

```
git merge-base --is-ancestor 1cc019ad5 c8cf54c1
git rev-list --merges 1cc019ad5..c8cf54c1
git diff --name-status 1cc019ad5..c8cf54c1
git show --shortstat ef204bb83; git show --numstat 77d863eb8
git diff --check 1cc019ad5..c8cf54c1
python -m py_compile services/model_capacity.py config/settings.py tests/test_lvs_l1_discovery_partial.py
python -m pytest <batches above> -q -p no:cacheprovider   # PYTHONDONTWRITEBYTECODE=1
node tests/js/round1025_hotfix{7,8,9,10}_*.js
```

Verdict: **APPROVED_FOR_DEPLOY** для `c8cf54c1a` / 2.58.227. Деплой допустим при выполнении runbook (manifest на фактическом HEAD, byte-identity, проверки после restart); это не VERIFIED и не заменяет postdeploy проверки.

Проведённые в review временные probe-файлы в `%TEMP%` удалены; worktree не изменялись (tracked clean).
