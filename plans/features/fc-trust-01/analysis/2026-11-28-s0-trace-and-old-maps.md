# FC-TRUST-01 — S0: трассировка строк, сверка старых карт, готовые evidence-записи (PM, 28.11.2026)

Роль: PM, read-only. Изменён только этот файл; `requirements-map.json`, `progress_scope.json`,
`workflow_state.md`, продуктовый код и тесты не редактировались.

- База продукта: выложенный **`3a78484b92a6f3ba1273360e4a34de396dcf52f1`** (`release/2.58.271`,
  2.58.271). Планировочный чекаут `C:\Code\Python\adminbot` (master) продуктового кода эпика не
  содержит — все проверки кода выполнены по блобу `3a78484b9`; `deploy-2.58.271.md` и
  `raw/deploy-*` лежат в docs-коммите `cd30faac1` на `release/2.58.271` (в `3a78484b9` их нет).
- Вход: `evidence/fct-s7-acceptance-2026-11-28/acceptance.md` sha256
  `208dc68a35d189ab73544eec20476fd23d44b7672e414769615c642d603c2e3e`; карта
  `requirements-map.json` sha256 `411717db0832663a1c22c9b1fe242474af6e972ec253e797981386440a0dcb24`
  (161 `items` + 47 `additional_requirements`; 141 required); решения S5–S8
  `evidence/fct-s5-s6-scoping-2026-11-28/decisions.md` (D-S8-1).
- `plans/progress_scope.json` пишется Orchestrator'ом параллельно (sha256 менялся между двумя
  чтениями: `1d81076f…` → `7f0dfca0…`), поэтому факты очереди ниже даны без пина sha.

## 1. S0: строка → артефакт → sha → статус

Слайс `FCT-S0-CAUSE`, 22 required-строки. Ключ строки — `source_id` (у `FCT-209`/`FCT-211`/`FCT-011`
несколько строк с одинаковым `req_id`). Статус — предложение, не применённое изменение карты.

| № | Строка (`req_id` · `source_id` · line) | Артефакт | Что доказывает | Статус | Остаток |
|---|---|---|---|---|---|
| 1 | `FCT-209` · L00007 · 7 | `plans/progress_scope.json` — `fc-trust-01.queue_history`: `2026-11-27 from 9 to 1, why: owner directive 2026-11-27: restore P0 engineering priority`; `vmq-onto-01.queue_position=5`, `self-diag-01.queue_position=6` (на момент чтения); `evidence/readiness-2026-11-27.md` sha256 `f96a16e48800317488b438a8c832d7aef090a6e84f38bc6b60311fc85b5a9fe8` | Эпик стоял в durable-очереди после обоих эпиков (positions 5/6 против 9) и стартовал только после их инженерной доставки (readiness §«Итог проверки»: `satisfied`, доставлены Q-07, QRNG-карта, D6). Порядок далее заменён прямым решением владельца 27.11 — замена записана в `queue_history`, не молчанием | `VERIFIED` | Требуется пометка о замене: текущие `queue_position=2` и `requirements-map.ordering_note`/`queue_position` («after:vmq-onto-01+self-diag-01») описывают отменённое состояние |
| 2 | `FCT-209` · MAN-FCT-04 · 16 | то же | то же (та же формулировка обязательства) | `VERIFIED` | тот же |
| 3 | `FCT-211` · L00008 · 8 | `evidence/readiness-2026-11-27.md` sha `f96a16e4…` (HEAD `8de666579` на момент планирования, прод `c974d3b81`=2.58.256, `do_not_redo` 25 VERIFIED строк); `deploy-2.58.271.md` (§1 identity, §3 settings md5 `50887d36…`, prompts 29) | До реализации проверены HEAD, локальный `plans/current_task.md`, deployed SHA и переиспользование предыдущих обязательств; активные настройки и версии промптов зафиксированы сейчас (2.58.271) | `REVIEW` | Нет сводного снимка `git worktree list` и активных настроек **на момент старта S2** (27.11): в `workflow_state.md` лишь фрагментарные упоминания путей отдельных полос, md5 строк настроек зафиксирован начиная с `deploy-2.58.264` |
| 4 | `FCT-211` · MAN-FCT-06 · 18 | то же | то же | `REVIEW` | тот же |
| 5 | `FCT-011` · L00033 · 33 | этот файл, §1.1 (`git grep -nF` по `3a78484b9`: 0 совпадений для `tass.ru/obschestvo/28300527`, `news.mail.ru/society/73034228`, `m24.ru/news/10112026/962365`, `base.garant.ru/414931980` и всех четырёх ID); S6-U3 `raw/green-broad.txt` sha256 `43a94d98766aca1e1cb2c79751dd366c56de87910c411bb81c65cb2a77d8aca9` (1248 passed, включает `test_fc_trust_retrieval.py` и семантические retrieval-тесты) | Ссылки не закодированы ни в одном продуктовом пути выложенного SHA ⇒ контрольная база не является whitelist и не подставляет готовый ответ; поиск по смыслу покрыт детерминированными тестами | `REVIEW` | Прогон кандидатный (`f6cd011e0`, база `3a78484b9`), ревью S6-U3 ещё не выдано; нужен один live-прогон тезиса без ссылок (`-m live_provider -k "real_provider fresh_claim"`) |
| 6 | `FCT-011` · L00034 · 34 | то же | то же | `REVIEW` | тот же |
| 7 | `FCT-011` · L00035 · 35 | то же | то же | `REVIEW` | тот же |
| 8 | `FCT-011` · L00036 · 36 | то же | то же | `REVIEW` | тот же |
| 9 | `FCT-131` · L00203 · 203 | §2, строка 1 (`plans/features/pvr-fc-corrective-01/requirements-map.json` sha256 `15c2964c9c903a8931f22873d11e4a4ac8f7296203b67dbee9388cb759e986b4`) | Сверка PVR-FC зафиксирована таблицей «статус/evidence/deployed SHA → переиспользовано/нужен фикс»; PVR UI и история промптов не перезапускаются (промпты фактчека запинены `4cd1e893…`, 29 ключей, md5 настроек `50887d36…` неизменен в 2.58.264→2.58.271) | `VERIFIED` | Карта PVR-FC не привязана к deployed SHA (`deployed_commit=""`, кандидат `ce6b27f9` ≠ релизный `a9e91310`) — фикс при закрытии старых строк (S8/FCT-225) |
| 10 | `FCT-132` · L00204 · 204 | §2, строка 2 (`plans/features/factcheck-clean-publication/requirements-map.json` sha256 `15a392a89f49320031be7638ece8f60e62d1d2885f28082868cd961b2991e55c`) | FCP-01…FCP-06 замаплены в строки FC (`covered_by` карты) и не перезапускаются; принято решение по каждой строке | `VERIFIED` | Карта FCP без `candidate_commit`/`deployed_commit` и с `strict_evidence=false`; для `FCP-07` нет `covered_by` (нужен маппинг на FCT-176/FCT-174) |
| 11 | `FCT-133` · L00205 · 205 | §2, строка 3 (`plans/features/evol/requirements-map.json` sha256 `cdf9f0b2cea91f7bec98013234d2ba723d80c17f53e51a3929a210fc95be1a15`): `ASAP-FC-ADMISSION-01` 25 строк — 25 `VERIFIED`; `ASAP-FC-EVIDENCE-STYLE-02` 60 строк — 59 `VERIFIED` / 1 `PENDING`; источник владельца `plans/owner_inputs/2026-10-31-asap-fc-admission.md` sha `0aef0297…`, `…-evidence-style.md` sha `a3583981…`; на выложенном дереве `tests/test_evol_fc_admission.py` (22 теста) и `tests/test_evol_fc_evidence_style.py` (24 теста) — зелёные в `raw/green-broad.txt` sha `43a94d98…` | Принятые улучшения допуска/охвата не откатываются: строки существуют и подтверждены, соответствующие модули тестов на выложенной базе зелёные. Предпосылка «карты нет» у `ASAP-FC-EVIDENCE-STYLE-02` фактически неверна | `VERIFIED` | Обязательные правки карты FC: запись `open_provenance_gaps` по `ASAP-FC-EVIDENCE-STYLE-02` («строк требований в картах нет») устарела — строки есть (59 V / 1 P); evidence-указатели старой карты (`plans/features/evol/audit/w7-fc-admission.md`, `w10-fc-evidence-style.md`) отсутствуют в чекауте и в истории git ⇒ dangling; строка `ASAP-FC-ES-TELEMETRY` остаётся `PENDING` |
| 12 | `FCT-134` · L00206 · 206 | `deploy-2.58.271.md` §1/§3 (коммит `cd30faac1`): `factcheck_prompts_sha256=4cd1e893d8c5fed8566ed242af1b1c54d90da91d71bd6dd7b782f1415dde1bb4`, `category='prompts' 29`, `bot_settings md5=50887d362fe93bf7646beae77cce32c6` «совпадает с зафиксированным на релизе 2.58.264»; `evidence/fct-s5-u1-2026-11-28/implementation.md` + D-S5-1 (`factcheck_prompts.py` не трогается); `asap-fc-voice-01` строки `FCV-L1-05`, `FCV-ACC-08` = `VERIFIED` | Речевой стиль, активные версии промптов и режимы не снесены: файл канона и число prompt-ключей не менялись минимум с 2.58.264 по 2.58.271, сохранённые тексты не перезаписаны (md5 строк настроек тот же) | `VERIFIED` | — |
| 13 | `FCT-135` · L00207 · 207 | `evidence/fct-s3-retrieval-remaining-2026-11-28/raw/green-context-cfg06.txt` sha256 `f619b6bbc43413f2cc24e4d43c5d7e74a26170416f95787c35ccb35a7400d191` (16 passed, `tests/test_factcheck_context_cfg06.py`, кандидат `a50bcaf6a` → 2.58.263 `4cdd72e17`); `evidence/fct-s2-target-implementation-2026-11-27/review-r2.md` sha `cea97295…` (`TestReferentialHint`, Reply/forward/альбом); `raw/green-broad.txt` sha `43a94d98…` (включает `test_fc_trust_target.py`) | Новое доказательное разделение не разрушает разрешение контекстной цели и предыдущие Reply: контекстные и target-тесты зелёные на обеих базах | `REVIEW` | Доказательство контекста привязано к 2.58.263, а не к выложенному `3a78484b9`; нужен один прогон `test_factcheck_context_cfg06.py` + `test_fc_trust_target.py` на выложенном SHA (или подтверждение широкого прогона S6-U3 после его ревью) |
| 14 | `FCT-136` · L00208 · 208 | `raw/green-p0-fc.txt` sha256 `a612c41cb06331d45ca5f73cea5f30184ca48eba6c8813bee9890ac288f274d5` (37 passed, `tests/test_factcheck_p0_fc.py`) и `raw/green-w1-public-text.txt` sha256 `45d9a96bee5b1d4adfda51ba6db11c001ae411ac9e97f9c2444aa75846d75567` (38 passed) на кандидате `a50bcaf6a` (2.58.263); `plans/features/cfg/requirements-map.json` sha `3767d9bc…`: `FC-R1-M1…M5` = `VERIFIED` (кандидат `97818475`, evidence `plans/features/factcheck-fix-2026-10-21/fc-r1-verification.md` sha `24ed2aa8…` + `review-fc-r1.md` sha `6782cede…`); `raw/green-broad.txt` sha `43a94d98…` содержит `p0_fc`, `fc_r1`, `post_release_w1` | Ранее подтверждённые части p0-factcheck-post-release и FC-R1 остаются стабильными на продуктовом коде, а изменённые контракты получили независимые ревью (S2/S3/S4/S5), а не перенос старых зелёных тестов | `REVIEW` | Те же прогоны не выполнены на `3a78484b9`; нужен один прогон `test_factcheck_p0_fc.py` + `test_factcheck_post_release_w1.py` + `test_factcheck_fc_r1_fix.py` на выложенном SHA |
| 15 | `FCT-214` · MAN-FCT-03 · 15 | `plans/features/fc-trust-01/slice-graph.json` (порядок зависимостей P0-срезов) + фактический порядок: S1–S5 закрыты раньше S6/S7/S8 (`evidence/` каталоги, `progress_scope.queue_note` 2.58.271) | P0-срезы (цель, семантика, retrieval, доказательства, вердикт, публикация) закрывались раньше P1 наблюдаемости и UX | `VERIFIED` | — |
| 16 | `FCT-212` · MAN-FCT-07 · 19 | `plans/owner_inputs/2026-11-11-fc-trust-01-current-task-excerpt.md` sha256 `7e25f03e5dac117659643144bda18ca5e4984e781583142952c6b311e401f041`; `progress_scope.owner_inputs` `OI-2026-11-11-FC-TRUST-01`; отсутствие отмен в очереди (`pvr-fc-corrective-01` остаётся на позиции 14, `unified-reply` на 3); `deploy-2.58.271.md` §3 (настройки не тронуты) | Постановка заменяет только неотправленные черновики: ранее отправленные задачи в очереди сохранены, пользовательские настройки не изменены | `VERIFIED` | — |
| 17 | `FCT-130` · MAN-FCT-33 · 201 | `requirements-map.json` sha `411717db…`: `reuse_policy`, `inherited_contracts` (7 записей), `prohibitions`, ~45 записей `covered_by` в PVR-FC/FCP/EVOL/UR; `evidence/readiness-2026-11-27.md` sha `f96a16e4…` (§`do_not_redo`, 25 переиспользуемых VERIFIED строк) | Сверка с действующими картами выполнена до реализации (реализованные срезы помечены `covered_by`/`duplicate`, а не продублированы), и ни одна строка не стала `VERIFIED` по факту наличия кода (141 required → 40 V / 15 R / 8 RFL / 78 P) | `VERIFIED` | Отдельно: `evidence/fct-s1-contract-2026-11-28/contract-freeze.md` sha `699110c8…` этой сверки **не** содержит (в нём 0 упоминаний PVR-FC/FCP/ASAP-FC/EVOL) — ссылаться на него как на доказательство FCT-130 нельзя |
| 18 | `FCT-137` · MAN-FCT-34 · 210 | §2 этого файла (6 старых карт с статусом/evidence/deployed SHA и решением) + `reuse_policy` карты («существующие строки закрываются только после проверенной функциональности в общем релизе») | Таблица пересечений заполнена по каждому из 6 пересечений; правило закрытия старых строк зафиксировано, отдельных многомесячных исследований не создаётся | `VERIFIED` | — |
| 19 | `FCT-190` · MAN-FCT-37 · 255 | `deploy-2.58.271.md` §1–§3 (deployed SHA, три источника версии, схема v50, routes/appjs/prompts sha, настройки) + `deploy-2.58.264/raw/effective-flags.txt` sha `73dd83d8…` (`flags.factcheck_pipeline_v2=true`, per-chat overrides — пусто) + `release-2.58.265…271` история | Зафиксированы deployed SHA, effective-флаги, версии промптов, история релизов и карты | `PENDING` | Один реальный trace инцидента 10.11.2026 отсутствует: `tools/factcheck_incident_probe.py` и `tests/fixtures/fc_trust_incident/**` (write-scope S0 по `slice-graph.json`) на `3a78484b9` не существуют. Нужен read-only probe инцидента либо явная фиксация утраты trace с воспроизведением на обезличенном оригинале |
| 20 | `FCT-010` · MAN-FCT-10 · 30 | этот файл §1.1: `git grep` по `3a78484b9` — `Миронов`/`каникул`/`перенос выходных`/`28300527` = 0 совпадений в `services/ handlers/ tests/ config/ web/` (готового ответа нет) | Готовый ответ для новости в продукте не закодирован (негативная половина требования) | `PENDING` | Нужен replay через реальные входы (forward+caption+календарь) на S7-харнессе; `tests/test_fc_trust_acceptance.py` на `3a78484b9` отсутствует |
| 21 | `FCT-012` · MAN-FCT-12 · 38 | этот файл §1.1: тот же grep (0 совпадений) — «ожидаемый вывод не закодирован ни в коде, ни в фикстурах»; детерминированная часть вердикта покрыта `test_fc_trust_verdict.py` (24 теста, S4-U2) | Контрольный смысл не зашит в код/фикстуры; разделение «предложение ≠ принятое изменение» обеспечено вердиктным слоем | `PENDING` | Нужен прогон сценария 1 (пересланный пост с календарём: факт заявления установлен, принятие отделено, USD/RUB и ник не в evidence, частичный OCR не блокирует текст) — харнесса нет |
| 22 | `FCT-011` · MAN-FCT-11 · 32 | то же, что строки 5–8 | Само утверждение «внешняя контрольная база, не whitelist» подтверждено отсутствием URL/ID в продукте и семантическими retrieval-тестами | `REVIEW` | тот же |

Итог по слайсу: **10 `VERIFIED` / 9 `REVIEW` / 3 `PENDING`** (из 22 required).
`REVIEW`-остаток в 6 случаях из 9 — не дефект, а привязка к более раннему deployed SHA
(`a50bcaf6a`/2.58.263) либо кандидату `f6cd011e0`; закрывается прогоном на `3a78484b9`.

### 1.1 Выполненные read-only проверки (сырьё для двух строк и пяти FCT-011)

```
$ git grep -nF "<url|id>" 3a78484b9 -- services handlers web config
tass.ru/obschestvo/28300527    -> 0
news.mail.ru/society/73034228  -> 0
m24.ru/news/10112026/962365    -> 0
base.garant.ru/414931980       -> 0
28300527 / 73034228 / 962365 / 414931980 -> 0
$ git grep -lF "garant.ru" 3a78484b9            -> 0 файлов
$ git grep -niE "Миронов|каникул|перенос выходных|28300527" 3a78484b9 -- services handlers tests config web -> 0
$ git cat-file -e 3a78484b9:tools/factcheck_incident_probe.py   -> нет
$ git ls-tree 3a78484b9 -- tests/fixtures/fc_trust_incident     -> пусто
$ git ls-tree 3a78484b9 -- tests | grep test_fc_trust_acceptance -> нет
```

## 2. D-S8-1: старые карты (FCT-131…FCT-136)

Все sha256 — файлов в планировочном чекауте на момент чтения.

| № | Строка | Старая карта · sha256 | Строки пересечения и их фактический статус | Evidence и deployed SHA | Решение | Нужен фикс |
|---|---|---|---|---|---|---|
| 1 | `FCT-131` | `plans/features/pvr-fc-corrective-01/requirements-map.json` · `15c2964c9c903a8931f22873d11e4a4ac8f7296203b67dbee9388cb759e986b4` | 46 строк пересечения: верхнеуровневые `FC-01…FC-07` — 7 `PENDING`; `C4.1…C4.14` — 13 `PENDING` + `C4.9 VERIFIED`; подстроки `FC-0x.y` — 22 `VERIFIED` + 3 `PENDING` (`FC-06.1…06.3`) ⇒ **23 V / 23 P**. Отдельно `PVR-*` (UI/история промптов): 41 строка — 37 `VERIFIED` / 4 `PENDING` | evidence у `FC-0x.y` — по 1–3 записи с `artifact_path` (`artifact_commit`/`ref`); **`deployed_commit=""`**, `candidate_commit=ce6b27f9…`; фактический релиз 2.58.180 (`721bab10`) / 2.58.181 (`92070d0e`) с кандидатом `a9e91310` (`readiness-2026-11-27.md` §`do_not_redo`, `requirements-map.inherited_contracts`) | **reused**: реализованные подстроки не перевыпускаются (`inherited_contracts`: «повторно не реализуются»), `covered_by` FC→PVR-FC покрывает ~25 обязательств; PVR UI/история промптов не перезапускаются — канон промптов фактчека запинен (`4cd1e893…`), число prompt-ключей 29 и md5 настроек `50887d36…` неизменны с 2.58.264 | Привязать карту к deployed SHA (сейчас пусто, кандидат в карте расходится с релизным `a9e91310`); верхнеуровневые `FC-01…07`/`C4.x` закрывать только после проверки в общем релизе (FCT-137, S8/FCT-225) |
| 2 | `FCT-132` | `plans/features/factcheck-clean-publication/requirements-map.json` · `15a392a89f49320031be7638ece8f60e62d1d2885f28082868cd961b2991e55c` | `FCP-01…FCP-07` — 7 required, **все `PENDING`**, evidence нет ни у одной; 12 context-строк `PENDING` | **deployed SHA отсутствует** (`candidate_commit=""`, `deployed_commit=""`, `strict_evidence=false`, `slice_graph_path=""`) — карта никогда не биндилась | **reused**: `covered_by` карты FC закрывает `FCP-01`→FCT-801/804/904, `FCP-02`→FCT-701/805, `FCP-03`→FCT-104/702, `FCP-04`→FCT-501/503, `FCP-05`→FCT-023, `FCP-06`→FCT-803; реализованные части не перезапускаются | `FCP-07` (Reviewer проверяет фактический вход Verbalizer, выход и опубликованный текст) **без `covered_by`** — добавить маппинг на FCT-176/FCT-174 (S7 сценарий 11); задать candidate/deployed при первом закрытии |
| 3 | `FCT-133` | `plans/features/evol/requirements-map.json` · `cdf9f0b2cea91f7bec98013234d2ba723d80c17f53e51a3929a210fc95be1a15` | `ASAP-FC-ADMISSION-01` — 25 строк, **25 `VERIFIED`**; `ASAP-FC-EVIDENCE-STYLE-02` — 60 строк, **59 `VERIFIED` / 1 `PENDING`** (`ASAP-FC-ES-TELEMETRY`, evidence пусто) | evidence строк → `plans/features/evol/audit/w7-fc-admission.md` и `…/w10-fc-evidence-style.md`: **обоих файлов нет в чекауте и в истории git** (`git log -- path` пуст) ⇒ dangling-указатели. `deployed_commit=bd0f38ed1bb08e9787c67c516b1ce76f1da42cb7`, `candidate_commit=0b198ad2…` | **reused**: источник владельца существует (`owner_inputs/2026-10-31-asap-fc-admission.md` sha `0aef0297…`, `…-evidence-style.md` sha `a3583981…`), а на выложенном `3a78484b9` модули `tests/test_evol_fc_admission.py` (22) и `tests/test_evol_fc_evidence_style.py` (24) зелёные в широком прогоне S6-U3 (1248 passed) | Исправить запись карты FC `open_provenance_gaps` («строк требований в картах нет» — неверно, строки есть); честно зафиксировать отсутствие `w7`/`w10` и перепривязать evidence на owner source + тесты; `ASAP-FC-ES-TELEMETRY` остаётся `PENDING` (trace-телеметрия не реализована) — это не блокер FC |
| 4 | `FCT-134` | `plans/features/asap-fc-voice-01/requirements-map.json` · `d7a17478cb4948557791ab72cef47a6e38baed9804432e94fcb7fe9599e0efcd` | `FCV-*` 93 строки: **37 `VERIFIED` / 56 `PENDING`**; для совместимости существенны `FCV-L1-05` (единственный источник истины, версии/provenance) и `FCV-ACC-08` (registry: активные редакции и история) — обе `VERIFIED` | `deployed_commit=40d615f1011c2ed80badf8d8d430b696e16a4ea3`, `candidate_commit=5fc2ded5…`; текущая проверка совместимости — пины `deploy-2.58.271`: `factcheck_prompts_sha256=4cd1e893…`, prompts 29, md5 `50887d36…` (= 2.58.264); D-S5-1: `factcheck_prompts.py` не меняется | **reused / совместимо**: стиль, активные версии промптов и режимы не сносятся, сохранённые тексты не перезаписываются | Для FC фикса нет. 56 `FCV-PENDING` — собственный остаток VOICE-01, не работа FC и не блокер |
| 5 | `FCT-135` | `plans/features/evol-reply-context-integrity-01/requirements-map.json` · `01efa190f1130fd0ec2157cb2702659ea4dc4b7d1ab794a2a06298ec9036be8a` | 312 items: 148 required `VERIFIED` / 137 required `PENDING` / 65 context; 43 additional: 11 V / 27 P / 5 duplicate. Пересечение с FC: `RC-S031`, `RC-TGT-EXPLICIT-HINT`, `RC-MED-RELATION-NOT-PRESENCE` — `VERIFIED`; `RC-S025`, `RC-S041`, `RC-MED-ALL-ROUTES`, `RC-CLM-NO-NEIGHBOR-PROOF` — `PENDING` (все уже замаплены в FCT через `covered_by`) | evidence у VERIFIED-строк — S2/aналогичные артефакты; `deployed_commit=2de11dc0c3a836b44e047484a80ddb0425891ad0`, `candidate_commit=fb761f73…` | **reused**: контекстная цель не откатывается — `tests/test_factcheck_context_cfg06.py` 16 passed (`raw/green-context-cfg06.txt` sha `f619b6bb…`) и target-тесты (`review-r2.md` sha `cea97295…`) | Закрывать `RC-*` строки только после проверки в общем релизе; перепривязка к `3a78484b9` — при закрытии (сейчас карта привязана к 2.58.2xx-линии `2de11dc0`) |
| 6 | `FCT-136` | `plans/features/p0-factcheck-post-release/requirements-map.json` · `420d888202b970b1eda83ad1607ce86701b85ce54672c163c0ee5654bfde9a9a`; `FC-R1` — `plans/features/cfg/requirements-map.json` · `3767d9bcbe5cd5ff0e8522532ee96d1c84406bc6b0aabdea04e62fb5b08c5e7f` | `p0-factcheck`: 60 required `VERIFIED` (29 items + 31 additional), 1 `READY_FOR_LIVE`, 192 duplicate `PENDING` + 2 context. `FC-R1-M1…M5` — 5 `VERIFIED` | `p0-factcheck`: `deployed_commit=95e6c7c9f4b6bdf18c27af51079c2878f801f2ac` (2.58.139), `candidate_commit=98a4254f…`; evidence `evidence/w1.md`+`review-w1.md`, `plans/reports/final-report-p0-cycle-2026-10-27.md`. `FC-R1`: кандидат `97818475…`, evidence `plans/features/factcheck-fix-2026-10-21/fc-r1-verification.md` sha `24ed2aa8…`, `review-fc-r1.md` sha `6782cede…` | **reused**: регрессия на текущем коде — `test_factcheck_p0_fc.py` 37 passed (`raw/green-p0-fc.txt` sha `a612c41c…`), `test_factcheck_post_release_w1.py` 38 passed (`raw/green-w1-public-text.txt` sha `45d9a96b…`), `test_factcheck_fc_r1_fix.py` в широком прогоне (1248 passed) | Старые deployed SHA (95e6c7c9 — 2.58.139) историчны: не переписывать, перебиндить только при закрытии строк (S8/FCT-225). Прогоны выше — на `a50bcaf6a`/2.58.263, нужен тот же набор на `3a78484b9` |

## 3. Готовые evidence-записи для вставки в карту

Вставка без переписывания; `candidate_commit` = выложенный SHA, на котором выполнялся прогон.

### FCT-906 (`FCT-S6-OBSERVABILITY`, «админка показывает effective/источник/влияние»)

```json
"evidence": [
  {
    "type": "test",
    "candidate_commit": "3a78484b92a6f3ba1273360e4a34de396dcf52f1",
    "artifact_path": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct906-param-coverage.txt",
    "artifact_sha256": "a9c2e287edf9da46f76c7d7b7f14381fb5eed97960c31dcecd82f234be4e7567",
    "ref": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct906-param-coverage.txt sha256=a9c2e287edf9da46f76c7d7b7f14381fb5eed97960c31dcecd82f234be4e7567; tests/test_fc_trust_retrieval.py",
    "observation": "На выложенном 3a78484b9 (2.58.271) pytest tests/test_fc_trust_retrieval.py -q -k 'owner_param or owner_value or admin_config or limits_resolve' = 7 passed / 63 deselected. Выборка разрешается ровно в 7 node ids (все без параметризации): test_factcheck_owner_params_are_registered_for_admin, test_factcheck_owner_param_types_match_planner_contract, test_factcheck_owner_param_defaults_come_from_code_canon, test_factcheck_owner_params_are_seeded_with_defaults, test_owner_value_reaches_effective_limits_with_provenance, test_admin_config_shows_factcheck_defaults_before_first_save, test_limits_resolve_existing_keys_with_provenance. Они утверждают: ключи limits.factcheck_* зарегистрированы в существующей группе limits_factcheck с per_chat=true, не hidden, не secret; типы соответствуют контракту планировщика; заводские значения берутся из код-канона; сид даёт реальные значения; значение владельца доходит до effective-лимитов с источником наследования; админ-конфигурация показывает заводские значения до первого сохранения. Живой UI-снимок effective на проде этим прогоном не измерялся."
  }
]
```

### FCT-317 (`FCT-S6-OBSERVABILITY`, «длина ответа / бюджет доказательства / антиспам разведены»)

```json
"evidence": [
  {
    "type": "test",
    "candidate_commit": "3a78484b92a6f3ba1273360e4a34de396dcf52f1",
    "artifact_path": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct906-param-coverage.txt",
    "artifact_sha256": "a9c2e287edf9da46f76c7d7b7f14381fb5eed97960c31dcecd82f234be4e7567",
    "ref": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct906-param-coverage.txt sha256=a9c2e287edf9da46f76c7d7b7f14381fb5eed97960c31dcecd82f234be4e7567; tests/test_fc_trust_retrieval.py",
    "observation": "Бюджет поискового доказательства задан отдельными измеряемыми ключами: limits.factcheck_max_queries_total, limits.factcheck_search_text_chars, limits.factcheck_page_size, limits.factcheck_excerpt_chars, limits.factcheck_primary_fetches, limits.factcheck_retrieval_seconds(_max), limits.factcheck_refine_calls, limits.factcheck_claim_portion — все зарегистрированы с per_chat=true и заводским значением из код-канона; значение владельца доходит до effective-лимитов с provenance (7 passed / 63 deselected на 3a78484b9). Прогон не включает limits.factcheck_max_symbols (длина пользовательского ответа) и limits.factcheck_cooldown_seconds: их effective-показ этим прогоном не подтверждён."
  },
  {
    "type": "test",
    "candidate_commit": "3a78484b92a6f3ba1273360e4a34de396dcf52f1",
    "artifact_path": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct1001-904-adjacent.txt",
    "artifact_sha256": "5cd01a0bb6c4f1cebfce798d80d19340061886c7bdb50a701296e081ea68d6e1",
    "ref": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct1001-904-adjacent.txt sha256=5cd01a0bb6c4f1cebfce798d80d19340061886c7bdb50a701296e081ea68d6e1; tests/test_evol_fc_admission.py",
    "observation": "pytest tests/test_evol_fc_admission.py tests/test_fc_trust_render.py -q на 3a78484b9 = 57 passed. В составе модуля допуска: test_single_flight_and_antispam_preserved (single-flight и антиспам на месте), test_settle_cooldown_reports_actual_outcome и test_retry_after_early_refusal_not_blocked (кулдаун списывается по фактическому исходу, ранний отказ не блокирует повтор). Сетевые и транспортные защиты не сняты; адаптивность обсуждается отдельно от них."
  }
]
```

### FCT-1001 (`FCT-S4-EVIDENCE-VERDICT`, «отказы/лимиты не списываются зря»)

Запись ниже покрывает **только** возврат лимита/single-flight/антиспам/кулдаун. Провайдерский
fallback, backoff, кооперативная отмена и глобальный дедлайн в этот прогон **не входят**
(`tests/test_fc_trust_retrieval.py` в команде отсутствует) — строка остаётся `PENDING`
до прогона `pytest tests/test_fc_trust_retrieval.py -q -k "provider_timeout or provider_error or rate_limit or global_deadline or cancelled"`.

```json
"evidence": [
  {
    "type": "test",
    "candidate_commit": "3a78484b92a6f3ba1273360e4a34de396dcf52f1",
    "artifact_path": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct1001-904-adjacent.txt",
    "artifact_sha256": "5cd01a0bb6c4f1cebfce798d80d19340061886c7bdb50a701296e081ea68d6e1",
    "ref": "plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct1001-904-adjacent.txt sha256=5cd01a0bb6c4f1cebfce798d80d19340061886c7bdb50a701296e081ea68d6e1; tests/test_evol_fc_admission.py",
    "observation": "57 passed на 3a78484b9 (tests/test_evol_fc_admission.py + tests/test_fc_trust_render.py). По лимитам и отказам зелёные: test_persistent_tracker_refund_deletes_slot (слот возвращается при техническом/раннем отказе), test_settle_cooldown_reports_actual_outcome и test_settle_cooldown_reports_refund_failure (возврат по фактическому исходу, сбой возврата виден), test_retry_after_early_refusal_not_blocked, test_single_flight_and_antispam_preserved, test_v2_stops_before_paid_search (v2 останавливается до платного поиска). Провайдерский fallback/backoff/кооперативная отмена/глобальный дедлайн этим прогоном не проверялись."
  }
]
```

## 4. Что остаётся и что требуется поправить

- Слайс `FCT-S0-CAUSE`: **10 `VERIFIED`, 9 `REVIEW`, 3 `PENDING`**.
- Держат эпик внутри S0 (12 строк): `FCT-211`×2 (L00008, MAN-FCT-06), `FCT-011`×5 (L00033–L00036, MAN-FCT-11), `FCT-135` (L00207), `FCT-136` (L00208), `FCT-010` (MAN-FCT-10), `FCT-012` (MAN-FCT-12), `FCT-190` (MAN-FCT-37).
- Вне S0 без изменений: `FCT-113`×4 — `REVIEW` (S1: 10 V / 4 R), `FCT-192` — `REVIEW` (S3: 16 V / 1 R).
- Требуемые правки **карты** (не строк, не кода): (1) пометка о замене порядка владельцем 27.11 в `ordering_note`/`queue_position`; (2) исправление `open_provenance_gaps` по `ASAP-FC-EVIDENCE-STYLE-02` (строки есть: 59 V / 1 P) и честная фиксация отсутствия `w7`/`w10`; (3) `covered_by` для `FCP-07`; (4) при закрытии старых строк — их привязка к deployed SHA общего релиза (сейчас у PVR-FC `deployed_commit` пуст, у FCP — нет биндинга вовсе).
- Противоречие в `acceptance.md` §2/§7 (для честности при связывании FCT-1001): прогон `57 passed` — это `tests/test_evol_fc_admission.py` + `tests/test_fc_trust_render.py`; `tests/test_fc_trust_retrieval.py` (отмена/rate_limit/дедлайн) в него не входил.
