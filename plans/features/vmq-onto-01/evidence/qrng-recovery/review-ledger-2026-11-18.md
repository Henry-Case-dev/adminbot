# Review-ledger QRNG P1–P4 — независимые verdict'ы Reviewer (PM-транскрипция)

| Поле | Значение |
|---|---|
| Автор файла | PM (привязка карты QAN-REC), **не** Reviewer |
| Дата | 2026-11-18 |
| Назначение | Единая точка, на которую ссылается `requirements-map-qrng-recovery-2026-11-17.json` для evidence-записей `type=review`. |
| Что это | Дословная транскрипция четырёх записанных verdict'ов Reviewer (P1/P2/P3/P4) из durable-состояния проекта. Reviewer в этих инкрементах **не коммитил отдельного файла-артефакта**; сам verdict существует, приводится здесь без изменения смысла. |
| Чего здесь нет | Нет `VERIFIED`, нет production-доказательств, нет новых проверок, нет claims, которых не было в записях Orchestrator'а/Reviewer'а. |
| Источник записей | `plans/workflow_state.md` на planning-коммите `255f673f` (мастер-линия), абзацы: P1 approved (`:423`), P2 approved (`:437`), P3 approved (`:461`), P4 approved (`:598`); ограничения фаз — в `implementation.md` каждого кандидата. Номера строк — по состоянию `255f673f`, дальше они сдвигаются. |
| Честный пробел | session id Reviewer'ов P1–P4 не сохранились: lane-реестр `WorkspaceData/agent_lanes/` этих прогонов не содержит (после очистки 19.11), поэтому `review_session` в карте не проставляется. |

## 1. P1 — `2e4c11cf` (база `34c25d09`, 2.58.213)

- **Verdict:** `Approved for P1 release preparation` (в карте: `verdict="Approved"`, `verdict_scope` ниже).
- **Кандидат:** `2e4c11cf` (`fix/qrng-p1`; corrective F1–F5 поверх `40be2117`/`438046d6`, база `34c25d09`).
- **Источник:** `plans/workflow_state.md` абзац «P1 is **Approved for P1 release preparation** at `2e4c11cf`…» (`255f673f:423`); предыдущий цикл — «The QRNG P1 review returned **Needs Fixes** on `438046d6`: F1…F4» (`:419`).
- **Что закрыто по записи:** F1 — 13 новых падений в семи неизменённых тестах из-за пина схемы 47→48; пин переустановлен на 48 без ослабления ассертов (102 passed). F2 — `/api/status` публиковал `last_batch.config_fingerprint`, равный отпечатку ключа ANU; заменено на explicit allowlist + `config_matches`, значения отпечатка наружу нет. F3 — `provider_reserve` не был fingerprint-scoped; теперь scoped + `provider_quarantined`/`reserve_quarantined`. F4 — удаление ключа снимало фильтр и снова открывало старые партии; пустой current теперь strict (`config_fingerprint IS NULL` — только легаси). F5 — формулировки evidence.
- **Прогоны по записи:** 29 P1, 196 random/QND, 197 schema/apps, 386 mandatory, webapp 1455/33, JS 117/4; RED на `438046d6` и M6–M8 записаны.
- **Ограничение, зафиксированное Reviewer'ом:** P1 **не** выпускается отдельным релизом до P4 — подсказка у поля ключа в UI всё ещё обещала зачисление проверочной партии, а API уже отдаёт `deposited=false`.
- **Явно не проверено (по записи):** живой ANU-запрос действующим ключом, production DDL — после деплоя; см. `p1/implementation.md` §4.

## 2. P2 — `84abc2e5` (база P1 `2e4c11cf`)

- **Verdict:** `Approved for P2 release preparation`.
- **Кандидат:** `84abc2e5` (`fix/qrng-p2`; corrective F1/N3 поверх `ba1619bc`).
- **Источник:** `plans/workflow_state.md` абзац «P2 is **Approved for P2 release preparation** at `84abc2e5`…» (`255f673f:437`); первый цикл — `:431` (реализация `ba1619bc`), corrective — `:435`.
- **Что закрыто по записи:** F1 — 4301-значная строка `length` в ответе LfDR давала сырой `ValueError` мимо контракта `LfdrError` и не отмечала failure у breaker'а; теперь ASCII-digit + предел 12 символов до `int()` плюс защитный `try/except`, итог `validation_failed`/`sent=true`/`fails=1`, есть регресс-тест. N3 — устаревший комментарий `status_snapshot` исправлен. Приёмка P3 «общий `LfdrClient` для resolve/refill» записана явно.
- **Прогоны по записи:** 63 P2, 29 P1, 196 random/QND, 386 mandatory, webapp 1455/33, JS 117/4; RED на `ba1619bc` показывает сырой `ValueError`, M8 убивает guard.
- **Явно не проверено:** LfDR в runtime-пути (это P3), живая доступность сервиса как SLA; см. `p2/implementation.md` §5.

## 3. P3 — `6cf4c32c` (код `835b2433`, база P2 `84abc2e5`) + evidence `81372732`

- **Verdict:** `Approved for P3 release preparation`.
- **Кандидат:** `6cf4c32c` (`fix/qrng-p3`; review target был `79b1e6ba`, код `d2ce1907`), docs-only evidence correction — `81372732`.
- **Источник:** `plans/workflow_state.md` абзац «Focused re-review of `6cf4c32c` (code `835b2433`) is **Approved for P3 release preparation**…» (`255f673f:461`); обязательная docs-only правка E1 — `:463` («Done at `81372732`»).
- **Что проверено независимо (по записи):** bounded failover ANU 401/429/500 → LfDR (refill `completed` с реальной партией, draw `quantum`/`provider_id=lfdr`, `prng_active=false`); all-fail → `failed` с attempts и нулём партий; breaker-open провайдер пропускается на следующем вызове; `fallback_enabled=false` не зовёт LfDR; заводской PRNG-дефолт `false` при сохранённом `true` владельца (`INSERT … ON CONFLICT DO NOTHING`); chat-scope `GET /api/config` скрывает ровно три selector-ключа от member, admin/global видят.
- **Прогоны по записи:** 51 P3, 29 P1, 63 P2, 310 random/QND, 386 mandatory, webapp 1455/33, JS 117/4, catalog 45/1; 12 мутаций убиты, sha256 модуля совпал.
- **E1 (docs-only, `81372732`):** `implementation.md` 37/296/1892 → 51/310/**1932/28** (+consumer 443/5), точные списки файлов в `repro-commands.txt` вместо плейсхолдеров, 28 broad- и 5 consumer-failing node id зафиксированы в `parity-failures-p3.json` с пустым set-diff против `84abc2e5`. Только evidence, продукт не менялся, повторного код-ревью нет. **Запись в `plans/workflow_state.md:463` называет 1949/26 — это цифра предыдущего прогона на другой выборке файлов; авторитет — сам артефакт `81372732` (63-файловый список, 1932/28).**
- **Важно для сборки:** `81372732` — ребёнок `6cf4c32c` на `fix/qrng-p3`, но **не предок** `7f0e50ac` (P4 ответвился от `6cf4c32c`). Значит одобренная docs-правка P3 в дереве кандидата отсутствует; поезд обязан включить `81372732` отдельным мержем (docs-only, без повторного ревью кода), иначе релизное evidence будет противоречить одобренной записи P3.
- **Явно не проверено:** живые запросы ANU/LfDR в runtime, production effective-state — после деплоя; см. `p3/implementation.md` §7.

## 4. P4 — `7f0e50ac` (продукт `52662927`)

- **Verdict:** `Approved for release preparation`.
- **Кандидат:** `7f0e50ac` (`fix/qrng-p4`; продукт — `52662927`, поверх `0fe92544`/`cbb3f9f7`; evidence-tip `901f569d` без изменений продукта).
- **Источник:** `plans/workflow_state.md` абзац «P4 is **Approved for release preparation** at `7f0e50ac` (product `52662927`)…» (`255f673f:598`); история цикла — `:516` (Needs Fixes), `:568` (corrective `70ec0b6f`), `:582` (re-review `70ec0b6f`), `:592`/`:594` (F5 coverage pin).
- **Что проверено независимо (по записи):** F1 — Sleep-карточка через один компонент `random-entry-card` на workspace-странице и в legacy-модалке, deep link `#/modules/sleep` и вход из каталога, ссылка ведёт на `#/modules/random`. F2 — e2e измеряет **применённый** CSS (`cssRules=2143`, computed 12 px), падает при `octet-stream`; статус-стаб не эхо primary (IBM `configured=false`, не зелёный); ветки 422 и disabled-модуля. F3 — fallback-стрелки в строке провайдера на 390/320. F4 — при выключенном модуле не печатается заводское значение. F5 — Python-пин `tests/fixtures/qrng_p4_random_keys.json` против `param_catalog` (hidden и read-only master исключены) и JS-сборка шести динамических ключей из реальной разметки; три RED-пробы убиваются. F6 — документированный merge-time дубль `WORKSPACE_TABS.mod_random` (решать в пользу B3). F7 — высота пустой IBM-карточки 127–128 px вместо 416 px.
- **Прогоны по записи:** JS 118/4 (те же pre-existing), e2e 35/35 (`cssRules=2143`), tab mapping 40, mandatory 386, random/QND 310, UI-мутации 12/12, e2e-мутации 4/4; Browser Use выполнен Reviewer'ом на отдельном headless Chrome (карточка видна, клик ведёт на страницу, CSS применён).
- **Явно не проверено:** живой TMA-клиент, живые ANU/IBM/LfDR и production effective-state — после деплоя; см. `p4/implementation.md` §5.

## 5. Покрытие QAN-REC этими verdict'ами

| Verdict | Строки карты, которые он покрывает как независимое одобрение |
|---|---|
| P1 `2e4c11cf` | `QAN-REC-REG-01` (реестр/канонический id), `QAN-REC-KEY-02`, `QAN-REC-KEY-03`, `QAN-REC-KEY-04`, `QAN-REC-RBAC-01`, `QAN-REC-SEC-01`, `QAN-REC-FALL-02` (PRNG-honesty), `QAN-REC-PROV-02` (provenance/entropy), `QAN-REC-EXC-02`, `QAN-REC-EXC-04`, `QAN-REC-EXC-05`, `QAN-REC-ARCH-01` |
| P2 `84abc2e5` | `QAN-REC-LFDR-01` |
| P3 `6cf4c32c` | `QAN-REC-SEL-01`, `QAN-REC-SEL-02`, `QAN-REC-FALL-01`, `QAN-REC-EXC-03`, `QAN-REC-CFG-01`, `QAN-REC-RBAC-02`, `QAN-REC-UI-02` (status-DTO часть), `QAN-REC-ACT-01` (источник данных) |
| P4 `7f0e50ac` | `QAN-REC-UI-01`, `QAN-REC-UI-02` (витрина), `QAN-REC-UI-03`, `QAN-REC-UI-04`, `QAN-REC-UI-05`, `QAN-REC-ACT-01` (витрина), `QAN-REC-LLM-01`, `QAN-REC-EXC-01` |

Привязка «verdict → конкретный req_id» — работа PM по трассировке одобренного объёма фазы. Reviewer одобрял **фазу** (кандидат целиком), а не каждую строку по отдельности; отдельного per-row verdict'а не существует, и это здесь не изобретается.

## 6. Отложенные (postdeploy-only) строки

`READY_FOR_LIVE` ставится только строкам, чья приёмка физически требует deployed-кандидата: нет отдельного preprod-контура, production — единственная реальная среда. Это `QAN-REC-FALL-01`, `FALL-02`, `PROV-02`, `UI-02`, `KEY-01`, `SEC-01`, `CFG-01`, `ANU-01`, `LFDR-01`, `ACT-01`, `DEPLOY-01`.

Каждая фаза в своём одобренном evidence прямо записывает, что живые проверки — последеплойные и **не** заявляются (`p1` §4 п.5–6, `p2` §5 п.1 и п.5, `p3` §7 п.2, `p4` §5). Поэтому одобрение «for release preparation» включает отложенную живую проверку как известную границу, а не как открытый дефект.

**Честная оговорка:** отдельного per-row объекта `approved_postrelease_wait` Reviewer не выпускал. Объект `postrelease_wait` в карте сформулирован Orchestrator'ом/PM (trigger = deploy поезда QRNG на базе deployed 2.58.216, owner = DevOps/Reviewer, `contract_ref` = соответствующее ограничение фазы) и записан в review-evidence как `approved_postrelease_wait`, потому что он выражает ровно ту отложенную проверку, которую одобренный evidence объявляет последеплойной. Если Orchestrator считает нужным формальный per-row sign-off, его может выдать один focused reviewer delta; этот файл такого sign-off не подменяет.

## 7. Что этот ledger **не** даёт

- Не даёт права на `VERIFIED`: ни одна строка не может стать `VERIFIED` до фактического деплоя и postdeploy-проверок на exact deployed SHA.
- Не заменяет последеплойное evidence: 11 строк выше — ровно те, что закрываются только живой проверкой.
- Не расширяет одобренный объём: наблюдения в карте ограничены тем, что записано в verdict'ах и в `implementation.md`/`tests-*.json` каждой фазы.
- Не трогает IBM: `QAN-REC-IBM-01..03` остаются `PENDING`/`blocked_external` (нет IAM/instance/CRN/backend, нулевой бюджет платных job'ов; P5).
