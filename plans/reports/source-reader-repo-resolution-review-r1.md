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
