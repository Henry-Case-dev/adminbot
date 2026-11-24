# UR-C cluster C — финальные 4 строки (PM plan, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 16:20 +12:00 (2026-11-24 04:20Z).
Режим: планирование; продукт/тесты не менялись. Deploy/SSH/LLM/прод не вызывались.

Вход: binding `ur_c_final_bind_2026_11_24`, main UR line `61d54788f`, карта
**262 = 205 V / 57 P**, UR-C **66 = 62 V / 4 P**, PARTIAL **4**
(`UR-21.11`, `UR-21.18`, `UR-RES-03`, `UR-23.6`).

```json
{
  "decision": "ur_c_cluster_c",
  "recorded_at": "2026-11-24",
  "base": "61d54788fe546149cf78e96ee79cb8576ddefb97",
  "rows": 4,
  "rows_product": ["UR-21.18", "UR-RES-03", "UR-21.11"],
  "rows_reviewer_only": ["UR-23.6"],
  "one_writer": true,
  "integrated_candidate": true,
  "visual_gate": true,
  "ddl": false,
  "qrng": false,
  "new_gates": 0,
  "owner_qa": false,
  "threshold_or_prompt_weakening": false
}
```

## 1. Состав и правила

| Строка | Класс | Что закрывает | Кто |
|---|---|---|---|
| `UR-21.18` | bounded product fix | model-aware physical reserve в едином capacity | Builder |
| `UR-RES-03` | read-only trace/API | anti-cycle cap/TTL виден в production trace/API | Builder |
| `UR-21.11` | UI-binding | legacy-карточка читает `directDiagnostics.reason_code` | Builder |
| `UR-23.6` | **Reviewer decision only** | finite n-грамм = «по смыслу»? | Reviewer (не Builder) |

- **Один writer**, base `61d54788f`, ветка от UR-линии. Один интегрированный кандидат
  (три продуктовых изменения вместе) + один visual gate. `UR-23.6` не входит в
  продуктовый диф: это read-only Reviewer-решение; при подтверждении — PM binding,
  при отказе — строка остаётся PARTIAL/backlog. Автоповышения нет.
- Запрещено: DDL/миграции, сброс настроек, новые per-chat настройки, QRNG/IBM,
  правки `requirements-map.json`/`progress_scope.json` в кандидате, ослабление
  тестов/порогов/промптов, новый endpoint при достаточности существующего.
- Rollback `UR-21.18` — только env (`DIRECT_RESERVE_MODEL_AWARE_ENABLED=0`, default ON);
  byte-parity прежней формулы. Значение/override `limits.chat_budget_reserve_ratio`
  не сбрасывается.

## 2. `UR-21.18` — model-aware reserve (замороженный контракт Architect `710f8e223`)

Только стадии `direct.primary`/`direct.fallback`; Summary/intel не меняются.

```text
reserve = max(1024, min(model_max, target + 256))
target  = reserve_target_tokens > 0 ? reserve_target_tokens : model_max
```

- `reserve_target_tokens` Direct передаёт как `longform_max_output_tokens()`
  (`services/response_extent.py:201`; default 4096, clamp 16384).
- Приоритет: caller `max_output_tokens` → stage env (Summary L1/L2) →
  model metadata (switch ON) → ratio fallback → floor.
- `output_reserve_source`: `model_capability` | `ratio_fallback` | `legacy_ratio` | `floor`.
- Ratio влияет **только** при `ratio_fallback`/`legacy_ratio`.
- Effective state приёмки — factory defaults: `AUTO_BUDGET_RESOLVER_ENABLED=ON`,
  `MODEL_CAPACITY_RESOLVER_ENABLED=ON`, `DIRECT_RESERVE_MODEL_AWARE_ENABLED=ON`
  (новый, env-only, без UI); без env override.

**Наблюдаемость (аддитивно, read-only):** `BudgetResult` +
`AUTO_CONTEXT_BUDGET`/`CONTEXT_CAPACITY` несут `output_reserve_source`,
`model_max_output_tokens`, `reserve_target_tokens`; оба diagnostics-места и оба
selection-budget DTO в `direct_chat_service.py` получают те же скаляры.
`/api/config` для `limits.chat_budget_reserve_ratio`: `eff.status="legacy"`,
`active_consumer="services.auto_budget (fallback)"`; UI — Advanced/read-only,
title «fallback-доля», инспектор показывает источник резерва.

**Тесты (дискриминирующие, обязательные):**

1. Stub NanoGPT catalog: `context_length=131072`, `max_output_tokens=8192`,
   `reserve_target_tokens=4096` → reserve **4352**, source `model_capability`;
   ratio `0.02` и `0.5` резерв **не меняют**.
2. `max_output_tokens=2048` → reserve **2048** (не больше физического max).
3. Нет max-output metadata → reserve `13107`, source `ratio_fallback`;
   switch OFF при известном max → `13107`, `ratio_fallback`;
   resolver OFF (legacy) → `13107`, `legacy_ratio`.
4. Summary не затронут: L1/L2 reserves `4000`/`6000` при известном max_output.
5. Инвариант потолка: window {16384, 131072, 1048576} × ceiling {4096, 16384} →
   reserve ≥ ceiling (когда model_max ≥ ceiling).
6. Реальный call site: `direct_chat_service._compose_user_content`
   (`:12804`) / существующий compositional test подтверждает передачу
   `reserve_target_tokens` и source/model_max в обоих DTO/событиях.
7. UI/js: capability-строка без «настройки доли»; fallback-строка с долей;
   отсутствие полей — «источник не зафиксирован»; input readonly.
8. Регрессия: `tests/test_auto_budget_asap31.py:59` остаётся зелёным (`13107`),
   capacity/stage-D, direct context/capacity, UI-21 node+pytest — зелёные;
   `py_compile`/`git diff --check` 0.

**Falsification:** ratio меняет reserve при известном max_output; reserve >
model_max; Summary reserve изменился — кандидат не принимается.

Postdeploy-наблюдение (не row-acceptance): один реальный Direct-ход показывает
`output_reserve_source="model_capability"` и `model_max_output_tokens>0`;
если каталог не отдал max-output — честно `ratio_fallback`. Строка остаётся
preprod-verified (`live_required=false`).

## 3. `UR-RES-03` — anti-cycle cap/TTL в production trace/API

Остаток `URCA-R1-02`: `style_policy.repetition_view`
(`services/style_policy.py:2215`) отдаёт `window/cap/ttl_seconds/ngram_n`, но
вызывается только тестами. Нужно:

- аддитивное read-only поле `repetition` в существующем
  `GET /api/direct/context-diagnostics` (или существующем turn trace) с
  `window/cap/ttl_seconds/ngram_n/source`; без текста/хешей сообщений;
- то же в одном production-событии хода (`AUTO_CONTEXT_BUDGET`/`CONTEXT_CAPACITY`
  whitelist `agentic_events` — R17-safe числа/энум), не только helper;
- существующий throttle-контракт (`burst_limit`, `cooldown_seconds`, `source`)
  сохраняется без изменений и остаётся видимым в `direct_chat_throttle`;
  лимиты/значения не меняются;
- тест: реальный вызов diagnostics/события при активном окне возвращает
  непустые `cap`/`ttl_seconds`/`ngram_n`, а не только `repetition_view()`;
  без DDL и без нового endpoint.

## 4. `UR-21.11` — legacy UI card

Остаток `URCA-R1-03`: backend `reason_code` уже аддитивен; legacy-карточка
(`web/index.html:7285-7292`) рендерит только counts. Нужно:

- читать `directDiagnostics.reason_code` и показывать код; человеческую подпись
  добавлять только если она уже есть в существующем UI-словаре; иначе — сам код
  без выдуманной подписи; неизвестный/пустой код — честное «причина не
  зафиксирована», без подстановки `default`;
- current-turn `ur21ReductionLine` (`web/app.js:21242-21272`) не ломать;
- node-тест: известный код → код (и метка, если словарь существует),
  неизвестный/пусто → honest unknown;
- visual gate Playwright + Browser Use 1440/1280/390/320: карточка видима,
  no overflow, pageerror/consoleErrors `[]`.

## 5. `UR-23.6` — только узкое Reviewer-решение

- Вход: `ur-23/review-r1.md` (sha `4f709aab…`, кандидат `c5839366`), PARTIAL;
  Architect `710f8e223` §3 предлагает finite n-грамм интерпретацию.
- **Architect decision ≠ Reviewer verdict.** Нужен отдельный read-only Reviewer
  verdict: «exact/n-грамм/локальный контекст + generation-time контроль
  достаточно для acceptance «по смыслу и локальному контексту», post-hoc
  переписывание запрещено R-04/R-05».
- При подтверждении — PM binding `UR-23.6` VERIFIED с `verified_scope` и ссылкой
  на новый review; при отказе — остаётся PARTIAL/backlog, отдельный инкремент.
- Никакого Builder-патча и никакого семантического постпроцессора.

## 6. Acceptance / DoD cluster C

- `UR-21.18`, `UR-RES-03`, `UR-21.11` → VERIFIED после независимого ревью одного
  интегрированного кандидата; `UR-23.6` — по узкому Reviewer-вердикту.
- Тесты: новые unit/integration + обязательная регрессия
  `test_auto_budget_asap31.py`, capacity/stage-D, direct context/capacity,
  `test_ur_c_final_a.py` (8), `test_ur_13_memory_types_scale.py` (11),
  UI-21 node+pytest; visual gate; `py_compile`/`diff --check` 0.
- Никаких DDL/QRNG/requirements/owner QA; новых гейтов/задач/очередей нет.
- Если строка требует другого контракта/owner fork — stop и report, не
  подменять acceptance.

## 7. Release path после cluster C

1. Merge cluster C candidate в UR-линию; PM binding (row evidence на фактический
   candidate SHA, counts/gates пересчёт сканом).
2. Если `UR-23.6` подтверждён — binding VERIFIED; иначе остаётся PARTIAL и
   честно учитывается в release-решении.
3. UR-A dependency: release-candidate должен пере-привязать/закрыть
   `required dependency UR-A` (сейчас 6 ошибок на map-candidate `edd7d4725`).
4. Release/Delivery — только при 0 обязательных PENDING и фактическом deployed SHA.
   Гейты не ослабляются; `gates_waived=0`.
5. P5B/QRNG IBM-01..03 — отдельный трек (external package/key/CRN/QPU), не UR-C
   blocker, но блокирует QRNG release.

## 8. Serialization

- Cluster C — один writer в UR-линии, base `61d54788f`; файлы:
  `config/settings.py`, `services/auto_budget.py`, `services/model_capacity.py`,
  `services/direct_chat_service.py`, `services/agentic_events.py`,
  `services/param_catalog.py`, `services/style_policy.py` (read),
  `web/app.js`, `web/index.html`, tests. Пересечений с QRNG нет.
- `UR-23.6` Reviewer-решение — read-only, параллельно, без записи в продукт.
- Planning-файлы — один writer (PM).

## 9. Builder prompt

> Роль: Builder. **UR-C cluster C**, base `61d54788fe546149cf78e96ee79cb8576ddefb97`,
> один writer. Закрой три строки одним интегрированным кандидатом:
> (1) `UR-21.18` — model-aware reserve ровно по контракту
> `max(1024, min(model_max, target+256))`, target=`longform_max_output_tokens()`,
> ratio только fallback, source в DTO/событии/инспекторе, env-rollback
> `DIRECT_RESERVE_MODEL_AWARE_ENABLED=0`, factory ON;
> (2) `UR-RES-03` — read-only `repetition` (window/cap/ttl/ngram/source) в
> существующем context-diagnostics и одном production-событии, лимиты не менять;
> (3) `UR-21.11` — legacy-карточка читает `directDiagnostics.reason_code`,
> unknown honest, visual gate 1440/1280/390/320.
> Без DDL/QRNG/requirements/owner QA; не ослаблять тесты/пороги/промпты.
> `UR-23.6` не трогать — отдельный Reviewer decision.
> DoD: дискриминирующие тесты из PM plan §2–§4, регрессия, visual gate,
> `py_compile`/`diff --check` 0; evidence
> `plans/features/unified-reply/evidence/ur-c-final-a/builder-c-2026-11-24.md`.
> Если нужен другой контракт/DDL/owner fork — stop и report.
