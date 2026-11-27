# EMBED-IDENTITY-COMPAT — аддендум r2 (2026-11-27)

Проверка двух изменений после review `review-delivery-2026-11-27.md`
(sha256 `5a394f09e268e21a7d43bee08e11862038124095d70c4a9451debfe734fcf9bb`, **не изменён**):

1. переформулировка `IDENT-05`, `IDENT-06`, `CANARY-02` (`reformulated_2026_11_27`, owner-source `6631186c…` §1);
2. снятие фиктивной Reviewer-записи с `GOV-07` и новый снимок реестра `registry-snapshot-2026-11-27.json`.

- **Роль:** Reviewer, read-only по продукту/тестам/картам. Записан только этот файл.
- **Кандидат:** `e3467ccb787709650af3f493a88861e60ac51684` (2.58.245), не менялся.
- **Продукт/тесты не менялись** с r1: `e3467ccb7` неизменяем, повторный прогон не требуется; использованы выводы r1 (§5: 267 passed) и новый контрпример §2.
- **Проверочный worktree:** пересоздан detached на `e3467ccb7` для контрпримера и удалён после проверки (`unit-check` → `cleanup_complete=true`).

## 1. Сверка состояния карты

| Проверка | Факт |
|---|---|
| `candidate_commit` / `deployed_commit` | `e3467ccb787709650af3f493a88861e60ac51684` / тот же |
| Обязательных строк | **70** (`DEC-07` → `disposition: duplicate`; F2 r1 закрыт) |
| Статусы | 66 `VERIFIED`, 2 `REVIEW` (`ACC-13`, `GOV-07`), 2 `READY_FOR_LIVE` (`MODEL-SWAP-01/02`) |
| Строк с candidate-bound evidence | 69 из 70 (у `ACC-13` только старые записи на `e4ee54f3c`) |
| r1-артефакты | `review-delivery-2026-11-27.md` = `5a394f09…` (совпадает), `review-run-2026-11-27.txt` = `06e4f523…` (совпадает) |
| `DEC-07` | `duplicate`, `status: VERIFIED`, `superseded_by` присутствует — переклассификация корректна, привязка не требуется |

Пересчитанные PM digest'ы подтверждены: `IDENT-05` `d3952291…`, `IDENT-06` `72227b4c…`, `CANARY-02` `eac0966a…`; `previous_contract_sha256` совпадают с digest'ами старого текста (`909ddcb9…`, `eb8072ea…`, `625b18a8…`).

## 2. Проверка поведения, на которое опираются новые тексты

Что подтверждено (и было одобрено в r1 §7 SIMPL-01/03/04):

- смена только provider connection при совпадающем MSI → `compatible`, `INSTANT_COMPATIBLE`, `needs_probe=false`, проба не вызывается **даже при `force_probe=True`** (`tests/test_embed_simplify_2026_11_24.py::test_simpl01_provider_endpoint_change_keeps_index_serviceable`: `embed_fn=probe_must_not_run`, `probed == []`, `maybe_schedule_rebuilds()==[]`, поколение не создаётся, `reindex_required=false`);
- `classify_identity_compatibility` при совпавшем space и `canary_verdict=None` → `COMPAT_INSTANT` (`tests/test_p0_embed_admission_msi.py::test_same_space_without_canary_is_instant_compatible`);
- проба выполняется при отсутствующем MSI ровно один раз (`test_no_msi_probe_success_persists_msi_admission`);
- смена model-space (модель/ревизия/размерность/preprocessing/params) → `incompatible` + существующий `controlled_migration` (`tests/test_p0_embed_admission_msi.py::test_different_msi_is_text_only`: `state=incompatible`, `reason_code=identity_changed`, `_vec_write_allowed=False`).

Что **не** подтверждено — и поэтому не может быть в acceptance:

> «Фактическая сверка старых и новых векторов выполняется … **или при смене model-space**» (IDENT-05)
> «Проба/canary выполняется **при смене model-space** или при недостаточном/отсутствующем MSI» (CANARY-02)

Проверено кодом и контрпримером: при смене model-space проба **не** выполняется — расхождение доказывается метаданными, дальше идёт `controlled_migration`. Контрпример (реальные `resolve_index_compat`/`ensure_index_compat` кандидата, подменено только чтение состояния; worktree на `e3467ccb7`):

```
{"case":"same-space","state":"compatible","class":"INSTANT_COMPATIBLE","action":"none","needs_probe":false,"ensure_state":"compatible","ensure_action":"none","probe_calls":0}
{"case":"model-space change","state":"incompatible","reason":"dimension_changed","class":"INCOMPATIBLE_DIMENSION","action":"controlled_migration","needs_probe":false,"ensure_state":"incompatible","ensure_action":"controlled_migration","probe_calls":0}
```

Дополнительно: `ensure_index_compat` при `incompatible` не вызывает `compat_probe` (ветка `if not compat.get("needs_probe")` → `_resume_rebuild_under` + return), а `compat_probe` вызывается только в ветке `needs_probe` (MSI недоступен).

Для `IDENT-06` дефект другого рода — **внутреннее противоречие строки**: acceptance утверждает «при расходящихся … векторах не даёт вердикт compatible», а `residual_risk` той же строки прямо фиксирует «другая ревизия модели под тем же именем и той же размерностью не обнаруживается». Оба утверждения одновременно истинными быть не могут; кроме того, «или векторах» без условия «при выполненной пробе» — это расширение acceptance относительно проверенного поведения (при совпавшем MSI векторы не сравниваются).

## 3. Вердикты по трём строкам

**Сейчас привязывать нельзя ни одну из трёх.** Подтверждать reformulated-тексты в текущем виде означало бы заверить непроверенное утверждение (F1 остаётся открытой для этих строк).

Ниже — точные строки, которые я проверяю и разрешаю привязать к этому аддендуму. Замена — только `acceptance` (остальные поля строки без изменений, `previous_contract_sha256` → текущий digest). Иное написание требует нового ревью: я проверял именно эти формулировки, а не итоговый файл (его на момент проверки не существовало).

### 3.1 IDENT-05 — заменить acceptance на:

```
При совпадении model-space (модель и существенные параметры генерации) смена провайдера, ключа, URL, credential alias, PCI или quota group не запускает пробу и не запускает перестройку: индекс остаётся serviceable, вердикт instant-compatible по метаданным MSI (test_same_space_without_canary_is_instant_compatible, test_simpl01_provider_endpoint_change_keeps_index_serviceable). Фактическая сверка старых и новых векторов выполняется только при недостаточном/отсутствующем MSI; смена model-space классифицируется как несовместимость по метаданным и ведёт в существующий controlled_migration без пробы (test_different_msi_is_text_only).
```

Изменение ровно одно: удалён ложный фрагмент «или при смене model-space», добавлено проверенное поведение с уже существующим тестом.
Ожидаемый `contract_sha256` (если остальные поля не менялись): `8c50ce4ba44b50228ced35fde8a3214b2c7cbf7bc0145821ac78563c19715abd`.

### 3.2 CANARY-02 — заменить acceptance на:

```
Смена только provider connection (провайдер/ключ/URL/alias/quota-group) при той же model-space не запускает canary-пробу и не инициирует rebuild: память продолжает работать на действующем индексе (test_simpl01_provider_endpoint_change_keeps_index_serviceable, test_same_space_without_canary_is_instant_compatible). Проба/canary выполняется только при недостаточном/отсутствующем MSI; смена model-space определяется по метаданным MSI и ведёт в controlled_migration без canary-пробы (test_different_msi_is_text_only).
```

Ожидаемый `contract_sha256`: `fb69c9f8da29d8b10532fe963b4f888979459802d8c01988a61682eacaf617c3`.

### 3.3 IDENT-06 — заменить acceptance на:

```
Одинаковое имя модели при расходящихся существенных параметрах не даёт вердикт compatible; расхождение векторов классифицируется как несовместимость только когда оно обнаруживается выполненной пробой (MSI недостаточен/отсутствует). Смена model-space (ревизия/размерность/preprocessing/params) ведёт к rebuild, а не к adopt (test_ident_02_msi_changes_with_every_identity_field, test_scenario_03_same_name_different_space_is_incompatible). Расхождение только connection identity (провайдер/ключ/URL/alias/quota-group) вердикт compatible не отменяет — это не смена model-space.
```

Устранено противоречие с `residual_risk`: «или векторах» заменено на условие «обнаружено выполненной пробой»; `residual_risk` остаётся как есть и теперь не конфликтует с acceptance.
Ожидаемый `contract_sha256`: `0f757f716c5a8af2d708734879cd26480b97f013ec921e1a6e4d2a5ed4c9ebe6`.

## 4. GOV-07 — снимок реестра

Снимок `plans/features/embed-identity-compat/evidence/model-swap/registry-snapshot-2026-11-27.json`, sha256 `7d3d0c296c460f7b54da275c3e4c2c4be836f58e0f8c300952b644eecdef34ea`, 997 B. Автор — Orchestrator (не я).

Что проверено независимо (сравнение с живым `plans/progress_scope.json`, чтение 2026-11-27T22:39+12):

| Поле | Снимок | Живой реестр | Совпало |
|---|---|---|---|
| `id` | `embed-identity-compat` | `embed-identity-compat` | да |
| `status` | `PENDING` | `PENDING` | да |
| `execution_state` | `active` | `active` | да |
| `queue_position` | 8 | 8 | да |
| `priority` | `P0` | `P0` | да |
| `blocked_by` | `[]` | `[]` | да |
| `updated` | `2026-11-27T22:05:00+12:00` | `2026-11-27T22:05:00+12:00` | да |
| `progress.total_required` | 70 | 70 обязательных в карте | да |
| `progress.verified_rows` | 66 | 66 `VERIFIED` | да |
| `progress.needs_evidence_rows` | 4 | 2 `REVIEW` + 2 `READY_FOR_LIVE` | да (сводно) |
| `progress.blocked_rows` | 0 | 0 (DEC-07 → duplicate, не required) | да |

**Вердикт: снимок принимается как доказательство GOV-07 без нового прогона.** Обоснование: (а) acceptance GOV-07 — процессная («задача в очереди и идёт штатным workflow»), а не продуктовая; (б) содержимое снимка я сверил поле-в-поле с авторитетным файлом; (в) снимок даёт неизменяемый пин, тогда как `progress_scope.json` меняется. Авторство Orchestrator'а не проблема сама по себе: снимок — копия файла, которую я независимо проверил, а не отчёт о собственной работе.

Ограничения:
- снимок фиксирует состояние на 22:05 (+12), а не будущее очереди; после правок карты его `note`/`progress` устареют — это нормально для пина;
- `progress.needs_evidence_rows: 4` — сводная цифра (2 `REVIEW` + 2 `READY_FOR_LIVE`), а не «4 одинаковых статуса»;
- `plans/progress_scope.json` имеет mtime позже снимка (22:20), но запись `embed-identity-compat` не изменилась (поле `updated` то же) — сверял саму запись, а не mtime файла.

Для привязки: `inspection`-запись на снимок уже есть; нужна одна `review`-запись `verdict: "Approved"` на этот аддендум. Проверено симуляцией гейта (§6).

### 4.1 Неблокирующее замечание (Orchestrator)

`source_note` записи `embed-identity-compat` в `plans/progress_scope.json` всё ещё заканчивается фразой «Задача VERIFIED» и содержит старые привязки `570e1eee`/`e4ee54f3` и счётчики 59 строк. Текущая карта: 70 обязательных, 66 `VERIFIED`, доставка на `e3467ccb7`. Это не влияет на GOV-07 (очередь и workflow на месте), но реестр противоречит карте; обновить `source_note` при применении реконсиляции.

## 5. Что осталось после этого аддендума

1. Применить §3.1–3.3 дословно и привязать три строки к этому аддендуму (одна `review`-запись `Approved` на каждую; `test`-запись на run-log с node-id уже есть).
2. `GOV-07`: привязать снимок (`inspection`) + `review` `Approved` на этот аддендум → строка может стать `VERIFIED`.
3. `ACC-13`: addendum к `report.md` (описывает снятую семантику: пауза при `insufficient`, admission по `conn`) — как в r1 §7.
4. `MODEL-SWAP-01/02`: визуальный прогон Playwright + Browser Use (desktop/mobile), без реальной смены модели.
5. После этого — `requirements_gate.py check --stage delivery --strict-evidence` на `e3467ccb7`.

## 6. Проверка формы привязки (симуляция)

Симуляция на временной копии карты (удалена): `GOV-07` + `inspection`(снимок) + `review`(`Approved`, этот аддендум) → единственная оставшаяся ошибка `GOV-07: mandatory not ['VERIFIED'] (got REVIEW)`, то есть approval и implementation evidence приняты; после перевода строки в `VERIFIED` она проходит. Для трёх строк форма записей та же, что проверена в r1 §9.1 (`test`+`review`, для `live_required` — плюс `production`).

## 7. Итог

| Строка | Вердикт r2 |
|---|---|
| IDENT-05 | **не привязывать сейчас**: ложное «проба при смене model-space»; привязывать только после дословной замены §3.1 |
| IDENT-06 | **не привязывать сейчас**: противоречие acceptance ↔ `residual_risk`; привязывать только после дословной замены §3.3 |
| CANARY-02 | **не привязывать сейчас**: то же ложное утверждение, что в IDENT-05; привязывать только после дословной замены §3.2 |
| GOV-07 | **снимок достаточен**: содержимое сверено с живым реестром, принимается как evidence; нужна `review`-запись на этот аддендум |

Ограничение честности: я проверял поведение кода и точные строки §3; итоговый текст карты после правки я не видел. Разрешение ограничено дословными строками §3 — любое отличие требует нового ревью.