# FIX-DEPLOY-IDENTITY-STALE-01 — независимое ревью r1

- Кандидат: `d202a8f40bbfb3e5443c41a1c1168a580f3de1a8` (tree `d05a82bc6210076d9a4a4db36b4ee57e90817324`)
- База: `f4cda1d8c` (утверждённое разрешение source-reader); branch `fix/deploy-identity-stale`
- Объём: 8 файлов, +126/−11 (`services/deploy_identity.py`, `services/diagnostic_collector.py`,
  `services/runtime_probes.py`, `services/source_reader.py`, 4 тестовых файла)
- Evidence задания: N5/N6/N7 в r2-разделе `plans/reports/source-reader-repo-resolution-review-r1.md` (`e720daf59`)

## Вердикт: APPROVED_FOR_RELEASE_PREPARATION

Объявленный остаток N5 закрыт, N6 и N7 закрыты; источник правды для «deployed identity» больше не
выдаёт неизвестный deployed SHA за подтверждённый. Блокирующих находок нет; ниже — два незаблокирующих
остатка и один pre-existing флейки-тест, который обязан быть починен отдельно.

## Независимое воспроизведение (не по описанию Builder)

Все сценарии — на реальном git-checkout (не мок), одинаковый сценарий на базе и кандидате.
Stale-состояние создано физически: манифест на HEAD → новый коммит в следующей секунде → процесс
запущен после HEAD, дерево чистое, версия checkout == runtime.

| Сценарий | База `f4cda1d8c` | Кандидат `d202a8f40` |
|---|---|---|
| A. Stale-манифест | `code=verified_deployed`, `reason=""`, `deployed_sha=null`, `local_source_verification=verified_deployed` (**дефект N5**) | `code=verified_running_checkout`, `reason=manifest_stale`, `deployed_sha=null`, `local_source_verification=local_unverified`, `conflict=[]` |
| B. Свежий манифест, SHA == checkout | `verified_deployed`, `deployed_sha` = HEAD | `verified_deployed`, `deployed_sha` = HEAD (не изменилось) |
| C. Свежий манифест, чужой (не-предок) SHA | `mismatch/sha_conflict`, оба SHA | `mismatch/sha_conflict`, оба SHA (не изменилось) |
| D. Stale + версия checkout неизвестна | `verified_deployed` (**дефект N6**) | `local_unverified/manifest_stale` |
| E. probe + collector на реальной записи A | `status=ok`, `verified=true`, `healthy=true`, `service_identity=verified`, `source_verified=true`, `manifest_stale` в facts отсутствует | `status=stale`, `verified=false`, `healthy=null`, `service_identity=unknown`, `source_verified=false`, `facts.manifest_stale=true` + `checkout_newer_than_manifest`, `reason_code=manifest_stale`, page `degraded`, CLAIM_UNKNOWN «deployed SHA unknown» |

Отдельно: в полной записи A (JSON целиком) нет утверждения о совпадении deployed SHA; `version_provenance.consistent=null`.
Тем самым новые тесты RED на базе и GREEN на кандидате — оракул не тавтологичен.

## N6 / N7

- N6: предикат совпадения версии теперь требует оба известных значения (`checkout_version is not None and
  runtime_version is not None and ==`). Формулировка «версия совпадает» выдаётся только для
  `verified_running`, который недостижим без реального равенства. Проверены оба края: `runtime_version=None`
  (тест) и отсутствующий `APP_VERSION` в checkout (мой прогон) → `local_unverified/manifest_stale`.
- N7: `LocalSnapshotProvider._empty_verification` → `manifest_stale=None`, `manifest_stale_reason=root_unavailable`;
  `SourceReader._source_selection` сохраняет `None` (isinstance bool), а не превращает в `false`.

## Закрытые наборы и потребители

- `CODES`: 6 значений, новый ровно один; `REASONS` уже содержал `manifest_stale` (новых причин нет).
  `_IDENTITY_STATUS_MAP` покрывает все коды, кроме `unknown` (дефолт `STATUS_UNKNOWN`);
  `STATUS_STALE` — штатный статус bundle (severity 3, входит в `usable`). Дрейфа нет.
- `diagnostic_collector`: карта deployment-verification получила новый код → `False`; добавлены
  `runtime.manifest_stale`/`manifest_stale_reason`, `reason_code` не маскируется под OK.
- correlation (`deploy_identity.correlate_traceback`) на том же stale-дереве: `release.verification=not_confirmed`,
  `status=degraded`, `newest_deployed=false` — «verified» не подставляется.
- `handlers/checkup.py` печатает `source_verified=False`; UI/JS-таблиц, разбирающих коды деплоя, нет.
  Ни один потребитель не трактует неизвестный код как успех.
- Source reader не потерял функциональность: `LOCAL_USABLE_VERIFICATIONS` по-прежнему содержит
  `verified_running`, поэтому чтение локального кода в stale-состоянии сохраняется; понижено только
  утверждение о deployed identity.

## Тесты (фактические прогоны, кандидат)

- `tests/test_deploy_identity*.py` — 119 passed
- `tests/test_source_reader_canonical_self_resolution.py` — 19 passed (9 канонических форм, fresh wording, stale payload)
- `tests/test_diagnostic_probes.py` — 75 passed
- диагностика + self-diag группа (10 файлов) — 257 passed
- source-reader набор (6 файлов) — 169 passed
- `test_self_diag_golden.py` + `test_record_self_diag_golden.py` — 43 passed
- `tests/test_release_manifest.py` — 20 passed в 5 из 6 прогонов, 1 failed в одном (см. NB-1)
- `tests/test_selfdiag_corrective_research.py` — 35 passed / 2 failed; те же два падения дословно на базе
  (`_l1_reply_block() ... unexpected keyword argument 'preserve'` и ledger-тест), к деплой-identity не относятся
- доп. потребители identity (`test_smart_e_local_first_source`, `test_smart_corrective_budget_policy`,
  `test_smart_exec_evidence`, `test_evidence_bundle`, `test_checkup_contract`) — 132 passed / 3 failed;
  эти 3 (prompt-telemetry) падают идентично на базе, к изменению отношения не имеют

## Находки (незаблокирующие)

**NB-1 — pre-existing флейки-тест, ожидание противоречит shipped stale-семантике.**
`tests/test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas`.
Тест пишет манифест и сразу делает коммит, затем ожидает `mismatch`. Если коммит попадает в следующую
wall-clock секунду, срабатывает stale-эвристика: база даёт `verified_deployed`, кандидат —
`verified_running_checkout`, тест падает в обоих случаях (наблюдал 1/3 на базе, 1/6 на кандидате).
Значит заявленное «test_release_manifest 20 passed» недетерминировано, а само ожидание теста несовместимо
с дизайном stale (deployed SHA честно неизвестен, mismatch не фабрикуется). Вред для прода нет:
утверждения о совпадении/SHA не появляется. Требуется отдельный follow-up: зафиксировать время коммита
(`GIT_COMMITTER_DATE`) либо принять stale-классификацию в ожидании теста.

**NB-2 — tri-state применён только на слое provider (как и было заявлено в N7).**
`deploy_identity._empty_record` для недоступного корня по-прежнему отдаёт `manifest_stale=false`,
поэтому probe/collector показывают `manifest_stale=false` при `code=unavailable` (проверено). Ложного
success-claim нет (`status=unavailable`, `verified=false`), но «неизвестно» на уровне identity-записи
всё ещё представлено как «не stale».

**NB-3 — мелочь:** `_empty_verification` ставит `manifest_stale_reason=root_unavailable` и для
`internal_error`/нечитаемого источника; фактическая причина остаётся в поле `reason`.

## Обязательно проверить live (DevOps, после деплоя)

1. Identity: `git -C /var/www/admin_bot rev-parse HEAD` == доставленному кандидату; процесс перезапущен после HEAD.
2. `.deploy/release.json`: после доставки либо перезаписан на доставленный SHA (`python tools/release_manifest.py --restart`),
   либо честно отсутствует. Если манифест останется устаревшим, self-diag будет показывать
   `deploy.identity` = stale/degraded — это ожидаемое честное состояние, а не дефект, и «чинить» его
   подавлением нельзя.
3. Self-diag/деплой-секция: при stale-манифесте ожидать `deploy_code=verified_running_checkout`,
   `service_identity=unknown`, `manifest_stale=true` в facts, `verified=false`; при свежем — `verified_deployed`.
4. Убедиться, что в отчёте/UI нет строки «identity verified»/совпадения SHA при неизвестном deployed SHA.
5. Source reader на проде по-прежнему читает локальный код (0 сетевых вызовов), note говорит, что
   deployed SHA не подтверждён.

Локальный код не подтверждает production identity — пункты 1–5 выполняются на сервере после доставки.

## Честные ограничения ревью

- Ограничение Builder про «golden-recorder тест обрывает shell» у меня не воспроизвелось: оба golden-файла
  проходят (43 passed), отдельных обрывов не наблюдал.
- Прогоны на Windows/PowerShell; git-таймстемпы секундной точности, что и является причиной NB-1.
