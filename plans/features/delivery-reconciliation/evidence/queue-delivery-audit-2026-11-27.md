# Аудит фактической доставки и приоритетов по всей очереди (2026-11-27)

Роль: **PM, read-only**. Прямое указание владельца 2026-11-27.
Карты, `progress_scope.json`, `workflow_state.md`, код и production **не изменялись**.
Единственная запись — этот файл. Деплоев, перезапусков, сообщений в чаты не было;
production не опрашивался (использованы только существующие evidence-артефакты в репозитории).

## 0. Каноника и точка отсчёта

| Что | Значение |
|---|---|
| Планировочный checkout | `C:\Code\Python\adminbot`, ветка `master`, HEAD `c553e4ff25` |
| Production | `2.58.257` @ `9516c912554bb1062f62a63b6689f418c1cb5425`; health local+public 200, `NRestarts=0`, schema v49, DDL 0, backup keep=2 — `plans/features/fc-trust-01/evidence/release-2.58.257/deploy-2.58.257.md` |
| Реестр | `plans/progress_scope.json`: 61 задача, 20 VERIFIED, 34 PENDING, 6 WAITING_EXTERNAL, 1 BUILDING; 41 запись в `engineering_queue` |
| Статусы строк | 5185 VERIFIED / 45 REVIEW / 157 READY_FOR_LIVE / 2141 PENDING / 8 FAILED; требования 5185/7536; слайсы 370/627 |
| `engineering_delivery` | **0/61**, `certified_task_ids=[]`, `reconcile_task_ids` — 24 задачи, `external_evidence_task_ids=[]` |
| Очередь | `queue_registration_complete=true`, issues 0; позиции 3…52 (свободны 1, 2, 4, 46) |
| Линия продукта | release-ветви и общий prod-граф `9516c9125`; `master` — планирование/интеграция, не рантайм |

Системная причина нуля: ни один сохранённый gate-артефакт не содержит строки `delivery_receipt_v1=`,
поэтому `workflow_progress.py` не может сертифицировать ни одну задачу (единственный
`delivery_gate_ref`-файл на 24 задачи — `voice-transcription-recovery-01/evidence/release-2.58.216/delivery-gate-2.58.216.txt`,
и он в формате до v3.5.6).

## 1. Метод (воспроизводимо, без прогонов тестов)

Для каждой карты 24 задач запускался **read-only** строгий гейт доставки на текущем содержимом карт:

```
.venv\Scripts\python.exe <OPENCODE_CONFIG>\tools\requirements_gate.py check \
  --map <map> --stage delivery --candidate <map.candidate_commit> \
  --deployed-commit <map.deployed_commit> --repo C:\Code\Python\adminbot --strict-evidence
```

Дополнительно: сверка родословной (`git merge-base --is-ancestor <sha> 9516c9125`),
наличие deploy-evidence, упоминающего фактический SHA, проверка `artifact_path`/`artifact_sha256`
по каждой строке, наличие `delivery_evidence`. Тесты не запускались, ничего не деплоилось.

Ограничение метода, которое надо держать в уме: гейт печатает не более 50 ошибок на карту
(`... and N more`), поэтому в таблицах ниже для больших карт указано «≥». Классы ошибок:

- `nobind` — «no evidence bound to reviewed candidate» (доказательство привязано к другому SHA);
- `noartifact` — «no candidate-bound evidence points to an existing repo artifact»;
- `noreview` — «missing candidate-bound independent Reviewer approval»;
- `noimpl` — «missing candidate-bound implementation evidence»;
- `status` — «mandatory not ['VERIFIED']»;
- `depmiss` — «deployed commit missing or differs from reviewed candidate» / «map deployed_commit does not match»;
- `nodeployev` — «delivery: missing candidate/deployed-bound production health evidence»;
- `inventory` — карта не построена корректно из источника (source_line/source_text_sha256/slice-graph);
- `wait` — «invalid postrelease_wait».

## 2. ЗАДАЧА A — 24 задачи из `reconcile_task_ids`

### 2.1. Сводная таблица

Класс: **A** — receipt строится сейчас, без новых доказательств; **B** — строится из существующих
доказательств после точечной приборки (привязка/attestation), без прогонов тестов и без деплоя;
**C** — строгий receipt из существующих доказательств не строится.

| # | task_id | статус/поз | candidate → deployed | в линии прода | гейт | чего конкретно не хватает | класс |
|---|---|---|---|---|---|---|---|
| 1 | voice-transcription-recovery-01 | WAITING_EXTERNAL/49 | `5046090c7` → `5046090c7` (2.58.216) | да | **rc=0, PASS**, `deferred=[VT-AMEND-INCOMING-UPDATE]` | только строка `delivery_receipt_v1=` в сохранённом артефакте гейта | **A** |
| 2 | llm-vision-scheduler-p0 | WAITING_EXTERNAL/50 | `c8cf54c1a` → `c8cf54c1a` (2.58.227) | да | rc=1, 36 | 33 `nobind` (перепривязка к `c8cf54c1a`); `LVS-EXEC-09` без Reviewer-записи; `LVS-OUT-05` PENDING (агрегатный критерий закрытия); нет `delivery_evidence` (deploy-2.58.227.md существует) | **B** |
| 3 | smart-corrective-01 | WAITING_EXTERNAL/51 | `c97c06e45` (2.58.203-линия) → тот же; p0-карта `8e68e48b8` (2.58.207) | да | rc=1, 147 + 71 | основная карта: 279/384 Reviewer-записей валидны, 105 привязаны к другим SHA; p0-карта: 32 строки без Reviewer-записей, 16 без артефактов, 16 без impl-привязки | **B** (нужен один ограниченный reviewer-проход по p0-карте) |
| 4 | cfg-01-07 | VERIFIED/нет поз. | `79ec3726c` → `79ec3726c` | да | rc=1, 252 | 247 обязательных строк: **0** Reviewer-записей, 236 impl-доказательств привязаны к другим SHA, 46 `nobind` | C |
| 5 | win-glass-hotfix | VERIFIED/нет поз. | `0ca661fe8` → `955268639` (2.58.85) | **нет** (`955268639` не предок `9516c9125`) | rc=1, 42 | нет ни одной Reviewer-записи (23), 16 без impl-привязки, `depmiss`, deploy-evidence отсутствует; сам файл `web/static/glass-refraction.js` в проде **есть** | C |
| 6 | p0-save-init-ux | VERIFIED/нет поз. | `3b02366e6` → тот же | да | rc=1, 30 | 29 строк без Reviewer-записей (impl 29/29 валидны); нет `delivery_evidence` (deploy-25890 есть) | C |
| 7 | p0-vision-universal | VERIFIED/нет поз. | `113f3a629` → тот же | да | rc=1, 33 | 26 `nobind`, 6 `noreview`, нет `delivery_evidence` | C |
| 8 | add-tr-2026-10-19 | VERIFIED/нет поз. | `be60041fd` → тот же | да | rc=1, 63 | 42 `nobind`, 4 `noreview`, 4 live-строки без postdeploy-доказательств, deploy-evidence отсутствует | C |
| 9 | samples-ux | VERIFIED/нет поз. | `27b1165ac` → `acc285d77` | оба да | rc=1, 88 | 41 `noreview`, 5 без артефактов, 4 без impl-привязки | C |
| 10 | pemsoc-one-reaction | VERIFIED/нет поз. | `dcaca75bc` → тот же | да | rc=1, 13 | карта не инвентаризирована (`inventory=0`, 8 ошибок источника), 4 `nobind`, нет deploy-evidence | C |
| 11 | p0-delta-analysis | VERIFIED/нет поз. | `076f7391a` → тот же | да | rc=1, 281 | 133 обязательных строк, 137 manual-строк, Reviewer-записей нет | C |
| 12 | asap5-multimodal | VERIFIED/нет поз. | `00a20622c` → `05c408f6f` | оба да | rc=1, 175 | 157 строк без Reviewer-записей, 9 без impl-привязки | C |
| 13 | post-asap5-corrective | VERIFIED/нет поз. | `dec28b993` → `6d08c5112` | оба да | rc=1, 47 | 27 строк без Reviewer-записей, 8 без артефактов, `depmiss`, нет deploy-evidence | C |
| 14 | p0-admin-cache-toggle-save | VERIFIED/нет поз. | `a602aa618` → `5c8bf35db` | оба да | rc=1, 7 | 5 строк без Reviewer-записей, `depmiss`, нет `delivery_evidence` (deploy-258140 не про этот SHA) | C |
| 15 | p0-history-analysis | VERIFIED/нет поз. | `0b8dfe6af` → `5346ee765` | оба да | rc=1, 235 | 125 строк, Reviewer-записей нет; deploy-evidence — `deploy-old-vps.md` | C |
| 16 | p0-meme-image-only | VERIFIED/нет поз. | `345a2ed7c` (2.58.150) → тот же | **нет** (не предок `9516c9125`) | rc=1, 34 | 11 строк без Reviewer-записей/артефактов; маркеры `P0 MEME-IMAGE-ONLY` в `services/direct_chat_service.py` в проде **есть** | C |
| 17 | meme-pipeline-refactor-01 | VERIFIED/нет поз. | `092734a68` → `bd0f38ed1` | оба да | rc=1, 490 | 164 строки без Reviewer-записей, 17 без артефактов, `depmiss` | C |
| 18 | epic-prompt-versioning-ux-01 | VERIFIED/нет поз. | `cd17ec91` → `f4a44167` | оба да | rc=1, 70 | 44 `nobind`, 3 `noartifact`, 3 `noimpl` на 58 строк | C |
| 19 | reply-context-integrity-rci | VERIFIED/21 | `428259e2` → **пусто** | код да, SHA доставки не зафиксирован | rc=1, 21 | `deployed_commit` не заполнен; 6 строк без Reviewer-записей и артефактов | C |
| 20 | p0-init-meme-ux-diag | VERIFIED/5 | `258761675` → тот же | да | rc=1, 112 | 111 из 114 строк без Reviewer-записей (impl 114/114 валидны) | C |
| 21 | vmq-memory-cognitive-research-01 | VERIFIED/45 | — / — | — | rc=1, 56 | карта недействительна: «authoritative source changed», 35 `inventory`-ошибок, `slice_graph_path` даёт двойной путь (`plans/features/vmq-onto-01/plans/features/vmq-onto-01/slice-graph.json`), `candidate_commit` пуст | **B\*** (только починка карты) |
| 22 | p0-history-coverage-temporal-egress-01 | WAITING_EXTERNAL/52 | `1cc019ad5` → тот же (2.58.226) | да | rc=1, 20 | 4 строки в REVIEW; 15 impl-доказательств привязаны к другим SHA; нет `delivery_evidence` (deploy-2.58.226.md есть) | **B** |
| 23 | p0-embed-503-failover | VERIFIED/47 | `d86bf66d4` → тот же | да | rc=1, **2** | `E503-REPORT-01` без Reviewer-записи (только inspection); нет `delivery_evidence` (deploy-2.58.230/231 есть) | **B** |
| 24 | p0-embed-503-failover-postdeploy | VERIFIED/48 | `7a4d5724d` → тот же | да | rc=1, **1** | `PD-NODUP-01`: impl-доказательство указывает на **живую** карту `smart-execution-reliability-01/requirements-map-exp-amendment.json`, её sha256 с тех пор изменился → нужен неизменяемый артефакт | **B** |

### 2.2. Счётчики по задаче A

- **Доказано доставлено (receipt строится сейчас): 1** — `voice-transcription-recovery-01`.
- **Строится из существующих доказательств после приборки (B/B\*), без тестов и деплоя: 6** —
  `llm-vision-scheduler-p0`, `smart-corrective-01`, `vmq-memory-cognitive-research-01`,
  `p0-history-coverage-temporal-egress-01`, `p0-embed-503-failover`, `p0-embed-503-failover-postdeploy`.
- **Не строится из существующих доказательств (C): 17.**
- Из 24 задач deploy-evidence, упоминающего фактический SHA доставки, **нет у 11**:
  `smart-corrective-01` (основная карта), `cfg-01-07`, `win-glass-hotfix`, `add-tr-2026-10-19`,
  `pemsoc-one-reaction`, `p0-delta-analysis`, `asap5-multimodal`, `post-asap5-corrective`,
  `p0-meme-image-only`, `meme-pipeline-refactor-01`, `epic-prompt-versioning-ux-01`,
  `p0-init-meme-ux-diag` (плюс `reply-context-integrity-rci` — пустой `deployed_commit`).
  Для них receipt физически нельзя собрать: нет production-доказательства, привязанного к candidate.

### 2.3. Что это значит по существу

1. «Реализовано» — подтверждается: код всех 24 фич присутствует в прод-графе `9516c9125`
   (проверено по путям/маркерам: `services/voice_transcripts.py`, `handlers/voice_transcription.py`,
   `services/checkup_service.py`, `services/mca_retrieval_context.py`, `services/tool_router.py`
   c `_HISTORY_BARE_AGO_RE`, `services/semantic_contracts.py`, `handlers/factcheck.py`,
   `web/static/glass-refraction.js`, маркеры `P0 MEME-IMAGE-ONLY`).
2. «Независимо проверено» — для большинства исторических карт **не зафиксировано машиночитаемо**:
   в них нет ни одной записи `type=review, reviewer_role=Reviewer`, привязанной к candidate.
   Это не значит «не проверяли»; это значит «доказательство не в той форме, которую принимает строгий гейт».
3. «Интегрировано в линию прода» — да для 22 из 24; для `win-glass-hotfix` и `p0-meme-image-only`
   SHA доставки вне линии, доказано только присутствие кода.
4. «Реально работает на `9516c9125`» — прямыми live-доказательствами на текущем SHA подтверждены
   только фичи релиза 2.58.257 (FCT-S2-TARGET, VMQ MEM-07) и ранее — 2.58.256/255. Для остальных
   24 задач live-доказательство относится к их историческим релизам; переносить его на `9516c9125`
   без новой проверки нельзя.

## 3. ЗАДАЧА B — фактическая природа остатка

### 3.1. Открытые строки 11 задач (только `disposition=required`)

| Задача | PENDING | REVIEW | READY_FOR_LIVE | природа остатка |
|---|---|---|---|---|
| voice-transcription-recovery-01 | 0 | 0 | 1 | (г) естественное событие: реальный входящий voice/video_note после 2.58.216; агент не может создать входящий Update (в проекте нет MTProto-клиента, см. §3.3) |
| llm-vision-scheduler-p0 | 1 | 0 | 33 | (б) live-проверка своими силами: 402 закрыт (§3.3), реальные L1-вызовы идут с HTTP 200, параметры маршрута наблюдаемы read-only на проде; 1 PENDING — агрегатный критерий закрытия, зависит от тех же строк |
| smart-corrective-01 | 0 | 0 | 27 | (г) поведение чекапа на реальных инцидентах; частично (б): сам чекап — агентский инструмент, прогон возможен на проде |
| p0-history-coverage-temporal-egress-01 | 0 | 4 | 0 | (а)+(б): 2 строки конкретные и агент-проверяемые (`HC-ACC-PAIRED`, `HC-ACC-HISTORY` — harness `p0/hc-accept` жив, фиксы уже в проде); 2 строки субъективные (`HC-ACC-NO-OBJECTIVITY`, `HC-ACC-FREE-SPEECH`) — по правилу владельца 2026-11-25 не могут быть обязательным гейтом |
| unified-reply | 33 | 0 | 0 | (а) реальный инженерный пробел: активный P0-addendum владельца 2026-11-26, три карты без candidate, UR-28.4 review r1 NEEDS_FIXES |
| embed-identity-compat | 0 | 0 | 5 | (в) решение владельца: MODEL-SWAP-03/04/05 требуют реальной смены embedding-модели, а `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md:55` прямо запрещает массовую перестройку сейчас; MODEL-SWAP-01/02 — (б) |
| fc-trust-01 | 133 | 0 | 8 | (а) реальный инженерный пробел (S3…S6); 8 строк S2-TARGET — (б) постдеплойная проверка на 2.58.257, плюс дефект карты: у строк стоит `postrelease_wait` при `live_required=false/live_when=preprod` → гейт отвергает wait |
| self-diag-01 | 0 | 0 | 24 | (г) 19 строк требуют реального пользовательского Telegram-сеанса (harness отсутствует), 1 — перезапуска (AMX-06), остальные — read-only постдеплойный проход; по правилу 2026-11-25 не могут блокировать закрытие |
| vmq-onto-01 | 33 | 11 | 9 | (а) память/онтология (M-04/M-05, ONTO-A/B, MEM-04, TIME-01/02/07) + (в) QRNG IBM-01..03 (ключ/CRN) + (б) часть live-строк |
| mod-acl-ux-01 | 60 | 30 | 13 | (а) M6 — 28 строк политики новых чатов, M2/M1 — 20 строк, M4A/M4B/M5A — 5 строк; 30 REVIEW — M3 (18, дизайн-ревью), M4A (6), M5C (5), M5B (1) |
| smart-execution-reliability-01 | 0 | 0 | 2 | (б) 2 live-строки (SFC-5-10) + приборка доказательств: 828/828 и 705/705 строк VERIFIED, гейт падает только на 13 привязках |

Итого по 11 задачам: **260 PENDING, 45 REVIEW, 122 READY_FOR_LIVE**; все 45 REVIEW очереди
находятся именно здесь (mod-acl 30, vmq 11, p0-hc 4).

### 3.2. Классификация остатка (а/б/в/г)

- **(а) Реальный инженерный пробел — 303 строки**: 260 PENDING + 43 REVIEW
  (unified-reply 33, fc-trust 133, mod-acl 60+30, vmq 33+11, p0-hc 2).
  Это единственная часть, которая требует Builder/Reviewer.
- **(б) Live-проверка своими силами — 46+ строк**: llm-vision 33+1, fc-trust 8, smart-exec 2,
  embed-identity 2, p0-hc 2, часть self-diag/vmq (read-only проход по проду).
  Прод-доступ есть (DevOps read-only SSH + read-only SQLite/PG подтверждены в
  `plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/index.md:21-33` и
  `plans/features/smart-execution-reliability-01/evidence/wave-s12-2.58.254/provider-triage-2026-11-27.md:9-15`).
- **(в) Только внешний ресурс — 3 строки**: QRNG IBM-01..03 (ключ/CRN IBM отсутствует,
  `random.primary_setting_state=absent`, `ibm_quantum configured=false`), плюс 3 строки
  MODEL-SWAP-03/04/05 — но это не «внешний ресурс», а **продуктовое решение владельца**
  (сейчас запрещено тем же owner input).
- **(г) Эксплуатационное/естественное наблюдение — 40 строк**: voice 1, self-diag 19, smart-corrective 22.
  Агент не может их сгенерировать: в проекте нет MTProto-клиента (`requirements.txt` без
  telethon/pyrogram, `.session`-файлов нет), `plans/current_task.md:175` прямо требует
  естественного входящего Update от пользователя.

### 3.3. Проверка устаревших блокеров

| Блокер из отчётов | Актуален? | Доказательство |
|---|---|---|
| LLM 402 / `insufficient_balance` | **Нет.** Эпизод `2026-11-26T02:58:59Z…07:04:25Z` закрыт | `…/wave-s12-2.58.254/provider-triage-2026-11-27.md`: 727 `LLM request OK` за 24 ч, 0 отказов за последние 2 ч, последний 402 — `07:03:27Z`; пользователи не пострадали (0 `[direct] LLM failed`) |
| IBM key/CRN | **Да, актуален** | `…/qrng-rfl-2.58.256/index.md:50`: `ibm_quantum configured=false, reserve=0, state=provider_unconfigured` |
| Отсутствие тестовой Telegram-среды | **Да, технический факт**: нет пользовательского MTProto-клиента; но по правилу владельца 2026-11-25 это не гейт | `plans/current_task.md:175` + отсутствие telethon/pyrogram/`.session` |
| Доступ к прод-БД/SSH | **Нет проблемы**: доступ есть и используется read-only | evidence выше (`SET TRANSACTION READ ONLY`, `mode=ro`, `BatchMode`) |
| ANU/LfDR «вне порядка» | Не блокер: сохранённый пустой `fallback_order=[]` — решение владельца (§5 контракта) | `…/qrng-rfl-2.58.256/index.md:45-80` |

**Вывод по B:** ни одна из четырёх «закрытых» P0 не имеет открытого инженерного пробела
в объёме, который заявлен их меткой `engineering_closed_live_parked`; но и receipt-доказательства
у них нет. Реальный инженерный P0 сейчас один — `unified-reply`; следом `fc-trust-01` (S3+) и
`mod-acl-ux-01` (M6).

### 3.4. Почему `embed-identity-compat` стоит «PENDING queued» при 2.58.245

Факты: 2.58.245 выложен (`…/embed-identity-compat/evidence/release-2.58.245/deploy-2.58.245.md`,
deployed `e3467ccb7`), код в линии прода (проверено: map candidate `e4ee54f3c` — предок `9516c9125`),
строки 66 VERIFIED / 5 READY_FOR_LIVE.

Причины, все — учётные, а не инженерные:
1. Реестр не обновлялся после деплоя: `execution_state: queued`, `position_status: appended`,
   `active_work` заканчивается словами «DevOps deploy in flight». Перехода в
   `delivered_awaiting_evidence` не было.
2. 5 строк MODEL-SWAP-01..05 — `READY_FOR_LIVE`, но **без `postrelease_wait`**
   (28.4-й блок гейта: `future_observation()` требует `live_required=true` + `live_when=postdeploy`
   + заполненный `postrelease_wait`). Поэтому task нельзя ни закрыть (не VERIFIED), ни запарковать.
3. Строки MODEL-SWAP-03/04/05 по определению не могут быть подтверждены: они про **будущую**
   смену модели, а `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md:55`
   запрещает массовую перестройку «в текущей ситуации». Гейт доставки карты падает (проверено,
   20+ строк без Reviewer-записей) — receipt не строится.
4. `delivery_evidence` в карте нет, strict-receipt не выпускался.

То есть задача **доставлена инженерно**, но реестр держит её как открытую P0-работу в очереди —
и она занимает runnable-слот, хотя работы там нет.

### 3.5. Почему 4 P0 стоят на позициях 49–52

1. `queue_position` присваивается при **адмиссии** в очередь (по возрастанию), а не по приоритету:
   задачи 44–52 — самые свежие записи (`unified-reply` 44, `vmq-memory-cognitive` 45,
   `embed-identity` 47, `p0-embed-503` 47, `-postdeploy` 48, четыре P0 — 49–52).
   Поэтому «хвост очереди» = «последние admitted», а не «последние по важности».
2. Их `execution_state` — `engineering_closed_live_parked`, которого **не знает**
   `workflow_progress.audit_execution_queue`: канонический маркер парковки —
   `delivered_awaiting_evidence` (`workflow_progress.py:137-190`). Всё остальное попадает в
   `dispatch_disposition: assess_runnable`.
3. Их `delivery_gate_ref` либо отсутствует (`llm-vision-scheduler-p0`), либо содержит gate-вывод
   без `delivery_receipt_v1=` и/или с `FAIL` (`smart-corrective-01`, `self-diag-01`).
   Без проходящего receipt каноническую парковку включить нельзя — иначе гейт справедливо
   ругнётся «delivered_awaiting_evidence требует … ссылки на успешный delivery gate».
4. Итог: четыре P0 с меткой «закрыто» выглядят в отчётах как открытая P0-работа в конце очереди,
   при этом `engineering_delivery=0/61`. Это и есть источник ощущения «P0 стоит неправильно».

## 4. ЗАДАЧА C — предложение (НЕ применять)

Принципы: только доказательные переходы; ничего не объявлять VERIFIED без receipt; не трогать
активные writer-lane; не делать косметическую перенумерацию.

### 4.1. Сертификация доставки (без тестов, без деплоя)

1. **voice-transcription-recovery-01** — перезапустить уже проходящий гейт и сохранить его
   полный вывод (включая `delivery_receipt_v1=` и `engineering_delivery=PASS`) в существующий
   `evidence/release-2.58.216/delivery-gate-2.58.216.txt`; затем
   `status: WAITING_EXTERNAL`, `execution_state: delivered_awaiting_evidence`,
   `deferred_req_ids: ["VT-AMEND-INCOMING-UPDATE"]`. Результат: 1/61 certified.
2. **smart-execution-reliability-01** (поз. 3): 13 привязок (11+2 Reviewer) + impl-доказательство
   `EXP-E-AMEND-STAMP-01` + `delivery_evidence` для `requirements-map-exp-amendment.json`;
   затем receipt по 4 картам → `delivered_awaiting_evidence`. Сейчас метка `parked_evidence`,
   которую инструмент не распознаёт.
3. **p0-embed-503-failover** — добавить Reviewer-запись для `E503-REPORT-01`
   (по `evidence/release-2.58.230/binding-2026-11-22.md` она не Reviewer-запись) и `delivery_evidence`
   (`deploy-2.58.230.md`); прогнать гейт → receipt.
4. **p0-embed-503-failover-postdeploy** — заменить у `PD-NODUP-01` указатель на живую карту
   `smart-execution-reliability-01/requirements-map-exp-amendment.json` неизменяемым артефактом
   (снимок/хеш-манифест) → receipt.
5. **vmq-memory-cognitive-research-01** — починить `slice_graph_path` (двойной join: путь уже
   содержит `plans/features/...`) и пересобрать source-inventory; затем receipt по 7 строкам.
6. **p0-history-coverage-temporal-egress-01** — 15 привязок impl-доказательств к `1cc019ad5`,
   `delivery_evidence` (`deploy-2.58.226.md`); 2 конкретные REVIEW-строки перепроверить
   существующим harness `p0/hc-accept` (фиксы `_HISTORY_BARE_AGO_RE` и plain-literal уже в проде)
   на `2.58.257` — блокер 402, из-за которого прогон не состоялся, снят.
7. **llm-vision-scheduler-p0** — 33 привязки к `c8cf54c1a`, Reviewer-запись для `LVS-EXEC-09`,
   `delivery_evidence` (`deploy-2.58.227.md`); `LVS-OUT-05` закрыть read-only проходом по реальным
   L1-вызовам на `2.58.257` (402 снят).
8. **smart-corrective-01** — перепривязка 105 Reviewer-записей основной карты + один ограниченный
   reviewer-проход по p0-карте (32 строки, 16 артефактов); затем receipt.

### 4.2. Переклассификация по правилу владельца 2026-11-25 (bounded acceptance)

9. `HC-ACC-NO-OBJECTIVITY` и `HC-ACC-FREE-SPEECH` — из обязательных в `owner_optional`
   (`owner_policy_ref` = `plans/owner_inputs/2026-11-25-bounded-acceptance-rule.md`), с сохранением
   инженерных компаньонов (те же строки остаются проверяемыми, но не блокируют закрытие).
10. `self-diag-01`: 19 строк, требующих реального пользовательского Telegram-сеанса, — оставить
    как nonblocking-наблюдение с честной фиксацией «агент не может воспроизвести»; не держать
    задачу в runnable из-за них.
11. `MODEL-SWAP-03/04/05` — привести к валидной будущей проверке: `live_required: true`,
    `live_when: postdeploy`, `postrelease_wait{nonblocking, reason, trigger: реальная смена модели
    владельцем, next_check, owner: agent-role, contract_ref: plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md:55}`
    — либо `owner_optional`; затем `embed-identity-compat` → `delivered_awaiting_evidence`.

### 4.3. Позиции/статусы (минимум изменений)

| Задача | Сейчас | Предложение | Почему |
|---|---|---|---|
| `fc-trust-01` | поз. 9, BUILDING, P0 | поз. 1 (активная lane), без смены статуса | единственная реально строящаяся P0-линия (S3 в worktree `feat/fct-s3-retrieval`) |
| `unified-reply` | поз. 44, PENDING, P0 | поз. 2, `position_status: active` | активный P0-addendum владельца 2026-11-26; 33 PENDING — единственный реальный P0-пробел |
| `p0-history-coverage-temporal-egress-01` | поз. 52, WAITING_EXTERNAL, `closed_engineering` | поз. 3 до получения receipt; после §4.1.6 → `delivered_awaiting_evidence` | самый дешёвый P0-выход; 2 строки проверяемы сейчас |
| `vmq-onto-01` | поз. 7 | поз. 4 | 33 PENDING + 11 REVIEW остаются, но после UR/FC |
| `mod-acl-ux-01` | поз. 8 | поз. 5 | 60 PENDING (M6 28) — крупный, но не новейший P0 |
| `self-diag-01` | поз. 6, PENDING/queued | после §4.1/4.2 → `delivered_awaiting_evidence`; до этого — не первая runnable | инженерных строк нет, только приборка |
| `embed-identity-compat` | поз. 47, PENDING/queued, `appended` | после §4.2.11 → `delivered_awaiting_evidence` | доставлено 2.58.245, работы не осталось |
| 4 P0 (49–52) | `engineering_closed_live_parked` | канонический `delivered_awaiting_evidence` **только** с проходящим receipt (сегодня — только voice) | иначе они не паркуются и выглядят runnable |
| `voice-transcription…` | 49 | 49 (позиция закрытой задачи смысла не имеет) | не перенумеровывать |
| `smart-execution-reliability-01` | поз. 3, `parked_evidence` | оставить поз. 3 до receipt-работы; затем `delivered_awaiting_evidence` | приборка дешёвая и разблокирует сертификацию |
| `add-exp-2026-10-19` | PENDING, `status_drift_candidates` | проверить и выровнять статус реестра с картой | единственный drift-кандидат инструмента |

Не предлагается: трогать `win-glass-hotfix`/`p0-meme-image-only` переписыванием SHA,
объявлять что-либо VERIFIED без receipt, менять `deployed_commit` «под текущий релиз».

### 4.4. Что остаётся инженерной работой после приборки

`unified-reply` (33), `fc-trust-01` (133), `mod-acl-ux-01` (60 + 30 REVIEW), `vmq-onto-01`
(33 + 11 REVIEW) и 2 конкретные строки `p0-history-coverage`. Это 259 обязательных строк,
которые никакая приборка не закрывает.

## 5. Явный список недоказуемого

1. Точная SHA-доставка `win-glass-hotfix` (`955268639`) и `p0-meme-image-only` (`345a2ed7c`):
   SHA вне прод-линии; доказано только присутствие кода в `9516c9125`.
2. Строгая доставка 11 карт без deploy-evidence, упоминающего SHA (§2.2, п. 4) — без нового
   production-артефакта или реконструкции исторического релиза receipt не строится.
3. «Функционально работает на `9516c9125`» для 20 VERIFIED-задач: для них нет live-доказательства
   на текущем SHA; есть только историческое и отсутствие регрессий.
4. `vmq-memory-cognitive-research-01` — карта недействительна (источник изменён), 7 VERIFIED-строк
   не подтверждаются машиночитаемо.
5. `reply-context-integrity-rci` — `deployed_commit` пуст; какой релиз является доставкой, из
   карты не следует (код в линии есть).
6. 8 FAILED-строк в `asap-speech-arch/requirements-map-p0-hotfix.json` (7) и
   `p0-corrective-factcheck-speech/requirements-map.json` (1): реальные незакрытые пункты
   P3-задач (`PROBES-*`, `REQ-EX-STABLE-EFFECT`) — не проверялись в этом аудите по существу.
7. Точная граница 402-эпизода по времени начала топ-апа не изолирована (сам evidence это честно
   фиксирует, §5 provider-triage).

## 6. Топ-5 реальных инженерных пробелов (по исходному приоритету)

1. **`unified-reply`** (P0, активный addendum 2026-11-26): 33 обязательные строки PENDING,
   3 карты без candidate, UR-28.4 review r1 NEEDS_FIXES. Сейчас стоит 44-й в очереди.
2. **`fc-trust-01`** (P0, BUILDING): 133 PENDING (S3…S6); S2-TARGET доставлен в 2.58.257, но
   8 строк ждут постдеплойной проверки и имеют дефект `postrelease_wait` при `live_required=false`.
3. **`mod-acl-ux-01`** (P0): 60 PENDING (M6 — 28 строк политики новых чатов, M2/M1 — 20)
   + 30 REVIEW (M3 дизайн-ревью — 18).
4. **`vmq-onto-01`** (P0): 33 PENDING (M-04/M-05, ONTO-A/B, MEM-04, TIME-01/02/07)
   + 11 REVIEW; QRNG IBM-01..03 — внешние.
5. **`p0-history-coverage-temporal-egress-01`** (P0): 2 конкретные REVIEW-строки
   (`HC-ACC-PAIRED`, `HC-ACC-HISTORY`), проверяемые существующим harness на 2.58.257.

## 7. Ссылки

- Гейты: вывод `requirements_gate.py check --stage delivery --strict-evidence` по 30 картам
  (24 задачи A + 6 задач B), команда в §1; результаты агрегированы в §2.1/§3.1.
- Реестр/прогресс: `plans/progress_scope.json`, `python <OPENCODE_CONFIG>/tools/workflow_progress.py
  --scope-file plans/progress_scope.json --require-queue --json`.
- Production 2.58.257: `plans/features/fc-trust-01/evidence/release-2.58.257/deploy-2.58.257.md`.
- 402/провайдеры: `plans/features/smart-execution-reliability-01/evidence/wave-s12-2.58.254/provider-triage-2026-11-27.md`.
- QRNG/IBM: `plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/index.md`.
- Embedding: `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md` (§2, стр. 55),
  `plans/features/embed-identity-compat/evidence/release-2.58.245/deploy-2.58.245.md`.
- Bounded acceptance: `plans/owner_inputs/2026-11-25-bounded-acceptance-rule.md`,
  `plans/owner_inputs/2026-11-25-p0-acceptance-boundaries-amendment.md`.
- Гейт-артефакты: `…/voice-transcription-recovery-01/evidence/release-2.58.216/delivery-gate-2.58.216.txt`,
  `…/smart-corrective-01/evidence/gates/delivery-2.58.207-8e68e48b.txt`,
  `…/self-diag-01/corrective-2026-11-13/gate-delivery-2026-11-20.txt`.
