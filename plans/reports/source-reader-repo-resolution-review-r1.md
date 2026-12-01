# Независимое ревью: source-reader canonical self-repo resolution (R1)

Дата: 2026-12-02. Роль: Reviewer (независимо от Builder).

- Кандидат: `6fd2f86cdf5c4e492e22cbd6cfca82a08bd90931`, tree `44ebec10bbcfb7a8a2b0bdc7317a6254cb7d10c3`
- База: `12ad31816d363d164f3f7ea2969a8dc92d3dd8d6` (production 2.58.293)
- Ветка: `fix/self-diag-repo-resolution` (не слита, не задеплоена)
- Scope: 5 файлов, +944/−7 — `services/deploy_identity.py`, `services/source_reader.py`, `services/tool_router.py`, `tests/test_deploy_identity.py`, `tests/test_source_reader_canonical_self_resolution.py`. Промптов, settings, DDL, UI, shop, media нет; захардкоженных реальных SHA/chat_id в runtime-коде нет.

## Вердикт: NEEDS_FIXES

Основной механизм исправления работает и воспроизведён независимо; блокирует один фактически неверный
identity-claim в payload, который выдаётся модели именно в целевом (stale-manifest) сценарии.

## Что проверено независимо

### 1. Live-shaped сбой воспроизведён на базе, исправлен на кандидате

Реальный git-checkout (2 коммита, canonical origin, stale `.deploy/release.json` на предке), реальные
`SourceReader`/`ToolRouter`, GitHub-провайдер — детерминированный stub со счётчиком вызовов.

База `12ad31816`:
- `repo="adminbot/adminbot"` при `target=self` → `status=error`, `error=source_missing`, `stage=discover`,
  `network_calls=1`, вызовы `[resolve_repo]`, один run, retry нет. Это в точности live-форма
  `error_json={"http": 404, "network_calls": 1, "retryable": false}`.
- `repo="adminbot"` → `no_relevant_results` через `search`; `repo="services/image_generation.py"` → 2 сетевых
  вызова и `source_missing`; GitHub file-URL своего репо → 3 сетевых вызова и `source_missing`. Свой код на базе
  не читается ни одной из неоднозначных форм.

Кандидат `6fd2f86c` (те же условия):
- `adminbot`, `image_generation`, `Henry-Case-dev/adminbot`, `services/image_generation.py`,
  `https://github.com/<canonical>` (с путём и без), `github.com/<canonical>`, а также 2-сегментная loose-форма
  при `target=self` → `status=ok`, `provider=local_snapshot`, `network_calls=0`, stub не вызван,
  `commit` = HEAD фикстуры, snippet содержит реальный маркер файла, `repo_resolution.match=self_canonical`
  с честной `form` (`bare_name`/`service_name`/`app_path`/`canonical_url`/`loose_canonical_slug`).
- Live-форма `adminbot/adminbot` → `loose_canonical_slug`, 0 сетевых вызовов, реальный код. Сбой 2.58.293 закрыт.

### 2. Внешний репозиторий не переписывается

- Без `target=self`: `acme/definitely-not-this-project` → `source_missing` + типизированный
  `repo_resolution.match=unknown_external`, `is_self=false`, canonical рядом, сообщение "not the canonical
  self-repository ... No own-code fallback was applied"; ровно один `resolve_repo`.
- Явный внешний URL при `target=self` → тот же типизированный payload, retry НЕ выполняется (1 run).
- Неразобранный bare-аргумент без `target=self` → типизированный `unknown_external`, без сетевого поиска.
- `source_missing` для канонического запроса больше не возникает.

### 3. Canonical retry: не более одного, не по URL

- Внешний `repo` + `target=self` + 404 → ровно 2 run (первый + один retry), в payload один `canonical_retry`
  с `discarded_error/source_missing`, `discarded_http=404`, `network_calls_before=1`; итог — локальное чтение.
- Retry инлайновый (не рекурсивный), при `cursor` отключён; внешний URL retry не запускает.
- Итоговый `network_calls` относится ко второму run (0), сетевой вызов первого run виден только в
  `canonical_retry.network_calls_before` — см. N1.

### 4. Safety

- `path=".env"`, `"private.key"`, `"/etc/passwd"`, `"C:\Windows\win.ini"`, `"./../../etc/passwd"` →
  `path_denied`, локального чтения нет, значение секрета и абсолютный путь хоста в payload не попадают.
- Traversal-подобные `repo` (`"../../etc/passwd"`, `"services/../.env"`, `"C:\Windows\win.ini"`) локально
  НЕ читаются: один внешний `resolve_repo` (404) и canonical retry → `not_found`. Утечек нет.
- `repo="settings"` резолвится в `config/settings.py` (service-name форма). Это внутри репозитория и под тем же
  deny-list, т.е. не новый обход, но форма широкая — см. N3.

### 5. Deploy identity

- Stale-манифест (предок HEAD), HEAD новее `deployed_at`, процесс после HEAD, чистое дерево, версия checkout ==
  runtime → `manifest_stale=true`, `deployed_sha=null`, `consistent=null`, `code=verified_deployed`,
  `local_source_verification=verified_deployed`, `verification=verified_running`,
  `ref_source=running_checkout`, `deployed_matches_checkout=null`.
- Негативные ветки честные: процесс до HEAD, грязное дерево, отсутствие process start или несовпадение
  APP_VERSION → `local_unverified/manifest_stale`, `deployed_sha=null`, `running_unverified`; SHA не выдуман.
- Свежий манифест с чужим (не-предок) SHA → строгий `mismatch/sha_conflict`, `deployed_sha` = значение манифеста.
- Shallow clone (ancestry неизвестна) → строгий `sha_conflict`, без выдуманного SHA.
- Манифест без `deployed_at` → `unknown/manifest_incomplete`.

### 6. Тесты

- `tests/test_source_reader_canonical_self_resolution.py`: 16 passed на кандидате; на базе 12 failed / 4 passed
  (Builder указал 10/4 — фактический RED шире; на вердикт не влияет).
- Deploy-identity + turn-resolution + новый файл: 143 passed (совпадает с заявленным набором).
- Source-reader/diagnostic/self-diag superset (16 файлов, 476 тестов): 474 passed / 2 failed;
  оба падения (`test_selfdiag_corrective_research.py::TestContinuationContext::...`,
  `...::test_direct_l1_addendum_and_outage_keeps_previous_decision`) падают теми же именами на базе
  (`TypeError` в тестовом стабе `_l1_reply_block(preserve=...)`, `direct_chat_service.py:9233`), к кандидату
  отношения не имеют.
- tool_router/tool_loop/smoke_round1016: 68 passed.
- 23 файла с `direct` в имени (621 тест): 614 passed / 7 failed; все 7 имён падают на базе (те же 7:
  `test_direct_context_scenarios_asap3::TestStaleSummary::test_lag400_middle_topk_under_pressure`,
  5× `test_direct_fallback_recompose_asap32`, `test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`).

## Блокирующее замечание

### F1. В stale-сценарии payload утверждает несуществующее совпадение deployed SHA с checkout

- Ожидаемо: при `deployed_sha` неизвестном (stale-манифест) ни одно модельно-видимое поле не должно заявлять,
  что deployed SHA совпадает с checkout.
- Фактически: tool-result `read_source_code` для своего кода в целевом сценарии содержит
  `source_selection.note = "локальный код работающей версии подтверждён: deployed SHA совпадает с checkout,
  рабочее дерево чистое"`, тогда как в том же объекте `source_selection.deployed_sha = ""`,
  `verification = "verified_running"`, а `manifest_stale` в tool-payload отсутствует вовсе.
  Источник — ветка note для `LOCAL_VERIFICATION_VERIFIED_RUNNING` в `_local_source_state`
  (`services/source_reader.py`, ~стр. 635–637), переиспользованная новым stale-путём.
- Почему блокирует: это ровно тот класс «invented deployed identity», который кандидат должен устранять:
  модель получает ложное утверждение о подтверждённом deployed SHA и может передать его владельцу; поле
  противоречит структурированной identity в том же payload. Промптовая note в
  `resolve_self_repo_identity` при этом корректна — расходится только tool-result.
- Направление исправления: в `_local_source_state` для `identity_code == "verified_deployed"` при
  `identity.manifest_stale` (или отсутствующем `deployed_sha`) выдавать note про live-факты
  (процесс запущен после HEAD-коммита, дерево чистое, версия совпадает); прежнюю формулировку оставлять только
  когда `deployed_sha == checkout_sha`. Добавить assert на note в stale-тест.

## Незаблокирующие наблюдения (не veto)

- N1. После canonical retry `payload.network_calls=0`, хотя один внешний вызов был; он виден только в
  `canonical_retry.network_calls_before`. Метрики/логи по `network_calls` недосчитают попытку.
- N2. При `target=self` неразобранный аргумент (например, `".env"`) сначала типизируется как `unknown_external`,
  затем отбрасывается retry; итог — `not_found` + `canonical_retry`. Утверждение Builder о типизированном
  `unknown_external` для unparsed верно только без `target=self`.
- N3. Service-name форма резолвит любой top-level модуль (`settings` → `config/settings.py`). Внутри репо и под
  deny-list, но догадка широкая; форма раскрывается в `repo_resolution.form`.
- N4. Новые тесты патчат `sr.local_snapshot_root`, но не `runtime_application_root`, поэтому `_resolution_root()`
  для path-форм смотрит в реальный checkout, а не в фикстуру. End-to-end чтение всё равно доказано
  (`commit` == HEAD фикстуры), но изоляция путей неполная.
- N5. `verified_deployed` при `deployed_sha=None` даёт в `diagnostic_collector`/`runtime_probes`
  `service_identity=verified`/`healthy=True`. Как «running == checkout по live-фактам» это допустимо, но
  семантика «deployed» шире, чем доказано; стоит держать в виду при чтении диагностик.

## Что обязательно проверить DevOps после деплоя (live)

1. Identity: `git -C /var/www/admin_bot rev-parse HEAD` == доставленный кандидат; процесс перезапущен после
   HEAD-коммита; `.deploy/release.json` либо указывает на этот SHA, либо даёт
   `manifest_stale=true`/`deployed_sha=null` — но не старый SHA как совпадающий.
2. Реальный turn в «Тестовой»: попросить прочитать собственный код; в tool-result `read_source_code` —
   `status=ok`, `provider=local_snapshot`, `network_calls=0` (либо `canonical_retry` с `discarded_http=404`
   и `network_calls_before=1`), `repo=Henry-Case-dev/adminbot`, `commit` == задеплоенному HEAD, snippet с
   реальными строками; нет `TOOL_CALL_FAILED source_missing` и нет `L1_CAPABILITY_REJECTED`.
3. `repo_resolution.match` ∈ {`self_canonical`, `self_canonical_retry`}; `source_selection.verification=verified_running`;
   `deployed_sha` пуст или равен HEAD; после F1 note не должен утверждать совпадение deployed SHA при пустом SHA.
4. `resolve_self_repo_identity`: stale-кейс → `ref_source=running_checkout`, `deployed_matches_checkout=null`;
   свежий манифест → `deployed_sha`, `deployed_matches_checkout=true`; `false` для задеплоенного HEAD быть не должно.
5. Внешний запрос (`target=external`) по-прежнему даёт типизированный `unknown_external` и не читает свой код.
6. Логи: отсутствие новых `source_missing` на self-запросах; в `[tools]` нет роста сетевых вызовов на self.

Локальный код сам по себе не подтверждает production identity — пункты 1–6 выполняются на сервере после деплоя.

---

# R2 (2026-12-02): focused re-review of the identity-note fix

- Кандидат: `f4cda1d8cfbc82b78720fb8d1592e02da4545082`, tree `373be7f35631d607396ae62dc107d853f5ac624e`
- База: `6fd2f86cdf5c4e492e22cbd6cfca82a08bd90931` (r1-кандидат)
- Scope: 3 файла, +123/−10 — `services/source_reader.py` (+47/−7), `tests/test_source_reader_canonical_self_resolution.py` (+69),
  `tests/test_deploy_identity_d4b.py` (+7/−3). Промптов, settings, DDL, UI, shop, media нет; захардкоженных SHA/chat_id
  в добавленных строках нет; `services/deploy_identity.py` не менялся.

## Вердикт R2: APPROVED_FOR_RELEASE_PREPARATION

F1 закрыт. Остаётся объявленный остаток N5 на уровне диагностики (deploy_identity code + diagnostic_collector /
runtime_probes), не создающий ложного SHA или «match»-утверждения; он вынесен в обязательный follow-up slice ниже.

## Закрытие F1 (независимое воспроизведение)

Тот же реальный git-checkout со stale-манифестом (предок HEAD, HEAD новее `deployed_at`, процесс после HEAD,
чистое дерево, версия checkout == runtime), реальные `SourceReader`/`ToolRouter`.

- Stale tool-result `read_source_code`:
  `source_selection.verification=verified_running`, `deployed_sha=""`, `manifest_stale=true`,
  `manifest_stale_reason=checkout_newer_than_manifest`; note содержит «подтверждён по live-фактам… deployed SHA не
  подтверждён и с checkout не сравнивается» и НЕ содержит «deployed SHA совпадает».
  `local_source_verification=local_unverified`; `local_source_note` — live-факты + «deployed SHA не подтверждён».
  `repo_identity.deployed_sha=null`, `manifest_stale=true`, `local_source_verification=local_unverified`.
- Свежий манифест с равным SHA: `deployed_sha=<sha>`, `manifest_stale=false`, note «deployed SHA совпадает с
  checkout», `local_source_verification=verified_deployed`, `local_source_note` «подтверждённая ревизия».
- Свежий манифест с чужим (не-предок) SHA: `code=mismatch`, `reason=sha_conflict`, `manifest_stale=false`,
  `deployed_sha=<чужой>`, note — «соответствие деплой-версии не подтверждено», `local_source_verification=local_unverified`;
  ложного match нет.

## Проверка изменённого существующего теста (не ослабление oracle)

`tests/test_deploy_identity_d4b.py` изменён только в одном блоке (+7/−3). Старый assert
`local_source_verification == "verified_deployed"` опирался на фикстуру `_identity(code="verified_deployed")`,
у которой `deployed_sha=None`, то есть на состояние, которое до r1 было недостижимо, а после r1 стало реальным
stale-путём. В этом состоянии утверждение «подтверждённая ревизия» ложное, поэтому прежний assert стал неверным,
а новый (`local_unverified`, отсутствие «подтверждённая ревизия», наличие «не подтверждено») — честная контрактная
проверка. Доказательство привязки к исправлению: новый тест RED на базе `6fd2f86`
(`assert 'verified_deployed' == 'local_unverified'`) и GREEN на кандидате. Прочие assert-ы файла не ослаблены,
включая сохранённый `payload["verified"] is True` (это content-level проверка байтов против checkout, не deployment
identity).

Новые тесты также RED на базе `6fd2f86`: `test_stale_manifest_tool_payload_never_claims_deployed_sha_match` и
`test_fresh_manifest_with_equal_sha_keeps_match_wording` (последний — из-за отсутствия `manifest_stale` в payload),
GREEN на кандидате.

## Mechanics не изменились

- Канонические формы (`adminbot`, `image_generation`, `owner/name`, `services/<file>.py`, GitHub URL с путём и без):
  `provider=local_snapshot`, `network_calls=0`, stub не вызван, `commit` == HEAD фикстуры, реальный snippet.
- Внешний repo без `target=self` и внешний URL: типизированный `unknown_external`, без локального чтения;
  URL retry не запускает.
- Canonical retry (внешний `repo` + `target=self` + 404) — ровно один, покрыт `test_self_target_retries_unknown_repo_
  with_canonical_identity`; `tool_router.py` в r2 не менялся.
- Safety: `path=".env"`, `"private.key"`, `"/etc/passwd"`, `"./../../etc/passwd"` → `path_denied`, утечки секрета
  и абсолютного пути хоста нет; ответы не содержат значения секрета.

## Тесты

- `tests/test_source_reader_canonical_self_resolution.py`: 18 passed.
- Deploy-identity + turn-resolution + новый файл: 145 passed.
- Source-reader/diagnostic/self-diag набор (13 файлов, 345 тестов): 343 passed / 2 failed — те же два
  `test_selfdiag_corrective_research.py` (`TestContinuationContext::test_continuation_plan_uses_real_ledger_report_and_reads_code`,
  `test_direct_l1_addendum_and_outage_keeps_previous_decision`), падают теми же именами и по той же причине на базе.
- tool_router/tool_loop/smoke: 68 passed.
- smart_* набор (c1 limits, corrective source reader, e local first, exec selfdiag, corrective budget policy): 129 passed.

## Остаток N5: принят для этого кандидата с обязательным follow-up

`deploy_identity.collect_identity` по-прежнему возвращает `code=verified_deployed` для stale-пути (deployed SHA
неизвестен). Следствие в диагностике: `runtime_probes` deploy-наблюдение даёт `status=OK`, `verified=True`,
`healthy=True` при `facts.deployed_sha=null`, а `diagnostic_collector` — `service_identity="verified"`,
`deployed_sha=null`, `deploy_code=verified_deployed`; `manifest_stale` в facts отсутствует. Ложного SHA или
утверждения о совпадении нет, новерхнеуровневый health-claim «identity verified» в stale-состоянии шире доказанного.

Принято для данного кандидата, потому что: source-reader-слой теперь честен во всех видимых полях; SHA/матч не
фабрикуются; delivery-проверка обязана зафиксировать свежий манифест либо `manifest_stale=true`. Это осознанно
объявленный остаток, а не скрытый дефект.

Follow-up slice (обязателен до следующего релиза, меняющего deployment identity):
1. `deploy_identity` — отдельный код для «running checkout verified, deployed SHA unknown» (например
   `verified_running_checkout`) либо явная передача `manifest_stale`/`deployed_sha is None` в диагностику.
2. `diagnostic_collector` и `runtime_probes` — не выдавать `service_identity=verified`/`verified=True`/`healthy=True`
   при неизвестном deployed SHA; отражать `manifest_stale` и `deployed_sha=None` в facts/claims как unknown/partial.
3. Тесты: stale-манифест → deploy-наблюдение не verified; свежий манифест с равным SHA → verified.
4. Source-reader-честность (r2) сохранить без регрессии.

## Новые незаблокирующие наблюдения

- N6. Note утверждает «версия совпадает», хотя r1-логика `running_checkout_verified` считает совпадением и случай
  `checkout_version is None`/`runtime_version is None` (нечитаемый settings/неизвестная runtime-версия). В этом
  краевом случае формулировка сильнее доказанного; стоит либо обусловить текст фактическим сравнением, либо
  ужесточить предикат.
- N7. `_empty_verification` не содержит `manifest_stale`/`manifest_stale_reason`; при недоступном локальном корне
  `source_selection.manifest_stale=false` (неизвестность выдана за «не stale»). Малозначимо, но лучше `None`.

## Post-deploy live assertions (R2)

1. Identity: `git -C /var/www/admin_bot rev-parse HEAD` == доставленному кандидату; процесс перезапущен после
   HEAD-коммита; `.deploy/release.json` либо указывает на этот SHA (свежий), либо даёт
   `manifest_stale=true`/`deployed_sha=null` — старый SHA не должен выдаваться за совпадающий.
2. Реальный turn в «Тестовой»: `read_source_code` → `status=ok`, `provider=local_snapshot`, `network_calls=0`
   (или `canonical_retry` с `discarded_http=404`/`network_calls_before=1`), `repo=Henry-Case-dev/adminbot`,
   `commit` == задеплоенному HEAD, snippet с реальными строками; нет `TOOL_CALL_FAILED source_missing`,
   нет `L1_CAPABILITY_REJECTED`.
3. `repo_resolution.match ∈ {self_canonical, self_canonical_retry}`; `source_selection.manifest_stale` присутствует;
   при пустом `deployed_sha` note НЕ содержит «deployed SHA совпадает», `local_source_verification != verified_deployed`.
4. При свежем манифесте с равным SHA: `deployed_sha == HEAD`, `manifest_stale=false`, note содержит совпадение,
   `local_source_verification=verified_deployed`.
5. `resolve_self_repo_identity`: stale → `ref_source=running_checkout`, `deployed_matches_checkout=null`;
   свежий → `deployed_matches_checkout=true`; `false` для задеплоенного HEAD быть не должно.
6. Диагностика (остаток N5): если в отчёте/пробе deploy-наблюдение показывает `verified/healthy` при
   `deployed_sha=null`, зафиксировать это как известный остаток; release не считать подтверждённым по одной
   «service_identity=verified» без сверки манифеста.

Локальный код не подтверждает production identity — пункты 1–6 выполняются на сервере после деплоя.
