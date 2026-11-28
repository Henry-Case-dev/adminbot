# Сверка учёта доставки: 25 задач «на сверку» — фактическое состояние

Дата: 2026-11-28. Поручение: `plans/owner_inputs/2026-11-28-delivery-reconciliation-and-release-overhead.md` §1.
Роль: read-only сверка по уже существующим доказательствам. Не новая приёмка, не новое исследование реализации,
не правки продукта, карт, `progress_scope.json`, `workflow_state.md`, `plans/current_task.md`.

## 0. Что именно проверялось и чем

Список задач взят не из отчёта, а из фактического вывода инструмента
(`python <OPENCODE_CONFIG>/tools/workflow_progress.py --scope-file plans\progress_scope.json --require-queue --json`,
поле `engineering_delivery.reconcile_task_ids`): **25 идентификаторов**, `certified_task_ids` = 4,
`optional_observation_task_ids` = 5 (пересекаются с 25).

Использованные read-only средства:

- `workflow_progress.py --require-queue --json` — источник списка 25 и метрик 4/26/25/39;
- `requirements_gate.py check --stage delivery --strict-evidence --repo .` по каждой карте (только печать, ничего не пишет);
- `requirements_gate.py check --stage release --strict-evidence --repo .` по каждой карте (для отделения «гейт релиза уже
  проходил» от «проходила ли доставка»);
- собственный разбор карт через функции самого гейта (`bound_evidence`, `valid_proofs`, `independent_approval`) — точные
  счётчики строк, а не обрезанный вывод «первые 50 ошибок»;
- `git cat-file`/`git ls-tree`/`git merge-base`: существование SHA, версия `APP_VERSION` на коммите, наличие файла-артефакта
  в дереве `HEAD` (линия планирования), в коммите деплоя карты и в текущем проде `3a78484b9` (2.58.271);
- `sha256` файлов в рабочем дереве и blob-хэши в конкретных коммитах.

Ни одного нового теста, прогона набора, деплоя или правки не выполнялось.

## 1. Как инструмент понимает «доставлено» (причина, по которой 25 задач «висят»)

Сертификация в `workflow_progress.audit_delivery_receipts` — это не статус задачи, а проверка receipt-файла
`delivery_gate_ref` с machine-checkable строками `delivery_receipt_v1=`, где для **каждой обязательной строки карты**
должны одновременно сойтись:

1. `delivery_receipt_v1=` строка на каждую карту задачи, с хэшами входов (`inputs`), совпадающими с текущими файлами;
2. `candidate` в receipt = `candidate_commit` карты и = `deployed_commit` карты (для `kind=deployment`);
3. у каждой required-строки есть **candidate-bound** доказательство с существующим в репозитории `artifact_path`;
4. среди этих доказательств есть `type=review` + `verdict∈Approved…` + `reviewer_role=Reviewer` и отдельно
   `type∈{unit,integration,e2e,live,production,ui,provider,test,manual,static,inspection,contract,smoke}`;
5. `delivery_evidence` карты содержит `type=production` с `candidate_commit=deployed_commit=deployed`.

Факт: **из 25 задач `delivery_gate_ref` есть только у `smart-corrective-01`**, и этот receipt — рукописный
(`plans/features/smart-corrective-01/evidence/gates/delivery-2.58.207-8e68e48b.txt`, sha256
`503d368ffbc354d6c7977744eacc3e399bec817d0bbe67d17e33053fcf5f2421`): в нём есть `engineering_delivery=PASS`, но
**ноль** строк `delivery_receipt_v1=`, а в той же строке `stage=delivery … errors=5`. Такой файл не может сертифицировать
ничего (см. §6, противоречие П-1).

Вывод: 25 задач — это не 25 «недоделанных функций», а **25 отсутствующих/непригодных delivery-receipt'ов**. Ниже — что
именно мешает в каждом случае.

## 2. Пять системных фактов (действуют на большинство задач)

**С-1. Карты эпохи release-гейта не содержат типизированных доказательств.** В картах октября–ноября evidence-записи
заведены как `ref` + `observation` (иногда с `artifact_path`/`artifact_sha256`), но без `type`, `verdict`,
`reviewer_role`. Delivery-гейт требует именно типизированные candidate-bound review + impl. Примеры масштаба:
`cfg` — 617 записей, из них 0 с `verdict`, 71 вообще без `type`; `p0-history-analysis` — 249 записей `review` без
`verdict`; `meme-pipeline-refactor-01` — 198 таких записей; `p0-init-meme-ux-diag` — 302 записи, 3 с `verdict`
(отсюда 111 строк «нет reviewer approval» при 114/114 проходящих impl).

**С-2. Карты фиксировали «код-кандидат», а гейт требует «= деплой-SHA».** В 8 картах `candidate_commit` — коммит
продуктового кода, `deployed_commit` — релизный bump-коммит, и гейт падает на `deployed commit missing or differs`.
Проверено: `candidate` является предком `deployed` у `samples-ux` (3 коммита), `asap5-multimodal` (1),
`post-asap5-corrective` (4), `p0-admin-cache-toggle-save` (1), `meme-pipeline-refactor-01` (2),
`p0-history-analysis` (304), `epic-prompt-versioning-ux-01` (8-символьные короткие SHA: `cd17ec91` / `f4a44167`).
У `win-glass-hotfix` кандидат `0ca661fe` вообще не содержится в изолированном релизе `95526863` (2.58.85) — перенос был
семантическим (`d637cfe9`), зато `0ca661fe` является предком текущего прода `3a78484b9`.

**С-3. Дерево планирования и дерево деплоя разошлись.** `master` (канон планирования, `42cb239eb`) содержит актуальные
`plans/`, но продуктовое дерево `APP_VERSION = 2.58.111`; прод `3a78484b9` (2.58.271) содержит продуктовый код и
замороженную старую копию `plans/`. Поэтому один `--repo` физически не может проверить все записанные пути:
- `plans/features/pemsoc-one-reaction/impl.md` и `release-258128.md` есть в `dcaca75b` и в `3a78484b9`, но **никогда не
  попадали в master**;
- `plans/features/p0-meme-image-only/{reports/review.md,deploy-2.58.150.md}` есть только в прод-дереве;
- `plans/features/prompt-versioning-ux/**` (23 пути) есть только в прод-дереве;
- наоборот, `plans/features/speech-applicability-core-ux-01/evidence/release-2.58.262/review-r1/review-r1.md` есть только
  в master (в `c0db22aa9` и в `3a78484b9` его нет).

**С-4. Байтовые хэши продуктовых файлов не переживают последующие релизы.** В `meme-pipeline-refactor-01` даже на самом
`deployed_commit bd0f38ed` совпадают 586 из 797 записанных sha, 207 расходятся (например
`services/meme_initiative.py`: записано `b540a59d…`, на коммите `9421f8d1…`). Аналогично `samples-ux`,
`post-asap5-corrective`, `asap5-multimodal`, `p0-meme-image-only`. Модель «sha256 файла в рабочем дереве» к историческим
доказательствам не применяется ретроспективно без пере-базирования хэшей.

**С-5. У 16 из 25 задач в реестре нет `title`, у 12 из 25 — нет `queue_position`/`priority`.** Это исторические записи
(они не входят в 39 активных позиций очереди). Дублей `P0-CORRECTIVE` в реестре нет: id уникальны, у
`smart-corrective-01` и `post-asap5-corrective` разные id, источники и карты.

## 3. Классификация 25 задач

Категории (мои обозначения, соответствуют заданию):

- **K1 DELIVERED-STALE** — реализовано/проверено/выложено, доказательства есть, в реестре не хватает только
  receipt-полей; гейт доставки проходит на существующей карте (или после одной ссылки).
- **K2 DELIVERED-STALE-MAP** — выложено, но карта не даёт сертифицировать: нужна миграция метаданных доказательств
  (не новый инженерный прогон).
- **K3 UNDELIVERED** — есть реально не закрытый объём работ.
- **K4 UNDELIVERED-REAL-BLOCKER** — внешний/технический блокер.
- **K5 OPTIONAL-OBSERVATION** — необязательное наблюдение.
- **K6 REGISTRY-ERROR** — ошибочная/неполная учётная строка.

Столбец «gate»: `D` — результат `--stage delivery`, `R` — `--stage release` на существующей карте (rc и число ошибок);
`ok/rows` — строки, полностью проходящие delivery-проверку по моему точному пересчёту.

| # | id | Кат. | Доказательство доставки (версия @ SHA; артефакт; sha256) | gate | Минимальное действие в реестре/карте |
|---|----|------|----------------------------------------------------------|------|--------------------------------------|
| 1 | `speech-applicability-core-ux-01` | K2 | 2.58.262 @ `c0db22aa9`; `…/evidence/release-2.58.262/deploy-2.58.262.md` `08664736eee24fcf01863c82f2726a11d580be1831fa1ec0b8a7902f1275b6af`; `gate-release.txt` `774369817c8f5673…` | D rc1 44+46; R rc0 обе карты | 36 строкам (58) и 41 (59) нужен typed impl-proof, 8+5 — candidate-bound review; затем один receipt на 2 карты → `delivery_gate_ref`, `engineering_closed_at` |
| 2 | `llm-vision-scheduler-p0` | K2 | 2.58.260 @ `7b68bd25`; `…/evidence/release-2.58.227/deploy-2.58.227.md` `4df88b372a04681c10eb42191e6b92335b272631c60cbb5b75bbe3773682cba5` | D rc1 68; R rc1 67; 0/67 | 65 строк привязаны к `642fa3cd`/`c8cf54c1` — `reuse_on_metadata`+`contract_sha256` или rebind; `LVS-OUT-05` PENDING (итоговая строка) → READY_FOR_LIVE с approved wait либо VERIFIED после live; затем receipt |
| 3 | `smart-corrective-01` | K2 | 2.58.203 @ `c97c06e4`, 2.58.207 @ `8e68e48b`; `…/release-evidence/2.58.203/deploy.md` `1f6d3c9e4a404341b090c0de6d07e39742cf304197d9c8355778d7aa983afecc` | D rc0 (карта 1, 384/384) + 4 строки (карта 2); R rc1 22+5 (только RFL) | привязать доказательства к `SC-P0-LIVE-01..04`; пересобрать ОДИН receipt реальным гейтом (текущий рукописный не годится) → `delivery_gate_ref` |
| 4 | `cfg-01-07` | K2 | 2.58.129 @ `79ec3726`; `plans/features/cfg/cfg-final-report.md` `3a9bea0dae455129cc59f1ab4f9f595ad0dc5f8f0aafe200cac6639bba08be15` | D rc1 252; R rc1 247; 0/247 | 245 строк привязаны к `d860a529` (reuse/rebind); 0 типизированных review в 617 записях; вернуть в planning-дерево 2 файла, существующих в `79ec3726`/проде (`evidence/release-258129.md`, `evidence/cover-style-json-fix.md`) |
| 5 | `win-glass-hotfix` | K2 | 2.58.85 @ `95526863` (изолированный релиз), кандидат `0ca661fe` ∈ прод; `release-2.58.85-report.md` `a950208f865e166f88b6c3c86a54836dd0a10c15937754b9b4b2b6b9a82376e7` | D rc1 42; R rc1 2; 0/23 | зафиксировать в карте отношение «кандидат ≠ релизный SHA изолированного релиза»; типизировать review из `review-wg.md`; 15 строкам — impl-proof; `delivery_evidence` из `evidence/release/deploy-run.txt`+`postdeploy_probe.json` |
| 6 | `p0-save-init-ux` | K2 | 2.58.90 @ `3b02366e`; `…/evidence/release-25890/deploy-run-summary.md` `e291d1bbb8ae83a8e06839bab05f8c6391661fd48385b575e356d86c287b4007` | D rc1 30; R rc0; 0/29 (impl 29/29) | добавить typed review во все 29 строк из `review-release-25890.md`; `delivery_evidence` → receipt |
| 7 | `p0-vision-universal` | K2 | 2.58.95 @ `113f3a62`; `…/evidence/release-25895/deploy/deploy-summary.md` `3600c7c95f7c4385…`; `release-25895-report.md` `30b3abd9462d772a…` | D rc1 33; R rc1 26; 0/32 | 26 строк привязаны к другому коммиту (reuse/rebind), 6 — review; затем receipt |
| 8 | `add-tr-2026-10-19` | K2 | 2.58.108 @ `be60041f`; `…/release-258108/deploy.md` `f848212d77d98e04e97ca03c3fad8414bb6f1719a9c9588876e0b5177b97b004` | D rc1 63; R rc1 57; 0/58 | 53 строки reuse/rebind, 5 — review; 4 live-строки (`ADTR-POSTGEN-OFF/ON/DEDUP`, `ADTR-VERIFY-DOD3`) требуют честного решения по `live_required` (прецедент NEXT-02) или live-доказательства |
| 9 | `samples-ux` | K2 | 2.58.100 @ `acc285d7` (кандидат `27b1165a` — предок); `…/evidence/release/deploy.md` `1c12cad7327da1c3be3c42d85bb02d973db412ef0c2ea6481c10b20d30381159` | D rc1 88; R rc1 12; 0/64 | 53 строки — typed review из `evidence/review-samples-ux.md`; 11 строк — расхождение sha продуктовых файлов (`tests/test_samples_categories.py` и др.) и отсутствующие в master `evidence/build/*` → пере-базирование или контрактное доказательство |
| 10 | `pemsoc-one-reaction` | K2 | 2.58.128 @ `dcaca75b`; `release-258128.md` @ `dcaca75b` sha256 `c103ba8260d16c4683bdb3bfed1f580f43de82d3fa7036055c071ab813209cca` | D rc1 13; R rc1 12; 0/4 | карта без inventory (0 items, 7 строк источника не размечены, `req_id`-строки без `artifact_path`/`type`): разметить источник, проставить `artifact_path`+`type` для 4 строк, перенести `impl.md`+`release-258128.md` в planning-дерево |
| 11 | `p0-delta-analysis` | K2 | 2.58.134 @ `076f7391`; `…/evidence/impl.md` `43934fd093fdeee5aa7fbfb7faccab29b8001f6ea41ba20755f02b2242aabd8d` | D rc1 281; R rc1 31; 0/133 | 102 строки — review, 85 — impl, 31 — artifact; 76 ссылок на `evidence/live-scenarios.md` и 1 на `tests/test_p0_delta_depth_instruction.py` отсутствуют в master, но есть в `076f7391`/проде → импорт + типизация + пере-базирование sha |
| 12 | `asap5-multimodal` | K2 | 2.58.135 @ `05c408f6` (кандидат `00a20622` — предок); `release-258135/deploy.md` `4bc3fc72180f3504ecf1e5bfe170d1fe86ea6c098b7036461d783e06b6a9adf9` | D rc1 175; R rc1 5; 0/157 | 153 строки — review, 8 — impl; 2 ссылки указывают на логи, которых **никогда не было в git** (`w1-nostalgia-tests.log`, `w1-nostalgia-seams.log`) → заменить на существующий `evidence/w1-nostalgia.md` |
| 13 | `post-asap5-corrective` | K2 | 2.58.136 @ `6d08c511` (кандидат `dec28b99` — предок); `evidence/live-reprobe-258136.md` `e2490bb0651cd545311a331516a89cd23a1ea57419b07a35c1df0f324719aa23` | D rc1 47; R rc1 10; 0/27 | 19 строк — review, 1 — impl; 12 строк ссылаются на `tests/test_post_asap5_w1_writer_core.py`, чей sha расходится уже на `6d08c511` → пере-базирование/rebind |
| 14 | `p0-admin-cache-toggle-save` | K2 | 2.58.140 @ `5c8bf35d`; `…/evidence/deploy-258140.md` `022da02bc9f6ccd4fc0a46e4eea80ce6d174a66cbfcdd2242908fa46f25597ca` | D rc1 7; R rc1 1; 0/5 (impl 5/5) | типизировать review из `evidence/review.md` (5 строк) + `delivery_evidence`; зафиксировать `candidate`/`deployed` по конвенции |
| 15 | `p0-history-analysis` | K2 | 2.58.141 @ `5346ee76` (кандидат `0b8dfe6a` — предок на 304 коммита); `evidence/deploy-old-vps.md` `19ef03389997e5720edd7fa96383b0ca251e5330fb03aea465194f94f3edeb4a` | D rc1 235; R rc1 1; 0/125 | 125 строк — только `review`-записи без `verdict`; 108 — без impl; выбрать конвенцию candidate/deployed и добавить impl-доказательство |
| 16 | `p0-meme-image-only` | K2 | 2.58.150 @ `345a2ed7` (в текущую прод-линию не входит); `deploy-2.58.150.md` @ `3a78484b9` sha256 `05e73f7e6d413b134a89228baeeb96d35c756c644ca6b2c04fa45e0514e00d2b` | D rc1 34; R rc1 11; 0/11 | импортировать release-дерево (`reports/review.md`, `deploy-2.58.150.md`), типизировать 11 review, пере-базировать sha продуктовых файлов; зафиксировать, что релиз был изолированным (2.58.150) |
| 17 | `meme-pipeline-refactor-01` | K2 | 2.58.151 @ `bd0f38ed` (кандидат `092734a6` — предок); `…/reports/w-p8-review.md` `b1bd6a4f4a20871736cf390cdc4590070da056a0196684409cd364b5e6caba15` | D rc1 490; R rc1 165; 0/164 | 162 строки: 207/797 sha расходятся даже на `bd0f38ed`; 198 review-записей без `verdict`; 2 строки привязаны к другому коммиту. Самая объёмная миграция |
| 18 | `epic-prompt-versioning-ux-01` | K2 | 2.58.155 @ `f4a44167` (в карте короткие SHA); 0/58; артефакты `plans/features/prompt-versioning-ux/**` есть только в прод-дереве (`pv-s4-review.md` @ `3a78484b9` `c4d7c5053bbce695…`) | D rc1 70; R rc1 49; 0/58 | нормализовать `candidate_commit`/`deployed_commit` до полных SHA; 48 строк reuse/rebind; 68 review-записей типизировать; импортировать `prompt-versioning-ux` evidence |
| 19 | `reply-context-integrity-rci` | K6 | `deployed_commit=""`; 6 строк VERIFIED с code+test sha, но без `type`/`artifact_path`; `case-trace.md` `d4aa89c0572c95ba88ce4e37a159f0b694bf6130f5b9ac497780207263fe7d65` | D rc1 23; R rc1 10; 0/6 | строка — не самостоятельная поставка: в `queue_note` прямо сказано «исполнено внутри двух эпиков». Решение идентичности: свернуть 6 строк в карту эпика-поставщика либо пометить как регистрацию без собственной доставки; вычистить 12 строк-источников без `req_id`/`disposition` (status PENDING) |
| 20 | `p0-init-meme-ux-diag` | K2 | 2.58.197 @ `25876167`; `…/evidence/pb-llm/controlled-25876167.md` `2b8c48e79f274bac6bfeff23a0ce2f84c6a1109ecddd9d866699dc3a07458612` | D rc1 112; R rc0; 3/114 | impl проходят 114/114; не хватает только typed review в 111 строках — артефакты есть (`evidence/closure-train/review-3b1c4ba9.md`, `final-train/review-*`, `pb-llm/review-controlled-25876167.md`); добавить `delivery_evidence` |
| 21 | `p0-history-coverage-temporal-egress-01` | **K3** | 2.58.226 @ `1cc019ad`; `…/evidence/release-2.58.226/deploy-2.58.226.md` `c2dadc25895f0292ff1d6bc19b26691a46158a7c53ce95599af83b9ec2344af9` | D rc1 4; R rc1 4; 33/37 | 4 строки `REVIEW`: `HC-ACC-NO-OBJECTIVITY`, `HC-ACC-PAIRED`, `HC-ACC-HISTORY`, `HC-ACC-FREE-SPEECH`. В их evidence записано: реальный Writer-текст не прогонялся из-за LLM HTTP 402. Нужен **один ограниченный real-text ACCEPT-прогон + вердикт Reviewer** (или Reviewer-approved перевод в READY_FOR_LIVE с nonblocking wait) |
| 22 | `p0-embed-503-failover` | K2 | 2.58.230 @ `d86bf66d`; `…/evidence/release-2.58.230/deploy-2.58.230.md` `d60d5aed3a63c965d794b73b2d308c7574517cfa202d7f3704276110a2af9db1` | D rc1 1; R rc0; 12/13 | одна строка `E503-REPORT-01` без typed review → привязать существующий review-артефакт, затем receipt |
| 23 | `p0-fts-index-integrity-01` | **K1** | 2.58.261 fix @ `f0dc7d878`, в проде с 2.58.262 @ `c0db22aa9`; `…/evidence/release-2.58.261/postdeploy-2.58.261.md` `f493aff9ab011cbaa03c8da97357ebd6ae694b876993cf9f9a9f432fef7fb744` | D rc1 **1** (только «нет deployment-доказательства»); R rc0; 10/10 | добавить в карту `delivery_evidence` (`type=production`, `candidate=deployed=c0db22aa9`, `artifact_path` на `postdeploy-2.58.261.md` + sha) → гейт проходит → `delivery_gate_ref`, `engineering_closed_at` |
| 24 | `p0-row-media-marker-nameerror-01` | K2 | 2.58.262 @ `c0db22aa9`; `…/evidence/2026-11-28/gate-release.txt` `86dedb697a2093267f6b891b98a61398de45583fdf164e21aea341a92b838b19` (+ `deploy-2.58.262.md` `08664736…`) | D rc1 2; R rc0; 6/8 | `RMM-06` — impl-proof, `RMM-07` — typed review; затем receipt |
| 25 | `p0-dream-loop-block-01` | K6 | 2.58.270 @ `438ad790e` (предок прода); `…/evidence/fix-2026-11-28/review-r1/review-r1.md` `4abee23f31b777af5f3abcbc8c6ca72dbfd50a3b7995d93cce1c4c5df6ef660a` | нет карты | `maps: []` при `coverage_complete: true`; `workflow_progress` показывает задачу в `unmapped_tasks`. Решение: собрать карту из `source-2026-11-28.md` + `implementation.md` + `review-r1.md` + deploy-доказательства 2.58.270, либо снять `coverage_complete` и зарегистрировать как unmapped |

## 4. Итоговые счётчики

| Категория | Кол-во | Задачи |
|---|---|---|
| K1 DELIVERED-STALE (только поля реестра/receipt) | **1** | `p0-fts-index-integrity-01` |
| K2 DELIVERED-STALE-MAP (миграция метаданных доказательств) | **21** | 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,20,22,24 |
| K3 UNDELIVERED (реальная работа) | **1** | `p0-history-coverage-temporal-egress-01` |
| K4 UNDELIVERED-REAL-BLOCKER | **0** | — |
| K5 OPTIONAL-OBSERVATION | **0** | см. ниже |
| K6 REGISTRY-ERROR | **2** | `reply-context-integrity-rci`, `p0-dream-loop-block-01` |
| **Всего** | **25** | |

Про K5: инструмент относит к `optional_observation_task_ids` 5 задач (`cfg-01-07`, `win-glass-hotfix`,
`p0-vision-universal`, `add-tr-2026-10-19`, `samples-ux`) — из-за необязательных `owner_optional` строк внутри них. Но у
всех пяти одновременно есть инженерный учётный разрыв (см. таблицу), поэтому ни одна из них не является «только
наблюдением». Отдельных задач, где необязательное наблюдение — единственное, что осталось, среди 25 нет.

Доставка по существу: у 23 из 25 в карте есть `deployed_commit`, и этот коммит существует в git. У 21 он является
предком текущей прод-линии `3a78484b9` (2.58.271). Два исключения по SHA-родству — `p0-meme-image-only` (2.58.150) и
`win-glass-hotfix` (2.58.85): это изолированные релизы, которые выкладывались на тогдашний прод; у `win-glass` кандидат
`0ca661fe` при этом входит в текущую линию, у `p0-meme-image-only` в текущей линии присутствует область (тест и модули
есть в `3a78484b9`, содержимое изменено последующими релизами). У `reply-context-integrity-rci` `deployed_commit` пуст,
у `p0-dream-loop-block-01` карты нет вовсе.

## 5. Задачи, где нужен НОВЫЙ инженерный шаг

1. **`p0-history-coverage-temporal-egress-01`** — единственная задача с реально не закрытым объёмом: 4 строки P0-ACCEPT
   (`HC-ACC-*`) в статусе REVIEW. Записанная причина — внешний отказ провайдера (LLM HTTP 402) на момент приёмки; на
   сегодняшний день работа LLM в проде подтверждается последующими релизами, но текущее состояние лимита я не проверял.
   Нужен один ограниченный real-text прогон Writer + независимый вердикт Reviewer, либо Reviewer-approved перевод этих
   строк в READY_FOR_LIVE с nonblocking wait (существующий механизм). Это не «блокер», а обычная работа агентов.
2. **`llm-vision-scheduler-p0`** — код и деплой есть (2.58.260 @ `7b68bd25`); 33 строки READY_FOR_LIVE с approved wait и
   одна итоговая строка `LVS-OUT-05` в PENDING. Закрытие итоговой строки требует реальных live-наблюдений. Это
   наблюдение, которое ведут агенты, а не новая реализация; оно не должно удерживать инженерное закрытие.
3. **`smart-corrective-01`** — 4 отложенные live-строки (`SC-P0-LIVE-01..04`) — тот же класс: наблюдения агентов, не
   инженерия.

Больше нигде нового инженерного шага не требуется: остальные 22 задачи — учёт и метаданные доказательств.

## 6. Противоречия в доказательствах (обе ссылки)

**П-1. `smart-corrective-01`.** Receipt `…/evidence/gates/delivery-2.58.207-8e68e48b.txt` одновременно утверждает
`engineering_delivery=PASS` и `stage=delivery … errors=5`, не содержит строк `delivery_receipt_v1=` и не содержит хэшей
входов. Фактический прогон сегодня: карта 1 — rc0 (384/384), карта 2 — 4 ошибки (`SC-P0-LIVE-01..04` без evidence),
итого rc1. Вывод: рукописный receipt недействителен, нужен реальный.

**П-2. Семантика гейтов.** `speech-applicability-core-ux-01`, `p0-save-init-ux`, `p0-init-meme-ux-diag`,
`p0-embed-503-failover`, `p0-fts-index-integrity-01`, `p0-row-media-marker-nameerror-01` проходят `--stage release`
(rc0), но не проходят `--stage delivery`. Это не противоречие продукта: release-гейт не требует независимого approval по
каждой строке, delivery-гейт требует. Формулировка «гейт релиза EXIT 0» в старых `queue_note` не означает сертификации
доставки.

**П-3. `p0-meme-image-only` / `win-glass-hotfix`.** `deployed_commit` карты (`345a2ed7` / `95526863`) не является предком
текущего прода, при этом `win-glass`-кандидат `0ca661fe` входит в прод, а область `p0-meme-image-only` присутствует в
прод-дереве. Читать `deployed_commit` как «доставлено в текущую линию» нельзя — это исторические изолированные релизы.

**П-4. `pemsoc-one-reaction`, `p0-meme-image-only`, `epic-prompt-versioning-ux-01`.** Артефакты, на которые ссылается
карта, существуют в релизном/прод-дереве, но отсутствуют в каноническом planning-дереве (и наоборот — review-артефакт
`speech-applicability` есть только в planning-дереве). Один `--repo` не покрывает оба дерева.

**П-5. `p0-fts-index-integrity-01` и `p0-row-media-marker-nameerror-01`.** `source_path` указывает на evidence другой
задачи (`…/fc-trust-01/evidence/release-2.58.259/postdeploy-2.58.259.md` и
`…/p0-fts-index-integrity-01/evidence/release-2.58.261/postdeploy-2.58.261.md`). Формально это производный источник
(дефект найден в postdeploy), но провенанс в реестре читается неоднозначно.

**П-6. Метрики отчёта.** «engineering delivery 4/65» и «registry-certified 26/65» — не противоречие: первое считает
receipt'ы, второе — статус задачи. Расхождение целиком объясняется §1–§2.

## 7. Чего в этой сверке НЕ делалось

- не менялись продукт, карты, `progress_scope.json`, `workflow_state.md`, `plans/current_task.md`;
- не создавались новые задачи, эпики, гейты, наблюдения;
- не выполнялись тесты, live-проверки, деплои; единственные запуски — read-only `requirements_gate.py check`,
  `workflow_progress.py` и git-чтение;
- ни одна задача не переведена в VERIFIED и ни одна доставка не аннулирована из-за нового HEAD, версии или отчёта.

## 8. Что из этого следует для реестра (наблюдение, не решение)

Механическая часть («дописать `delivery_gate_ref`/`engineering_closed_at`») закрывает **1 задачу из 25**. Для 21 задачи
требуется миграция метаданных доказательств в картах: привести `type`/`verdict`/`reviewer_role`/`artifact_path` к
требованиям delivery-гейта по уже существующим review- и deploy-артефактам, привязать доказательства к деплой-SHA и
разрешить расхождения sha продуктовых файлов. Это учётная, а не инженерная работа, но её объём — около 1 400 строк из
1 925 обязательных во всех 25 картах (сейчас полностью проходят 503), и она упирается в три системных препятствия из
§2 (С-1…С-3), которые одним «дозаполнением полей» не решаются: нужно либо расширить модель receipt'а на историческое
доказательство (проверка артефакта в коммите его создания), либо принять отдельное правило сертификации для карт до
введения receipt'ов. Это выбор уровня Orchestrator/владельца, а не PM-правка метаданных; в этой сверке он не принимался.
