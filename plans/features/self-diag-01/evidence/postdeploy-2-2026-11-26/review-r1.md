
# SELF-DIAG-01 — независимая проверка пост-деплойного прогона `SP-DIAG-PD2` перед привязкой строк (review-r1)

- **Роль:** независимый Reviewer (read-only; никаких правок продукта/тестов/карты/очереди; один артефакт — этот файл).
- **Сессия:** `ses_de8af89c7ffeISeStvmQpAAOms`
- **Дата:** 2026-11-26
- **Кандидат (фактически выложен):** `b5bb71c7a6e89bbf13de88b6f013725dcf633563` (2.58.252), предыдущий `ffdc6eadf…` (2.58.251).
- **Проверяемый артефакт:** `plans/features/self-diag-01/evidence/postdeploy-2-2026-11-26/` (`index.md` + 19 файлов).
- **Метод:** три опоры — чтение фактического кода по `b5bb71c7a` (blob-иd локального репозитория побайтово равны записанным prod-хешам: `web/api/routes.py` sha256 `606899ac…` и др.), чтение реальных ассертов тестов, самостоятельное воспроизведение рисковых проверок на точном дереве `b5bb71c7a`.

## 1. Машинный блок вердикта

```json
{
  "schema": 1,
  "review": "review-r1",
  "pass": "SP-DIAG-PD2",
  "candidate_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
  "verdict": "APPROVED_FOR_BINDING",
  "pass_quality": "HIGH_WITH_MINOR_BOOKKEEPING_FLAWS",
  "reviewer_session": "ses_de8af89c7ffeISeStvmQpAAOms",
  "independent_reproduction": {
    "tests_7_files_on_deployed_tree": "305 passed, 1 warning (мои прогоны, git-дерево b5bb71c7a)",
    "tests_targeted_16": "16 passed (мои прогоны; deselected 359 на моём более широком наборе файлов против 125 у прогона)",
    "factory_prompt_sha256_recomputed": "3140bb36404467973eb4d34afccb5409add55262d256d6d7a60b8df333980052 (3462 chars) — совпадает с prompt.json и fac:-ревизией живого API",
    "artifact_hashes_rechecked": "19/19 совпали с artifacts.json/index.md",
    "defects_rederived_from_code": ["AC-11 confirmed", "D6-12 confirmed"]
  },
  "bindable_rows": [
    {"id": "SD1-AC-21", "basis": "мой AST-аудит истинных выложенных байтов source_reader.py: 0 запрещённых импортов, 0 shell/eval/exec; DENIED_ARGUMENT_KEYS = frozenset(21) в runtime_probes.py:152-156; 10 dangerous-argument кейсов + unknown/mistyped прошли у меня лично; НО см. finding F-R1 про неверный хеш в ast-audit.json"},
    {"id": "SD1-GRAL-01", "basis": "инвентарь перепроверен git-grep по b5bb71c7a: ровно 1 class DiagnosticCollector, 1 class ToolRouter (tool_router.py:2210), collect_for_checkup определён один раз (diagnostic_collector.py:770) и вызывается только из tool_router.py:6603 и handlers/checkup.py:212; единственное совпадение agent/orchestrator — дата-класс OrchestratorBudget (direct_execution.py:232, предсуществующий, не агент)"},
    {"id": "SD1-GRAL-04", "basis": "config/settings.py:533 CHECKUP_ENABLED default True; module_registry.py:615/722 flags.checkup_enabled=True (master_param); живые 403 для moderator на /api/access/diagnostic_policy; дисклеймер: конкретные живые значения флага (updated_at 2026-09-10) не видны в сохранённом усечённом body_head (см. F-R3)"},
    {"id": "SD1-D6-03", "basis": "factory sha256 пересчитан мной из выложенных байтов и совпал (3140bb364044…, 3462); активная ревизия rev:5430d85134ed (4596, sha12 258b12daf94a) не тронута, 0 ревизий после деплоя; чатовый override владельца сохранён (12469, sha12 31d175065461); blob checkup_prompts.py baf9f0828 идентичен 2.58.251 и 2.58.252 (identity-compare)"},
    {"id": "SD1-D6-07", "basis": "живой payload: реальные psutil-метрики, job statuses, deployed identity, code_check; ограниченная попытка commit metadata выполнена реально (recent_commits code=ok, 0.006 s, кламп limit=9→5); ОДНАКО «прочитать доступный локальный лог при каждом вызове» живьём не наблюдался (чекап в окне не запускался, logs.* в payload — declared/not_checked) — привязка обязана сохранить остаток live-checkup, который сам прогон честно паркует в §10 (см. F-R6)"},
    {"id": "SD1-D4-09", "basis": "wiring подтверждён кодом: deploy:identity probe (runtime_probes.py:2029-2041) зовёт recent_commits только по явному include_commits, с клампом limit и asyncio.wait_for-таймаутом; _git_log (deploy_identity.py) выполняет только git log --format -n, без tree/diff; живой вызов limit=2 вернул code=ok; «на каждый explicit чекап» живьём не наблюдался — привязка сохраняет тот же остаток live-checkup (F-R6)"},
    {"id": "SD1-EVD-01", "basis": "ассерт test_uses_shared_collector_and_keeps_report прочитан мной: проверяется DI-передача одного collector в явный чекап (logs_text проходит сквозь, факты идут перед логами, per-run telemetry), тест в составе 305, прошедших у меня; AST-инвентарь подтверждает один collector и два входа (tool-loop + явный чекап)"},
    {"id": "SD1-D7-01", "basis": "4 секрет-теста прошли у меня на выложенном дереве; test_tool_result_never_leaks_secret — реальный дискриминирующий ассерт (секрет вживляется в tool result и должен быть замаскирован «скрыто:…»); secret-scan метод состоятелен (см. §4)"},
    {"id": "SD1-D7-04", "basis": "305 тестов воспроизведены мной на git-архиве выложенного SHA; артефакты независимых ревью существуют (evidence/final/review-final-454727ed.md, review-final-fixes-dae6ffea.md); прод-проверки — этот самый прогон"},
    {"id": "SD1-D7-05", "basis": "deploy-2.58.252.md §8 (deploy-пул 3→2, candidates=0, companions удалены); прогон нашёл и удалил собственный остаток /var/tmp/sd2-main.json и повторно проверил TMP_CLEAN — честная самофиксация; локальный scratch удалён"},
    {"id": "SD1-D7-06", "basis": "plans/workflow_state.md несёт owner-facing поля (Task, Last completed, Production 2.58.252, Acceptance, Next unlocks); deploy-2.58.252.md §12 фиксирует непроверенное; ссылочный (не пересказный) характер подтверждён"},
    {"id": "SD1-D2-32", "basis": "ui-render.json (1440 и 390): 9 категорий с data_class, роли, 3 действия, 48 переключателей, hard rules, explain-форма, 0 console/page/request errors, только GET; payload_sha совпадает с payload-redacted.json (sd 0b3e5147…, pol 704aa604…); рендер — точные выложенные байты (git archive) с реальными payload; moderator 403 на policy-роуте"},
    {"id": "SD1-AMX-01", "basis": "подраздел в существующих «Доступах» (index.html data-self-diag-access, v-if=isGlobal_admin) рендерится; capabilities — из services/diagnostic_policy.CAPABILITIES (9 подтверждены в payload), роль-домен — access.DIAG_ROLE_DOMAIN; второго ACL нет: матрица строится access.chat_param_matrix/effective_matrix (проверено кодом)"}
  ],
  "bindable_with_mandatory_residual_note": [
    {"id": "SD1-D6-07", "residual": "live-checkup leg (лог живьём при реальном вызове чекапа) остаётся; при привязке оставить остаток видимым, как это делает сам прогон в §10"},
    {"id": "SD1-D4-09", "residual": "«на каждый explicit чекап» подтверждён wiring-ом и тестами, но живой чекап в окне не запускался — тот же остаток live-checkup"}
  ],
  "rejected_rows": [
    {"id": "SD1-AC-11", "reason": "дефект F-PD2-1 подтверждён мной независимо (код + живой ответ): в глобальном скоупе /api/config любая аутентифицированная роль получает полный эффективный текст промптов; контракт строки нарушен живьём — НЕ привязывать как VERIFIED; не является регрессией 2.58.252"},
    {"id": "SD1-D6-12", "reason": "дефект F-PD2-2 подтверждён мной независимо: /api/status/self-diagnosis всегда отдаёт runtime.uptime_seconds=null (TypeError при вычитании datetime из ISO-строки); элемент uptime строки обязателен — НЕ привязывать; остальные элементы строки (type/PID/deployed_sha/log backend/code-check/missing evidence) подтверждены"},
    {"id": "SD1-AMX-06", "reason": "render-плечи (переключатели, explain, роли, mobile) подтверждены; ноги «сохранение настроек + применение к реальным tool calls + переживание рестарта» в read-only прогоне недостижимы — классификация UNVERIFIABLE верна, строку не привязывать (остаток уже запаркован)"}
  ],
  "defect_confirmations": {
    "F-PD2-1 (blocks SD1-AC-11)": {
      "confirmed": true,
      "code_evidence": "web/api/routes.py@b5bb71c7a:709-722 — chat-ветка применяет access_srv.can_view_param(ctx, matrix); 723-728 — глобальная ветка (elif ctx is not None) фильтрует ТОЛЬКО spec.secret; services/access.py default_matrix: prompts.* → view_roles=[local_admin] только; param_catalog: prompts.checkup_system_prompt — category prompts_checkup, не secret → глобальная ветка его не скрывает ни для какой роли",
      "live_evidence": "api-matrix.json cfg_moderator: 200, 837383 B, включая character.core full_text; machine-блок прогона: prompts.checkup_system_prompt 4596 chars, sha12 258b12daf94a = хеш активной ревизии, 27 prompts.*-ключей; лег user доказывается кодом (в глобальной ветке нет фильтра ролей) + journal_tail показывает реальную сессию role=user (403 на /api/prompts/.../versions) — но прямого cfg_user-кейса в артефакте нет (см. F-R2)",
      "severity": "HIGH по контракту строки / MEDIUM по данным: реальное раскрытие полного текста промптов (персона + 27 блоков) любой аутентифицированной роли — нарушение заявленного контракта строки и UI hard-rules; НО секреты/ключи при этом фильтруются (secret-ветка 727-728 сохранна, ключи masked), креденшелов не утекает; pet-проект, 1-2 личных чата",
      "pre_existing": true,
      "pre_existing_evidence": "идентичная глобальная ветка существует в ffdc6eadf (2.58.251, ~строка 722) и d20a7f73 (2.58.199, ~строка 552) — не регрессия 2.58.252",
      "design_boundary_note": "plans/features/mod-acl-ux-01/evidence/m1/m1c-choke-point-design.md §8 (M1-C, 2026-11-26, r3-ревью) явно принимал эту границу КАК by-design для ЛЮБОЙ аутентифицированной TMA-роли («Значения промптов там отдаются любой TMA-роли (кроме секретов)»; прямо названо следствие: «чатовый зритель, опустив X-Chat-Id, видит глобальные значения промптов через /api/config»), с закрытием «отдельной строкой». Т.е. принятие покрывало произвольные роли, а не только админ-UI. НО оно не отменяет более раннее owner-требование SD1-AC-11 (owner input 2026-11-09: «Публичный юзер не может получить действующий prompt readback ни прямым запросом…») — это междокументный конфликт, и строка AC-11 и есть та «отдельная строка закрытия». Честное состояние — NOT_SATISFIED с дефектом, что прогон и зафиксировал; фикс (глобальная ветка подчиняется матрице/канону prompt_text) правильный и уже отправлен Builder."
    },
    "F-PD2-2 (blocks uptime в SD1-D6-12)": {
      "confirmed": true,
      "code_evidence": "web/api/routes.py@b5bb71c7a:4609-4620: uptime_seconds = int((datetime.datetime.now(utc) - started_at).total_seconds()) — started_at это ISO-СТРОКА (services/status_service.py:76-77 и 87-88: self.started_at = datetime…isoformat()) → TypeError → except → None; /api/status считает корректно через time.monotonic()-started_monotonic (status_service.py:1234)",
      "live_evidence": "payload-redacted.json: runtime.uptime_seconds=null; ui-render.json честно фиксирует uptime_placeholder_dash=true в обоих вьюпортах",
      "severity": "MEDIUM (функциональный дефект диагностики: обязательный элемент uptime строки D6-12 не работает вообще; не безопасность, не потеря данных)",
      "pre_existing": "in_epic_not_252_regression",
      "pre_existing_evidence": "блок внесён коммитом 61e50806b (2026-11-13, слайс D6 эпика SELF-DIAG-01) и существовал во всех последующих выкладках; как регрессия 2.58.252 не классифицируется — в пределах эпика, впервые наблюдался на живом payload"
    }
  },
  "findings": [
    {"id": "F-R1", "severity": "minor_artifact_integrity", "text": "ast-audit.json записывает services/source_reader.py sha256 d0b7d14e…/272481 B, что не совпадает ни с одной закоммиченной версией и НЕ с выложенными байтами (84359cc3…/277866 B из identity-compare.json); index.md в proof AC-21 при этом цитирует «84359cc3659c…», противореча собственному артефакту. Субстантивные утверждения я перепроверил на истинных байтах: 0 запрещённых импортов, 0 shell/eval/exec — выводы верны, запись хеша неверна/устарела. Не блокирует; при привязке AC-21 сослаться на мою перепроверку или починить запись."},
    {"id": "F-R2", "severity": "minor_evidence_gap", "text": "AC-11: лег role=user заявлен в machine-блоке, но в api-matrix.json нет кейса cfg_user (есть cfg_moderator). Лег доказывается кодом (в глобальной ветке фильтра ролей нет вообще) и journal_tail подтверждает реальную role=user сессию, однако при повторной проверке после фикса стоит записать прямой cfg_user-кейс."},
    {"id": "F-R3", "severity": "minor_evidence_visibility", "text": "GRAL-04: конкретные живые значения flags.checkup_enabled (source=global, updated_at 2026-09-10) не видны в сохранённых артефактах (body_head усечён до ~500 символов, сортировка начинается с character.core). Кодовые дефолты (settings.py:533 True; module_registry:722 True) и живые 403 подтверждают строку; при желании можно приложить точечный JSON-фрагмент."},
    {"id": "F-R4", "severity": "minor_bookkeeping", "text": "tests-precise.json: «16 passed, 125 deselected» — команда/набор файлов для этого отбора не записана; моё воспроизведение на более широком наборе файлов дало 16 passed, 359 deselected (те же 16 тестов зелёные). Итог не меняет; учёт набора неточен."},
    {"id": "F-R5", "severity": "context_for_binding", "text": "Междокументный конфликт по AC-11: M1-C §8 (2026-11-26, r3) принял глобальную границу /api/config by-design для любых ролей, тогда как owner-требование SD1-AC-11 (2026-11-09) требует закрытия. Привязка не должна «закрывать» конфликт объявлением строки удовлетворённой: корректное состояние — NOT_SATISFIED + фикс (уже в работе у Builder)."},
    {"id": "F-R6", "severity": "residual_note", "text": "D6-07 и D4-09: «при каждом вызове/на каждый explicit чекап» подтверждено payload-критерием плана + wiring + тесты, но живой чекап в окне не запускался (checkup_triggered=0; logs.* в payload declared/not_checked). Прогон честно паркует это в §10. При привязке этих двух строк остаток live-checkup должен остаться видимым; полная live-валидация «каждого вызова» останется на первом реальном чекапе."}
  ],
  "refuse_to_bind": [
    "SD1-AC-11 (до исправления F-PD2-1 и повторной роль-матрицы, включая прямой cfg_user-кейс)",
    "SD1-D6-12 (до исправления F-PD2-2 и повторного рендера с числовым uptime)",
    "SD1-AMX-06 (до авторизованного сохранения и штатного рестарта)"
  ]
}
```

## 2. Что именно я проверил сам (не по summaries)

1. **Identity.** 19/19 хешей артефактов совпали; blob `b5bb71c7a:web/api/routes.py` локально = sha256 `606899ac…` = prod-запись; `source_reader.py` = `84359cc3…` (277866 B) = prod. Воспроизведены factory-хеши промпта. Локальный репозиторий содержит объект `b5bb71c7a` (ветка релиза ответвлена от master-документационной линии — для проверки это несущественно: blob-иd совпадают с прод-записями).
2. **Код обоих дефектов.** Прочитаны обе ветки маршрута `/api/config` (709-728), `default_matrix`/`can_view_param`/`eligible_type` в services/access.py, spec `prompts.checkup_system_prompt` в param_catalog.py, блок uptime (routes.py 4609-4620) и тип `started_at` (status_service.py 76/87). Предсуществование: идентичная глобальная ветка в `ffdc6eadf` и `d20a7f73`; uptime-блок внесён `61e50806b` (слайс D6, 2026-11-13).
3. **Тесты.** Я сам извлёк точное дерево `b5bb71c7a` (выборочный git-archive, 67 MB, temp вне репозитория, удалён после) и прогнал: (а) 7 SELF-DIAG-файлов → **305 passed, 1 warning** (совпало с claims); (б) 16 целевых тестов (`-k` отбор по именам из tests-precise.json) → **16 passed**. Ассерты прочитаны: `test_tool_result_never_leaks_secret` вживляет секрет в tool result и требует маскировки; `test_uses_shared_collector_and_keeps_report` проверяет DI одного collector в явный чекап (logs_text проходит, факты перед логами, per-run telemetry) — это не тавтологии.
4. **D4-09 wiring.** `deploy:identity` probe (runtime_probes.py:2029-2041) зовёт `recent_commits` только по `include_commits`, с клампом лимита и `asyncio.wait_for`-таймаутом; `_git_log` (deploy_identity.py) выполняет только `git log --format… -n`, tree/diff не тянется; `test_recent_commits_clamps_limit_and_marks_deployed_basis` существует.
5. **GRAL-инвентарь.** git-grep по выложенному дереву: ровно 1 `class DiagnosticCollector`, 1 `class ToolRouter`, `collect_for_checkup` определён один раз; единственный agent/orchestrator-хит — дата-класс `OrchestratorBudget` (предсуществующий). `DENIED_ARGUMENT_KEYS` — frozenset из ровно 21 ключа (runtime_probes.py:152-156), обязательный набор покрыт.
6. **D6-03.** `CHECKUP_SYSTEM_PROMPT` импортирован из выложенных байтов: 3462 символа, sha256 `3140bb364044…` — равно `factory_sha256_deployed_code` и живой `fac:3140bb364044`; активная ревизия (4596, sha12 `258b12daf94a`) не создана деплоем (0 ревизий после), blob носителя `baf9f0828` идентичен 2.58.251/2.58.252.
7. **GRAL-04.** `config/settings.py:533` `_env_bool("CHECKUP_ENABLED", True)`; `module_registry.py:615/722` — заводское включение; живые 403-ответы moderator на policy-роуте.
8. **UI-evidence.** `ui-render.json`: статический сервер над точным git-архивом, payload_sha побайтово равны payload-redacted.json; в обоих вьюпортах 0 console/page/request errors, только GET, нет секретных маркеров; симптом дефекта uptime честно записан как `uptime_placeholder_dash=true`; матрица: 9 категорий, 48 переключателей, hard rules, explain. «0 errors» правдоподобно: список api_calls — только GET-чтение существующих роутов. Ограничение моей проверки: я не могу визуально открыть PNG (модель без image-input) — опираюсь на DOM-текст, хеши и согласованность payload; рендер не живой TMA (прогон это честно раскрывает в §12.5, живой WebView остаётся естественной эксплуатацией, не гейтом).
9. **Secret-scan метод.** Авторитетный источник — `output_projection.known_secret_values()` внутри выложенного процесса (`complete=true`, `missing=[]`, 22 значения, в артефакт не пишутся); позитивный контроль (вживлённое реальное значение найдено) и контроль чувствительности (2-символьная мутация НЕ найдена — нет ложных срабатываний) реальны и дискриминирующи; плюс паттерн-контроль сантайзера (`sk-live-…` → redacted). Вторичный .env-скан (55) дал только непубличные-несекретные настройки, которые /api/config и так публикует. Метод состоятелен, слепым сканером не является.
10. **Honesty-проверка прогона.** Прогон сам: нашёл и удалил собственный временный файл на сервере (с повторной TMP_CLEAN), честно указал «uptime: —» в рендере, не запускал живой чекап (read-only, mca_events), раскрыл, что скриншоты — рендер выложенных байтов, а не живой TMA, и главное — сам сообщил два продуктовых дефекта против собственного прогона вместо замалчивания. Признаков подгонки/приукрашивания не найдено; найдены только мелкие бухгалтерские дефекты (F-R1..F-R4).

## 3. Оценки по строкам (выборочно ≥5 разобраны глубоко)

Глубоко разобраны: AC-21, GRAL-01, GRAL-04, D6-03, D6-07, D4-09, EVD-01, D7-01, D6-12, AC-11 (+ AMX-01/D2-32 по UI-артефактам, D7-04/05/06 по ссылкам). Полная таблица — в JSON-блоке выше.

## 4. Ограничения этого ревью

1. Код читался из объекта `b5bb71c7a` локального репозитория (blob-иd побайтово равны prod-записям identity.txt), SSH-подключений к проду я не делал — прогон уже снял identity с трёх источников, а мне для независимости достаточно байтового равенства.
2. PNG-скриншоты не просмотрены визуально (модель без image-input); их хеши/размеры сверены, DOM-тексты рендера согласованы.
3. Живой чекап/рестарт/запись настроек — вне read-only прогона и вне этого ревью (остатки уже запаркованы прогоном).
4. Свежесть identity не перепроверялась на момент ревью (прод мог уйти вперёд); привязка обязана перепроверить `/healthz` и SHA в момент фактического binding-шага.

## 5. Вердикт

Прогон `SP-DIAG-PD2` — добросовестный, дискриминирующий и воспроизводимый: я независимо повторил его ключевые проверки (305/16 тестов, factory-хеш, инвентарь, оба дефекта) и получил те же результаты. **APPROVED_FOR_BINDING** для 13 строк-кандидатов, из которых D6-07 и D4-09 привязываются с обязательным сохранением остатка live-checkup (F-R6); AC-11 и D6-12 корректно NOT_SATISFIED (оба дефекта подтверждены мной, оба — не регрессия 2.58.252: F-PD2-1 предсуществующий, F-PD2-2 внутриэпический) и НЕ подлежат привязке до фикса; AMX-06 корректно UNVERIFIABLE. Никакой привязки строк AC-11/D6-12/AMX-06 до устранения причин не допускаю.
