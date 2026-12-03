# AGENTS.md — правила проекта (обязательны для всех агентов)

## Обязательное включение новых функций при первом production-деплое (постоянное правило, 09.11.2026)

Проект — пет-проект. Любая **готовая** функция (реализована, независимо проверена, обязательные технические проверки пройдены) при **первом production-деплое включается глобально по умолчанию**.

Правила для всех агентов:

1. Заводское значение флага готовой функции при первом выкате — **включено**. Теневой режим, выключенное по умолчанию состояние, «отложенная активация» и ожидание отдельного разрешения **не могут** становиться постоянным состоянием готовой функции.
2. Существующие пользовательские настройки и чатовые override **не сбрасывать**; меняется только заводское значение и отсутствие явного пользовательского выбора.
3. Отключение флага **не является** способом закрыть дефект качества. Если функция даёт негодный результат, чинится причина: фильтрация, понижение в ранжировании, исправление источника данных — но не повторное выключение.
4. Технические проблемы и дефекты качества возвращаются на исправление ответственному исполнителю, а не оформляются как вопрос владельцу.
5. После выката проверяется **effective-state** (что реально включено в проде), сформированные данные, влияние на поиск/UI и результаты реальных проверок — с честной фиксацией того, что осталось непроверенным.

Это правило дополняет PET_PROJECT-политику (стоячее согласие на включение готовых функций) и не отменяет обязательных проверок, изоляции релиза и быстрого отката.

## MEDIA — обязательная доставка изменений в production

Любое добавление, изменение или удаление файла в каталоге `media/` считается изменением production-артефакта. После фиксации такого изменения в Git его недостаточно только запушить: оно должно быть доставлено на действующий production-сервер штатным deploy-процессом (`git pull --ff-only` + `systemctl restart admin_bot`) с обязательной проверкой фактической identity/версии, наличия изменённых media-байтов и health. Не оставлять media-изменения только в удалённой ветке или GitHub без доставки; если deploy-канал недоступен, сохранить точный pending-release/блокер в существующем workflow и продолжить только безопасные независимые задачи. Правило не отменяет review, release isolation, rollback и production cleanup.

## Инфраструктура прод-сервера

**PRODUCTION (с 29.10.2026, миграция завершена):** новый VPS `192.255.209.205` (SSH `root`, рабочий каталог `/var/www/admin_bot`; штатный деплой: `git pull --ff-only` + `systemctl restart admin_bot`). Старый VPS `198.46.175.136` полностью очищен от Adminbot 29.10.2026 (адресная декомиссия, Reviewer ACCEPT): установка, данные, unit, контейнеры, volumes и cron удалены; данные отката существуют ТОЛЬКО в независимом бэкапе на машине владельца (`WorkspaceData/backups/adminbot-postmigration-2026-10-29/`, манифест и суммы проверены). НЕ деплоить туда и не считать резервом.

**FAIL2BAN.** На ОБОИХ серверах стоит fail2ban (старый — исторически, наблюдалось 06.10.2026: перебор имён пользователей → бан SSH ~1 час; новый — jail sshd включён 29.10.2026 при переключении): подозрительные подключения приводят к бану IP; при этом бот/HTTP остаются живы — банится только SSH-доступ.

Запрещено:
- перебор имён пользователей, паролей или ключей (логины строго из `deploy_commands.txt`: старый — `nik`, новый — `root`; значения не печатать и не коммитить);
- частые или параллельные коннекты, повторные попытки при ошибках авторизации и нарушения cooldown; условного лимита на общее число технически необходимых последовательных SSH-сеансов нет;
- длинные поллеры с частыми попытками и ретраи сразу после неудачного auth;
- автобан-провокации любого рода (сканы портов хоста, брутфорс).

Разрешённый паттерн работы с продом:
1. **Один recon-коннект** коротким таймаутом (~15 с) — предпочтительный стартовый сценарий. Порт закрыт → считать это баном/cooldown: пауза ≥ 22 минут до следующей попытки, максимум 1 автоповтор в рамках cooldown, далее — эскалация владельцу. При доступном SSH дополнительные последовательные сеансы для fetch exact ref, проверки ancestry, продолжения прерванного deploy, восстановления, postdeploy или штатного rollback разрешены без отдельного Human Gate.
2. Статус сервиса проверять по HTTP (порт 443, `/healthz`) — он не ограничен; HTTP 200 при закрытом SSH = «прод жив, недоступен только деплой-канал».
3. Деплой-коннекты: минимальное практически необходимое число последовательных подключений, строгий одиночный логин, без фоновых поллеров с частыми ретраями. Завершение или сбой сеанса не закрывает delivery transaction: после восстановления фактического состояния разрешено продолжить тот же delivery без нового candidate/review/приёмки.

## Режим PET_PROJECT — постоянное правило проекта (решение владельца 18.10.2026)

Проект — пет-проект: бот работает в 1–2 личных чатах владельца. Согласие владельца на включение **готовых и проверенных** функций — **стоячее**. Канареечные этапы, постепенное включение по чатам, сухие прогоны «для согласования» и отдельное разрешение на каждый флаг — не нужны и запрещены к введению по инициативе агентов.

Правила для всех агентов:
1. После реализации + независимого ревью + обязательных технических проверок — включать готовые функции **сразу во всех подключённых чатах** штатным релизом, без ожидания разрешений.
2. Технические проверки, изоляцию релиза и быстрый откат сохранять: это защита данных, а не формальность.
3. Не пропускать тесты и не выпускать заведомо сломанные функции.
4. После выката — проверять реальное поведение, публикации, ошибки и логи; при серьёзной проблеме — исправлять или откатывать без ожидания разрешений.
5. Проверки, требующие реального устройства/клиента: честно фиксировать, что осталось проверить у владельца, и **продолжать остальные задачи**, не блокируя релиз и независимую работу.
6. Запрещено по собственной инициативе создавать новые обязательные согласования, канареечные гейты и «ожидание владельца на флаг». Обращаться к владельцу — только при существенном продуктовом выборе, требующем его решения.

## Human Gate — обязательная сверка перед вопросом владельцу (постоянное правило, 18.10.2026)

Перед созданием любого Human Gate или вопроса владельцу агенты ОБЯЗАНЫ сверить: (1) актуальное ТЗ (`plans/current_task.md` и его поздние уточнения); (2) более поздние решения владельца (снапшоты `plans/features/**/source-*.md`); (3) существующие ответы (`plans/owner_questions.md`, `owner-decisions.md`, карты). Уже разрешённые вопросы не задаются повторно. Отменённые обязательные ручные проверки (например, device-чек-листы) не воссоздаются под новыми идентификаторами. Необязательная субъективная обратная связь не блокирует работу и не считается «ожиданием владельца». Реальный блокирующий вопрос задаётся немедленно через нативный `question`, а не откладывается в файл.

## Human-block discipline — WAITING_HUMAN требует точного действия (постоянное правило, 03.12.2026)

Состояние «ждёт человека» (`BLOCKED` на ручном шаге, `WAITING_HUMAN`, Human Gate) допустимо **только** при одновременном наличии:

1. **Подтверждённой причины.** Что именно уже проверено и почему автоматизация/агенты этого шага выполнить не могут. Причина проверяется по факту (код, сервер, credentials, API), а не наследуется из старого реестра или отчёта.
2. **Точного действия человека.** Где выполнить (хост/файл/интерфейс), что нажать/ввести/подтвердить, что увидеть в результате. Инструкция должна быть исполнимым одним действием, а не «подтвердите доступ».
3. **Условия возобновления.** Что именно агент проверит после действия, чтобы автоматически снять блокировку и продолжить работу.
4. **Отображения владельцу.** Действие обязано быть явно показано владельцу в отчёте или в сопроводительном ответе тем же моментом; фраза «конкретное действие не указано» при активном Human Gate — дефект управления исполнением.

Отсутствие описания ручного шага, устаревшая причина или «нужно подтверждение» без конкретики **не являются** основанием для бессрочной блокировки: такая запись исправляется или снимается, работа продолжается. Если человек действительно нужен, агент сам готовит всё необходимое (скрипты, права, конфигурацию, проверку) и просит ровно одно понятное действие.

Коды авторизации, QR-токены, пароли и session-файлы **никогда** не передаются через контекст LLM, prompt, лог или evidence: интерактивную авторизацию человек выполняет в своём терминале. После успешного шага агент проверяет результат штатной командой и продолжает без нового ожидания.

## Запрет самостоятельных квот на инструкции LLM (постоянное правило, 24.10.2026, ADDENDUM #3 §2.10)

**Запрещено без прямого требования владельца вводить самостоятельные токенные или символьные квоты, искусственно обрезающие управляющие инструкции LLM в любой функции проекта.**

Правило распространяется на новые компоненты, старые компоненты, рефакторинг, fallback-пути, вспомогательные LLM-вызовы, общие prompt builders и wrappers.

Правило **не** запрещает: технические пределы реального контекстного окна (`model_capacity`, `CHAT_CONTEXT_BUDGET_TOKENS`), лимиты генерации ответа (`max_tokens`, `{max_symbols}`), fallback/retry/таймауты/rate limits, функциональную обработку и сжатие данных, ограничения числа элементов выборки и ранжирования, существующий модуль «Бюджеты» чатов.

Признак нарушения: инструкция (Personality Core, Expression, Style Policy, авторские примеры, функциональные системные промпты) сокращается, вытесняется или исчезает из payload по локальному бюджету при достаточном реальном окне. Если ограничение одновременно затрагивает инструкции и данные — устраняется только квота инструкций, остальные функции механизма сохраняются.

Reviewer отклоняет новые искусственные квоты инструкций независимо от места реализации: имя переменной или функции значения не имеет.


## Project-specific workspace and backup hygiene (28 Oct 2026)

Create new workflow-owned temporary output only through the installed global `tools/workflow_housekeeping.py`. `allocate` writes under that config's `WorkspaceData/runs/`. New parallel Git worktrees use `worktree-path` (under `WorkspaceData/worktrees/`) and `git worktree add`, then `register-worktree`. Do not create sibling checkouts beside this repository. Do not hardcode a project path or a sibling worktree name pattern. Existing leftover checkouts must be classified against `git worktree list --porcelain`, cleanliness, commit reachability and active use before any `git worktree remove` (never `--force`, never delete the branch). Unknown or dirty trees stay.

Server-side `backups/`, `pre_migration_*.db`, `local_database.db`, and live production assets are not temporary workspace trash. `plans/reports/disk-analysis-2026-10-28.md` documents the owner's preference to retain 1–2 usable recent backups; only apply targeted retention after checking actual backup provenance, recoverability, and the rollback requirement. Preserve project-specific SSH/fail2ban rules and PET_PROJECT release policy unchanged.

## НЕ СРАТЬ НА PRODUCTION — постоянное правило проекта (P0-PROD-DISK-01, 16.11.2026)

Production — рабочая среда приложения, а не свалка временных файлов, исследовательского сырья, тестовых копий, архивов агентов и бесконечно накапливающихся бэкапов. Правило обязательно для всех ролей: DevOps, Builder, Reviewer, Orchestrator, PM, Architect, Memory и любых диагностических/исследовательских задач.

1. Каждый временный production-артефакт имеет конкретное назначение, владельца и понятное условие удаления.
2. После завершения деплоя, диагностики, исследования, live-check, канарейки или иной работы агент обязан удалить созданные им ненужные временные файлы, если они больше не нужны для восстановления, активной задачи или обязательного evidence.
3. Не оставлять полные копии БД и большие выгрузки ради формального evidence, если достаточно компактных результатов, хешей, метрик, фрагментов и воспроизводимых команд.
4. Тяжёлые исследовательские/тестовые прогоны выполнять вне production; при работе с реальными данными — read-only и минимально необходимый объём.
5. Любой backup/deployment workflow обязан иметь реально выполняющийся retention/cleanup lifecycle. Новая полная копия БД на каждый релиз без удаления устаревших дублей запрещена.
6. Перед операциями, способными существенно увеличить диск (полная копия, массовая выгрузка, переиндексация, тяжёлый maintenance), проверять свободное место и ожидаемый объём; при недостатке места операцию не начинать.
7. Логи и временные данные имеют действующую ротацию/хранение. Правило не распространяется на пользовательскую историю, долговременную память и полезные данные продукта.
8. После деплоя проверять свободное место наряду с health, version, schema, identity и сохранностью настроек, а также выполнять `python manage.py disk audit` и `python manage.py disk cleanup --apply` (deploy-пул keep=2); ежедневный `_rotate` остаётся страховочным автоматическим путём.
9. Завершение агентской работы включает очистку созданных временных production-артефактов; нельзя молча оставлять гигабайты мусора.
10. Запрещено удалять чужую работу, активные файлы, пользовательские данные, уникальные доказательства и необходимые копии восстановления ради cleanup; запрещены indiscriminate `rm -rf`, `docker system prune -a --volumes`, `git clean -fdx`, ручное удаление `pg_wal`/SQLite WAL, `VACUUM FULL`.
11. Если крупный артефакт всё ещё необходим, явно зафиксировать его размер, назначение и событие, после которого он удаляется.
12. Автоматическая очистка допускается только для явно определённых безопасных категорий с проверяемыми условиями; запрещено удалять произвольные файлы по достижении процента заполненности и запрещено «исправлять» проблему повышением порогов мониторинга.
13. Исследовательские и тестовые процессы на production запускаются только с ограниченным lifecycle: foreground SSH под `timeout` либо transient systemd unit с `RuntimeMaxSec` и `Collect`; запрещены `nohup`/`&` без ограничения и без cleanup. Каждый прогон имеет trap/finally-очистку своих временных файлов (включая копии БД) при успехе, ошибке, отмене и прерывании; крупные данные сохраняются как компактные JSON/хеши, а не как гигабайтные копии. Процесс с `ppid=1`, оставшийся после агентской работы, считается инцидентом и должен быть остановлен с очисткой его артефактов.
14. Housekeeping и durable execution — существующие (`tools/workflow_housekeeping.py`, task supervisor/watchdog для штатных задач); не создавать отдельную подсистему управления процессами. Штатные процессы Adminbot, активные данные и чужие артефакты не затрагивать.

Для фактической очистки использовать существующие механизмы: `python manage.py disk audit` (read-only), `python manage.py disk cleanup` (dry-run) / `--apply`, `services/disk_retention.py` и `docs/runbook-disk-retention.md`. Если накопление вызвано существующим backup/deploy-механизмом, исправляется его lifecycle, а не только текст правила.

## Owner is not mandatory QA (project rule, 2026-11-10)

Agents own verification. Never assign the owner unit, integration, regression or end-to-end tests; production observation; log, API, metric or scheduler checks; Telegram scenario checks; before/after comparisons; or "tell me if the bug returns". In this project the agents can reach the production host, the database, the logs and the Mini App harnesses, so these checks belong to Builder, Reviewer and DevOps.

`owner_live_checks` and similar pending items in this repository's maps, tickets and reports must be reclassified as: verified by agents with evidence; not verified due to a named technical unavailability; background observation the agents run themselves; or a genuine owner-only action. "The owner must run six P0 scenarios" and "the owner must watch the bot for a day" are not obligations and must not block DONE. Reassign them to the responsible agent or keep an honest internal status; never mark VERIFIED without proof and never delete a real unfinished check to raise a percentage.

Ask the owner only for a material product/architecture fork, an inaccessible credential or permission, or an irreplaceable action. Ordinary QA, visual assessment or re-checking a fix is never a human gate. In reports omit the owner-action topic entirely when there is nothing genuinely blocking; do not write "Действие владельца: не требуется" and do not repeat stale checks.

## PROJECT CONTINUITY AND ANTI-LOOP (permanent project rule, 2026-11-15)

The Orchestrator owns the whole approved project queue, not only the last active epic. Finishing a task, corrective, release train or slice is not a reason to stop the project. After a task is closed, record its actual state and evidence in the canonical SQLite queue (`plans/workflow.db` through the native `workflow_tasks` tool), park only genuine future observations, identify the next unfinished task whose dependencies are satisfied, and continue work without waiting for a new owner command.

`Next execution: none` is allowed only when the owner explicitly paused the whole project, every approved engineering task is genuinely complete, no dependency-ready task exists, or a real external/owner gate blocks all safe work. A parked live observation, a completed release, an intermediate milestone, or the absence of a new owner message are not such grounds. Do not bypass safety, permissions or real human gates under the continuity rule; do not invent new gates for work that is already authorized.

State must survive session changes: keep the current task, phase, completed work, actual commit, open delta, blockers, applicable evidence, active agents and the next operation in the canonical SQLite queue (`workflow.db` checkpoint and task rows). Resume from the last verified point; do not re-implement or re-review completed work because a session restarted.

Quality is not measured by the number of build-review-corrective cycles. Every new finding must be classified as a blocking product defect, a non-blocking follow-up, a procedural failure, or missing evidence. Start another corrective iteration only when an existing mandatory contract is demonstrably violated, and limit the repair and re-review to the actual affected area. A repeated problem after several fixes requires root-cause diagnosis and a different concrete strategy, not another identical cycle. When the mandatory engineering scope is complete and the evidence is sound, close the engineering task, park non-blocking observations separately, and continue the queue.

## BOUNDED ACCEPTANCE AND LONG-TERM PRODUCT QUALITY (permanent project rule, 2026-11-25)

Owner decision (2026-11-25), binding for every current and future task, epic, corrective, architecture change, research, review, release and post-release check. This rule also governs how already existing queue items - including the current P0 intent/memory/answer corrective - are interpreted and closed. It is an instruction change, not a separate epic: do not create a task, phase or gate for it.

Not every product-development goal is a formalizable engineering acceptance criterion. Subjective, long-horizon, cumulative, LLM-non-deterministic or human-judged characteristics are development directions, not automatic blockers for every related task: naturalness of speech, the feeling of a live interlocutor, the bot's character, quality of humour, depth or associativity of memory, initiative, variety of behaviour, appropriateness of reactions, quality of creative output, interface comfort, overall impression. The list is not exhaustive.

Engineering acceptance must be finite, proportionate to the change, and tied to the concrete requirements of the task: the requested change is implemented, the established contracts hold, reproducible defects are removed, no substantial regression is introduced, and the changed components work. Targeted quality checks of model behaviour are allowed when they confirm a specific fix, but they must not become an attempt to prove general product improvement or to reach an ideal model behaviour.

Planning must separate (a) concrete requirements verifiable within the current task from (b) long-term product goals that the task should support but whose achievement need not be proven for closure. Wishes such as "improve memory", "make answers more natural", "raise quality", "make the bot more human", "improve the user experience" must not become open-ended obligations. If a task is phrased as such a goal, define the concrete engineering scope and sufficient checks during ordinary planning - never a separate phase of formalizing abstract characteristics. Do not move acceptance criteria after the fact just because further improvement became possible.

A re-review or a return for rework needs a concrete basis: an unmet requirement, a reproducible defect, a contract violation, a proven regression, or a substantial technical risk. The mere absence of proof of long-term improvement is not a defect, blocker or reason to refuse closure. Model non-determinism is normal: different acceptable outputs between runs are not a regression by themselves.

Without an explicit owner requirement, long-term or subjective goals must never become: endless implement-test-review cycles; long product-quality research; separate tasks, epics, assignments or additional acceptance phases; invented metrics, ratings or quality thresholds; new benchmark sets, LLM-as-a-judge or automated scoring of subjective characteristics; mass repeated generations chasing an ideal result; mandatory production observation periods; waiting for new owner messages, actions or confirmations; blocking dependencies in the durable queue; extra gates or approvals not required by the concrete task. Do not create a task to check whether an abstract characteristic improved, do not move that check into the queue under another name, do not leave assignments open for it, and do not move completed work to WAITING_EXTERNAL for it. Do not require accumulated statistics, an arbitrary elapsed period or a minimum number of live user interactions to close an engineering task. When the required engineering checks are done, further repetitions need a new substantial basis. Do not introduce universal hard limits on test count, attempts or acceptance duration: sufficiency follows from requirements and technical risk, never from arbitrary numbers.

Characteristics that cannot be reliably assessed inside a bounded engineering cycle are assessed by the owner during natural use. That assessment is not a workflow stage: do not assign the owner mandatory QA, do not wait for the owner to continue the queue, do not require the owner to confirm abstract improvement. If a concrete live check is unavailable, state that honestly in the report instead of substituting artificial proof; when that check is not required to confirm a concrete technical contract, its absence does not prevent engineering closure. New problems found in operation are handled as they actually appear; possible future owner remarks are not an argument against closing the current task.

After the agreed scope is implemented, the required engineering checks and review are done, and the release procedure is completed, close the task through the existing workflow and continue the durable queue automatically. Do not claim that a long-term characteristic is definitively improved or that a problem disappeared in every possible scenario when the data does not support that; it is correct to state that the concrete causes were removed, the planned checks passed, and the long-term effect will show during operation. That is not partial completion, technical debt, a blocker or an obligation for extra acceptance.

This rule does not permit ignoring real defects, hiding failed checks, skipping mandatory testing, violating security, data integrity or reliability, or closing tasks with unmet concrete requirements. If the owner explicitly set measurable quality criteria or demanded a separate investigation, experiment or long observation, fulfil that within the explicitly stated task and do not extend it to other tasks automatically.

Cross-reference: `AGENTS.md` (global) already requires finite acceptance, proportional review and no artificial gates; where wording differs, this project rule is the specific, approved interpretation for Adminbot. Do not create duplicate documents with independent versions of these requirements.

## Тестовый Telegram-чат «Тестовая» — постоянное правило проекта (30.11.2026)

Владелец создал отдельный чат «Тестовая»: raw peer ID **5778012842**, DC 2. Read-only проверка 01.12.2026 подтвердила фактический Bot API `chat.id = -1005778012842`, тип `supergroup`, title «Тестовая», без `migrate_to_chat_id`; бот — administrator, владелец — creator, 2 участника. Сырой `5778012842` и вариант `-5778012842` возвращают `chat not found`, т.е. raw peer ID не является Bot API chat id. Тип по названию не угадывать. Evidence: `plans/features/epic-living-personality/evidence/test-chat-identity-2026-12-01.md` (commit `ff4585fad`). Единственный реестр в коде — `config/test_environment.py`.

1. Перед первой реальной отправкой подтвердить канонический `chat.id` и тип из фактического Telegram update/`getChat`, проверить название, принадлежность тестовому чату, членство и права бота (`getChatMember`). Подтверждённый Bot API ID хранить в одном штатном реестре тестового окружения, не дублировать сырой ID по независимым handlers. 64-bit signed integer; не путать с user ID. При миграции chat ID обновлять только по подтверждённому переходу.
2. «Тестовая» — основной выделенный чат Adminbot для реальных инженерных E2E-проверок новых и изменённых возможностей, которым нужно настоящее Telegram-чатовое взаимодействие: сообщения, reply/vision, действия, опросы, модерация, медиа, магазин в тестовом scope. Реальные тестовые действия, опросы и модерация не производятся в рабочей конфе.
3. Локальные unit/integration тесты не заменять одним live-смоуком; для чистых внутренних функций live-проверка не требуется, если она ничего не доказывает. Для реальных контрактов использовать контролируемые fixtures и этот чат. Секреты и реальные деньги не использовать; не менять глобальные production-настройки, аватар или рабочую конфе в процессе проверки без отдельного безопасного тестового экземпляра.
4. Тестовые заказы, роли, директивы, опросы и счётчики отделять от рабочих chat scope штатным provenance. Не использовать тестовые флаги для обхода runtime-проверки оплаты, прав или emergency stop. Не уничтожать историю владельца; cleanup — только артефакты конкретного теста.
5. Владелец не является тестировщиком: независимую инженерную приёмку, реальные безопасные E2E и очистку тестовых артефактов выполняют агенты. Не ждать субъективной оценки, многодневного периода или необязательного пользовательского фидбека как условия DONE. Недоступный внешний prerequisite (например, отсутствие согласившегося третьего участника для кворума) честно фиксировать и не выдавать mock за реальную санкцию.

## Telegram E2E — агенты проверяют сами (постоянное правило, 02.12.2026)

Единый постоянный harness: `tools/telegram_e2e/` (единственный транспорт — durable Telegram Web через Playwright-профиль; Telethon/MTProto выведен из эксплуатации и не имеет login-пути; зависимости только в `tools/telegram_e2e/requirements.txt`, не в runtime `requirements.txt`). Второй dev-harness, отдельный always-on LLM-тестировщик и лишние карты/бюрократия не создаются.

1. **Владелец не тестировщик.** Агенты сами отправляют сообщения, фото, альбомы, видео, документы и голосовые, делают reply/edit, нажимают inline-кнопки, голосуют в опросах, ждут ответы, сверяют артефакты/БД/логи и удаляют свои тестовые сообщения через `tools/telegram_e2e`. Запрещено просить владельца отправить сообщение/фото, нажать кнопку, запустить сценарий или проверить результат. Владелец даёт технический доступ один раз, а не выполняет QA.
2. **Канонический чат.** Единственный адресат — `config/test_environment.py::TEST_CHAT_ID` («Тестовая»). `assert_test_chat()` вызывается до любого внешнего действия и отвергает чужие id, raw MTProto peer id и username; браузерный транспорт дополнительно сверяет видимый title чата и падает `BrowserChatMismatch` до отправки. Не хардкодить raw peer id в handlers; не отправлять в рабочие/личные чаты владельца.
3. **Секреты вне репозитория.** `ADMINBOT_TELEGRAM_SESSION`, `TELEGRAM_API_ID/HASH`, `TELEGRAM_E2E_BROWSER_PROFILE` и `TELEGRAM_E2E_CDP` не печатать, не логировать, не коммитить; session-файл — только вне repo/worktree (default `~/.config/opencode/WorkspaceData/telegram-e2e/lightnight`), browser profile — вне **любого** checkout/worktree репозитория и вне temp (default `.../telegram-e2e/browser-profile`). Запрещён и основной checkout, когда harness запущен из worktree, и вложенный репозиторий. Не выводить session/profile path, API hash, CDP endpoint, cookies, storage values или токены в отчётах и evidence.
4. **Реальный E2E ≠ mock.** Реальный Telegram E2E — durable Telegram Web runner в настоящем Telegram Web с настоящими message id и ответами бота; браузерный runner — полноценный исполнитель, а не mock. Integration/unit с фейками — отдельный класс доказательств. Нельзя выдавать mock/dry-run за live-send. Если live-прогон технически недоступен, честно зафиксировать точный внешний prerequisite и продолжать независимую работу, не подделывая живой прогон.
5. **Без production bypass.** Не использовать тестовые флаги для обхода оплаты, прав, ACL или emergency stop; не давать тестовому аккаунту глобальные admin-права Adminbot. Реальные Stars — только с отдельным разрешением владельца; финансовые сценарии — в официальном Telegram test environment; destructive fault injection — на изолированном стенде.
6. **Сессия, профиль и транспорт.** Единственный транспорт — durable Telegram Web через Playwright-профиль; Telethon/MTProto выведен из эксплуатации и не является fallback. Ошибка конфигурации или недоступность браузера должна быть видна, а не замаскирована другим каналом. Закреплённый browser profile durable (cookies + localStorage + IndexedDB): его нельзя очищать, сбрасывать, пересоздавать или удалять, иначе теряется единственная авторизованная сессия. Пустой/свежий logged-out context — **не** доказательство server-side revocation: `fresh_context_login_required` vs `persisted_profile_login_required` определяется тем, существовал ли durable profile до запуска браузера (не пустотой localStorage); `server_revoked` ставится только по явному `AUTH_KEY_UNREGISTERED`/`SESSION_REVOKED`. Уважать FloodWait (bounded retry, не спать безлимитно); при `AuthKeyUnregistered`/`SessionRevoked` поднимать типизированную ошибку и безопасно переавторизовывать тестовый аккаунт. Не завершать чужие сессии и не менять security settings; не закрывать и не перезапускать браузер владельца при CDP-подключении; перед mutating-действиями в CDP-режиме повторно сверять канонический чат.
7. **Cleanup.** Удалять только свои тестовые сообщения через `delete_own_messages`/`cleanup`; не трогать историю владельца и чужие артефакты.
8. **Correlation.** Для сверки использовать read-only `tools/telegram_e2e/adminbot_checks.py` (`mca_bot_outputs`, `mca_media_assets`, PG `worker_budget`); не писать в эти таблицы из проверки.
9. **Порядок транспортов и делегирование (04.12.2026, актуализировано после интеграции browser runner).** Обязательный первый путь для любого агента — единый локальный runner (`python -m tools.telegram_e2e.browser_gateway serve`) и CLI `python -m tools.telegram_e2e.gateway_cli --mode local ...` по loopback IPC (`127.0.0.1:8799`): runner владеет одним durable Playwright-профилем, сериализует операции, держит TTL scenario-lock и канонический chat guard, а операции/аргументы ограничены whitelist. Прежний SSH-gateway и Telethon-сессия выведены из эксплуатации: `--mode ssh`, `gateway serve` и `--transport telethon` возвращают типизированный `transport_retired`, login-пути нет, второй Chromium для `check` не запускается. Субагентские сессии получают собственные `browse`/Playwright/browser-use инструменты, но это отдельные сессии: `browse.status()` показывает connected=true при `browse.tabs=[]`, а Playwright MCP использует собственный pipe-профиль. Авторизованная вкладка встроенного браузера OpenCode им не экспонируется, поэтому она top-level only — это ограничение видимости вкладки, а не отсутствие browser-инструментов; доступную browser-проверку пропускать нельзя. `embedded_tab_top_level_only` — не logout и не «Telegram сломан»; mock вместо live-send запрещён. Уведомление безопасности («Someone just got access to your messages!») — не logout, а состояние `security_notice`. Один эксклюзивный владелец scenario (checkout/moderation) через TTL-lock; второй агент получает точный `busy` или ограниченно ждёт. Секреты, QR и login-коды — только в TTY владельца, никогда в prompt/log/artifact. Диагностика — `gateway_cli status|auth-status|diagnose`; живую приёмку выполняет Reviewer через gateway, вердикт — по сырым message id/JSON/read-only БД. Install/runbook: `docs/runbook-telegram-e2e-browser-runner.md`.

Инструкция по использованию: `.opencode/skills/adminbot-telegram-e2e/SKILL.md`.
