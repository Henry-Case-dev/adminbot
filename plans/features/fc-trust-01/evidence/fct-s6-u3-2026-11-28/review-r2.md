# Reviewer R2 — S6 U3, повторное ревью после RV-S6U3-01

- Дата: 2026-11-28. Reviewer правок не вносил.
- Product-кандидат не изменился: `f6cd011e0ef73fdce9633185f7b2889c2bf7e3fe`.
- Новый tip: `c3c0e1cb3ff88cc9f4d7c8fa2a52f1b4208dd1fc`; база прежняя `3a78484b9` (2.58.271).
- Worktree чистый до/после; временный base-worktree удалён без `--force`.
- Evidence: `.../fct-s6-u3-2026-11-28/implementation.md`
  sha256 `9651f9560f8980aecccc2f12f009f8f429040450f958608a90bdcac71ba1cc87` (подтверждён),
  коммит `adc71b571` — подтверждён (раздел RV-S6U3-01).

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

RV-S6U3-01 снят. Нового материала для блокировки нет.

## Что проверял (только фикс и затронутые инварианты)

1. **Diff исправления.** `git show c3c0e1cb3` = ровно 5 файлов: `tests/test_mca23_planned_vs_actual.py`
   (+6/−1) и 4 evidence/raw файла. Продуктовый код не менялся (`rev-parse f6cd011e0` совпадает,
   `routes.py`/`prompts.py` хэши ниже). В тесте изменена только константа
   `ROUTES_SHA256_F11` `b8f63355…` → `5c20750a…` + комментарий.
2. **Guard не ослаблен.** `test_routes_pin_untouched` по-прежнему:
   `assert hashlib.sha256(_ROUTES).hexdigest() == ROUTES_SHA256_F11` — байтовый freeze из фактического
   файла, без `skip`/`xfail`, константа задана литерально (не вычисляется из файла). Комментарий
   лишь фиксирует причину re-pin; проверка сохранена.
3. **Пин и хэши.** `web/api/routes.py` sha256
   `5c20750a0a273651600a2baf1fe0a74a842585742af1e1a846cf1f8ecff79bdf` — совпадает с константой и
   заявленным; `services/factcheck_prompts.py` sha256
   `4cd1e893d8c5fed8566ed242af1b1c54d90da91d71bd6dd7b782f1415dde1bb4` — не изменён.
4. **Дискриминация пина (сам, не по логу).** Base `3a78484b9` + обновлённый guard → **1 failed**
   (ожидает `5c20750a…`, фактический `b8f63355…`); кандидат `c3c0e1cb3` → зелёный.
5. **Инварианты, принятые в R1, не переоткрывал:** API-диff routes = только endpoint, RBAC 401/403,
   отсутствие секретов, валидация/422, read-only, заводской флаг ON с сохранением override —
   без новых изменений в этих файлах; повторно прогонены соответствующие тесты.

## Прогоны (кандидат)

| # | Проверка | Результат |
|---|---|---|
| 1 | `test_mca23_planned_vs_actual.py` + `test_round1025_f8_registry.py` + `test_fc_trust_s6_aggregate_api.py` + `test_fc_trust_s6_aggregates.py` + `test_factcheck_p0_fc.py` | **108 passed** (12.13 s), 0 failed |
| 2 | Base `3a78484b9` + обновлённый `test_routes_pin_untouched` | **1 failed** (подтверждает дискриминацию пина) |

## Findings

- **RV-S6U3-01 — RESOLVED.** Оба guard'а (`f8_registry` и `mca23`) пинят фактический sha
  `5c20750a…`; набор mca23/f8_registry/api/aggregates/p0_fc зелёный.
- Новых findings нет. Ранее принятые ограничения остаются в силе без изменений:
  **B-1** (живой визуальный прогон Mini App — нужен Telegram `initData`/сервер; UI проверен
  статически + `node --check`), **B-2** (FCT-905 = PENDING: нет storage-теста «ключи/сырой чат не
  попадают в run/evidence»). Оба — не блокеры этого фикса.

## Статусы строк (без изменений)

FCT-901/902/903/904/316 = **REVIEW**; FCT-905 = **PENDING** — согласен.

## Ограничения доказательств

- Живой Mini App/прод effective-флаги не проверялись (вне скоупа этого ре-ревью).
- Временный base-worktree для проверки дискриминации удалён без `--force`.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`. RV-S6U3-01 снят, guard не ослаблен, продукт не менялся,
пин `5c20750a…` корректен, наборы зелёные.