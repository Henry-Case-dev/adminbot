# K6 — два реестровых пробела закрыты по существу (2026-11-28)

Роль: PM (сверка доставки, корректировка 2026-11-28). Только карты, evidence и этот отчёт.
`progress_scope.json`, `workflow_state.md`, `current_task.md`, продуктовый код и тесты не менялись;
новых прогонов тестов не выполнялось. Оба пробела взяты из
`plans/reports/delivery-reconciliation-2026-11-28.md` (категория K6, «реестровый пробел/ошибка записи»).

---

## 1. `p0-dream-loop-block-01` — минимальная честная карта

### Источник

| Поле | Значение |
|---|---|
| `source_path` | `plans/features/p0-dream-loop-block-01/source-2026-11-28.md` |
| `source_sha256` | `0b8d4618eeb4e962f1f25d353e117e1fb2567ce09acc9453db1517419384fc02` |

Снимка `plans/owner_inputs/2026-11-28-*` для этого инцидента **не существует** (проверено поиском
`728994`/`mmr`/`dream` по `plans/owner_inputs/`). Авторитетный зарегистрированный источник — feature-снимок
задачи; он же указан в `progress_scope.json` (`source_path` + `source_sha256`), поэтому карта построена
по нему, а не по выдуманному owner_inputs-файлу.

### Строки (ровно принятые и доказанные обязательства, ничего нового)

| req_id | строка источника | обязательство | статус |
|---|---|---|---|
| `DLB-INCIDENT` | 18 | тяжёлый MMR/cosine-отбор deep-sleep исполняется на asyncio loop и блокирует HTTP/Telegram — причина воспроизведена (RED на `6d97c02d8`: 4 failed, `loop_ticks=1`; probe Reviewer: INLINE `ticks=1`) | VERIFIED |
| `DLB-OFFLOOP` | 33 | отбор вынесен из loop (`asyncio.to_thread`), loop тикает: 14 тиков в тесте, 185 в probe Reviewer | VERIFIED |
| `DLB-BUDGET` | 34 | бюджет `_MMR_SELECT_TIMEOUT_SECONDS=5.0`, частичный top-by-rel, `stats["mmr_budget_exhausted"]=1`, WARNING без текстов фактов | VERIFIED |
| `DLB-IDENTITY` | 34 | выбранный набор/порядок идентичны синхронному `_mmr_select` (`same=True`, probe `identical=True`) | VERIFIED |
| `DLB-NOREGRESSION` | 32 | нет регрессии: 445 passed целевой набор, 473 passed финальный; DDL 0, флаги/LLM/маршруты не менялись | VERIFIED |

Остальные 8 строк инвентаря — `context` (заголовки, оперативный restart, числа инцидента, хост-факты).
В источнике L37 ссылается на `stack-0530.txt`, которого в каталоге задачи нет ни в одном коммите —
файл не воссоздавался, пробел зафиксирован в причине строки `L00037` и ниже.

### Идентичность ревью и деплоя

- `candidate_commit = deployed_commit = 438ad790eb998d1af6d6731be4392ea1d6179b4e` (2.58.270, фактический
  HEAD из `deploy-2.58.270.md` и `queue_note`).
- Reviewed product `e30ae12bf0a6fff5f7eac7bfaea400175dd55c52`; на релизной линии —
  `344d6126b9aeec4cc1d6b1d5c685f78e607ae50c` «byte-identical to reviewed e30ae12bf».
- Идентичность подтверждена существующими артефактами: `release-2.58.270/raw/identity.txt`
  (`index_eq_product=True`, `bytes_equal_product=True`, sha256 `e93a4aac…` для `summary_memory.py`,
  `d209eb3e…` для теста), `raw/identity-committed.txt` (`*_blob_eq_product=True`), и деплой-проверкой на
  хосте (`git rev-parse HEAD:<path>` = блобы кандидата). Исходные SHA не переписаны: они в каждом
  `observation` (`produced_on`).
- `verdict` в карте — `Approved` (словарь гейта); буквальный вердикт артефакта
  `VERDICT: APPROVED_FOR_RELEASE_PREPARATION` сохранён в observation.

### Восстановление релизного evidence

`plans/features/p0-dream-loop-block-01/evidence/release-2.58.270/` был закоммичен на релизной ветке
(`63f6d4422`, `438ad790e`, `ba757f423`) и отсутствовал в каноническом planning-checkout. Файлы
восстановлены побайтово из `ba757f423` — 25 файлов, sha256 сверены с коммитом, расхождений **0**.
Это перенос существующих доказательств, а не новые проверки.

### Гейты (полный вывод — `evidence/delivery-receipt-2026-11-28.txt`)

```
delivery: engineering_delivery=PASS, acceptance=RUN_RELEASE_GATE, deferred_req_ids=[]
          stage=delivery inventory=8 manual=5 scoped=5 errors=0
          delivery_receipt_v1=... (kind=deployment, candidate=deployed=438ad790e…)
release:  stage=release inventory=8 manual=5 scoped=5 errors=0
```

`acceptance=RUN_RELEASE_GATE` (нет отложенных строк) — поэтому дополнительно прогнан `--stage release`,
он зелёный: обязательные строки полностью приняты, отложенных future-proof нет.

### Что даст регистрация (проверено симуляцией, не правкой реестра)

Копия `progress_scope.json` с добавленными `maps` + `delivery_gate_ref` для этой задачи, запущенная
`workflow_progress.py --require-queue --json` из канонического корня: задача попадает в
`engineering_delivery.certified_task_ids`, исчезает из `unmapped_tasks` и из
`reconcile_task_ids` (`done` 6, `unmapped_tasks: []`). Временный файл скоупа удалён.

Предлагаемая дельта реестра (применяет Orchestrator):

```json
{
  "id": "p0-dream-loop-block-01",
  "maps": ["plans/features/p0-dream-loop-block-01/requirements-map.json"],
  "delivery_gate_ref": "plans/features/p0-dream-loop-block-01/evidence/delivery-receipt-2026-11-28.txt"
}
```

`coverage_complete: true` уже стоит и остаётся верным; статус/`execution_state` не меняются.

---

## 2. `reply-context-integrity-rci` — решение по идентичности записано

### Решение

`identity_decision_2026_11_28.kind = registration_alias_without_own_delivery`.

Задача — **регистрация среза без собственной доставки**. Owner input 2026-11-07 менял два существующих
эпика и не создавал нового; отдельный id понадобился только потому, что похожий id
`evol-reply-context-integrity-01` занят 285-строчным эпиком. Записи не слиты, строки не удалены,
статусы и хеши не переписаны.

### Проверенные факты (git, 2026-11-28)

- `git branch -a --contains 1703ff46c` → только `fix/factcheck-ambiguous-context`.
- `git merge-base --is-ancestor 1703ff46c release/2.58.162` → **false** (2.58.162: deployed `8af1b10a`,
  rollback `a563ee31`).
- `git merge-base --is-ancestor 428259e2 master` → **true**: порт живёт только в planning-линии.
- Ни одна проверенная релизная ветка не содержит фикс ⇒ **доставки в прод нет**, `deployed_commit`
  остаётся пустым. `VERIFIED` в реестре описывает реконструкцию прод-кейса и инженерное доказательство
  порта, а не выпуск.

### Владение второй частью задания

Строки 10-22 того же owner input (чистая публикация FactCheck) уже принадлежат
`factcheck-clean-publication` — строки `FCP-01..07` в
`plans/features/factcheck-clean-publication/requirements-map.json`, статус **PENDING (0/19)**.
В карте RCI эти 7 строк инвентаря переведены из безликого `context` в `duplicate` с
`covered_by {task_id, map, req_ids}`; владение теперь явное, доставка нигде не заявлена.
Строки 1-8 инвентаря получили `linked_req_ids` на `RCI-01..06`.

### `delivery_kind` намеренно НЕ выставлен в `non_deployment`

Причины (записаны в карте): RCI-01 несёт реальное live-требование (production trace), а независимое
Reviewer-одобрение не сохранено артефактом. `--non-deployment` пришлось бы выдать только через отказ от
live-требования и подмену доказательств. Честное состояние — «alias без собственной доставки»:
delivery-receipt для этого id не заявляется и не подделывается.

### Что осталось непривязанным (честно)

1. `RCI-06.evidence[2]` — единственная запись без `type`/`artifact_path`: её `ref` указывает на саму карту
   (циклическая ссылка). Всего размечено 21 из 22 записей; циклическая оставлена как есть.
2. Независимого Reviewer-артефакта для `428259e2`/`1703ff46c` в репозитории **нет** (проверено
   2026-11-28) — заявление RCI-05 «независимая проверка» не подтверждено файлом.
3. Поведение RCI-фикса отсутствует в проде; если оно ещё нужно — требуется реальный релиз под
   провайдерской задачей.
4. `artifact_sha256` записей относятся к блобам `428259e2`/`a563ee31`; planning-checkout ушёл вперёд,
   поэтому строгий гейт потребует сверки перед любым receipt (хеши не переписаны, добавлены
   `artifact_sha256_note`).

---

## 3. Контрольные sha256 (после правок)

| Файл | sha256 |
|---|---|
| `plans/features/p0-dream-loop-block-01/requirements-map.json` | `37d08a7786add677b343da3274fefdb25b6c7f81eafce6f9315834bb2f841e0f` |
| `plans/features/p0-dream-loop-block-01/evidence/delivery-receipt-2026-11-28.txt` | `65087178b4d41856bce89f9936fbc2392d4bec01c5de1b04bc9f4952ac957f93` |
| `plans/features/evol-reply-context-integrity/requirements-map.json` | `a5c2a691482127fdefdd957c7a6ef683361015e0b0c0f4f67b092df9b87e2de1` |
| `plans/features/p0-dream-loop-block-01/source-2026-11-28.md` | `0b8d4618eeb4e962f1f25d353e117e1fb2567ce09acc9453db1517419384fc02` |

## 4. Границы работы

- Не менялись: продуктовый код, тесты, `plans/progress_scope.json`, `plans/workflow_state.md`,
  `plans/current_task.md`.
- Новых прогонов тестов не было; использованы существующие RED/GREEN-артефакты и `review-r1`.
- Пробелы не «позеленены»: там, где доказательства нет, оно названо отсутствующим.
