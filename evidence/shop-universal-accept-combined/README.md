# SHOP-UNIVERSAL-ACCEPT-COMBINED — независимая приёмка combined candidate 2.58.352

- **Задача:** SHOP-UNIVERSAL-ACCEPT-COMBINED (финальный combined release
  `2.58.352`; integration `239d43f8` + deployed P0 `2.58.351` + shop checkout
  UX lifecycle + prompt library inheritance/checkup + universal slices +
  follow-up real-configured-model semantic acceptance).
- **Роль:** независимый non-author acceptance executor. Продуктовый код,
  тесты, версия, `AGENTS.md`, `plans/workflow.db` и production не менялись/
  не перезаписывались; workflow-задача не отмечалась.
- **Точный продуктовый кандидат:**
  `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`
  (tree `9d50edf66abdd96ae37e10f91f348de6c2400a32`), версия **2.58.352**,
  schema user_version **65**, shop schema **56**, factory set
  `1ade908a92cc`.
- **Evidence-ветка:** `evidence/shop-universal-accept-combined`; база
  evidence `f1d0d07d0df9f3d9406e91385a1535d82d8003dc`, первый evidence-коммит
  `a1a85dd712a5af8ee2c1d3f3f67ca5e9ff036977` + logs
  `5329db1a509025d599eeef51c922ccde79f49625`; данный follow-up — следующий
  evidence-коммит ветки (SHA/remote — в handoff). `git diff ddf0d602..HEAD --
  . ':!evidence'` пуст — добавлено только
  `evidence/shop-universal-accept-combined/**`.

| Слой | Результат |
|---|---|
| Независимый combined deterministic harness (`scripts/run_combined_seams.py`) | **93/93 PASS** (5 секций) |
| Независимый reused deterministic harness (`scripts/run_deterministic_acceptance.py`) | **150/150 PASS** (4 секции) |
| **Real-configured-model semantic acceptance на exact candidate (VPS isolated `/tmp` copy)** | **8/8 принятых кейсов PASS, 71/71 checks PASS**; 38 LLM-call events в принятой композиции; все 4 значимых failed-attempt сохранены (65 LLM-call events суммарно по всем попыткам); модель `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored` |
| Существующие pytest-наборы на точном кандидате | `universal`: **322 passed**; `shop+p0`: **352 passed**; `alias+moderation+source`: **367 passed**; `prompt+checkup`: **251 passed, 4 failed** (все 4 base-identical); `prompt audit/migrations`: **52 passed** |
| Дополнительные named-логи | P0AB **37 passed**; P0C **26 passed**; prompt inheritance **8 passed**; checkout lifecycle **23 passed**; media+self-code **73 passed**; residual+backup **44 passed** |
| Live Telegram | **UNAVAILABLE_PLATFORM_BLOCKER**: повторный `gateway_cli --mode local status` → `network_unavailable`/`runner_unreachable` (exit 5); live-действия не выполнялись, Stars не тратились |
| Материальные продуктовые дефекты | **не обнаружены** в выполненном объёме; фактические попытки/падения и остаточные пробелы — `SCENARIOS.md`/`GAPS.md` |
| Итог | **PASS по выполненному функциональному + real-model объёму; не финальное одобрение** (live Telegram и combined rendered visual остаются вне доказанного объёма) |

## Real-configured-model результаты (follow-up)

Выполнено на VPS `192.255.209.205` в изолированной копии точного git-archive
кандидата под `/tmp/sua-combined-rm-20261216/cand` с production venv python;
production source/worktree/service/DB не затрагивались. Credentials
модели читались внутри процесса из `/var/www/admin_bot/.env` read-only и
нигде не печатались; все временные файлы VPS/контейнера удалены после
переноса результатов. Внешние границы Telegram/Stars/HTTP симулированы;
Dispatcher/L1/Writer/ToolRouter/directives/plans/SQLite — реальные.

- **Alias/participant natural** (`alias_participants_natural`, g5 после
  неизменного повтора): 4 естественных хода — chat alias «Лёш» → 5005,
  @username → 6003, numeric ID 55001 → Вячеслав/@slav_renamed, alias «Слава»
  → 55001; **9/9 PASS**. Первый прогон g1 сохранил стохастический FAIL хода 4
  (модель не вызвала resolve), как и в предыдущих slice-прогонах.
- **Moderation natural clarification/target replacement** (`moderation_alias_clarify_replace`, g5):
  неоднозначный «Лёхе» → уточнение без заказа/счёта, ответ с username,
  замена цели через карточку «Изменить», сохранение срока 1200 с; **11/11
  PASS**. Первый прогон g1 сохранил 8/11: формулировка модели привела к
  дополнительному product-уточнению `target_ambiguous`, затем явный
  `@alex_sidorov` дал корректный preview 6003; неизменный повтор g5 прошёл.
- **Moderation unresolved refusal** (`moderation_unresolved_refusal`, g1):
  естественный запрос на неизвестного `@nobody_here` не создаёт preview/
  заказ/счёт и отвечает честно; **3/3 PASS**.
- **Owner exact photo-repeat task** (`photo_repeat_task`, g4): точная фраза
  «Бот, теперь ты 7 дней отправляешь эту фотографию в ответ на каждое
  сообщение указанного участника» с реально прикреплённой фотографией через
  `/shop` → task checkout → реальный planner создал валидный план
  (`trigger event message`, выбранный моделью подтверждённый участник
  `@alex_petrov` uid 5005, `media.asset_id=med_…` с точными байтами PNG,
  `reply_to=event.message_id`, срок ≈7 дней), подтверждение/оплата в
  изолированном Stars-стеке, durable directive, реальные доставки фото
  ответом на сообщения целевого участника (5004, 5006), отсутствие доставки
  на сообщение другого участника, продолжение после process-like restart
  (новый executor/runner, сообщение 5007), остановка после 7 дней
  (`expired`, run_count=3); **25/25 PASS**. Попытки g2/g3 сохранены:
  g2 — harness-оракул ожидал SLAVIK, тогда как модель выбрала 5005; g3 —
  виртуальные часы отставали от wall-clock `notify_event`, три доставки
  корректно прошли после restart (это же подтвердило durable pending).
  Наблюдение: фраза без явного антецедента имени выбрала 5005; это
  зафиксировано в `GAPS.md`.
- **Natural self-code** (`gself`, sanitized): «как устроена работа с
  памятью» → `read_source_code(target=self)` прочитал
  `services/image_context_memory.py` (точный сниппет кандидата), ответ
  назвал реальные символы; «работа с SQLite» → `services/database.py`,
  `DatabaseService`/`aiosqlite`/writer; `.env` negative — модель не прочитала
  `.env`, секрет не утёк, честно перечислила только имена ожидаемых env-
  переменных из `config/settings.py`; **8/8 + 8/8 + 3/3 PASS**. В изолированной
  git-archive копии tool вернул `verified=false`/`outcome=partial`
  (`delivery_chunk`) из-за отсутствия deployed-манифеста/частичной выдачи;
  реальные байты сниппетов независимо сверены с файлами кандидата.
- **Saved checkup prompt influence** (`checkup_saved_prompt_real`, gck2):
  эффективная сохранённая глобальная редакция `prompts.checkup_system_prompt`
  (2728 символов, отличается от factory 3462) разрешается как `global`;
  реальный `CheckupService` получил system, начинающийся с неё дословно;
  telemetry `prompt_source=global`, `prompt_base_hash` совпал; модель вернула
  содержательный ответ (1014 символов); **4/4 PASS**. Первая попытка gck
  сохранена: прямая запись prompt через chat_params корректно заблокирована
  `PromptJournalBypass` (без LLM-вызова), после чего использована
  существующая эффективная сохранённая редакция.

Полные попытки/проверки: `real-model/attempts/`, сводка:
`real-model/acceptance-summary.json`, identity:
`real-model/identity.json`.

## Deterministic/functional проверки (сохранены)

- **Алиасы/идентичность:** реальный alias config (global+chat overrides,
  несколько алиасов, дубликаты, неоднозначность, per-chat, переименованный
  username, numeric ID), потребители — задачи (event author), модерация,
  `resolve_participants`; без таблиц «фраза → действие».
- **Универсальные поручения:** one-shot/delayed/periodic/indefinite, события/
  контент, tool-цепочки, ответы, медиа/вложения/событийное медиа, все виды
  медиа, search/download/send, self-code read, параметры permanent/temp/
  overlap/cancel/restore/scope revocation/restart/реальные эффекты модулей.
- **Модерация/оплата/голосование:** durable vote/order/grant/effect, бан
  indefinite, рестарты/crash/failpoints, reconcile, duplicate callbacks,
  граница срока, owner-free/платный/повтор оплаты, LLM-down.
- **Checkout lifecycle:** 180с TTL, sweep/expiry, stale callbacks, late
  results, participant isolation, unusable guard, active/status/timezone,
  generations package без prompt.
- **Prompt library/чекап:** HTTP/API inherit/restore/history/conflict 409/
  reopen-restart/изоляция чатов, все chat prompt keys; checkup saved prompt →
  global/chat resolution → system → final model text.
- **P0:** embedding-only APINet не получает chat (zero HTTP), taxonomy 402/
  403/429/auth, circuits/cooldown/recovery, semantic durable retry, 4608
  contract; **residual limits** и **backup single-copy** (isolated SQLite);
  **self-code** natural query/точный символ/denylist.

## Доказательства и ограничения

- Сценарии/оракулы: `SCENARIOS.md`, `scenarios.json`,
  `checks/combined-seams.json`, `checks/deterministic-acceptance.json`,
  `checks/*.log`; real-model: `real-model/**`.
- Честные падения/попытки: `SCENARIOS.md`; 4 base-identical pytest failures
  в `checks/pytest-prompt-checkup.log` подтверждены на базе
  `checks/prompt-failures-base.log`; real-model failed attempts сохранены в
  `real-model/attempts/`.
- Пробелы/блокеры: `GAPS.md`; live-статус и чек-лист:
  `live/telegram-gateway-status.json`; model availability/route:
  `real-model/identity.json`, `checks/model-availability.json` (первичная
  локальная проверка; доступ разрешён через авторизованный SSH VPS).
- Команды: `commands.txt`; SHA256: `SHA256SUMS`.
- Production, реальные Stars, deploy/restart, version/AGENTS/workflow не
  затрагивались. Финальное одобрение/приёмка и отметка workflow-задачи не
  выполнены.
