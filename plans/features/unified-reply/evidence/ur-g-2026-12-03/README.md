# UR-G acceptance trace — 2026-12-03

- **Кандидат (код/тесты):** `bfea4f164` — production 2.58.291 (ветка `release/2.58.291`).
- **Ветка работы:** `feat/ur-g-acceptance-trace-2026-12-03` (worktree `…/unified-reply-41500c30aca7-922cc0a0`).
- **Карта:** `plans/features/unified-reply/requirements-map.json`. Состояние карты импортировано из master `2993eb5b2` (там уже VERIFIED строки UR-17/17.3/17.5/17.6, UR-ACC-E5/E6, UR-28.4); код и тесты — на production-базе `bfea4f164`. Причина: master — docs/planning-линия, `release/2.58.291` — кодовая линия; иначе trace откатил бы уже закрытые строки.
- **Область:** только evidence/map. Product code, prompts, settings, DDL, UI не изменялись.

## Команды и фактические результаты

| Команда (cwd = worktree) | Результат |
|---|---|
| `python -m pytest tests/test_ur_acceptance_trace.py -q` | **7 passed** (26.74 s) |
| `python -m pytest tests/test_ur_g_acceptance.py tests/test_ur_c_sched.py tests/test_ur_c_clock.py tests/test_ur_17_historical_dialog.py tests/test_ur_bot_output_history.py tests/test_ur_d_writer.py -q` | **101 passed** (18.91 s) |
| `python -m pytest tests/test_ur_c_sched.py tests/test_ur_per_chat_schedule.py tests/test_ur_c_clock.py tests/test_ur_f_inspector_step2.py -q` | **81 passed** (19.94 s) |
| `python -m pytest tests/test_104_backend_additions.py::test_b12_alias_resolver_override_then_global tests/test_direct_chat.py::TestCfg01DirectChatLimits::test_per_chat_override_isolated_and_inherit_restored tests/test_direct_chat_prompts.py::TestChatSystemPromptCanon::test_w1_role_block_is_owner_text_byte_exact tests/test_ur_context_selection.py::TestReplyBranchAndSelfOutput::test_old_episode_reachable_with_real_messages tests/test_ur_context_selection.py::TestMemoryQuery::test_identity_prior_carries_real_uids tests/test_rlr_admin_manifest.py::test_catalog_rows_exist_readable_and_carry_classification -q` | **6 passed** (5.00 s) |
| `python -m pytest <45 файлов> -q --timeout=90 --timeout-method=thread`, где список собран из `tests/test_ur_*.py` + `tests/test_unified_reply_ur_b_*.py` + `tests/test_rlr_*.py` (PowerShell `Get-ChildItem`, т.к. pytest не раскрывает glob) | **793 passed, 9 failed, 1 warning** (151.46 s); 9 падений — вне UR-G (см. «Честные ограничения») |

## Вердикты по строкам UR-G

### Переведены в VERIFIED (доказано тестами/статикой на этой базе)

| req_id | Доказательство | Что именно доказано |
|---|---|---|
| **UR-30.2** | `tests/test_ur_acceptance_trace.py::TestUr302SelfOutputChain::test_chain_writes_one_ledger_and_payload_sees_own_words` (7 passed) + `tests/test_ur_bot_output_history.py` + `tests/test_ur_d_writer.py::TestDeliveryBoundary` | Композитный прогон на frozen UTC: Direct → Initiative → Factcheck (длинный вердикт чанками → одна ledger-строка с полным текстом) → Summary; правка = новая ревизия; failed send не попадает в историю доставленного; истёкший TTL `bot_replies` восстанавливает дату/родителя из `mca_bot_outputs`; слова бота только в своём чате; реальный payload L2 видит свои слова с фактической датой и без style-якорей. Мульти-участниковая адресация — `TestDeliveryBoundary` + UR-17.3. |
| **UR-30.5** | `tests/test_ur_c_sched.py` (TestPerChatTimezones, TestDstBerlinSpring, TestSameDateDedup, TestGoodmorningPerChat) + `tests/test_ur_c_clock.py::TestUrRes08Matrix` + `tests/test_ur_per_chat_schedule.py::TestNextDue`/`test_manual_summary_prompt_uses_chat_zone_not_global` | Один пояс чата доходит до Direct L1/L2, инициативы, фактчека и Summary L1; два чата в разных зонах стреляют в свои локальные слоты в одном свипе; следующий слот Summary/Goodmorning считается в поясе чата; DST spring/fall, повторный тик, рестарт, атомарный claim двух workers и смена зоны не дают повторной публикации. |
| **UR-ACC-TRACE** | `tests/test_ur_acceptance_trace.py` + `tests/test_ur_f_inspector_step2.py` + `tests/test_ur_ui_effective_config.py::TestTurnDiagnostics` | Machine trace хода: L1 plan → tools → coverage/evidence → L2 completion/finish_reason → style → delivery с `tg_message_ids`; Inspector-проекция join по `chat_id+trace_id`, честные `None` для отсутствующих стадий, только коды/digest; `include_text=1` отдаёт текст лишь при праве на тот же чат (иначе 403), текст другого чата не утекает. |
| **UR-SAVETY** | `tests/test_direct_chat_prompts.py` (byte-exact owner prompt), `tests/test_direct_chat.py::test_per_chat_override_isolated_and_inherit_restored`, `tests/test_104_backend_additions.py::test_b12_alias_resolver_override_then_global`, `tests/test_ur_context_selection.py::test_identity_prior_carries_real_uids`/`test_old_episode_reachable_with_real_messages`, `tests/test_rlr_admin_manifest.py::test_catalog_rows_exist_readable_and_carry_classification`; сохранность эмбеддингов/памяти — UR-ACC-C8 (VERIFIED) | Owner prompt/версии byte-exact; chat overrides изолированы и восстанавливают наследование; alias priority per-chat → global; GUID/UID участника и старый эпизод доступны; каталог/фабричные назначения читаемы; UR-волна не пересоздаёт embeddings (C8). |
| **UR-BAN-10** | Статический скан `plans/features/unified-reply/**` (только текст самого запрета в карте/контракте; введённых «+30% интеллекта»/IQ-метрик нет) + критерий результата: `tests/test_ur_acceptance_trace.py` (реальный tool call/доставка), `tests/test_ur_d_writer.py::TestDeliveryBoundary` (адресация), `tests/test_ur_17_historical_dialog.py` (хронологическая переписка) | Ложные показатели не вводятся; проверяемый критерий — конкретная переписка, факты/адресация, отсутствие механических потерь, реальный web tool call и названные исключения. |
| **UR-EXEC-WORKFLOW** | Статика: `.github/` отсутствует; `openspec/` и `.openspec/` отсутствуют; работа в `plans/features/unified-reply/{requirements-map.json,slice-graph.json,evidence}`; `git log --all -- .opencode` не содержит unified-reply-агентов (только telegram-e2e) | Эпик шёл в существующем plans/-workflow, без GitHub Issues как канала поручений и без новых agent-определений для UR. |
| **UR-EXEC-RULE** | `git log`/merge_state: реальные implementation-коммиты и merge всех срезов (UR-A 4cc99286→dc296207, UR-B da6299e9, UR-C 9ac64a61, UR-D 6374eedc→9a996c79, UR-C-CLOCK 7632fdb6→aad47f23, UR-C-SCHED c451e0f93/46ed79a10, UR-E 24d7c2439); архитектурные развилки — `evidence/ur-c-clock/arch-2026-11-25.md`, `evidence/ur-c-3/arch-ur-11-2026-11-24.md`, `evidence/ur-c-final-c/arch-ur-a-dependency-2026-11-24.md` | Исполнители сдавали код (не исследование вместо кода); развилки закрыты Architect-документами; human gate не подменял утверждённые требования. |

### Оставлены PENDING (нужен live/preprod/postdeploy либо это closure-уровень)

| req_id | Фактическая причина |
|---|---|
| **UR-30.7** | `live_required=postdeploy`. Приёмка DONE UR-23..30 требует реальных runtime-путей с захваченным model payload и пройденными E2E на рабочем развёртывании; статический/тестовый прогон этого не заменяет. |
| **UR-ACC-B2** | Метрика «≥95% размеченных случаев» — preprod-прогон размеченного набора с реальным поиском (трасса `search_called/search_status/source_count`). Структурные прокси (`tests/test_ur_b_live_wiring.py`) доказаны, сама метрика — нет. |
| **UR-ACC-D6** | Fixture `tests/fixtures/unified_reply/historical_dialog_2026_11_04.json` теперь в репозитории; детерминированная часть (серия целиком, reply-edges, участники) доказана `tests/test_ur_17_historical_dialog.py` (8 passed). Отсутствие рефрена «4 утра/диагноз» и проверка фактов — поведение модели на preprod/live, отдельной пробой не покрыто. |
| **UR-ACC-E9** | `live_required=postdeploy`: реальные E2E + независимый негативный Reviewer + проверка на рабочем развёртывании. E2E-часть (793 passed) есть; postdeploy-наблюдение — нет. |
| **UR-DONE-CRITERION** | Closure-критерий эпика: применяется в момент DONE (не закрываться документом/скриншотом/числом тестов; owner-зависимые проверки не блокируют инженерно завершённые задачи). Сам эпик ещё не DONE; половина «owner не QA» уже зафиксирована правилами проекта, но это не доказательство завершения. |

`UR-30.1` (slice UR-A) в этот trace не входит и не менялся.

## Честные ограничения

1. **9 падений вне UR-G.** В полном UR/RLR-прогоне падают `tests/test_ur_12_summary_watermark.py` (2), `tests/test_ur_f_inspector_step1.py` (6) и `tests/test_rlr_acceptance_rows.py::test_r0815…` (сетевой `ConnectTimeout`). Восемь падений детерминированно воспроизводятся поодиночке на неизменённой production-базе; код/настройки этим trace не менялись. Это существующие дефекты/долг соседних срезов, не блокеры UR-G.
2. **Разделение линий.** Карта импортирована из master `2993eb5b2`; файлы `evidence/ur-e-2026-12-02/*` существуют только на master и в этой ветке не перепроверялись. Их строки уже были VERIFIED до этой задачи и сохранены как есть.
3. **Imported map formatting.** Файл карты после правки структурно пересобран (`json.dumps(indent=2)`), побайтовый round-trip без изменений подтверждён; diff содержит только правки строк.
4. **Live UI/prod.** Реальный production/mini-app не трогался; UI-строки (UR-ACC-*) в этом trace не переоценивались.

## Валидация карты

- JSON разобран без ошибок; 261 `req_id` суммарно в `items` + `additional_requirements`; дубликатов нет.
- Изменены только перечисленные выше UR-G строки; остальные статусы сохранены.
