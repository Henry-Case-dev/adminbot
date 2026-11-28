# Независимое ревью итогового отчёта r1 — строка E503-REPORT-01

- Задача: `p0-embed-503-failover` (ticket `P0-EMBED-503-FAILOVER`), строка `E503-REPORT-01`
  (`MAN-E503-45`, slice `E503-ACCEPT`).
- Роль: независимый Reviewer. Только чтение + запись этого артефакта; карты, `progress_scope.json`,
  продуктовый код, тесты и очередь не менялись; прогонов не запускалось.
- Кандидат строки: `d86bf66d408266c928e24714c2f5779a4ddf8ebe` (release **2.58.230**,
  deployed 2026-11-21T18:39:20Z). Связанный corrective: **2.58.231** @ `7a4d5724d`;
  закрывающая проверка на **2.58.232** @ `462568ed7`.

## Что проверено (файл + sha256)

| Артефакт | sha256 | Роль |
|---|---|---|
| `plans/features/p0-embed-503-failover/requirements-map.json` | `25c68d828bdabc9db303141b73805d440dcae622a698d1da80f7ed675afc9291` | приёмка строки (5 пунктов), статус `VERIFIED`, evidence = binding §5 |
| `…/evidence/release-2.58.230/binding-2026-11-22.md` | `27e163db8b09e85f0d86b220cccb4253076eef490d03b0ca235bda252b880367` (совпадает с картой) | **§5 «Итоговый отчёт»** |
| `…/evidence/release-2.58.230/deploy-2.58.230.md` | `d60d5aed3a63c965d794b73b2d308c7574517cfa202d7f3704276110a2af9db1` | первоисточник фактов 2.58.230 |
| `…/evidence/release-2.58.230/delta-review-r1.md` | `11ebf3fc144481c63590ed733be064b8088ef0dd4cb7dae21cd9fddc34994c50` | строка 206: `E503-REPORT-01` = `PENDING_FINAL_REPORT` |
| `…/evidence/review-r1.md` | `d65ce25095cdee8ad35a741d824383784d33086acf2c27663a64f08513eb1dd4` | строки 230–231: требование к отчёту |
| `…/evidence/release-2.58.231/deploy-2.58.231.md` | `6e9a516d2cd88c7d572deb228c2b5c03fe4ada8f3e4aaee4c9ebb77d58be852b` | факты корректива |
| `…/evidence/release-2.58.231/binding-postdeploy-2026-11-22.md` | `6552bc192c4c2a5547f01d952c547f9d75576f3f9f7854d9ceb7e82884ca36eb` | §3–§5, §12: финальные числа |
| `…/evidence/release-2.58.231/deploy-2.58.231.json` | `33a3b8cc58cce70a0d820a35f967acaf1552fa819a2071af909bef184bc363e6` | машинный дубль smoke |
| `…/evidence/delivery-receipt-2026-11-28.txt` | `685c2b5cd397541f98ee8d5ad30caed140de352171bd1962d08d58895c77a412` | `FAIL: E503-REPORT-01: missing candidate-bound independent Reviewer approval` |

## Отчёт существует и его 5 пунктов фактически верны для 2.58.230

`binding-2026-11-22.md` §5 содержит 5 пронумерованных пунктов ровно по owner-тексту. Сверка с
`deploy-2.58.230.md`:

1. При 503 вызывался `primary` → `https://apinet.cloud/v1/embeddings`, `gemini-embedding-001`,
   `apinet_paid`; 5×503 с `alias=primary`/`provider=apinet.cloud` — совпадает (§2/§4/§11.2).
2. Fallback работает: `fallback_1/2` 200, 3072, L2 1.0, MSI `e540d4ad890e121d`,
   `ADMITTED_COMPATIBLE`/serviceable — совпадает (строки 102–103).
3. `eligible без vec` 4 477 → **4 367**, `graph_facts_vec` 31 704 → **31 814** (+110 = 10 tick +
   100 startup), 0 через primary, recent-24h 1 185 без изменений, `facts_text_only` 154 —
   совпадает (строки 61–74, 266–268).
4. `EXP-E-TRUNC-01`/`EXP-E-LAG-01` (+DOD-B/STAMP) — amendments в `smart-execution-reliability-01`,
   статус PENDING — совпадает.
5. Deployed `d86bf66d4`/2.58.230, `apinet` 503 остаётся внешним, полный backlog не заявлен.

Требование `review-r1.md:230` («разделить „failover исправлен“ и „apinet работает“; не выдавать
Google admission/backlog за факт без live-замера») выполнено: §5(5) прямо отделяет продуктовый
failover от внешнего 503 и не заявляет полный backlog.

## Чего не хватает, чтобы отчёт был действительно финальным

Отчёт написан до рецидива того же инцидента. В тот же день, 20:34–20:48Z, production снова дал
серии `primary ×4` на операцию, **33 `EmbeddingRetriesExhausted`**, при обеих spend-parked
Google-группах (причина — D1 early-return; `binding-postdeploy-2026-11-22.md` §3). Далее:
corrective **2.58.231** @ `7a4d5724d` (D1/D2/D3), закрытие на **2.58.232** @ `462568ed7`:
`graph_facts_vec` **32 364**, `eligible missing` **4 395**, KNN fact `32843` rank 1 / distance 0.0.

Следствие: пункт (5) «Продуктовый failover закрыт» без упоминания рецидива и корректива вводит в
заблуждение, а числа §5 (4 367 missing / 31 814 vec) уже не финальные. Это расхождение с
фактическим финальным состоянием инцидента и относится прямо к пункту (5) приёмки → IN_SCOPE.

## Вердикт: **Needs Fixes** (только документация)

**Finding `E503-REPORT-F1`** (IN_SCOPE, блокирует эту строку; не является продуктовым дефектом).
Итоговый отчёт существует и верен для 2.58.230, но не отражает рецидив и corrective, поэтому не
является финальным отчётом по инциденту 503.

Требуемое дополнение (~10 строк, без продукта, тестов, DDL, деплоя и новых прогонов):

- (a) рецидив 20:34–20:48Z (серии `primary ×4`, 33 `EmbeddingRetriesExhausted`, обе Google-группы
  spend-parked) и причина D1 early-return;
- (b) corrective 2.58.231 @ `7a4d5724d` (D1 park, D2 bounded probe, D3 no-spin), RED 11F/8P →
  GREEN 19/19;
- (c) закрытие на 2.58.232 @ `462568ed7`: vec **32 364**, missing **4 395**, KNN `32843` rank 1 /
  0.0;
- (d) внешние границы без изменений: `apinet` 503, Google 429 `kind=spend`, непрерывный self-heal
  не заявляется;
- (e) сохранить явное «failover исправлен ≠ apinet работает».

Место: либо новый §5bis в `binding-2026-11-22.md`, либо отдельный
`evidence/final-report-2026-11-22.md` со ссылкой из §5 и из строки карты. Карта меняется только
после дополнения.

## Что остаётся

1. Автор дополнения — PM/Builder (документация, без кода).
2. Узкое re-review дополнения: только текст, ссылки и совпадение чисел с §12 binding-postdeploy.
3. После этого строку можно связать с candidate-bound review evidence. Сейчас delivery-гейт
   корректно `FAIL`; pre-deploy подтверждение за пост-деплойное не выдаётся, и этот артефакт не
   утверждает VERIFIED для отчёта в текущем виде.

## Не является находкой

- Сами пять пунктов §5 фактически верны для выката 2.58.230 — продуктового дефекта в отчёте нет.
- Корректное отсутствие заявлений «apinet починен», «Google admission по PCI», «backlog полностью
  восстановлен» — наоборот, это правильная честная граница.