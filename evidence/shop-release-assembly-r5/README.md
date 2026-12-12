# SHOP-ENABLEMENT-01 r5 — provisional combined assembly (calendar combined `0caf` integrated)

**Статус: PROVISIONAL / НЕ ПРИНЯТ / НЕ ЗАДЕПЛОЕН.** Ничего не запушено/задеплоено;
main/remote/SSH/Gateway/Harness/queue/cleanup не тронуты. Токен `SHOP-ENABLEMENT-01` rev17.

## 1. Идентичность

| Роль | Значение |
|---|---|
| Candidate (product) | `40288d66e824e8570b179646e35f741693c422e9` |
| Candidate tree | `26c62e721ac298449850d8c82435a06224fe2718` |
| Parent (r4 candidate, immutable) | `9adc0fb6789ccef3de61c9d31ef5fef7bf354fc5` (tree `0aa210f3…`) |
| Base | production `d9cb8af…`, tree `a1193eb…` |
| Evidence head | коммит с `evidence/shop-release-assembly-r5/**` |
| APP_VERSION | `2.58.345` — не изменён; meta-pin не тронут |
| Delta vs parent | **2 файла** (`services/shop_service.py` + новый `tests/test_shop_calendar_reverse_consumer.py`) |
| Worktree | `…/SHOP-ENABLEMENT-01-ac2d5418c9b5-a766f1e1` |

Refs r3/r4 сохранены: `shop-enablement-r3-candidate`=`1fd2908d`,
`…-r3-evidence`=`f34b34b0`, `…-r4-candidate`=`9adc0fb6`, `…-r4-evidence`=`09b87c99`.

## 2. Frozen calendar combined input

| Роль | Значение |
|---|---|
| Frozen combined commit | `0caf6d16a24f1ecd64b09d516aeb5c2dde793bf4` |
| Tree | `701ccaf91a240e47bf36861250f3c66d118ab638` |
| Parent | `1fd2908deeefa0e438e639404270f1c4ea0b8fa9` |
| r7-combined review MANIFEST | `evidence/shop-calendar-review-inputs/r7-combined/MANIFEST.json`, sha256 `02241daf…`, 22 files |
| Author proof patch | `evidence/shop-calendar-fix-r6/patch-1fd-to-r6-adapted.diff`, sha256 `3419468c…` |
| Service sha256 | `fc94bd6dc3ee39dfe1495b49fc1b9a2a65afceb5838ee6e5cb822304ec98fc3e` |

**Метод:** минимальная дельта `1fd→0caf` применена на `9adc` (r4). `0caf` имеет
parent `1fd`, а `9adc.services/shop_service.py` **идентичен** `1fd` (frontend его не
трогал), поэтому дельта применена точно, без author WIP. Итоговые blob'ы совпадают
с `0caf` (shop_service `3fb16513…`, test `d18e1e23…`). Маппинг — `calendar-input-mapping.txt`.

## 3. Что меняет интеграция (SC01/SC02)

- **SC01**: `handle_pre_checkout` теперь применяет существующий
  `reverse_adjusted_context` через `_reverse_adjusted_for_order` **до**
  `validate_pre_checkout`, т.е. валидатор видит frozen reverse agreement
  (250 base30 / 300 base300), а не raw provider.
- **SC02**: `_assert_reverse_material_current` пересчитывает live base/factor цену
  внутри существующей claims-проверки (`_assert_order_claims(..., catalog=...)`);
  изменение base/factor после consent — material change (owner §10/§19) →
  `ReplaceStale`/канонический refund once, без stale effect.
- Calendar service/catalog/claims/store/planner и financial-модули **не
  перезаписывались**; менялся только `services/shop_service.py` + новый тест.

## 4. Сохранено из предыдущих версий

prior indefinite `param|plan|target`; `041679` atomic settlement; `17dc` financial
(r9); `05aa` CAS/late handler + structured terms; d9 media/docs/version `2.58.345`/
meta; r4 frontend F1+`a68`.

## 5. Проверки (изолированные)

- `tests-combined-seams.txt`: reverse consumer/intake, settlement r4/r5,
  commercial_confirm/parity (05aa), duration_selection (frontend), moderation_intake,
  calendar fix/indefinite — **157 passed**, exit 0. Включает
  `test_reverse_precheckout_uses_real_provider_agreement[30-250]`.
- Node frontend: `SHOP-CHECKOUT-OFFER-SUMMARY-OK`, `SHOP-DURATION-SELECTION-OK`.
- Не запускался широкий JS-unit: его 13 pre-existing failures известны и не
  являются предметом этой интеграции (см. `known-issues.md`); UI/ownbot failures
  `a68` не замалчиваются, но это не мой author-fix.

## 6. Текущий статус / pending

См. `known-issues.md`: calendar 27 Reviewer + independent moderation executor 68
активны на target `0caf` (approval нет); author 24 terminal; financial 45 / TX 38
approved bounded; frontend author 62 чинит F3/F5/ownbot (не трогать intake/web и
не копировать WIP); frozen `1fd` TASK real-LLM executor 51 активен. Финальная
natural C3/render-приёмка **не заявляется**.

## 7. Retention

Worktree сохранён (recovery запрещает destructive cleanup); evidence/candidate
нужны Reviewer/executor. Никаких recursive-удалений не выполнялось, своих
процессов — 0.
