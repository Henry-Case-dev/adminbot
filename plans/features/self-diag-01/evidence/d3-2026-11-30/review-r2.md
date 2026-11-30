# D3 (dispatch 2026-11-30) — независимое ре-ревью r2 (ограниченное)

**Кандидат:** `7241dcc95360613aa0ed5ed80a9cc082f07bbdbf`
**Родитель:** `2b740e3c1a16b312a2e5fe3e4cfe234453a348ae` (ревью r1 = NEEDS_FIXES)
**База:** `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (production-линия 2.58.276)
**Worktree:** `...\SELF-DIAG-01-D3-2026-11-30-f3a24cd6b8da-207ed0ef`
**Роль:** Independent Reviewer; продуктовый код, тесты, карта, очередь и прод не менялись.
**Дата:** 2026-12-01

## 1. Объём ре-ревью

`git diff --name-status 2b740e3c 7241dcc9` — только два изменённых evidence-файла (+15/−6):
`verification.md` и `contract-check.json`. `git diff --stat 30ec9a02 HEAD -- services tests handlers bot.py`
пуст: дерево продукта/тестов идентично ранее проверенному состоянию. Map/status/queue/checkpoint
не затронуты. Счётчики и нумерация в evidence не менялись: 92/163 тестов, 37 строк D3 =
35 VERIFIED / 2 RFL, 36 уникальных req_id = 34 VERIFIED / 2 RFL, areas 17, probes 26,
tools 18, inspect index 16.

## 2. D3-R1-F1 — исправлено

`verification.md:64` теперь: «Один **класс**, один `PROBE_REGISTRY` и один executor; при этом
на каждый вход свой лениво кэшированный экземпляр того же класса: `ToolRouter._diagnostics` →
`ToolDeps.diagnostics` и `handlers/checkup.py::_diagnostics_collector()` (глобальный кэш).
В проде `bot.py:609` вызывает `setup_checkup(..., db)` без `diagnostics`, а `bot.py:628`
создаёт `ToolRouter(ToolDeps(...))` без `diagnostics` — то есть два per-entry экземпляра,
но **не** параллельный реестр/executor».

Независимая сверка с кодом:
- `services/tool_router.py:6636-6652` — `_diagnostics()` кэширует экземпляр в `self.deps.diagnostics`.
- `handlers/checkup.py:157-175` — `_diagnostics_collector()` кэширует свой экземпляр в `global _diagnostics`.
- `bot.py:609` и `bot.py:628` **не** передают `diagnostics` → два per-entry экземпляра.
- Регулярный скан: ровно одно определение `class DiagnosticCollector`, ровно одно присваивание
  `PROBE_REGISTRY`, классов Executor/Registry нет.
- `contract-check.json` заменил `router_has_diagnostics` на объект `collector_instances`:
  `shared_class_registry_executor=true`, `per_entry_cached_instances=2`,
  `parallel_registry_or_executor=false`; JSON валиден (`json.load`).
- Поиск `единственн|single instance|router_has_diagnostics` по обоим файлам — совпадений нет;
  вводящего в заблуждение утверждения о единственном экземпляре не осталось.

## 3. D3-R1-F2 — исправлено

`verification.md:73-75` теперь: «2 `READY_FOR_LIVE` — это **D3-строки** `SD1-EVD-01` … и
`SD1-SEM-08` …; их остаточное доказательство — live/postdeploy, кодом D3 оно не закрывается».
Это соответствует карте (`slice="D3"`, `live_required=true`, `live_when=postdeploy`).
Формулировки «не входят в объём D3» больше нет. Раздел 5 также переформулирован на
«параллельную подсистему/реестр/executor» и корректно объясняет два кэшированных
экземпляра как два входа.

## 4. Вывод ре-ревью

Оба findings исправлены; новых материальных рисков нет: diff строго документальный,
дерево продукта идентично ранее проверенному, JSON валиден, счётчики не изменены.
Ранее полученное доказательство продуктового контракта остаётся в силе и не перепривязывалось.

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION — ограниченно D3 evidence.**

Это не подтверждение деплоя: deploy/SSH/push/прод не выполнялись и не проверялись.