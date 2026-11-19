# SELF-DIAG-01 corrective — финальный отчёт §9 (`SD1-COR-CL-02`)

**Роль:** PM, docs-only. **Составлен:** 2026-11-20. **Corrective:** 2026-11-13.
**Обязательство:** `SD1-COR-CL-02` — `corrective-2026-11-13/source-selfdiag01-plus-corrective-2026-11-13.md` (sha256 `b72efb3932264fd9448603051b3e3af5da30ad426e1cdbea8628a65a93a1dc8e`), строки 920–925; owner input `plans/owner_inputs/2026-11-13-selfdiag-corrective-journal-code-identity.md` (sha256 `c796c4c92e407c33fef47a9eafb7afe9596e78f825023e7c69ecd9a62b822b9d`), §9.
**Кандидат/деплой:** 2.58.199 @ `d20a7f730715ba9e9cba7673c0557794979be339`; база `234776589c934024ed0e8dceba189fb9d70d3215`.
**Статус документа:** проект отчёта. `SD1-COR-CL-02` остаётся `PENDING`; delivery PASS и DONE не заявляются. Карта, статусы строк, `progress_scope` и `plans/workflow_state.md` этим документом не менялись.

## 1. Почему первоначальная приёмка не выявила неработающий пользовательский сценарий

Первоначальная приёмка была **predeploy-приёмкой кандидата** `454727ed` (база `25876167`, 2.58.197), а не приёмкой реального пользовательского пути:

- `evidence/final/review-final-454727ed.md` §Limits: production effective-state, deployed SHA, `/healthz`, PostgreSQL и **реальные Telegram-сценарии не проверялись**; они оставлены отдельными postdeploy-проверками и не `VERIFIED`.
- `evidence/final/binding-final-454727ede7a2577b80dbef1b5d9c1ce3c4a3342d.md` §8: live Telegram не выполнялся (транспорт — существующие `FakeBot`/`FakeCache`), production-наблюдения не эмулировались; финальный DONE/приёмка этим срезом не объявлялись.
- Поэтому путь «реальный чекап → доставленный отчёт → продолжение с исследованием собственного кода» не исполнялся как единый end-to-end сценарий до формального завершения. Владелец зафиксировал именно этот разрыв: production-проверка 2.58.198 показала, что основные пользовательские сценарии работают не полностью (owner input §0), а мок SourceReader, наличие схемы инструмента или отдельный helper-тест не являются приёмкой пользовательского сценария (owner input §9, composite line 910).
- На уровне принятого кода причина видна прямо: чекап был одиночным вызовом `self.llm.generate([...])` без передачи tool schemas, диспетчера и цикла возврата результатов; `CheckupService` не получал conversation context, а handler публиковал обычное сообщение (`architecture-corrective.md` (a), (c)). Дефект находился ровно в этом непроверенном участке, поэтому набор helper/unit-проверок с фейковым транспортом этот путь не покрывал и дефект не выявил.

Иными словами, приёмка проверила компоненты и отчётность, но не тот пользовательский путь, в котором дефект существовал; реальные Telegram/production-проверки были отложены и не были выполнены до формального завершения.

## 2. Какие изменения устранили причину

| Подтверждённая причина | Изменение (кандидат) | Доказательство |
|---|---|---|
| Чекап — одиночный `llm.generate`, без tool schemas/цикла | `25cc299e` «checkup research loop…»: `CheckupService.checkup -> tool_loop.chat_with_tools -> ToolRouter`, результаты возвращаются той же модели | `review-core-76fcb829.md` ledger row 1; `ag-traces-76fcb829.json` route B |
| Продолжение не имело структурного контекста отчёта; ответ просил ссылку на репозиторий | `25cc299e`: continuation context по структурному `output_kind="checkup_report"` через существующий Direct L1/ToolRouter/Writer | `review-core-76fcb829.md` row 3; `ag-traces-76fcb829.json` route C |
| Typed decision форсировал `execution_mode="adaptive"` вместо канона `adaptive_tool_chain`; orchestrator не вызывался, L2 Writer не получал код | `76fcb829` (`_dx.EXECUTION_ADAPTIVE`); тест проверяет resolved mode, не строку | `review-core-76fcb829.md` row 4; `binding-core-76fcb829-semantic-utf8.md` §4 |
| Пустой L1 мог терять установленное намерение | `25cc299e`: `plan=None`, сохранение предыдущего решения только для reply-to-bot, без автоматического tool call | `ag-traces-76fcb829.json` route D; `review-core-76fcb829.md` row 5 |
| Недоступный журнал/источник давал ноль | `ea9e9f2a`: `unavailable`/`not_checked`, честные счётчики без фальшивого нуля | `ag-traces-76fcb829.json` route E; `release-2.58.199/deploy.md` §Live API smoke; `review-core-76fcb829.md` row 6 |
| Журнал не читался сервисным пользователем (`insufficient permissions`, rc=1) | DevOps: `usermod -aG systemd-journal adminbot` + `systemctl restart admin_bot`; rc=0, записи текущего invocation | `corrective-2026-11-13/journal-access-evidence.md` §§4–5 |
| Deploy identity: `deployed_sha=None`, `healthy=unknown`, `no_manifest` | `ea9e9f2a`: `tools/release_manifest.py` пишет `.deploy/release.json` до рестарта; `collect_identity` = `verified_deployed` | `release-2.58.199/identity-journal.md`; `release-2.58.199/deploy.md` §Deploy sequence |
| Закрытые данные могли попасть участнику | pre-dispatch diagnostic guard + повторная проверка перед возвратом; отказ без содержимого | `ag-traces-76fcb829.json` route F; `review-core-76fcb829.md` row 7 |

Совокупный corrective: core `76fcb829` (11 product-файлов, 670 добавленных строк), identity/counters `ea9e9f2a`, journal-env `1f2156ea`, релизный кандидат `d20a7f73` (106 файлов = 76 поезд + 30 пинов). DDL/миграций — 0; новых флагов/настроек — 0 (`requirements-map.json`, `corrective_2026_11_13_accounting`).

## 3. Чем доказано отсутствие лексического хардкода

Доказательство трёхслойное; ни один слой не выдаётся за production-приёмку:

1. **Механический скан diff'а** `23477658..76fcb829` по product-поверхности (`services/ handlers/ bot.py config/ web/`): 11 изменённых файлов, 670 добавленных строк; новых `import re`/`re.compile` — **0**; новых `KEYWORDS|PHRASES|SYNONYMS|TRIGGERS =` — **0**; единственное лексическое совпадение — ложное срабатывание `texts = [text for text in texts if text]`; вхождений 10 builder-формулировок в product-строках — **0** (`anti-hardcode-audit-76fcb829.md` §§2–3).
2. **Структурный путь**: `diagnostic_research` — optional typed-поле в существующей L1 JSON-схеме; закрытые enum `self|external|other|unknown` и `runtime|journal|source_code|memory`; `needed` — строгий `True`; неизвестный источник отбрасывается; `normalize_diagnostic_research` разбирает только типизированное поле; `DIAGNOSTIC_SOURCE_CAPABILITY` сопоставляет **имя источника из решения модели** существующей capability, а не пользовательскую фразу; контекст отчёта выбирается по `output_kind`, не по словам (`anti-hardcode-audit-76fcb829.md` §3; `review-core-76fcb829.md` row 2).
3. **Независимая проверка Reviewer**: личный trace полного пути сообщение → L1 → структурированное решение → capability/tool resolution → Router guard/RBAC → tool call → результат → повторная модель → publication/output guard → ответ, включая ветви обычного чекапа, continuation, self/external, пустого/недоступного L1, и собственные unseen/adversarial формулировки (`review-core-76fcb829.md` ledger + «Три независимые опоры»). Семантический live-run `semantic-live-76fcb829.json` (sha256 `4bed0834ea11380d28d410f5814f557f2adf70968b1d200a401f6f4f8fcc41e2`): 2 серии × 9 кейсов; 4/4 positive → `needed=true, target=self` + реальный `read_source_code` `ok`; 5/5 negative → `needed=false`, 0 tool calls; единственный флип `neg_external` — только в `target` (`null`/`unknown`), исход не менялся.

**Границы:** скан механический и покрывает только diff кандидата (исторические ветки — предмет прежних приёмок `SD1-SEM-*`/`SD1-AC-05`); live-run использовал локальный проектный провайдер `nano-gpt.com` / `deepseek/deepseek-v4.1-flash`, а не production route/model; production Telegram не проверялся. Это доказательство отсутствия **нового** лексического маршрута в corrective, а не production-приёмка.

## 4. Какие реальные действия выполнил бот

Трассы A–G — исполнение кандидата `76fcb829` в harness-окружении (реальные ToolRouter/БД/Writer/send; journal-ступень на границе subprocess — fixture). Production-эквивалентность не заявляется.

| Trace | Фактическое действие | Наблюдённый результат |
|---|---|---|
| A | `DiagnosticCollector.collect_for_checkup` с journal-ступенью | `bundle_status=degraded`, `journal_status=ok`, 1 error marker, `not_checked=["journal_contents"]`, facts 3024 chars; journald Linux-only, локально — `FakeFetcher` |
| B | `read_source_code(path="services/checkup_service.py", line_start=150, line_end=175)` + `inspect_runtime(probe="logs.window", scope="instance")` через `tool_loop` → `ToolRouter` | оба вызова исполнены; `result_source.status=ok`, `verified=true`; возвращены repo/path/line range; финальная синтезация по реальным данным |
| C | Продолжение после отчёта: structured decision `{needed:true, target:self, sources:[source_code]}`, объявлен `read_source_code`, результат передан в L2 Writer и отправлен | `tool_result.status=ok`; `writer_input_has_code=true`; `no_repo_request=true`; steps `l1_planner, orchestrator, orchestrator, l2_writer`; ответ по прочитанному коду |
| D | Пустой L1 (`LLMBadResponseError: empty content`) | `plan_is_none=true`; предыдущее решение `diagnostic_needed=true/target=self` сохранено (`preserved=true`); автоматического tool call нет; честная деградация |
| E | `logs.window` при недоступном источнике | `status=unavailable`, `reason_code=logs_read_failed`, `not_checked=["journal_window"]`, `facts={}` |
| F | `prompt_readback` участником через `_diagnostic_guard` | `denied=true`, `handler_calls=0`, отказ без раскрытия содержимого (`denied_prompt_content_member`) |
| G | `resolve_self_repo_identity` при несоответствии manifest/checkout | fixture: manifest `ffff…` vs checkout `d33d6f88…`, `deployed_matches_checkout=false`, `local_checkout_unverified`; checkout не выдан за deployed |

**Production-действия (read-only, отдельно от harness):** deploy 2.58.199 — healthz 200, schema 47, identity `verified_deployed` (`deployed_sha == checkout_sha == d20a7f73`, dirty=false), journal под `adminbot` rc=0, 0 traceback / 0 `attempt LOST` за 15 минут, deployed-build tests 108 passed, API smoke 401/401/200, counters `not_checked`, секретов 0, настройки не изменены. **В ходе smoke не отправлялось Telegram-сообщение, не выводилось тело промпта и не выполнялся LLM-вызов** (`release-2.58.199/deploy.md` §Live API smoke). Поэтому фактическая Telegram-доставка и production-продолжение не заявляются; журнал в production проверен DevOps как сервисный пользователь, а не сквозным чекапом бота.

## 5. Границы corrective и что остаётся future/live

- Настоящий отчёт закрывает corrective в рамках `self-diag-01` после независимой приёмки Reviewer; **родительский эпик не переоткрывается** и не перепроектируется (owner input §9, composite line 918).
- По карте остаются **40 уникальных `READY_FOR_LIVE`** (41 запись; 19 manual + 21 inventory) и **1 `PENDING` — `SD1-COR-CL-02`**; `REVIEW` — 0. Это nonblocking postdeploy-ожидания, а не code gaps.
- Ключевые незакрытые live-строки: `SD1-COR-AC-A` — реальный чекап владельца с journald текущего invocation; `SD1-COR-LIVE-TELEGRAM` — реальная Telegram-доставка отчёта и продолжение без просьбы о ссылке; плюс 31 corner-case §15 в `SD1-D7-*` и остальные postdeploy-наблюдения.
- Карта привязана к 2.58.199; текущая production-линия — 2.58.220 (по `evidence/readiness-2026-11-20.md`); перепривязка карты к 2.58.220 не выполнялась и этим отчётом не заявляется.
- Delivery-gate остаётся red на `SD1-COR-CL-02` до независимой приёмки этого отчёта; `acceptance=PENDING_FUTURE_EVIDENCE` с 40 deferred RFL. DONE/VERIFIED не заявляются.
- `review-core-76fcb829.md` — зафиксированный PM вердикт независимого Reviewer (Reviewer может заменить файл своим авторским артефактом без изменения строк); `binding-core-76fcb829-semantic-utf8.md` — PM-привязка, не независимое ревью.

## 6. Точный scope независимого Reviewer (для `SD1-COR-CL-02`)

**Проверить только этот отчёт и цитированные им артефакты** (read-only):

1. Все четыре пункта §9 раскрыты по существу, без подмены: (a) причина пропуска приёмкой, (b) изменения, (c) способ доказательства анти-хардкода, (d) реальные действия бота.
2. Каждое фактическое утверждение имеет точную ссылку на артефакт/локус; sha256 в §7 совпадают; нет выдуманных production/Telegram/LLM-исходов.
3. Границы честные: harness ≠ production; 40 RFL не выданы за проверенные; production smoke не выдан за Telegram/LLM-прогон; карта не перепривязана к 2.58.220.
4. Нет заявлений `CL-02=VERIFIED`, `delivery=PASS`, `DONE` или переоткрытия родительского эпика.
5. Вердикт: **Approved** или **Needs Fixes** с точными пунктами. При Approved — PM привязывает `SD1-COR-CL-02` к этому отчёту + review-артефакту и повторно запускает delivery-gate; ожидаемо `engineering_delivery=PASS`, `acceptance=PENDING_FUTURE_EVIDENCE`, 40 deferred RFL. При Needs Fixes — отчёт правится, статус остаётся `PENDING`.

**Вне scope Reviewer:** повторное ревью corrective-кода (уже reviewed на `76fcb829`/`d20a7f73`), продуктовые правки, SSH/production, изменение карты/`progress_scope`, owner QA.

## 7. Индекс цитированных артефактов

| Артефакт | sha256 | Роль |
|---|---|---|
| `plans/features/self-diag-01/corrective-2026-11-13/source-selfdiag01-plus-corrective-2026-11-13.md` | `b72efb3932264fd9448603051b3e3af5da30ad426e1cdbea8628a65a93a1dc8e` | Источник §9 (строки 920–925) |
| `plans/owner_inputs/2026-11-13-selfdiag-corrective-journal-code-identity.md` | `c796c4c92e407c33fef47a9eafb7afe9596e78f825023e7c69ecd9a62b822b9d` | Owner input §§0, 9 |
| `plans/features/self-diag-01/requirements-map.json` | `8775afe643584246965b250ea1d52df42caaf8be9cb26f8f77867aa4d3e1a21e` | Карта/счётчики/`SD1-COR-CL-02` |
| `plans/features/self-diag-01/corrective-2026-11-13/architecture-corrective.md` | `ad56af83680031a43fdcacbc5594546fce537fa845dc11ab5dfbf7114f589756` | Подтверждённые причины (a),(c) |
| `plans/features/self-diag-01/corrective-2026-11-13/review-core-76fcb829.md` | `18b57988efe9e855ef23be1c0c5f84ef9398861c578131616cc5affcb3b21a0a` | Вердикт Reviewer по core-срезу |
| `plans/features/self-diag-01/corrective-2026-11-13/ag-traces-76fcb829.json` | `82513c06f5185a30502c391a65736a6e4fc4c5b69c714e6cddc38f480703552a` | Трассы A–G |
| `plans/features/self-diag-01/corrective-2026-11-13/anti-hardcode-audit-76fcb829.md` | `b0b084e4a0c9a1c523418decfa9b8c262949d5a651102b6b6e44a2d6bdf06af6` | Механический анти-хардкод-скан |
| `plans/features/self-diag-01/corrective-2026-11-13/semantic-live-76fcb829.md` | `a80277eb73f797bf8808809bee9aceeb5d6690c29c5dc379aa7d3782e283cb66` | Семантическая обобщаемость |
| `plans/features/self-diag-01/corrective-2026-11-13/semantic-live-76fcb829.json` | `4bed0834ea11380d28d410f5814f557f2adf70968b1d200a401f6f4f8fcc41e2` | Первичные данные live-run |
| `plans/features/self-diag-01/corrective-2026-11-13/journal-access-evidence.md` | `378d4afca610fab76822a20848adfe11ae652c6f53d3e2bf7797ebeed1168c69` | Journal-права/rc=0 |
| `plans/features/self-diag-01/release-2.58.199/deploy.md` | `20b29add8d53b4506b1fe9c5a2ffe6e8c7f7adafd8cb7848b711fb46119c861e` | Deploy/smoke/границы |
| `plans/features/self-diag-01/release-2.58.199/postdeploy-read.txt` | `cb01633d9fda317b59e93ddac1c5a0a857e52fb3343eff1554ce447609f0a4a6` | Postdeploy read-only |
| `plans/features/self-diag-01/release-2.58.199/identity-journal.md` | `85a6ed458f8adb1d5a81922406bb3679b4c6ba025a12db9893fd003d82b03f54` | Identity/journal |
| `plans/features/self-diag-01/evidence/final/review-final-454727ed.md` | `03e32129433161fbef9d5e4069f09da2e382f482ec5dfc46eb5b80bdea4e659b` | Границы первоначальной приёмки |
| `plans/features/self-diag-01/evidence/final/binding-final-454727ede7a2577b80dbef1b5d9c1ce3c4a3342d.md` | `f8cfa329c3cf44f903c06463f0911261759816a16ea5af68a0e3a60edfe019b2` | FakeBot/FakeCache, live-границы |
| `plans/features/self-diag-01/evidence/readiness-2026-11-20.md` | `d92499ae9272d76fe76e762020feaaff8384426676e08edf710424825a39e532` | Счётчики/линия 2.58.220 |

Проверка хэшей (read-only, пример): `python -c "import hashlib;print(hashlib.sha256(open(r'<path>','rb').read()).hexdigest())"`.
