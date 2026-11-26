# Консолидация evidence S12 после review r1 — что было не так и что изменено

- **Ревью:** `review-r1.md` sha256
  `7f09cbbf2df9b0a5d5fa56fb9ed1010c2c9de6bec2e592d8f83352ef0e585ada`,
  вердикт `NEEDS_FIXES`. Этот файл — ответ по каждому блокеру.
- **Режим:** evidence-only. Продукт/тесты/миграции/настройки/карты не менялись;
  деплоя, рестарта, записей в БД не было. `review-r1.md` и
  `provider-followup-2026-11-27.md` не изменялись.
- **Дополнительные чтения:** 2 SSH-сеанса (23:38:12Z и 23:39:02Z), только
  `SELECT`/`journalctl`; провайдер не вызывался. Сырые выводы —
  `recheck-2026-11-27.md`.

## Блокер 1. `SXR-L8-01`: противоречие rollup ↔ l8_i3_i6, I1, I4, I5

**Что было не так.** `index.md` утверждал «все I1–I6 observed», а `l8_rollup` в
том же JSON писал I3/I5/I6 = `not_run`. Плюс I1 = 134668 против 134672 в JSON,
I4-утверждение смешивало «0 по двум событиям» и «9 unmapped в окне», I5 называл
только qnd и «всего 3 unresolved» без имён.

**Что изменено.**

- Добавлен `l8-per-item.md`: по каждому пункту — точная команда, ключи и
  значения из артефакта, метка `production/controlled`.
- `l8_rollup` объявлен **obsolete-by-construction**: он знает только
  `i1_spool`/`i2_stream`, поэтому I3/I5/I6 у него жёстко `not_run`, а
  `I6_events` — не KNN-пункт. Доказательство — сам JSON
  (`rollup.related_checks` без `l8_i3_i6`). Авторитет — `l8_i3_i6`.
- I1 = **134672** (`attempts.total`), live-дрейф 134784 на 23:38Z помечен.
- I4 разбит: по двум событиям строки (`experience.fresh_stream_lag`,
  `detector_scan`) в окне **0**; в окне **9** строк от других producer'ов —
  названы по именам/кодам/датам (`DREAM_DEEP_RUN` 6, `MEDIA_JOB_FAILED` 3).
- I5: перечислены **все 3** unresolved с `incident_id`, pipeline/stage, числом
  повторов, датами и причиной из `task_jobs` (`worker_lost`, `interrupted`,
  attempt 1/1), назван владелец-модуль; `asap8b01` — 2/2 resolved.

**Proof.** `l8-per-item.md` §0–1; `recheck-2026-11-27.md` §1–2;
`smart-2.58.254.json` (`i1_spool.attempts.total=134672`,
`l8_i3_i6.I3/I4/I5/I6`, `l8_rollup.items`).

**Остаётся честно открытым.** Пер-инцидентная привязка к конкретной задаче в
картах/backlog не записана (класс `worker_lost` отслеживается как
`M5A-PROD-R03`/QND-NONDET) — это bookkeeping PM, не пропущенное наблюдение.

## Блокер 2. `SFC-13-03`: числа журнала без источника

**Что было не так.** `provider_unavailable=28` и `budget_exhausted=0` были в
`index.md`, но отсутствовали в `journal-7d.md`; ревью потребовало источник или
удаление.

**Что изменено.** Выполнен повторный read-only срез журнала (23:38:12Z) той же
awk-командой; вывод сохранён в `recheck-2026-11-27.md` §3:

```
factcheck_lines=37 deadline_exceeded=2 budget_exhausted=0 provider_unavailable=28
llm401=0 llm402=229 llm400=11 insufficient_balance=115 invalid_key=0
truncated_reasoning=180 reasoning_only=0 knn_partial=1
```

Числа в `index.md` теперь берутся только из этого блока и сопровождаются датой
среза. Заодно зафиксировано, что окно «плывёт» (22:41Z: 39/168; 23:38Z: 37/180).

**Proof.** `recheck-2026-11-27.md` §3; `journal-7d.md` (исторические срезы,
ссылка на recheck).

## Блокер 3. `SFC-5-10` / `SFC-12-07`: «saved budget» не наблюдаем в проде

**Что было не так.** В проде нет ни одного сохранённого числового
`limits.factcheck_*` (все `sources=default`), есть только
`flags.budgets_enabled=false`. Значит переход «сохранённый старый бюджет при
OFF не продолжает enforcement» в production не наблюдаем, а `index.md` подавал
controlled-фикстуру 300/100 как будто это прод-наблюдение.

**Что изменено.**

- `SFC-5-10` → **`UNVERIFIABLE`**. Production-факт: budgets OFF у всех реальных
  чатов, все числовые лимиты `sources=default`. Controlled: OFF-резолвер даёт
  все капы `null`, прогон 6/6 не обрывается. Утверждение «сохранённый старый
  бюджет при OFF не продолжает enforcement» помечено
  **`not_observable_in_production`** с точной precondition: реальная сохранённая
  числовая строка `limits.factcheck_*` + effective OFF; создать её — значит
  писать настройки, что волне запрещено (нужен PM-approved synthetic substitute).
- `SFC-12-07`: A теперь **`production`** (реальный `production_smoke`,
  37.864 s, `budget=null`, `sufficient_evidence`), B — **`production`**
  (реальные прогоны 36–38 s при legacy-делине 10 s) + **`controlled`**
  (6/6 retrieval). C и F–J — **`controlled`** (fixed input). D/E —
  **`controlled`** с названной фикстурой (per-chat root `{budgets_enabled,
  retrieval_seconds:300|10, max:45, refine:3, total_queries:100|4,
  search_text_chars:8000}`), а прод-вариант помечен
  **`not_observable_in_production`**.
- Почему разный итог: acceptance `SFC-5-10` прямо требует production
  effective-конфигурации для этого перехода («проверяемо на production
  effective-конфигурации»), а `SFC-12-07` формулирует D/E как контракт «явно
  сохранённой настройки», который проверяется фикстурой через production
  resolver.

**Proof.** `index.md` §1 (`SFC-5-10`, `SFC-12-07` claims с метками);
`fc-2.58.254.json` (`effective_production`, `B_off_*`, `C`, `D`, `E`);
`provider-fc-2.58.254.json` (`production_smoke`, `smoke_formulations`,
`real_saved_overrides`).

## Блокер 4. Follow-up: четыре под-проверки

**Что было не так.** После r1 четыре под-проверки были закрыты follow-up'ом, но
в `index.md` остались старые формулировки и не были указаны дискриминаторы,
число вызовов и честная история первой FC-попытки.

**Что изменено.** В `index.md` §1 и §2 сведены:

| Строка | Дискриминатор | Вызовы | Вердикт |
|---|---|---|---|
| `SXR-L1-01` | 5 раундов, 7 вызовов, 3 в одном раунде, 7 разных аргументов, metered 7/7, без `chain_*` | 5 | `VERIFIED_CANDIDATE` |
| `SXR-L4-01` | фрагмент в payload + идентификаторы в ответе (5/6) + контроль без фрагмента (0) | 2 | `VERIFIED_CANDIDATE` |
| `SFC-12-07` A/B | реальный early success; OFF 36–38 s и 6/6 запросов без enforcement | 37 (вся FC-полоса) | `VERIFIED_CANDIDATE` |
| `SFC-14-03` | 2 независимые формулировки + baseline, 3× verdict/evidence/run row, 0 новых записей | 37 | `VERIFIED_CANDIDATE` |

Отдельно зафиксировано: первая FC-попытка упёрлась в кап **26** (`total=26`,
`max=26`, `remaining=0`, `smoke_formulations=not_observed`,
`formulation_1=provider_cap_reached`) и **сохранена** как
`provider-fc-cap26-2.58.254.json`, а не подчищена. Итог вызовов: follow-up
пишет 71 (6+2+26+37); из артефактов воспроизводится **70** (5+2+26+37) —
расхождение на 1 помечено `unknown` (артефакт первого L1-прогона не сохранён).

**Proof.** `provider-followup-2026-11-27.md` (не изменялся);
`provider-l1-2.58.254.json`; `provider-l4-2.58.254.json`;
`provider-fc-2.58.254.json`; `provider-fc-cap26-2.58.254.json`.

> Примечание по отпечаткам ключа: triage печатает fp8 `a8c42aa4` для
> 44-символьного hot-config-ключа, harness — `f1a3725f` при той же длине 44.
> Отпечатки считаются разными инструментами (разная соль/формат) и **между
> собой не сравниваются**; в `index.md` цитируется значение из артефакта
> harness, длина 44/51 совпадает с triage.

## Блокер 5. Пересчёт всех чисел

**Что сделано.** Каждое число в `index.md` либо взято из JSON-артефакта
(`smart`, `fc`, `provider-l1`, `provider-l4`, `provider-fc`), либо из
`recheck-2026-11-27.md`, либо из `exp-e/dod-b-2026-11-27.json`. Убраны/
исправлены:

| Было | Стало | Причина |
|---|---|---|
| I1 `134 668` | **134672** | значение из `i1_spool.attempts.total` |
| I3 «40 отклонённых» | **408 всего**, 40 = LIMIT-выборка | поле `rejected_total` в harness — длина выборки, не COUNT |
| I4 «0 unmapped в окне» без скоупа | **0 по двум событиям I4** + **9** у других producer'ов (названы) | COUNT с окном артефакта |
| I5 «3 unresolved» без имён | **3 названы** с причиной | `mca_incidents` + `task_jobs` |
| `provider_unavailable=28`, `budget_exhausted=0` без файла | те же числа с командой/датой в `recheck` | F07 |
| «71 provider call» | **70 воспроизводимо**, 71 — заявка follow-up, дельта `unknown` | артефакты |
| «saved 300/100 применены (source=chat)» (SFC-5-10/12-07) | **controlled fixture**, прод-вариант `not_observable_in_production` | F04/F05 |
| SQLite/disk/MainPID в шапке | убраны из шапки; disk — в `run-meta.md`, SHA/version/NRestarts — в `recheck` | нет источника в артефактах |

## Что не делалось

- Не провоцировался отказ провайдера ради `SFC-13-03`: `not_observed` остаётся
  честным.
- Не выполнялось новых provider-вызовов сверх follow-up.
- Не менялись `review-r1.md`, `provider-followup-2026-11-27.md`,
  `provider-triage-2026-11-27.md`, JSON-артефакты follow-up.
- Не менялись product-код, тесты, миграции, настройки, карты,
  `progress_scope.json`, `workflow_state.md`.
