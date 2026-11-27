# EMBED-IDENTITY-COMPAT — независимая проверка фактической доставки на e3467ccb7

- **Роль:** Reviewer (read-only по продукту/тестам/картам). Единственный записанный файл — этот артефакт.
- **Дата:** 2026-11-27.
- **Кандидат и deployed:** `e3467ccb787709650af3f493a88861e60ac51684` (2.58.245, 2026-11-25).
- **База сравнения старого доказательства:** `e4ee54f3cc12c39492c60eb2a0865f5da429454c` (2.58.113, 2026-10-23) — SHA, на который были привязаны 157 evidence-записей до исправления PM.
- **Проверочный worktree:** `WorkspaceData/worktrees/.../embed-identity-compat-d6cc6810a47c-951aa5a4`, detached на `e3467ccb7`, зарегистрирован через `workflow_housekeeping.py register-worktree`.
- **Текущий прод (проверено мной, read-only HTTP):** `GET https://admin-bot.duckdns.org/healthz` → `200 {"status":"ok","version":"2.58.257"}`; `GET /api/memory/embedding-change/preview?...` → `401 missing init data` (маршруты смонтированы, не 404). `9516c9125` (2.58.257) содержит `e3467ccb7` как предка (`git merge-base --is-ancestor` = да).
- **Итоговый вердикт:** **Needs Fixes** для whole-map delivery: 63 строки APPROVED, 4 NEEDS_EVIDENCE, 4 BLOCKED. Подробно — §7–§8. Вердикт не является отказом от доставки: сам выкат 2.58.245 подтверждён, но 4 строки нельзя честно привязать без решения по контракту.

## 1. Метод (три обязательных столпа)

1. **Фактическая реализация и вызывающие пути** прочитаны в дереве кандидата: `services/embedding_control_plane.py`, `services/summary_memory.py` (`_generation_gate`, `_index_generation_ok`, `_vec_write_allowed`), `services/graphrag_rebuild.py` (model-swap, `_activate`), `web/api/memory_agi.py` (preview/probe/state/start/cancel/resume), плюс тесты.
2. **Реальные утверждения тестов** прочитаны (не только имена): `test_scenario_01`, `scenario_03`, `test_antitheorem...`, `test_ident_02_*`, `test_canary_03_*`, `test_b1_*`, `test_model_swap_*`, `test_simpl*`, `test_p0_embed_admission_msi::test_same_space_without_canary_is_instant_compatible`. Проверено, что тест падал бы на сломанной реализации (например, `scenario_01` сначала требует `insufficient/needs_probe/serviceable=false`, потом ровно один embed-вызов).
3. **Самостоятельный риск-ориентированный контрпример** (не повтор прогона Builder): минимальный скрипт на модуле кандидата доказывает ключевое расхождение §3/F1 — при ACTIVE-строке с выводимым MSI смена connection объявляется compatible/INSTANT **без единого вызова пробы**, а legacy-строка без MSI уходит в `insufficient/needs_probe` с одной пробой. Результат и код — §6.

Дополнительно: 264 focused-теста прогнаны мной в worktree на `e3467ccb7` (§5), текущий прод проверен read-only по HTTP (выше), артефакты карты сверены по sha256 с фактическим содержимым (§4).

## 2. Lineage и что реально изменилось в embedding-коде

`git log --oneline e4ee54f3c..e3467ccb7 -- services/embedding_control_plane.py` (11 коммитов, только значимые):

- `30a2f868a`, `570e1eee5` — база EMBED-IDENTITY-COMPAT (октябрь).
- `60789cffa` — CANARY-03: проба пишет фактические model/revision/params.
- `0e853f7f6` — EVOL-010 (дефекты деградации, не семантика совместимости).
- `a319431cf`, `f90c0e593`, `8ca1371d3` — failover ног/квот (P0-EMBED-503).
- `3ffa6f2df` — **SIMPL-01..07**: смена провайдера/ключа больше не смена пространства; admission валиден по MSI, а не по PCI; при совпадении MSI — `INSTANT` без пробы; `insufficient` больше не паузит сборку; канонизация имени модели в MSI.
- `c9ef3dfa7` — F1: каноническая подпись модели в legacy-сравнении.
- `3e079d26e` (+ F2-фиксы `ba761b74e`, `21da28821`) — MODEL-SWAP-01..05: `model_override` для target-rebuild, фоновые поколения/чекпоинты/активация.

Итог по файлу: `+762/−169` между `e4ee54f3c` и `e3467ccb7`; **ноль** функций из identity/compat/admission-контура остались байт-идентичными. Поэтому «pereezd по metadata» старого доказательства (157 записей, `reuse_on_metadata`) **юридически невозможен**: acceptance.md разрешает reuse только при изменениях, ограниченных неисполняемыми Markdown/JSON под `plans/features/<feature>/evidence/`; здесь изменён продукт, тесты и поведение.

Семантические дельты, критичные для строк карты:

| Механизм | Было (e4ee54f3c) | Стало (e3467ccb7) |
|---|---|---|
| `classify_identity_compatibility` | MSI совпал, но canary не STABLE → `COMPATIBILITY_UNKNOWN`; нужен durable-допуск | MSI совпал → `INSTANT_COMPATIBLE`, проба не нужна; admission валиден по `space` |
| `admission_valid` | требует MSI **и** PCI (`space`+`conn`) | только `space` (MSI); `conn` — провенанс, не гейт |
| `model_space_identity` | `model` как есть | `_canonical_model_name(model)` (провайдерный namespace не входит) |
| `insufficient` | сборка ставится на паузу, `serviceable=false`, FTS | сборка не паузится; при ACTIVE+совпавшей размерности чтение открыто, запись text-only |
| `ensure_index_compat` | при compatible → adopt; при insufficient → пауза | при compatible (включая `INSTANT` по MSI) → немедленный возврат, проба не вызывается |

**Между 2.58.241 (`3f42cfdd1`) и e3467ccb7** embedding-контур менялся только аддитивно: `model_override` в `EmbeddingExecutor.embed`/`execute_embed` (MODEL-SWAP-03), новые функции model-swap в `graphrag_rebuild.py`, новые маршруты в `web/api/memory_agi.py`. `classify_identity_compatibility`, `admission_valid`, `resolve_index_compat` в этой дельте не менялись (проверено диффом). Это основание считать live-доказательства 2.58.241 применимыми к SIMPL-строкам (§7, SIMPL-01..07), но **не** основание для `reuse_on_metadata`.

**Между e3467ccb7 и текущим прод 9516c9125** (2.58.257) embedding-контур менялся один раз: `aa185309c` «blank text is not an embed request» (`summary_memory.py +53`), плюс ничего в `embedding_control_plane.py`/`graphrag_rebuild.py`. То есть семантика совместимости на текущем проде та же, что на кандидате.

## 3. Проверка deployed-кандидата (e3467ccb7)

Источник: `evidence/release-2.58.245/deploy-2.58.245.md` (sha256 `8492bd84…`, сверен), независимый delta-review `688738de…` (APPROVED_FOR_DEPLOY на точном SHA), плюс мои проверки дерева.

- **Тождество сборки:** manifest `deployed_sha == checkout_sha == e3467ccb787709650af3f493a88861e60ac51684`, `version_provenance runtime=2.58.245 = manifest=2.58.245`, `dirty_tracked=0`, рестарт 2026-11-25T06:13:28Z, `NRestarts 0`.
- **DDL 0:** schema v48, 129 таблиц, `schema_migrations=37`, `ddl_sha16 b7e42f687420de8c` идентичен pre-deploy backup; `requirements_or_migrations_diff_files=0`. Новых таблиц/реестров/флагов embedding нет (в диффе embedding-кода нет `CREATE TABLE`/`ALTER TABLE`; новых env-флагов нет, kill-switch `EMBED_COMPAT_ADOPTION_ENABLED` прежний, default ON).
- **Effective embedding config:** до и после байт-идентичен: `gemini-embedding-001`, `embedding_dim=3072`, primary `https://api.nano-gpt.com/api/v1`, fallback'и Gemini; ключи и quota-labels не менялись (`identical_before_after=true`); `pending=null`, строк `model_swap:%` 0 до и после, `model_swap`-джоб 0.
- **Поколения:** `graph_facts_vec` g1 `status=active`, `model=gemini-embedding-001`, `dims=3072`, `config_revision=adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815`, `unchanged=true`; `smart_archive` g1..g3 `superseded` без изменений; `rebuild_triggered_by_deploy=false`, `jobs_running_after=0`.
- **Счётчики:** `graph_facts 40701→40701`, `graph_facts_vec 40814→40814`, `embedding_cache 18401→18398` (естественный TTL), `task_jobs 72684→72688`.
- **Реальный smеж:** production executor → реальный провайдер, `dims=3072` за 1.12 с; KNN по `graph_facts_vec` на реальном индексе: rank1 = исходный факт 41492, cosine 0.992408 (остальные 0.844/0.814/0.811/0.808).
- **Маршруты смены модели:** 6 маршрутов до релиза 404, после — 401 без initData (смонтированы, auth-gated). Проверено также сейчас на проде 2.58.257 (§ заголовок): preview → 401.
- **Логи:** 0 ERROR/Traceback/exception, секретов 0, `model_swap_lines=0`.
- **Откат:** code-only `5621bda8d` (2.58.244), `merge_base_is_ancestor=true`.
## 4. Проверка артефактов карты (sha256)

Сверены фактические байты с `artifact_sha256` карты. Ключевое:

| Артефакт | В карте | Факт (worktree / `e3467ccb7`) | Вывод |
|---|---|---|---|
| `evidence/gov-report.md` | `424aadd4…` | совпадает | годен как статический аудит Октября; выводы перепроверены мной отдельно |
| `evidence/report.md` | `347b05d2…` | совпадает | **содержит устаревшие утверждения** (§6 F2, ACC-13) |
| `evidence/a0-probe/report.md`, `raw/knn_full_index.json` | `44e400a2…`, `fdb391c7…` | совпадают | физическое измерение на прод-данных; снято на старом коде |
| `evidence/resolver-pre/report.md` | `e90d85c2…` | совпадает | pre-deploy резолвер на старом коде |
| `evidence/gaps-closure.md` | `9f207859…` | **`3345a14d…`** | SHA устарел |
| `evidence/plan.md` | `201b7d29…` | **`c33f57ee…`** | SHA устарел |
| `tests/test_embed_identity_compat.py` | `b90c6f9a…` | **`4ad1c3e7…`** (245), `839671ee…` (worktree мастер) | SHA устарел дважды |
| `tests/test_embed_identity_compat_restart_legacy.py` | `484f442d…` | **`3015e496…`** (245) | SHA устарел |
| `tests/test_webapp_memory_overview_api.py` | `46059a89…` | **`e04c024a…`** (245) | SHA устарел |
| `tests/test_summary_memory.py` | `d38dadfc…` | **`6cb52361…`** (245) | SHA устарел |
| `tests/test_asap5_embedding_identity.py`, `test_graphrag_identity_reindex.py`, `test_embed_meta_wire.py` | `6b5ba78e…`, `de205a4a…`, `41e2f4ff…` | совпадают | годны (но см. §6 F4 про мастер) |
| `evidence/release-2.58.241/deploy-2.58.241.md`, `release-2.58.245/deploy-2.58.245.md`, `delta-review-r1.md`, `simplify-.../review-r1.md`, `model-swap/review-r2.md` | совпадают с работой | файлы отсутствуют в дереве `e3467ccb7`, есть в рабочем дереве | это нормальные post-deploy артефакты; доверять можно только после независимой проверки содержания (сделано) |

**Структурный факт, важный для привязки (F4).** Канонический planning-checkout (`C:\Code\Python\adminbot`, master, HEAD `c865572b1`) разошёлся с релизной линией на `3193b657c` (2026-10-29). `9516c9125` (2.58.257) **не является предком HEAD**, а в master вообще нет `model_swap`/`_canonical_model_name`/маршрутов `embedding-change`; файлы `tests/test_embed_meta_wire.py`, `tests/test_embed_model_swap_ux.py`, `tests/test_embed_simplify_2026_11_24.py`, `tests/test_p0_embed_admission_msi.py` в master **отсутствуют**. `requirements_gate.py` при `--repo` читает артефакты из рабочего дерева, поэтому привязка к этим путям даст «artifact missing»/«SHA differs». Привязывать нужно к артефакту, который существует в planning-tree (этот review или отдельный коммитнутый run-log), с точным указанием кандидата и node-id тестов в `observation`.

## 5. Мой независимый прогон на e3467ccb7 (worktree)

Интерпретатор: `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (3.12.0), cwd = worktree, `-p no:cacheprovider`, сеть не использовалась.

| # | Файлы | Результат |
|---|---|---|
| A | `tests/test_embed_identity_compat.py tests/test_embed_identity_compat_restart_legacy.py tests/test_asap5_embedding_identity.py tests/test_embed_meta_wire.py` | **55 passed** in 15.27s |
| B | `tests/test_graphrag_identity_reindex.py tests/test_webapp_memory_overview_api.py tests/test_embed_simplify_2026_11_24.py tests/test_embed_model_swap_ux.py` | **59 passed** in 33.51s |
| C | `tests/test_embedding_control_plane_asap4.py tests/test_p0_embed_admission_msi.py tests/test_asap6_embedding_generations.py tests/test_embed_fallback_slots_routing.py tests/test_evol010_embedding_defects.py tests/test_p0_embed_503_failover.py tests/test_asap8_f8_embeddings.py tests/test_soul1_w7_embedding_primary_slot.py` | **150 passed** in 24.67s |
| D | `tests/test_summary_memory.py -k VectorSearchFallback` | **3 passed**, 76 deselected |

Итого **267 passed, 0 failed** на коде кандидата. Это не отменяет F1: `test_same_space_without_canary_is_instant_compatible` и `test_simpl01_provider_endpoint_change_keeps_index_serviceable` **явно закрепляют** поведение «MSI совпал → INSTANT без пробы», то есть зелёные тесты подтверждают новую семантику, а не старую формулировку IDENT-05/CANARY-02.

Blob-sha256 использованных тестов на `e3467ccb7` (для привязки, если путь существует в planning-tree):

```
tests/test_embed_identity_compat.py                 4ad1c3e7693ed345c8d486a841bdb38452588e9ce17a6765528115a5f4651f84
tests/test_embed_identity_compat_restart_legacy.py  3015e4968c5079e4c058df8dc896af85041a2e033bf1185c3127bb34b4b62f70
tests/test_asap5_embedding_identity.py              6b5ba78e881b7f68ac3fede7e0c0678ac2e2071bb08e3b8c93285d3f49930c2b
tests/test_graphrag_identity_reindex.py             de205a4a0c8eed5d7dbb8cb6f8768af309eb150421bf4502d7d0a9945e61766a
tests/test_webapp_memory_overview_api.py            e04c024ac4bbc8c70c50669c7335514d693a5980effd920c0aa8c877d266e6a1
tests/test_embed_meta_wire.py                       41e2f4ff4a6976842545f01e4f7580188571b29df195cd8ba5d381b7919448e7
tests/test_embed_simplify_2026_11_24.py             9bf98d05b52772e9cb743f90abf2dd4af065ca5962f57b4735bac149da3ae24b
tests/test_embed_model_swap_ux.py                   61be2f00ead4fecaba6a1c6cb8ce45eb38965d37146441f12762ae20424eb407
tests/test_p0_embed_admission_msi.py                382a14a23fd547f75e38fdacf5f72df41c53e6a7aad4fff26635b51e6a10c743
tests/test_summary_memory.py                        6cb52361941c36a945ff00a5c6cf263a240628d956d12f1db48f292b8ce36420
```

## 6. Независимый контрпример

Скрипт (вне репозитория, `%TEMP%\opencode\challenge_noprobe.py`) подменяет только чтение состояния (ACTIVE-строка, current space/dims/fingerprint, счётчик live-строк) и `compat_probe`, затем вызывает **реальные** `resolve_index_compat` и `ensure_index_compat` кандидата.

```
{"msi_row": true,  "state": "compatible", "class": "INSTANT_COMPATIBLE", "reason": "",
 "needs_probe": false, "space_match": true, "probe_calls": 0}
{"msi_row": false, "state": "insufficient", "class": "COMPATIBILITY_UNKNOWN",
 "reason": "msi_unavailable", "needs_probe": true, "space_match": true, "probe_calls": 1}
```

Ожидалось по тексту IDENT-05/CANARY-02: при смене провайдера/подключения выполняется одна фактическая проба старых векторов. Фактически: при выводимом MSI проба **не выполняется вообще**, вердикт `compatible/INSTANT` принимается по метаданным. При отсутствии MSI — ровно одна проба (контроль). Это воспроизводимо и не зависит от сети/провайдера.

Риск: если новый шлюз отдаёт другую ревизию модели под тем же именем `gemini-embedding-001` (ровно сценарий L20 исходного ТЗ), пространства смешаются без обнаружения: размерность совпадёт, MSI совпадёт (revision в конфиге не задан), пробы нет. Это не потеря данных, но деградация семантической выдачи. Решение владельца 2026-11-24 §1 («смена провайдера не является сменой embedding-space») объясняет `INSTANT` по MSI, но не отменяет L20 и требует сохранить «защиту от смешивания действительно несовместимых пространств» — поэтому строки карты обязаны быть приведены в соответствие с фактическим поведением (F1), а не привязаны к старому доказательству.

## 7. Вердикты по строкам

Легенда: **A** = APPROVED (доказательство применимо к `e3467ccb7`; привязка — две записи по §9: `test` на `review-run-2026-11-27.txt` с перечисленными node-id + `review` `Approved` на этот файл); **N** = NEEDS_EVIDENCE (нужен конкретный прогон/артефакт); **B** = BLOCKED (нельзя честно привязать без изменения контракта/карты).

`contract_sha256` посчитан `requirements_gate.contract_digest(row)` на текущем тексте строки (без status/evidence). **Внимание:** если PM изменит текст строки (что требуется для B-строк), digest изменится — пересчитать.

### 7.1 IDENT / CANARY

| ID | Вердикт | Доказательство на e3467ccb7 | contract_sha256 |
|---|---|---|---|
| IDENT-01 | A | `test_asap5_embedding_identity::test_space_identity_ignores_key_quota_timeout_route` (MSI равен, PCI различается) — пройден | `fe698d649c5519c1f13a210e67a4b55f5e2e14702c9351e51b2c49a4fc1bdd01` |
| IDENT-02 | A | `test_ident_02_msi_changes_with_every_identity_field`, `..._stable_for_equal_values_and_param_order`; учтено, что `model` теперь канонизируется (провайдерный namespace не меняет MSI) | `5f0ea420a36def982f03984a0fc044ecfe7c82c7ea92b03dadb616af97c8308a` |
| IDENT-03 | A | тот же `test_space_identity_ignores_key_quota_timeout_route` (PCI отдельно от MSI) | `027a130763be6d35bad95b0dd0e45a5b1c38e645c2f683e024af03f0650869b5` |
| IDENT-04 | A | `scenario_01` (legacy-строка: insufficient→probe→adopt, rebuild не стартует) + мой контрпример: при MSI `INSTANT`, rebuild не стартует. Формулировка «уходит на фактическую проверку» верна только для строк без MSI (см. F1) | `4b450d3b12f80521e0fd3816ed6545e787244dec87013bf4522c036c9a51b056` |
| IDENT-05 | **B** | Текст требует пробу при совпадении модели/параметров; код её не выполняет при выводимом MSI (контрпример §6). Нужно решение: переформулировать строку по поправке владельца 2026-11-24 §1 (проба — когда MSI не выводится) либо вернуть ограниченную пробу при смене connection | `909ddcb9467a9115024fcdb95be7d34e4310e4941e0ca64960d681823c4ff52a` |
| IDENT-06 | **B** | «Одинаковое имя при расходящихся векторах не даёт compatible» выполняется только на legacy-пути (`scenario_03`); при MSI+другой ревизии под тем же именем вердикт `INSTANT`. Тот же корень, что F1 | `eb8072ea0c11e3552ddfe05874d5e423e3ef7c865617c22e67e84f278db46c6a` |
| IDENT-07 | A | `scenario_03`/`scenario_04` (другое пространство/размерность → incompatible, запись закрыта), `test_canary_drift_on_alias_change` (дрейф → CANARY_DRIFT) | `7455b1ab171a08a3d65a230aedda6314135114f9603705e67cd96ae9b2386eaf` |
| CANARY-01 | A | инспекция `e4ee54f3c..e3467ccb7` по `services/embedding_control_plane.py`: новый сервис/таблица/реестр/агент не добавлены, DDL 0 по deploy-evidence | `c4d85cb89768eeb8fac821815a25f9d3666d28a4c0dc00ff3fcd4d2b72452469` |
| CANARY-02 | **B** | Текст требует запуска canary при смене provider connection; фактически проба не запускается при выводимом MSI (контрпример §6). Нужна переформулировка (F1) | `625b18a8f6b363cc6a9a4b1680f65ca6e1246b0af55e58aade1cff5f2a9dbaee` |
| CANARY-03 | A | `test_canary_03_probe_records_actual_metadata`, `..._explicit_model_mismatch_is_incompatible`, `..._missing_revision_or_params_not_insufficient`, `..._probe_reads_last_embed_meta_from_embed_fn`; `test_embed_meta_wire` 4 passed | `3b8ed992260b554700434422ab260c4b9b975471c2b4891c56626fe262646330` |
| CANARY-04 | A | `scenario_08`, `test_uneven_chats_still_reach_min_sample` | `0304e88dd4d530a30c3194bc896f71e0ccdf37789ba55d95d6a622f983143304` |
| CANARY-05 | A | `scenario_01`: `len(embedder.calls)==1`, те же тексты через serving-путь | `22cf2553c00a0797b6221eb4dbd037cbb0a0703045415836684c7a8d47d6ee2f` |
| CANARY-06 | A | `scenario_02a`/`02b`: полоса 0.970–0.995 → ровно один повтор; иначе insufficient | `e96a1cb275bc544dac62766cdae0b27c0f20bee87aeda39d7f768e20d86b4c10` |
| CANARY-07 | A | `scenario_10` (hit5=1.0 на точных векторах, контроль чужого пространства). Прод-KNN `a0-probe` — историческое физическое измерение, не переносится на новый код автоматически | `10c3e0af2c9903a8a3ce7ce8178cc6a65df2d7e5d05da5e0b59109d99d8c1d86` |
| CANARY-08 | A | `scenario_01` (compatible), `scenario_03` (incompatible), `scenario_05` (insufficient) — все три ветки | `3494a84264a947676c712042c3d001ed3fe8ffcf95eb11a67b1212d589ee04fc` |
| CANARY-09 | A | `test_antitheorem_new_vs_new_cannot_prove_compatibility` (эталоны только из кэша → insufficient/no_old_vectors) | `5ba5aed44c8749e593e704558e5b341a89f2e358a4bf9101446dfe833aefab59` |
| CANARY-10 | A | тот же antitheorem + `scenario_10`; источник эталонов — `graph_facts_vec JOIN graph_facts` (прочитано в `compat_probe`) | `78023a5b168192332de27b383c0636a38a93246e4fc289501d4e241de5a277ef` |

### 7.2 DECISION

| ID | Вердикт | Доказательство на e3467ccb7 | contract_sha256 |
|---|---|---|---|
| DEC-01 | A | `scenario_01`: счётчик live неизменен, поколение одно, `_index_generation_ok=True` | `501a07c9cc641d40fd4264fd436dd3cfec63a891109c124b86e6a327a11368c2` |
| DEC-02 | A | `scenario_01`: `maybe_schedule_rebuilds()==[]`, нового building нет | `483daf1bb9b5dd87638af4e9516b67fd925cebe2c00e7124385940a848a5300d` |
| DEC-03 | A | `scenario_01` + `adopt_embedding_generation` — только `UPDATE` строки реестра; `embedding_cache` не чистится | `b504ac64f8fb585d2ba2bda47ca7f8ab0c2126a09ba76f3290546489b05900a7` |
| DEC-04 | A | `scenario_01` (`fingerprint/provider/endpoint` старые, `config_revision=adopt1:`), `test_adopt_idempotent_and_never_steals_other_active` | `4cf5663c2e3abfc9dca37a1e93e13d7865d7f4af2a6a76e2fe3d54a0452c820e` |
| DEC-05 | A | `test_new_write_after_adopt_is_searchable` | `9a2cade9bc777397482a90ce20352bd75de783f6562fd15665f38c7a634fec74` |
| DEC-06 | A | `scenario_01`: scheduler пуст, счётчики `graph_facts`/live неизменны | `72bb992fc1e52e72859aa6fee603c148586407e4614874e0024c136da1b7152a` |
| DEC-07 | **B** | Строка **явно superseded** поправкой владельца 2026-11-24 (карта, `superseded`) — replacement SIMPL-01/03/04. Привязка старого доказательства вернула бы отменённое требование. Нужно переклассифицировать строку (disposition), а не искать evidence. `STATES` гейта не содержат `SUPERSEDED` — использовать `duplicate`/`context` + `superseded_by` (как в vmq-карте) | `02d808951e13b82171f56106f153c7a1ce8c898c4f64367dc350825aaa78d0e6` |
| DEC-08 | A | `scenario_02b`/`scenario_05` (`maybe_schedule_rebuilds()==[]`), `test_b1_restart_then_insufficient_keeps_job_running_without_rebuild`. Старое имя `..._keeps_pause_...` больше не существует; утверждение «job остаётся paused» устарело (SIMPL убрал паузу) — в observation писать новое имя | `106e59feecbd7101a6f248d6aac3c4b7749773467f3540ce9c9527dfd6608752` |
| DEC-09 | A | `test_dec_09_rollback_after_adopt_keeps_data_and_is_reversible` (откат, FTS непустой, повторный adopt) | `c1367edb7bdc07b0f5f1d2a788314bb8ecb46040752145d92ab4b7ad676699ee` |
| DEC-10 | A | `scenario_05` + `test_summary_memory.py::TestVectorSearchFallback` (3 passed): при недоступном vec — непустой FTS | `04471afee1b5cfa6b4027ce8c10a25b7dea1ed24aa429eb66d7819313afbb9fd` |
| DEC-11 | A | `scenario_05` + `test_generation_status_and_panel_share_verdict` (state/reason/action; панель читает тот же вердикт) | `9444842a6bed6b0953ceeb178c8d8f3acde7c912aaad12d7dd1d6d882be21cfc` |
| DEC-12 | A | `scenario_03`/`04`: live не меняется, `_vec_write_allowed=False` до миграции, target — отдельное поколение | `b5309c1ef7a2d0c6859941f8c86a1f1f31eb511b207d23e01c7a4159f293aa1a` |
| DEC-13 | A | `scenario_03` + `test_identity_change_rebuild_activates_and_keeps_old_data` | `c1b4cd606ad45b6d653d2b8ba48b6139e9f0a7a7fcff5185786d29520d029940` |
| DEC-14 | A | `test_migration_chunked_resumable_source_intact`, `test_identity_change_rebuild_activates_and_keeps_old_data` | `4eba4a4be2ddd6c0fb0b22de98a8f43acf3a32ccb2a6dbe76ec5bc01b12ada0a` |
| DEC-15 | A | `test_b1_restart_then_incompatible_resumes_migration`, `test_b1_restart_then_insufficient_keeps_job_running_without_rebuild`, resumable migration | `9f4ff9f6ed41beb55293554e3e78a4be0abdf341f25f1b99252c4849530a84ec` |

### 7.3 INTEGRATION / ACCEPT

| ID | Вердикт | Доказательство на e3467ccb7 | contract_sha256 |
|---|---|---|---|
| INT-01 | A | `test_register_gate_and_inline_probe_wiring`, `test_generation_status_and_panel_share_verdict`, `scenario_01/05`, `test_webapp_memory_overview_api::test_compat_block_present_and_fail_open` | `50450d2fb4cffe0a47596a7a6f169996945205e74cac65afc1250bd5a0dd3704` |
| INT-02 | A | `scenario_01`: `_index_generation_ok=True`, `_vec_write_allowed=True` после adopt; legacy fingerprint/ключи кэша не менялись (прочитано в `summary_memory`) | `369d749f0d6dc6a3346a98cb182b408aface385eeb6a3d74176da82f75f7c02c` |
| INT-03 | A | `scenario_01/03/05`, `test_space_identity_ignores_key_quota_timeout_route` (profile_identity=PCI, classify учитывает ADMITTED) | `4ccf4ea6446c8b000871f4cc00afdf71c1ed0ebc9ce33ce3b8fa6415d6b4b82f` |
| INT-04 | A | `scenario_01` (scheduler пуст), `scenario_03` (`[INDEX]`), `test_identity_change_registers_generation_and_job` | `e3d7f23a22438025b6580cab9fa5bdc5828771acebc530c35f99dbf698a95917` |
| INT-05 | A | `test_generation_status_and_panel_share_verdict`, `test_compat_block_present_and_fail_open` | `80bd74f94ffc46c3cff676bb2c0fb5c1c4360d2fd6b554e377d1d730a2ade810` |
| INT-06 | A | `scenario_01`: после adopt новый base_url не блокирует поиск, `_index_generation_ok=True` (endpoint не сравнивается) | `2a6f52b3ff28683e69fbfd4d6e7f698060603530b11d9002b24a365b0254df2d` |
| ACC-01 | A | `scenario_01` | `b4294b8d631c871fcb46c669e2361c35d7113ba05c5774c704ae00bc4779bff1` |
| ACC-02 | A | `scenario_02a/02b` | `cda21908f14a3d43daaa4cda98a000f49d16d3d82e02aa9cecb1adcede5a7397` |
| ACC-03 | A | `scenario_03` (legacy-путь: другое пространство → incompatible, hit5 ниже floor) | `9ed9a02b2e5d1015f93c59b7a2b56d4f89daf5950c54f958607038fb32a1037c` |
| ACC-04 | A | `scenario_04` | `d1db57f50706a1234e10219d2da1e6818f0fa0534f25a8df5c8505f85c249f3c` |
| ACC-05 | A | `scenario_05` | `067d833805ff295f8b7f28fdbc9f772dd682e68e12ba7731db8015ca8386cd57` |
| ACC-06 | A | `scenario_06` | `bd19265d7f3fbd1c3431bc3b7778159cacbc7bb0220103b3bc298ffeae943e85` |
| ACC-07 | A | `scenario_07`, `test_b1_*` (рестарт не теряет вердикт/возобновляет сборку) | `1f73284748f4f687d2bfb5268fb185c85dc6a44c3df59f4c7bda2cc420210e38` |
| ACC-08 | A | `scenario_08` (один adopt, изоляция чатов) | `12e49bc1e21f52c7c66d3b22ffb8ee56c05ca3d744147a33aeef8ef8311e860f` |
| ACC-09 | A | `scenario_09` (запущенный rebuild отменяется, live цел) | `a36026f3ad92b2a7c5a0a776cfd9b8c2cf8b63f0ee97177d72ddb404609d9c99` |
| ACC-10 | A | `scenario_10` + production-факт 2.58.241 (реальный provider switch: semantic read rank 1 / cosine 0.819402 по 65 кандидатам) + 2.58.245 smеж (реальный embed 3072, KNN top-1 = исходный факт, cosine 0.992408). Ограничение: реальная семантическая выдача измерялась на 2.58.241; embedding-контур в дельте 241→245 не менялся (§2) | `51dddce23bbe13eed64de1c0cc4073392af4531a65fa1ac3e13225a130722a88` |
| ACC-11 | A | то же + 2.58.245: `rebuild_triggered_by_deploy=false`, `graph_facts_vec 40814→40814`, поколение не менялось, `pending=null` | `ed3ff4dfbc40581b86805b862f1cbeced39362ab7af1c964f5725bce1fe334c6` |
| ACC-12 | A | `scenario_01` (adopt без rebuild/переизвлечения, счётчики неизменны) + A0 (42/42 top-1 на прод-данных) | `907323e57aa1a2f766e9785e4e367f81a2dc2a7694a5faa9db9de67c44b2bf34` |
| ACC-13 | **N** | `report.md` §2/§3 описывает снятую семантику: «insufficient → сборка на паузе», «допуск валиден только при space16==space_now и conn16==conn_now». Нужен addendum/обновление описания под SIMPL (MSI-допуск, без паузы) и привязка к нему; старый текст привязывать нельзя | `fd3894f3b3d2630a6605906543a976abdd28254928a073562c1414bd61aeec42` |
| ACC-14 | A | `test_antitheorem_new_vs_new_cannot_prove_compatibility` + измеренные числа A0 (12/12, cosine 42/42, KNN 42/42) | `21aed1672766542eedef9cf3edd81cfa8d4c7d0af4d0ec24f2d7290917effa48` |
### 7.4 GOVERNANCE

| ID | Вердикт | Доказательство на e3467ccb7 | contract_sha256 |
|---|---|---|---|
| GOV-01 | A | инспекция диффа `e4ee54f3c..e3467ccb7`: новых сервисов/таблиц/реестров/агентов нет; `CREATE/ALTER TABLE` в embedding-коде 0; deploy DDL 0 (v48/129 таблиц, `ddl_sha16` идентичен) | `f8acb845d00173d6359cfe5268cbe623a84372ad55f75e78014b4eefb78d146d` |
| GOV-02 | A | `adapter_for`/`_provider_of`/`_is_gemini_endpoint` — из URL, без хардкода API.NET/Gemini; `scenario_01` (old-gateway.test→apinet.cloud тем же кодом); `test_adapter_selection` в control-plane наборе | `b09207fd15aca75f66b51f7c9154a2afe020476b9586f0e08938431be62cfdc9` |
| GOV-03 | A | `model_space_identity` включает model(revision)/dimension/task_mode/normalization/preprocessing/params; `scenario_03` (одинаковое имя + другие векторы на legacy-пути → incompatible). Формулировку «compatible требует пробу» не повторять (см. F1) | `2c8c4ca211dda0838e472bcd8f1301cd91aefd0c626c8ab9e887dc1528881e17` |
| GOV-04 | A | `test_garbage_admission_fails_closed` (мусорный `config_revision` не даёт допуска; проба обязательна), `test_kill_switch_off_restores_legacy_rebuild`; зафиксировано, что SIMPL осознанно снял admission-как-предусловие (owner 2026-11-24), а не «отключил защиту» | `f873ccf84a2674213ed19fc1be45705ef49e21dbc7fe62c5756fe468fdc212bc` |
| GOV-05 | A | `adopt_embedding_generation` — только `UPDATE` строки реестра; `DROP TABLE` в коде только для производных vec-таблиц в транзакционном swap (существовал и до фичи: `_migration_live_swap` есть на `e4ee54f3c`); source-факты не трогаются; `scenario_01/03/05/09` счётчики не уменьшаются; A0 — read-only | `a7dedad9acf3a175964d66ed494393ad0c4c3e44be773cd2663fce774c236c41` |
| GOV-06 | A | корректировка существующей архитектуры: расширены существующие control plane/canary/поколения; `arch-design.md` (sha совпадает), ΔDDL=0 | `aa8ddb9dcfd5dd17ea360224ea61006bc4700c85f279f56060dec587442c8050` |
| GOV-07 | **N** | Старый `progress-scope-entry-2026-10-23.json` фиксирует `status=BUILDING` — устаревший снимок очереди. Нужен свежий снимок записи задачи в `plans/progress_scope.json` (или ссылка на текущий registry-артефакт) с `queue_position`/статусом на дату привязки | `4ee4550d6cd958aa645515105d5612e1dd7c9bd9db237f7900bcc7b6b7ae220f` |

### 7.5 SIMPLIFY (owner amendment 2026-11-24)

Для всех семи строк доказательство 2.58.241 (`review-r1.md` `17fa8aab…`, `deploy-2.58.241.md` `f2547553…`) **применимо по существу**: между `3f42cfdd1` (2.58.241) и `e3467ccb7` identity/compat-функции не менялись, дельта — аддитивный `model_override` (MODEL-SWAP-03) и VMQ-правки в `summary_memory`, не затрагивающие embedding-контракт (§2). `reuse_on_metadata` всё равно неприменим (не metadata-only), поэтому привязка — review-entry этого артефакта + сохранение исходных артефактов 2.58.241 в наблюдении.

| ID | Вердикт | Доказательство | contract_sha256 |
|---|---|---|---|
| SIMPL-01 | A | `test_simpl01_provider_endpoint_change_keeps_index_serviceable`, `test_simpl01_msi_ignores_provider_namespace`, `test_p0_embed_admission_msi::test_same_msi_different_pci_writes_and_semantic_search` + live 2.58.241 (три ноги, запись, semantic read) и config-identity на 2.58.245 | `92ecaab67058e38c986d628ebdf5a014be89b1a2ca5ea06d24f29585f2e26c02` |
| SIMPL-02 | A | `test_simpl02_cache_gate_uses_model_space_not_provider`, `test_simpl02_insufficient_active_equal_dims_serves_reads`, `test_same_msi_different_pci_writes_and_semantic_search`; live 2.58.241 (fallback-ноги 3072/663 ms и 3072/339 ms, `creds=['primary']`) | `45163e3a6eb375845f4e1e5ce9668569491fcd1d2f1eface9790288ffa293837` |
| SIMPL-03 | A | `test_simpl03_missing_provenance_is_not_incompatible`, `test_simpl06_real_incompatibility_still_blocks_write`, `test_dimension_mismatch_is_text_only` | `c1871bcce28e851ca573a4b47c58d0ba8191fae543f8cc214a9f0188dca5eabf` |
| SIMPL-04 | A | `test_insufficient_does_not_pause_rebuild_until_verdict`, `test_b1_restart_then_insufficient_keeps_job_running_without_rebuild`, cooldown 900 c (прочитано) | `389bba864c3e66769fdc36daef5d296e89d2ee505770bf689b413c5ff4592653` |
| SIMPL-05 | A | `simplify-2026-11-24/review-r1.md` (+`evidence/audit-2026-11-24.md`), дифф `3ffa6f2df`: удалены `_PAUSED_BY_COMPAT`/`_pause_rebuild_under`, счётчик в `embed_once`, cache-гейт по MSI; новых сервисов/таблиц нет | `f13c2694283255d49e11ef425ace614e37f241d87372917d43e6b0bfe6f67be1` |
| SIMPL-06 | A | `test_simpl06_control_plane_rejects_malformed_vectors` (count/empty/ragged/NaN/inf/str), `test_simpl06_real_incompatibility_still_blocks_write`, `test_canary_drift_still_blocks_same_msi` | `540f347a5dad74ce7fed81f1667832ba75007888fe15c2e2fe9ddcc302133641` |
| SIMPL-07 | A | `test_simpl07_msi_and_admission_formats_unchanged`; дифф: 0 DDL, 0 новых таблиц/реестров/агентов; MSI 16 hex, admission `admit1:`/`adopt1:` прежние | `63c708ad68d4549232d700eccb21f715321ea417de1097566c9147102cac088a` |

### 7.6 MODEL-SWAP

| ID | Вердикт | Доказательство | contract_sha256 |
|---|---|---|---|
| MODEL-SWAP-01 | **N** | Backend доказан: `test_model_swap_01_provider_only_no_generation` (provider-only → `required=false`, одно поколение, `state=None`), `test_model_swap_01_canonical_model_name_is_same_space`. **Не доказана обязательная визуальная часть** («Модели и подключения» desktop+mobile): нужен реальный Playwright + Browser Use прогон на deployed-сборке; проверка не требует смены модели (preview read-only) | `fac4e1b3c854b8d392e968187300c41bd8092935dfb47893cdc50b123e5d7a07` |
| MODEL-SWAP-02 | **N** | Backend доказан: `test_model_swap_02_warning_names_old_and_new` (old/new модель, old_dims, текст про перестройку, поколение не создаётся), `..._dimension_only_requires_rebuild`. Нужен визуальный прогон предупреждения (desktop+mobile) на deployed-сборке | `ea7b9df085b8901eed0e77d206693044db31e07bae966cd5854b444aa353a06a` |
| MODEL-SWAP-03 | A | `test_model_swap_03_04_05_full_flow`, `..._resume_after_restart_from_checkpoint`, `..._cancel_keeps_old_index`, `..._crash_after_ready_finalized_by_tick`, `..._executor_uses_target_model_override`, `..._failed_is_cancellable` — реальная SQLite/`task_jobs`, чекпоинты, рестарт, отмена. Реальная смена модели на проде владельцем запрещена (`owner_inputs/2026-11-24-…:55`) и **не является** условием инженерной приёмки (bounded acceptance) | `9f8e6528d5a38d9a75fcebcea98330b7bb94ae88aa5b2158c3016685232f55a0` |
| MODEL-SWAP-04 | A | `test_model_swap_03_04_05_full_flow`: до активации `active.model=OLD`, конфиг не изменён, `old_index_serving=true`, `processed/total`, live-векторы старые; `test_simpl02_..._serves_reads` (FTS/чтение при insufficient) | `6bf23bb6c63a5ad598630d0f4fea090baea8efb42ff8f5fc74d41ae02829f9c1` |
| MODEL-SWAP-05 | A | `test_model_swap_05_source_change_during_build_never_activates` (`source_space_changed`, старый ACTIVE не тронут), `..._dimension_change_switches_ddl`, full_flow (нет смешивания, счётчики `graph_facts` неизменны) | `d5a3af4f47c5cd01179d7df80182a2f235b22fe8c0341d99b59bf687caa77a3d` |

**Итог по строкам:** APPROVED **63**, NEEDS_EVIDENCE **4** (ACC-13, GOV-07, MODEL-SWAP-01, MODEL-SWAP-02), BLOCKED **4** (IDENT-05, IDENT-06, CANARY-02, DEC-07).

## 8. Находки

### F1 — IN_SCOPE, severity medium (блокирует 3 строки, не продукт в целом)

- **Где:** `services/embedding_control_plane.py::classify_identity_compatibility` / `ensure_index_compat` / `admission_valid` на `e3467ccb7`.
- **Ожидалось (текст строк IDENT-05, IDENT-06, CANARY-02):** при смене provider connection без смены заявленной модели выполняется одна фактическая сверка старых и новых векторов.
- **Фактически:** при выводимом MSI вердикт `compatible/INSTANT_COMPATIBLE`, проба не вызывается (контрпример §6). Проба остаётся только для строк без MSI.
- **Почему это не «баг новичка»:** поведение осознанно введено `3ffa6f2df` (SIMPL-01..07), одобрено независимым ревью `simplify-2026-11-24/review-r1.md` и закреплено тестами `test_same_space_without_canary_is_instant_compatible` / `test_simpl01_provider_endpoint_change_keeps_index_serviceable`.
- **Дефект — в карте:** три `required`-строки сохранили старую формулировку, а `narrowed`-блок утверждает «фактическая проверка остаётся автоматической». Ни один прогон не может одновременно удовлетворить текст и текущий код.
- **Что требуется:** решение PM/Architect (в рамках поправки владельца 2026-11-24 §1) — либо переформулировать acceptance (проба при недоступном MSI; при совпадении MSI достаточно метаданных; residual risk зафиксировать), либо вернуть ограниченную пробу при смене connection. Для переформулировки: digest строк изменится, старые доказательства не переносить.
- **Остаточный риск, который нельзя терять:** другая ревизия модели под тем же именем и той же размерностью не обнаруживается (L20 исходного ТЗ).

### F2 — IN_SCOPE, severity medium (DEC-07)

`DEC-07` остаётся `disposition: required`, `status: VERIFIED` с evidence на `e4ee54f3c`, хотя блок `owner_amendment_2026_11_24.superseded` прямо объявляет её заменённой на SIMPL-01/03/04. Привязка evidence вернула бы отменённое требование; `STATES` гейта не знают `SUPERSEDED`. Нужно переклассифицировать строку (`disposition: duplicate|context` + `superseded_by`, как сделано в `vmq-onto-01`), а не искать доказательство.

### F3 — IN_SCOPE, severity medium (механика привязки ревью)

`requirements_gate.py` в receipt-режиме требует для **каждой** обязательной строки review-entry с `verdict` из `APPROVALS = {"Approved", "Approved for controlled deployment", "Approved for controlled deployment, parent not DONE"}` и `reviewer_role: "Reviewer"`. В карте сейчас `APPROVED_FOR_RELEASE_PREPARATION` / `APPROVED_FOR_DEPLOY` — эти значения **не проходят**. Кроме того `bound_evidence` требует непустые `ref` и `observation` у каждой записи (у MODEL-SWAP-записей `observation` пустой).

### F4 — IN_SCOPE, severity medium (артефакты и planning-tree)

1. Часть `artifact_sha256` устарела (§4): `test_embed_identity_compat.py`, `..._restart_legacy.py`, `test_webapp_memory_overview_api.py`, `test_summary_memory.py`, `gaps-closure.md`, `plan.md` — строгий гейт сообщит SHA mismatch.
2. Канонический planning-checkout (master, `c865572b1`) разошёлся с релизной линией на `3193b657c` (29.10.2026). `9516c9125`/2.58.257 **не предок** master; `services/embedding_control_plane.py` в master не содержит ни MODEL-SWAP, ни `_canonical_model_name`, ни маршрутов `embedding-change`; 4 тест-файла кандидата в master отсутствуют. Привязка к этим путям при `--repo` = planning-root даст «artifact missing».
3. Следствие: привязка должна идти на артефакт, существующий в planning-tree (этот review), с указанием кандидата и node-id в `observation`; тест-файлы кандидата как `artifact_path` использовать нельзя, если их нет в planning-tree.

### F5 — BACKLOG_ONLY (evidence-gap, не вето)

MODEL-SWAP-01/02: отсутствует обязательный визуальный прогон (Playwright + Browser Use) раздела «Модели и подключения» на deployed-сборке. Проверка не требует реальной смены модели: preview read-only, предупреждение до подтверждения. Также для ACC-13 нужен addendum к `report.md`, для GOV-07 — свежий снимок очереди.

## 9. Что привязать (точная, проверенная форма для PM)

**`reuse_on_metadata` для 157 старых записей неприменим** (продукт и тесты изменились; acceptance.md разрешает reuse только при metadata-only дельте). Вместо этого на каждую строку нужны **две** candidate-bound записи:

1. implementation evidence (тип `test`), ссылающийся на run-log этого ревью:
```json
{
  "type": "test",
  "candidate_commit": "e3467ccb787709650af3f493a88861e60ac51684",
  "ref": "evidence/model-swap/review-run-2026-11-27.txt#sha256=06e4f5234e6efe88603e97ca2f3d4c811f06addb8bfeeecb3eb8c81c5b47f226",
  "artifact_path": "plans/features/embed-identity-compat/evidence/model-swap/review-run-2026-11-27.txt",
  "artifact_sha256": "06e4f5234e6efe88603e97ca2f3d4c811f06addb8bfeeecb3eb8c81c5b47f226",
  "observation": "<ID>: node-id из §7 — PASSED в прогоне Reviewer 2026-11-27 на e3467ccb7 (всего 267 passed / 0 failed)"
}
```
2. independent approval (тип `review`):
```json
{
  "type": "review",
  "reviewer_role": "Reviewer",
  "verdict": "Approved",
  "candidate_commit": "e3467ccb787709650af3f493a88861e60ac51684",
  "ref": "evidence/model-swap/review-delivery-2026-11-27.md#sha256=<sha256 этого файла>",
  "artifact_path": "plans/features/embed-identity-compat/evidence/model-swap/review-delivery-2026-11-27.md",
  "artifact_sha256": "<sha256 этого файла>",
  "observation": "<ID>: verdict APPROVED для e3467ccb7; обоснование и ограничения — §7/§10"
}
```

Правила:
- `verdict` — строго `"Approved"` (значения `APPROVED_FOR_DEPLOY`/`APPROVED_FOR_RELEASE_PREPARATION` **не проходят** `APPROVALS`).
- `ref` и `observation` обязательны и непусты (иначе `bound_evidence` игнорирует запись).
- `type: "review"` сам по себе не является implementation evidence: гейт требует ещё тип из `{test, unit, integration, e2e, production, provider, static, inspection, contract, smoke, live, ui, manual}` — поэтому нужны обе записи. Проверено симуляцией (§9.1).
- Для чисто статических строк (GOV-01/02/06, CANARY-01) вместо `test` допустим `inspection` с тем же run-log/review-артефактом.
- **Строки с `live_required: true`** (ACC-10, ACC-11, SIMPL-01, SIMPL-02) в delivery-стадии требуют ещё одну запись с типом `production` (или `live`), candidate-bound:
```json
{
  "type": "production",
  "candidate_commit": "e3467ccb787709650af3f493a88861e60ac51684",
  "deployed_commit": null,
  "ref": "evidence/release-2.58.245/deploy-2.58.245.md#sha256=8492bd84085301238ddbf1883a9c5c869ac534f04f3030545a50e621c8561ced",
  "artifact_path": "plans/features/embed-identity-compat/evidence/release-2.58.245/deploy-2.58.245.md",
  "artifact_sha256": "8492bd84085301238ddbf1883a9c5c869ac534f04f3030545a50e621c8561ced",
  "observation": "<ID>: effective config byte-identical (gemini-embedding-001/3072/api.nano-gpt.com), real embed 3072 dims, KNN top-1 = source (cosine 0.992408), pending=null, rebuild_triggered_by_deploy=false; live write/search проба 2.58.241 применима — identity/compat-контур в дельте 241→245 не менялся (§2)."
}
```
  Это **production-факт на кандидате** (конфиг/поколения/реальный embed/KNN), но не повторный controlled write; поэтому в `observation` прямо указывается, что write/search live-проба относится к 2.58.241 с неизменённым кодом.
- `contract_sha256` нужен только при `reuse_on_metadata: true`; здесь не используется. Digest'и в §7 — для сверки текста строк.
- **Оба файла заморожены.** Любая правка меняет sha256 и ломает все привязки — исправления выпускать новым файлом (`...-r2.md`) и привязывать к нему.
- Старые записи на `e4ee54f3c`/`570e1eee` не переписывать; они остаются историей и автоматически не проходят `bound_evidence`.

### 9.1 Проверка рецепта гейтом (симуляции, временные копии удалены)

Все прогоны — на временной копии карты (`.tmp-sim-map-2026-11-27.json`), удалённой после каждого запуска; `--stage delivery --strict-evidence --candidate/--deployed-commit e3467ccb7`.

| Симуляция | Результат |
|---|---|
| `MODEL-SWAP-05` + только `review` | **прошла** (у строки уже есть candidate-bound deploy-запись как implementation evidence) |
| `IDENT-01` + только `review` | `FAIL: missing candidate-bound implementation evidence` → нужна вторая запись `test` |
| `IDENT-01` + `test`(run-log) + `review` | **errors=0** |
| `ACC-13` + `test`(run-log) + `review` | **errors=0** (формально; содержательно строка остаётся N — §7) |
| `SIMPL-01` + `test`+`review` | `FAIL: live requirement lacks evidence for stage delivery` → нужна `production`-запись |
| `SIMPL-01` + `test`+`review`+`production`(deploy-2.58.245) | **errors=0** |
| `ACC-11` + `test`+`review`+`production`(deploy-2.58.245) | **errors=0** |

Полный прогон карты в симуляции остаётся `engineering_delivery=FAIL` — это ожидаемо: цель была проверить форму записей, а не получить receipt без остальных строк.

## 10. Что осталось live / ограничения доказательства

1. **MODEL-SWAP-01/02 (визуал):** нужен реальный прогон UI (desktop 1440/1280, mobile 390) на deployed-сборке: (а) смена только ключа/URL → предупреждения нет, поколение не создаётся; (б) смена модели → предупреждение с old/new и размерностью, rebuild не стартует до подтверждения. Не требует смены модели.
2. **Производственная эффективная конфигурация:** проверена по deploy-артефакту кандидата (2.58.245) и косвенно на текущем проде (2.58.257: health 200, embedding-change маршрут 401). Я **не** перечитывал PG/настройки на живом 2.58.257 — это read-only действие другого прохода; семантика embedding-контура между 245 и 257 не менялась (§2).
3. **ACC-10/ACC-11:** реальная семантическая выдача измерялась на 2.58.241 (semantic read rank 1 / 0.819402) и 2.58.245 (self-match cosine 0.992408); перенос на 2.58.257 обоснован неизменностью контура (`aa185309c` — только blank-text guard), но это вывод по дельте, а не новый live-замер на 257.
4. **Реальная смена модели на проде не выполнялась и не должна выполняться** без решения владельца (`owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md:55`). MODEL-SWAP-03/04/05 приняты по детерминированным тестам механизма; это инженерная приёмка, а не подтверждение production-перестройки.
5. **`needs_probe` для legacy-строк** подтверждён тестами и контрпримером; фактическая проба на реальном провайдере в рамках этого ревью не запускалась (сеть/провайдер не требуются для контракта).

## 11. Вердикт

**Needs Fixes** (whole-map delivery): фактическая доставка 2.58.245 подтверждена, 63 из 71 обязательных строк доказаны на `e3467ccb7`; 4 строки требуют решения по контракту (F1/F2), 4 — недостающего evidence (F5). После переклассификации DEC-07, приведения IDENT-05/IDENT-06/CANARY-02 к фактической семантике, обновления `report.md`/снимка очереди и визуального прогона MODEL-SWAP-01/02 карта может быть привязана к `e3467ccb7` без подмены SHA и без `reuse_on_metadata`.