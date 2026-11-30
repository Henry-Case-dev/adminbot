# D3 (dispatch 2026-11-30) — независимое ревью evidence-кандидата r1

**Кандидат:** `2b740e3c1a16b312a2e5fe3e4cfe234453a348ae`
**База:** `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (production-линия 2.58.276)
**Worktree:** `...\SELF-DIAG-01-D3-2026-11-30-f3a24cd6b8da-207ed0ef`
**Роль:** Independent Reviewer; продуктовый код, карта, очередь и прод не изменялись.
**Дата:** 2026-12-01

## 1. Объём кандидата

`git diff --name-status 30ec9a02 2b740e3c` — только два добавленных файла (+148):

- `plans/features/self-diag-01/evidence/d3-2026-11-30/verification.md`
- `plans/features/self-diag-01/evidence/d3-2026-11-30/contract-check.json`

Продуктовых, тестовых, настроечных, map/queue/checkpoint изменений нет. `git status --porcelain`
в worktree пуст. Кандидат действительно evidence-only.

## 2. Независимо подтверждено

### 2.1 Наследование и состав слайса

- `git merge-base --is-ancestor 278c19e0bbe452a731cb6066102fbe9c47d34bd0 HEAD` → exit 0.
- `git merge-base --is-ancestor 30ec9a024c5e80170ae6c2702481c82a9873aaa4 HEAD` → exit 0.
- SHA-256 фактических файлов совпали с заявленными в evidence:
  - `services/evidence_bundle.py` `bfb889a9…49bc58`
  - `services/runtime_probes.py` `a3607816…9683f5`
  - `services/diagnostic_collector.py` `39b21f36…bcb9aa`
  - `tests/test_evidence_bundle.py` `d75383ca…c22f925`
  - `tests/test_diagnostic_probes.py` `2b8774e8…7afa7bc6`
  - `services/memory_health.py` `fabe126c…2558be3` (в evidence SHA не заявлен).
- Revert-коммитов по self-diag/D3-модулям не найдено.

### 2.2 Тесты (фактический прогон в worktree)

```
python -m pytest tests/test_evidence_bundle.py tests/test_diagnostic_probes.py -q
→ 92 passed in 15.01s

python -m pytest tests/test_diagnostic_policy.py tests/test_tool_schemas.py \
  tests/test_tool_router.py tests/test_checkup_service.py tests/test_memory_health.py -q
→ 163 passed, 1 warning (Starlette/httpx deprecation) in 8.54s

python -m compileall -q <8 in-scope modules/tests> → exit 0
git diff --check → exit 0 (пустой вывод)
```

Счётчики совпадают с evidence (92 и 163); расхождение только во времени прогона, что нормально.
`--collect-only` подтвердил 22 теста в `test_evidence_bundle.py` и 70 в `test_diagnostic_probes.py`.

### 2.3 Контракт D3 (проверено исполнением, не только чтением)

- `STATUSES` ровно 9: `ok/degraded/unavailable/permission_denied/not_configured/stale/unsupported/unknown/not_checked`; агрегация `[]→not_checked`, `ok+ok→ok`, `ok+degraded→degraded`.
- `AREAS` = 17; `PROBE_REGISTRY` = 26 probe; у каждой области есть probe (`areas_without_probe=[]`); expensive только `db.integrity`.
- Различение `declared → configured → probe_succeeded → healthy` закреплено кодом и тестами
  (`test_catalog_is_declared_and_configured_separately`, `runtime_probes.py:17-18,344-365`).
- `TOOL_CALLING_TOOLS` = 18; `inspect_runtime` — индекс 16 (17-й tool), параметры
  `area/probe/scope/time_window/cursor/arguments`, `additionalProperties=false`; enum `area`
  побитово равен `rp.AREAS`; вложенный `time_window.additionalProperties=false`.
- AST-скан `evidence_bundle.py` и `diagnostic_collector.py`: нет импортов/имён LLM/classifier/keyword
  (совпадения в grep — только комментарии). В bundle нет `sqlite3`/DDL/`INSERT`/`UPDATE`/`DELETE`.
- `collect_snapshot(None, None)` → `available=false`, `reason=no_db`, все метрики `None`.
- Expensive-гейт: при `expensive_enabled=False` `db.integrity` → `not_configured`/`expensive_probe_disabled`.
- Без DB `db.health` → `not_configured`/`missing_dependency:db` (честная недоступность).

### 2.4 Учёт карты требований

Из `plans/features/self-diag-01/requirements-map.json` (без правок):

- D3-записей 37: **35 VERIFIED, 2 READY_FOR_LIVE** (`SD1-EVD-01`, `SD1-SEM-08`).
- Уникальных `req_id` 36 (дубль `SD1-SEM-01`): **34 VERIFIED, 2 RFL**.
- Оба RFL имеют `live_required=true`, `live_when=postdeploy`; их приёмка — live-поведение
  (явный чекап/`handlers/checkup.py`, шов D6; следование контексту live-LLM, D7), а не код D3.

Заявленный в evidence счёт (35/2 и 34/2) точен.

## 3. Findings

### D3-R1-F1 (blocking, точность evidence)

`plans/features/self-diag-01/evidence/d3-2026-11-30/verification.md:64`:
«`ToolRouter._diagnostics` — единственная точка создания collector'а».

Фактически в базе `30ec9a02` есть **вторая** точка создания того же класса:
`handlers/checkup.py:157-175` (`_diagnostics_collector()` создаёт и кэширует свой
`DiagnosticCollector`). В проде `bot.py:609` вызывает `setup_checkup(..., db)` без
`diagnostics`, а `bot.py:628` создаёт `ToolRouter(ToolDeps(...))` тоже без `diagnostics`,
поэтому существуют два лениво созданных per-entry экземпляра одного класса/реестра.
`contract-check.json:48` утверждает только `router_has_diagnostics=true` и уникальность
не доказывает.

Нарушено: требование проверки «single shared collector (no parallel registry/executor)»
и достоверность evidence (п.5 постановки на ревью). Продуктовый контракт при этом не нарушен:
`PROBE_REGISTRY` один, реализация/executor один, второй экземпляр — это тот же класс для
второго входа. Исправление — только формулировка (например: «один класс/реестр collector'а
обслуживает оба входа; на каждый вход свой кэшированный экземпляр, параллельного реестра/
executor'а нет») либо отдельное доказательство единственного экземпляра.

### D3-R1-F2 (minor, та же правка evidence)

`verification.md:74`: «Обе строки не входят в объём D3».

В карте у `SD1-EVD-01` и `SD1-SEM-08` поле `slice = "D3"`, то есть это D3-строки, оставшиеся
`READY_FOR_LIVE` из-за postdeploy-приёмки (D6/D7), а не строки другого среза. Корректная
формулировка: «D3-строки, оставшиеся RFL; их остаточное доказательство — live/postdeploy
(D6/D7), кодом D3 не закрывается». Счёт 35/2 от этого не меняется.

## 4. Вердикт

**NEEDS_FIXES.**

Продуктовый код не требует изменений: D3 действительно реализован в базе `30ec9a02`,
тесты и контракт проходят независимую проверку. Блокирует только неточность самого
evidence-артефакта (F1; F2 — в той же правке). После исправления этих строк повторное
ревью ограничивается ими и не переоткрывает продуктовый контракт.