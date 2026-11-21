# LVS-L1-07/08/10: независимое review r1

Роль: Reviewer (subagent). Модель: DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash). Дата: 2026-11-21, 19:50 +12:00 (07:50 UTC). Режим: read-only по продукту, тестам, картам и progress; единственная запись - этот artifact, затем commit только его на master. Deploy, SSH, production, DB, LLM/provider не выполнялись.

Кандидат: `77d863eb89c15f8dda27edd1568bf7e7a273896d` (branch `fix/lvs-l1-discovery`), база `1cc019ad55bd26f465353ba97588cfc28ead859b` (2.58.226). Проверка: candidate worktree `.../llm-vision-scheduler-p0-09bee2fc3ea3-6769a574` @ 77d863e (tracked clean) и base worktree `.../release-p0-hc-2.58-226-c7ff08520e12-3b02cfca` @ 1cc019a (tracked clean). Diff кандидата: только `services/model_capacity.py` (+91/-19) и новый `tests/test_lvs_l1_discovery_partial.py` (243 строки); `config/handlers/web`, APP_VERSION, DDL, флаги и промпты не менялись.

```json
{
  "review": "LVS-L1-07/08/10 discovery partial-card candidate r1",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "77d863eb89c15f8dda27edd1568bf7e7a273896d",
  "base": "1cc019ad55bd26f465353ba97588cfc28ead859b",
  "branch": "fix/lvs-l1-discovery",
  "covered_ids": ["LVS-L1-07", "LVS-L1-08", "LVS-L1-10"],
  "product_delta": ["services/model_capacity.py +91/-19", "tests/test_lvs_l1_discovery_partial.py new 243 lines"],
  "blocking_findings": [],
  "non_blocking": ["LVS-L1-R1-N01", "LVS-L1-R1-N02", "LVS-L1-R1-N03", "LVS-L1-R1-N04"],
  "independent_runs": {
    "new_file_candidate": "7 passed in 3.74s",
    "new_file_base": "2 failed, 5 passed in 3.08s (max_output None == 4096 and None == 2048)",
    "mandatory_candidate_10": "339 passed in 69.22s",
    "mandatory_base_9": "332 passed in 64.28s",
    "capacity_adjacent_candidate": "135 passed in 57.61s",
    "writer_candidate": "21 passed in 10.60s",
    "fallback_file_candidate": "5 failed, 3 passed (same 5 also on base: 5 failed, 3 passed)"
  },
  "counterexamples": "section 3: output-only, caps-only, field-only, empty, 0/None window, unknown, false caps, OpenRouter partial/full, proven 200k, cache, OFF+override, route budgets",
  "row_recommendations": {
    "LVS-L1-07": "VERIFIED candidate-bound: RED/GREEN + independent probe; keep OFF+override nuance as N01",
    "LVS-L1-08": "VERIFIED candidate-bound: acceptance test + base/candidate probe; code change not needed",
    "LVS-L1-10": "VERIFIED candidate-bound: acceptance test + base/candidate probe; code change not needed; update stale PM note"
  },
  "residual": ["no deploy, deployed-byte, live, provider or production effective-state run; this is not a release VERIFIED"],
  "next_action": "Orchestrator may persist this verdict and bind L1-07/08/10 to this candidate and test; release preparation only, no production claim."
}
```

## 1. Точная идентичность и границы

| Проверка | Команда | Результат |
|---|---|---|
| lineage | `git log --oneline 1cc019ad5..77d863eb8` | один commit 77d863eb8, parent 1cc019ad5 |
| diff names | `git diff --name-status 1cc019ad5..77d863eb8` | M services/model_capacity.py; A tests/test_lvs_l1_discovery_partial.py |
| version | `git show 77d863eb8:config/settings.py` | APP_VERSION = "2.58.226", не менялся |
| config/web/handlers | `git diff --name-status 1cc019ad5..77d863eb8 -- config/handlers/web` | пусто |
| whitespace | `git diff --check 1cc019ad5..77d863eb8` | пусто |
| candidate worktree | `git status --short --branch`; `git rev-parse HEAD` | fix/lvs-l1-discovery; 77d863eb89c15f8dda27edd1568bf7e7a273896d; tracked clean |
| base worktree | `git status --short --branch`; `git rev-parse HEAD` | release/p0-hc-2.58.226; 1cc019ad55bd26f465353ba97588cfc28ead859b; tracked clean |

Границы соблюдены: нет второго resolver/detector, нет DDL/миграций, флагов, hot-config, prompts, web/handlers, модели/ключа; live-строки LVS-L1-32, LVS-OUT-01..05, LVS-EXEC-09 не тронуты (им нужен провайдер/live close-out). Новый тест использует только monkeypatch `_http_get_json`; сеть, LLM, БД и SSH в ревью не вызывались.

## 2. Что фактически изменено в коде

1. `_adapter_nanogpt_entry` (`services/model_capacity.py:1157-1202`) больше не требует `context_length`: частичная карточка с `max_output_tokens`/`max_completion_tokens`, либо capability-флагами, либо объявленным `output_token_field` возвращается как `(None, output|None, item)`. Полная карточка с окном по-прежнему приоритетнее, если документированные URL отдают разные item. Карточка без единого machine-readable поля остается miss. Обертка `_adapter_nanogpt_catalog` сохраняет прежний window-only контракт: для partial она возвращает None, поэтому ее внешние потребители не изменились.

2. `_resolve_uncached` для NanoGPT (`:1930-1968`): при отсутствии окна в карточке effective = exact registry (source `registry`, confidence `verified`) либо `_unknown_window()` (source `estimated_unknown`, confidence `estimated`). `max_output`, capability-флаги и output-поле карточки сохраняются; `max_output_source=provider_catalog` ставится только когда output реально есть. 1M не становится verified; `declared_context_window` не фабрикуется (None, кроме exact registry).

3. Аддитивное поле `max_output_source` в `CapacityResult` и `ModelCapability`, а также в `as_window_meta`/`as_event_fields` (`:683,718,1018,1037,1064`). Поле None у старых/неподтвержденных путей; полные ветки NanoGPT и OpenRouter заполняют его, когда output есть.

4. Precedence при default ON не изменена: proven_limit (0) -> developer override (1) -> runtime (2) -> provider catalog (3) -> route metadata (3b, сейчас no-op) -> exact registry (5) -> estimated_unknown (7). Partial-карточка обрабатывается внутри catalog-уровня (3), то есть после proven/override/runtime. OFF kill-switch не меняет порядок catalog -> registry -> legacy override; нюанс OFF+override+partial описан в N01.

## 3. Независимые контрпримеры (свой probe, без сети)

Probe: `C:\Users\main\AppData\Local\Temp\opencode\lvs_probe.py`, запуск с cwd candidate и base worktree; подменялся только `services.model_capacity._http_get_json` детерминированными фикстурами. Результаты: `lvs_probe_candidate.json` и `lvs_probe_base.json` (temp, не коммитились). Ни одного реального HTTP-вызова.

| Кейс | Candidate 77d863e | Base 1cc019a |
|---|---|---|
| NanoGPT: только `max_output_tokens=4096` | 1M estimated, `window_verified=false`, output=4096, `max_output_source=provider_catalog`, caps=None | 1M estimated, output=None, caps=None |
| NanoGPT: только `capabilities.reasoning=true` | 1M estimated, output=None, reasoning=True | 1M estimated, output=None, reasoning=None |
| NanoGPT: только `output_field=max_completion_tokens` | 1M estimated, output=None, `output_token_field=max_completion_tokens`, `output_field_source=provider_catalog` | 1M estimated, output=None, поле `max_tokens`, source default |
| NanoGPT: пустая карточка `{id,name}` | 1M estimated, output=None, caps=None, route usable, model не подменен, timeout 180 | то же |
| NanoGPT: `context_length=0` + `max_output_tokens=2048` | 1M estimated, output=2048, source provider | 1M estimated, output=None |
| NanoGPT: `context_length=null` + `max_output_tokens=4096` | 1M estimated, output=4096 | 1M estimated, output=None |
| NanoGPT: только `context_length=131072` | provider_catalog verified 131072, output=None | то же |
| Неизвестный ID без карточки | 1M estimated, output=None, route usable, timeout 180, deadline 360 | то же |
| Явные false capabilities | reasoning=False, tools=False, output=1024, 1M estimated | caps=None, output=None |
| OpenRouter: 200000 + top_provider 8192 | provider_catalog verified 200000, output=8192, `max_output_source=provider_catalog` | 200000 verified, output=8192 |
| OpenRouter: только top_provider 8192, без context_length | 1M estimated, output=None, caps=None | то же (N02) |
| `record_proven_limit(200000)` + partial-карточка | proven_limit 200000 verified, route estimated=false, output=None | то же; proven-level 0 сильнее карточки (pre-existing) |
| Cache: два вызова, payload изменен между ними | второй результат = первый (4096), ровно 1 catalog call | то же (output=None) |
| OFF live precedence + override 64000 + partial | `estimated_unknown` 1M, output=4096 | `developer_override` 64000, output=None (N01) |
| OFF live precedence + override 64000 + full window | provider_catalog 131072 | provider_catalog 131072 |
| L1 route для partial output-only | context 1M estimated, `max_output_tokens=4096`, `output_source=model_capability+max_output`, timeout 180 | context 1M estimated, `max_output_tokens=4608`, `output_source=model_capability` |
| L1 route для пустой карточки | usable=true, model тот же, `context_source=estimated_unknown`, `window_estimated=true`, `max_output_tokens=4608` | то же |
| L1 context budget unknown | `budget=782608`, `source=model_window_estimate`, `capacity_source=estimated_unknown`, `window_estimated=true` | то же (по committed probe) |

Вывод по рискам L1-07: partial-путь не дает 1M как verified (verified только exact registry 131072 или catalog window), не отключает и не подменяет модель, не фабрикует `context_length`, сохраняет output/capabilities/output-поле, выдает документированный route с timeout 180/deadline 360 (не 15/512), кэш и ключ не ломает. Output 4096 реально ограничивает L1-бюджет (4096 вместо 4608), что является ожидаемым использованием данных провайдера.

## 4. Тесты и дискриминация

| Прогон | Команда (cwd worktree) | Результат |
|---|---|---|
| новый файл, candidate | `pytest tests/test_lvs_l1_discovery_partial.py -q -p no:cacheprovider` | 7 passed in 3.74s |
| новый файл, base (копия как `tests/_review_lvs_l1_partial.py`, затем удалена) | то же на base worktree | 2 failed, 5 passed in 3.08s; падения ровно `None == 4096` и `None == 2048` в двух partial-тестах; base worktree после удаления clean |
| mandatory 10 файлов, candidate | `test_p0_l1_model_switch`, `test_capacity_resolver_asap31`, `test_capacity_nanogpt_asap32`, `test_capacity_stage_d_smart`, `test_asap42_step2c_image_capacity`, `test_summary_capacity_asap41`, `test_llm_client`, `test_asap7_direct_l1`, `test_direct_l1_l1d_contract`, `test_lvs_l1_discovery_partial` | 339 passed in 69.22s |
| mandatory 9 файлов, base | те же без нового файла | 332 passed in 64.28s (+7 = 339, арифметика сходится) |
| смежные capacity | 6 файлов `test_asap42_step2c_image_capacity`, `test_capacity_nanogpt_asap32`, `test_capacity_resolver_asap31`, `test_capacity_stage_d_smart`, `test_direct_context_capacity_asap3`, `test_summary_capacity_asap41` | 135 passed in 57.61s |
| Writer capacity | `pytest tests/test_ur_d_writer.py -q` | 21 passed in 10.60s |
| pre-existing fallback | `pytest tests/test_direct_fallback_recompose_asap32.py -q` на candidate и на base | оба: 5 failed, 3 passed; те же 5 nodeids; причина - тестовый двойник `_fallback_with_retries` не принимает `sent=`; к capacity не относится, регрессии нет |

Дискриминация нового теста: на base падают именно два теста, проверяющие сохранение output из partial-карточки; остальные 5 проходят (они проверяют уже существующее поведение 1M/proven/public-context/empty-card). Новый тест не тавтологичен: вызывается реальный `resolve_model_capability`/`resolve_l1_route`; мокается только сетевой `_http_get_json`; ассерты проверяют source/confidence/window/out/caps/route, а не копию реализации. Для L1-08/10 тесты проходят и на base - это ожидаемо для строк "уже выполнено"; доказательная сила - регрессионный контракт + committed `probe_base.json` + мой независимый base-probe.

## 5. Влияние на существующих потребителей

- Full-card NanoGPT/OpenRouter, unknown, 1M estimated, proven limit, public catalog context и default-ON override не изменились: base/candidate probe и mandatory-наборы совпадают.
- Partial-карточка теперь отдает реальный `max_output` и caps в `CapacityResult`; это осознанно меняет `reserve_for_capacity`/`_stage_output_reserve` для Summary и Writer (например, reserve 4096 вместо 4608/4000). Existing `test_summary_capacity_asap41` (в mandatory и adjacent) и `test_ur_d_writer` зеленые; это использование реальных данных провайдера, не деградация.
- `_adapter_nanogpt_catalog` (window-only wrapper) по-прежнему возвращает None для partial, поэтому его контракт не изменился.
- Cache key (`provider + host + model + override + fingerprint + route`) не менялся; partial estimated кэшируется 300 s как другие оценки; partial registry под live ON пере-резолвится существующим `skip_stale`. Probe: второй вызов с измененным payload вернул первый результат и не сделал второй HTTP call - ожидаемое TTL-поведение.
- `_resolve_route_metadata` - no-op; partial-ветка не создает route-precedence инверсии. Proven/override остаются выше catalog при default ON.
- Безопасность/данные/конкурентность: изменены immutable dataclass-поле и чистая логика резолва; новых API, DDL, секретов, глобального состояния, потоков/локов нет.

## 6. Findings

Blocking: нет. IN_SCOPE: нет. CRITICAL_OUT_OF_SCOPE: нет.

- **LVS-L1-R1-N01 (BACKLOG_ONLY, behavior nuance).** При `SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED=false` + `models.chat_context_window_override=64000` + NanoGPT partial-карточка без окна base возвращает `developer_override` 64000, candidate возвращает `estimated_unknown` 1M (потому что partial теперь считается catalog-hit и стоит на уровне 3, а legacy override - на уровне 6). Это не нарушает документированный порядок OFF-контура (catalog -> registry -> override) и не затрагивает default ON, но OFF-путь не является byte-for-byte legacy для этого нового класса карточек. Repro: probe `killswitch_off_override_partial`; expected (если нужен строгий legacy parity) - 64000/override, actual - 1M estimated. Не блокирует L1-07/08/10; рекомендуется отдельный guard/test, если project считает OFF kill-switch строгим rollback-контрактом.
- **LVS-L1-R1-N02 (BACKLOG_ONLY, provider symmetry).** OpenRouter item без `context_length`, но с `top_provider.max_completion_tokens` по-прежнему отбрасывается `_adapter_openrouter_entry` (окно обязательно), поэтому output/caps теряются и возвращается 1M estimated. Для реального OpenRouter schema это не доказано как встречающийся случай (context_length обычно присутствует), а explicit acceptance-тест L1-07 (документированный результат с provenance, не 512/15, не 1M verified) проходит. Follow-up: распространить partial-обработку на OpenRouter, если появится реальная карточка без окна.
- **LVS-L1-R1-N03 (BACKLOG_ONLY, test quality).** В `test_model_without_machine_card_passes_discovery` ассерт `route.usable is True` слабый: `resolve_l1_route` вычисляет `usable=(not dedicated or bool(key))`, то есть при `dedicated=True` с ключом он true независимо от capability/discovery. Содержательные ассерты (`route.model == model`, `context_source=estimated_unknown`, `window_estimated=true`, caps=None) реальны; для "не отключается" лучше добавить проверку фактического L1 call-path или admin discovery-verdict, а не только `usable`.
- **LVS-L1-R1-N04 (BACKLOG_ONLY, process/evidence).** `plans/features/llm-vision-scheduler-p0/slice-graph.json` L1 `write_scope` перечисляет конкретные test-файлы, но не новый `tests/test_lvs_l1_discovery_partial.py`; PM стоит добавить его в scope/map record. Также `implementation.md` формулирует precedence как "не изменён" без OFF+override nuance N01; при следующем касании evidence уточнить. Это не дефект продукта.

## 7. Достаточность evidence для привязки строк

- **LVS-L1-07.** Достаточно: candidate 77d863e + `tests/test_lvs_l1_discovery_partial.py` (RED на base 1cc019a, GREEN на candidate) + `implementation.md`/`probe.json`/`probe_base.json` + этот независимый probe. Это доказывает локальную/статическую часть acceptance (partial metadata, provenance, no 1M verified, no 512/15). Предлагается bind как VERIFIED в рамках candidate; live/provider не заявляется.
- **LVS-L1-08.** Достаточно: `test_proven_limit_below_estimate_wins_and_estimate_keeps_label` и `test_public_catalog_context_is_not_replaced_by_estimate` + committed `probe_base.json`/`probe.json` + мой base/candidate probe (1M estimated, proven 200k effective, public 200k not replaced). Код не менялся; acceptance выполнена и на base, и на candidate. Предлагается bind как VERIFIED локально. Важно: аллокация L1 context budget по-прежнему считается от 1M как planning estimate (`model_window_estimate`, `window_estimated=true`); это соответствует формулировке "1M - оценка, не физический предел". Если PM имел в виду изменение самой арифметики аллокации, это отдельное требование, не входит в этот acceptance.
- **LVS-L1-10.** Достаточно: `test_model_without_machine_card_passes_discovery` + probe (`card_no_machine_fields`: source/confidence видны, route usable, model не подменен, caps=None) + инспекция `resolve_l1_route` (нет disable/substitution пути). Предлагается bind как VERIFIED локально, с оговоркой N03 (`usable` слабый) и обновлением устаревшей PM-заметки "missing discovery verdict": отдельного артефакта verdict acceptance не требует; видимые source/confidence и tri-state - это и есть существующий discovery/compatibility path. Если PM ожидает отдельный UI/API verdict, это нужно сформулировать как новое требование, а не блокировать текущую строку.
- **Не bind:** LVS-L1-32, LVS-OUT-01..05, LVS-EXEC-09 (live/provider), production effective-state, deployed bytes, реальный ответ каталога вне документированной формы фикстуры.

## 8. Ограничения ревью

- Нет deploy, production, SSH, БД, LLM/провайдера и deployed-byte прогона; production effective-state не проверялся. Это APPROVED_FOR_RELEASE_PREPARATION, не release VERIFIED.
- Реальный ответ NanoGPT/OpenRouter каталога вне документированных форм (другие формы capabilities/output) не проверен; адаптер поддерживает документированные формы, неизвестные честно игнорирует.
- UI/UX слой не применяется: изменений визуального вывода/интеракций нет (backend capacity + tests).
- OFF+override nuance N01 и OpenRouter partial N02 - non-blocking наблюдения, не исправлялись в этом кандидате.
- Тесты запускались через `.venv` основного checkout при cwd candidate/base worktree; окружение не менялось, tracked-файлы worktree после прогонов чистые.


Методика запуска: все pytest-прогоны выполнялись как `python -m pytest <files> -q -p no:cacheprovider` с cwd соответствующего worktree и `PYTHONDONTWRITEBYTECODE=1`; base-прогоны - на неизмененном base worktree 1cc019a.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.**

L1-07 исправлен по существу: partial NanoGPT card без `context_length`, но с output/capabilities/output-полем больше не отбрасывается; реальные поля сохраняются; окно остается exact registry или `estimated_unknown`; 1M не выдается за verified; provenance честный; кэш/ключ и default-ON precedence не сломаны. RED 2/5 на base, GREEN 7/7 на candidate, mandatory 339/339, смежные capacity 135/135, Writer 21/21; 5 падений fallback-файла идентичны на base и candidate (pre-existing, не регрессия).

L1-08 и L1-10 подтверждены как уже выполненные: 1M estimated с явной пометкой, proven 200k эффективнее, публичный 200k не подменяется, модель без карточки проходит discovery с видимыми source/confidence и tri-state caps, без отключения/подмены. Evidence достаточно для bind этих строк по acceptance; production/live не заявляется. Остались только non-blocking N01-N04 (BACKLOG_ONLY).