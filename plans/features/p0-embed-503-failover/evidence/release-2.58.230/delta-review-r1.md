# Delta-review 2.58.230 — REL230-F1: PCI-bound admission блокирует рабочий Google fallback

- Задача: `p0-embed-503-failover` (P0). Ревью независимое; код/тесты/карта/очередь не менялись.
- Кандидат: branch `release/p0-embed-503-failover-2.58.230`, tip `50e01523e2f82f58a5eb7fa48923e63e59627f89`,
  content/bump `9d5cf5173fcf835974205aeeef373766b14a18bd`, code cherry-pick
  `a319431cf2b0361f4219bc1ac4b279cc48b75a98` (reviewed `4ace0a3ae52c321edfd2ef425d933198b6d08377`).
- Base/rollback: `94e227a2c096f4cc7b987c3253563bf0df442d17` (2.58.229, schema 48, DDL 0).
- Owner input: `plans/owner_inputs/2026-11-22-p0-embed-503-failover.md` (sha256 `d23bf6f9…28f09`) +
  **уточнение** `plans/owner_inputs/2026-11-22-p0-embed-admission-clarification.md`
  («admission — это MSI, PCI — только подключение»; критерий завершения: 503 apinet → Google fallback →
  новый факт получает настоящий вектор и находится через semantic search).
- Дата: 2026-11-22, локальное время 06:20 (+12). Деплой/SSH/LLM/прод не выполнялись.

## 0. Вердикт

**NEEDS_FIXES — блокер REL230-F1 (IN_SCOPE, owner clarification от 22.11.2026).**

Код 5xx/timeout-failover исправлен и проверен, но продуктовый критерий владельца не выполнен: при
одинаковом MSI (`gemini-embedding-001`, dim 3072/4, то же preprocessing/generation) и отличающемся
только PCI (apinet → Google) кандидат **отбрасывает реальный Google-вектор** и оставляет факт text-only.
Причина конкретная: durable admission сравнивается по `conn` (PCI), а не по `space` (MSI), и новый
write-гейт требует `state=compatible`, которого при смене шлюза не бывает без PCI-специфичной записи.
Это не доказанная несовместимость модели; это ложная блокировка штатного fallback.

```json
{
  "artifact": "P0-EMBED-503-FAILOVER delta-review r1",
  "task": "p0-embed-503-failover",
  "ticket": "P0-EMBED-503-FAILOVER",
  "reviewed_tip": "50e01523e2f82f58a5eb7fa48923e63e59627f89",
  "reviewed_content_tip": "9d5cf5173fcf835974205aeeef373766b14a18bd",
  "reviewed_code": "a319431cf2b0361f4219bc1ac4b279cc48b75a98",
  "reviewed_code_source": "4ace0a3ae52c321edfd2ef425d933198b6d08377",
  "base_rollback": "94e227a2c096f4cc7b987c3253563bf0df442d17",
  "base_version": "2.58.229",
  "version": "2.58.230",
  "verdict": "NEEDS_FIXES",
  "deploy_allowed": false,
  "blocking_findings": ["REL230-F1"],
  "in_scope_blocking": ["REL230-F1"],
  "critical_out_of_scope": [],
  "nonblocking": ["REL230-N01", "REL230-N02", "REL230-N03", "REL230-N04"],
  "owner_inputs": [
    "plans/owner_inputs/2026-11-22-p0-embed-503-failover.md",
    "plans/owner_inputs/2026-11-22-p0-embed-admission-clarification.md"
  ],
  "lineage_ok": true,
  "merge_commits_in_range": 0,
  "patch_id_identical": true,
  "product_scope_only_3_files": true,
  "ddl": 0,
  "schema": 48,
  "new_suite": "10/10 passed",
  "profile_15_files": "585 passed / 0 failed",
  "pin_guard": "856 passed / 4 failed (same ids; no candidate-caused pin breach)",
  "red_on_base": "6 failed / 4 passed (4 assertion-level: k-primary repeated instead of failover)",
  "mutants_killed": [
    "M1 exclusion ignored -> 3 failed",
    "M2 route admission always allowed -> 1 failed",
    "M3 no parking/exclusion -> 6 failed"
  ],
  "e2e": {
    "B1": "138/0 OK",
    "B2": "92/0 OK",
    "B3": "131 checks / 1 failure detail_closed (reproduced on base too)"
  },
  "verified": false
}
```

## 1. Линия и состав (проверено самостоятельно)

| Проверка | Факт |
|---|---|
| Ancestry | `94e227a2c` — предок `50e01523e` (`merge-base --is-ancestor` rc=0) |
| Merges в `94e227a2c..50e01523e` | 0 |
| cherry-pick vs reviewed | `patch-id --stable` = `cda0175b…` у обоих; обычный `patch-id` = `482e794b…` у обоих; `git diff 4ace0a3ae a319431cf -- <3 файла>` пусто |
| Product-diff `94e227a2c..9d5cf5173` | только `services/embedding_control_plane.py`, `services/summary_memory.py`, `config/settings.py` |
| DDL / migrations / prompts / web | пусто; `APP_VERSION = "2.58.230"` |
| Bump | 32 файла / 35+ / 35−; все 31 не-settings файла становятся байт-идентичными после нормализации `2.58.230→2.58.229` (включая экранированный `2\.58\.230`) |
| BOM/CRLF | `settings.py`: BOM, 3645 CRLF + 1 bare LF; services/новый тест — LF; профиль не изменился |
| `git grep 2.58.229` вне `plans/` | только историческая строка changelog в `settings.py`; живых пинов нет |
| `git diff --check` | чисто для code `a319431cf^..a319431cf` и bump `2cfd20854..9d5cf5173` (trailing whitespace есть только в сохранённых raw-логах evidence) |

Замечание к evidence: в `assembly.md` указан patch-id `97cbf4ca…` — я его не воспроизвёл ни `--stable`,
ни обычным режимом (`cda0175b…` / `482e794b…`), но инвариант «код идентичен reviewed» доказан прямым
diff и совпадением patch-id между сравниваемыми коммитами.

## 2. Блокер REL230-F1 (IN_SCOPE, owner clarification)

**Severity:** P0 functional (продуктовый критерий владельца), не стиль и не «наблюдение».

**Ожидаемо (owner 22.11.2026, §1–4):** одинаковые MSI/model/dims/preprocessing/generation → fallback
допускается к записи в действующий индекс; PCI — только подключение и не является доказательством
несовместимости. Если доказательства эквивалентности не хватает — **одна** ограниченная canary на
**сохранённых векторах старого индекса**, затем durable admission; иначе text-only. Критерий завершения:
503 → Google → новый факт имеет настоящий вектор и находится semantic search.

**Фактически (кандидат):**

1. Durable admission привязан к PCI. `format_admission(space, conn, …)`
   (`services/embedding_control_plane.py:2872`) пишет `conn`; `admission_valid` (`:2905-2920`)
   требует `admission["conn"] == conn_now` (docstring: «Смена шлюза/квоты → новый PCI → нужна одна
   повторная проба»).
2. При совпавшем MSI и другом PCI резолвер не объявляет совместимость: `resolve_index_compat`
   (`:3586-3593`) не проходит по admission и уходит в ветку `:3631-3637`: `state=insufficient`,
   `reason_code=compat_not_proven`, `class=COMPATIBILITY_UNKNOWN`, `needs_probe=true`,
   `action=retry_canary` — то есть «MSI совпал, допуска нет».
3. Новый write-гейт признаёт только `serviceable && state == compatible`:
   `services/summary_memory.py:3227-3232` (`_serving_route_write_allowed`). Для Google-маршрута
   это `False`.
4. Вектор выбрасывается на всех путях: `_save_graph_fact_embedding` (`summary_memory.py:5671-5679`)
   → `batch.text_only += 1`, `EmbeddingRouteNotAdmitted`, `return False`; archive-путь
   (`~7880`) → `return`; backfill-циклы (`~3769`, `~3855`) → `break` (deferred).
   Строка факта остаётся (FTS), векторной строки нет.
5. Кандидат сам это кодифицирует: `tests/test_p0_embed_503_failover.py:361-376` после реального
   Google 200/3072 утверждает `graph_facts_vec == 0` и отсутствие cache-hit; `:393-404` требует
   вручную переписать `config_revision` на `format_admission(space, conn_google, …)`
   (PCI-специфичный admission), и только тогда запись разрешается. Это ровно та ложная блокировка,
   которую владелец запретил.
6. Внутреннее противоречие проекта: существующий read-гейт `_index_generation_ok`
   (`summary_memory.py:2972-2975`) прямо документирует «смена только API-шлюза при той же модели не
   закрывает индекс (адаптер/квота/хост — провенанс, не пространство)» и остаётся открытым. Новый
   write-гейт требует обратного: индекс открыт на чтение, но запись от другого PCI запрещена.
7. Требуемый владельцем механизм уже существует и не используется для этого маршрута:
   `compat_probe` (`embedding_control_plane.py:3391`) / `_compat_probe_once` (`:3266`) —
   проба **новых** векторов против **старых** строк индекса; `needs_probe=true` /
   `action=retry_canary` и есть сигнал её запустить; durable admission пишется существующим
   adopt-путём (`_ensure_index_compat_inline`).

**Reproducer (мой независимый пробник, temp-копия байтов кандидата, вне продукта):**

```
[probe] live vec rows before: 1
[probe] MSI(served)==MSI(active): True | dims: 4
[probe] PCI primary: f48365cea61e77ef | PCI google: b5cf39b6eb4f6d80
[probe] admission stored: {"space": "b4a553446743779d", "conn": "f48365cea61e77ef", "checked": 12, "mean": 1.0}
[probe] compat: {"state": "insufficient", "reason_code": "compat_not_proven",
                 "class": "COMPATIBILITY_UNKNOWN", "serviceable": false,
                 "needs_probe": true, "action": "retry_canary"}
[probe] write_allowed(google, same MSI): False
1 passed
```

**Последствие:** критерий владельца «новый факт получает настоящий вектор и находится semantic search»
не выполняется; накопленный text-only backlog не восстанавливается через fallback; формулировки
`E503-IDENTITY-01`/`E503-ACCEPT-MATRIX-01` в текущем виде недействительны.

**Не является:** дефектом failover-маршрутизации (она работает), доказательством несовместимости модели,
или вопросом на согласование владельцу. Исправление — минимальное изменение существующего контракта
admission/write-path; без нового identity-механизма, без переиндексации, без смены модели.

## 3. Что проверено и в порядке (чтобы c5 не переделывал)

- **Тесты (tip, мой прогон):** новый `tests/test_p0_embed_503_failover.py` — **10 passed**;
  15-файловый профиль (включая `test_embedding_control_plane_asap4`, `test_embed_fallback_slots_routing`,
  `test_embed_identity_compat*`, `test_summary_memory`, `test_llm_client`, graphrag) —
  **585 passed, 0 failed**.
- **RED на базе** (`git archive 94e227a2c` + новый тест): **6 failed / 4 passed**; 4 падения —
  поведенческие (`assert ['k-primary','k-primary'] == ['k-primary','k-fb1']`), 2 — отсутствие
  `_PROVIDER_UNAVAILABLE_COOLDOWN_S`.
- **Мутации (мои):** убрать `if credential.alias in excluded` → 3 failed; `allowed = True` в
  route-admission → 1 failed; отключить парковку/исключение (`_mark_transport_failure` →
  `return False`) → 6 failed. Все три убиты новым набором.
- **pin-guard (24 Python-файла):** 856 passed / 4 failed, те же ID. 2 canon-падения воспроизведены на базе
  и на master; 2 diff-падения зависят от устаревших ref (`pre-round1026-a1`, `e8646af`). Решающий
  факт: множества `web/`-путей в diff от `e8646af` на базе и на tip **идентичны (37/37)**, а
  candidate-only пути — это только `plans/features/p0-embed-503-failover/**`,
  `plans/owner_inputs/2026-11-22-…` и новый тест; ни `web/`, ни `db/`, ни запрещённых путей
  кандидат не добавляет.
- **JS/синтаксис:** 4/4 JS-пина rc=0 (`HOTFIX7/8/9/10-…-OK`); `node --check web/app.js` rc=0;
  `py_compile` settings/обоих services/нового теста/обоих e2e-tools rc=0.
- **E2E (байты кандидата, temp-копия):** B1 `ui_mod_acl_m4b_status_e2e.py` — **138/0 OK**;
  B2 `ui_mod_acl_m4b2_status_e2e.py` — **92/0 OK**; B3 `ui_mod_acl_m4b3_status_e2e.py` — 131
  проверка, 1 падение `detail_closed`, воспроизведено и на base (см. REL230-N02).
- **Manifest (dry-run на tip):** `deployed_sha=50e01523e…`, `version=2.58.230`,
  `effect=deploy`, `dirty_tracked=false`; `previous_sha=null` без seed (в evidence —
  `9d5cf5173`/`94e227a2c`, см. REL230-N01).
- **Runbook:** честный — apinet не объявляется починенным, Google admission «unproven», один минимальный
  deployed-вызов, без mass/reindex, T0/T1 text-only, rollback `94e227a2c`, disk audit+cleanup, identity
  по строковому равенству HEAD и манифеста. После c5 в §5 нужно доказать именно запись вектора, а не
  только HTTP 200.
- **Состав/DDL:** только 3 файла продукта, schema 48 / DDL 0, новых флагов/эндпоинтов/промптов/UI нет.

## 4. Nonblocking (не вето, но зафиксировано)

| ID | Класс | Суть |
|---|---|---|
| REL230-N01 | evidence accuracy | `manifest-dry-run.json` снят на content-tip `9d5cf5173`, а ветка сверху имеет docs-only `50e01523e`. Деплой обязан сгенерировать манифест на хосте и записать фактический HEAD; нельзя выдавать `9d5cf5173` за deployed SHA, если выкатывается tip. |
| REL230-N02 | environment / evidence | B3 у меня 130/131 с `detail_closed` (два прогона на кандидате и один на базе). `web/`-байты кандидата байт-идентичны базе, поэтому это не регрессия кандидата; заявленные «131/131 OK» в моём окружении не воспроизводятся. |
| REL230-N03 | evidence accuracy | Утверждение «те же 4 pin-падения на базе» частично невоспроизводимо: в архиве без `.git` diff-тесты не выполняются, а на master один из двух diff-ID проходит. Нарушения кандидатом нет (см. §3). |
| REL230-N04 | backlog re-scope | `E503-R1-N01` (read/query path использует configured identity) остаётся backlog-only; `E503-R1-N02` («дополнительному alias нужен durable admission») после уточнения владельца должен быть переформулирован: допуск — по MSI + canary, а не по PCI. Не удалять и не превращать в отдельный блокер. |

## 5. Покрытые требования (пересмотр под уточнение владельца)

| ID | Статус после delta-review |
|---|---|
| `E503-FAILOVER-01` | PASS_CODE (маршрутизация 5xx/timeout на независимые ноги доказана RED/GREEN и мутациями) |
| `E503-AUTH-01` | PASS (401/403 не выводят независимые слоты; 429 уважает group cooldown) |
| `E503-IDENTITY-01` | **FAIL_CODE — REL230-F1** (admission PCI-bound; same-MSI fallback отбрасывается) |
| `E503-RECOVERY-01` | **FAIL — REL230-F1** (fallback-вектор не пишется, новые факты остаются text-only) |
| `E503-DIAG-01` | PASS_CODE (alias/provider/model, без секретов; R17 соблюдён) |
| `E503-ACCEPT-MATRIX-01` | **FAIL/PENDING — REL230-F1** (критерий «вектор + semantic» не выполнен; live-часть не заявляется) |
| `E503-EXCLUSIONS-01` | PASS (модель/индексы/DDL/промпты/UI/флаги не менялись; без переиндексации) |
| `E503-ROUTE-01` | EXTERNAL_EVIDENCE `f2540ac60` не перепроверялся (apinet 503 — внешний факт, не «починен») |
| `E503-REPORT-01` | PENDING_FINAL_REPORT (assembly/review честно не заявляют VERIFIED; после c5 обновить) |

## 6. Что должен доказать c5 (targeted re-review, без повторного полного аудита)

1. **same MSI + different PCI admitted:** при равных model/dims/preprocessing/generation и другом `conn`
   fallback получает запись в действующий индекс; в `graph_facts_vec` появляется строка, и **реальный
   vector/KNN search** находит этот факт (не только FTS).
2. **different MSI blocked:** при другой модели/размерности/preprocessing запись по-прежнему запрещена
   (text-only) с конкретным `reason_code`, без «доказанной несовместимости» из отсутствия PCI-записи.
3. **canary на старых векторах:** одна ограниченная проба существующим механизмом (`compat_probe`/
   `_compat_probe_once`) против сохранённых строк индекса, затем durable admission; не Google-vs-Google,
   не новый identity-контур, не переиндексация, не смена модели.
4. **Backfill:** накопленные text-only факты восстанавливаются идемпотентно; повторный backfill не дублирует.
5. **Primary recovery:** после исчезновения 503 маршрутизация возвращается на primary без потери данных,
   без mixed-space и без загрязнения cache под configured identity.
6. **Регрессии:** 10/10 нового набора (обновлённого под новый контракт), 15-файловый профиль 585+, B1/B2;
   мутации «same-MSI → блок» и «different-MSI → разрешено» должны быть убиты.

## 7. Ограничения этого ревью

- Не выполнялись: деплой, SSH, прод, live-провайдеры, изменения ключей/настроек/БД,
  `progress_scope.json`, `workflow_state.md`. Только локальные прогоны на байтах кандидата и
  чтение исходников.
- SEMANTIC-hit на кандидате доказать нельзя по построению: вектор не пишется; доказано отсутствие и причина.
- B3-падение `detail_closed` не атрибутировано кандидату (web не менялся) и воспроизводится на base.
- 2 pin-ID зависят от устаревших git-ref; полное воспроизведение «на базе» ограничено отсутствием `.git`
  в архивной копии.
- Никакой VERIFIED / «apinet починен» / «память восстановлена» не заявляется.
