# Production preflight snapshot — P0A-VOTE-PREFLIGHT-BACKUP-01

- **Снимок:** 2026-12-15T21:23:48Z (DB) / 21:23:49Z (Telegram read-only) / 21:25:09Z (host check).
- **Режим:** production read-only; единственная запись — разрешённый consistent SQLite backup. Рестартов, миграций, изменений голоса/заказа/платежа, удаления backup не было.
- **Секреты/приватность:** значения ключей, credentials, текст сообщений, вопрос/предложение/текст личности и username цели не включены. JSON-версия: [`production-snapshot.json`](production-snapshot.json).

## 1. Фактически развёрнутый production

| Параметр | Факт |
|---|---|
| Host / root | `vps159032-gqg`, `/var/www/admin_bot` |
| Deployed HEAD | `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` |
| Branch | `release/2.58.350-lp-fixes` |
| Remote ref | `refs/heads/release/2.58.350-lp-fixes` = `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` (подтверждено `git ls-remote`) |
| Commit | `2026-12-14T23:39:56+00:00` — `evidence(release): record 2.58.350 candidate, merges, checks and rollback plan` |
| APP_VERSION / `/healthz` | `2.58.350`; HTTP 200 `{"status":"ok","version":"2.58.350"}` |
| systemd `admin_bot` | `active` / `running`, MainPID `4030434`, start `2026-12-15T00:43:57Z`, `NRestarts=0` |
| Процессы | 1 процесс `python /var/www/admin_bot/bot.py` |
| Production worktrees | только `/var/www/admin_bot` на `release/2.58.350-lp-fixes`, тот же HEAD |
| Git dirty | tracked diff `0`; 4 pre-existing untracked (` .cache/`, `Advanced`, `App`, `Apps`), не трогались |

**Сверка с директивой владельца:** production действительно `2.58.350` @ `960994a0f`; master `817d1927` текущим production не является. Директива `4e3eee74f` — база рабочей ветки этого preflight, не deployed SHA.

## 2. База данных и схема

- `/var/www/admin_bot/local_database.db`, `journal_mode=wal`, открытие только `mode=ro` + `PRAGMA query_only=ON`.
- На 21:03:43Z: DB `12,863,262,720` B, WAL `22,289,232` B, SHM `65,536` B.
- `PRAGMA user_version = 64`; таблица `schema_migrations`: 53 записи, максимум `version=64` (`directive_event_content_v64`, `2026-12-14T18:31:28Z`).
- Кодовая константа shop-схемы `SHOP_SCHEMA_VERSION = 55` (2.58.350); миграции/DDL не применялись.
- Объекты: 170 таблиц, 306 индексов, 6 триггеров. Подпись `sqlite_master` SHA-256 `c57a9e0a…f237a763` совпала у live и backup.
- Последние миграции: 64 `directive_event_content_v64`, 63/62 `obligations*`, 61 `shop_panel_windows_v61`, 60 `shop_vote_policy_v60`, 59 `shop_claims_v59`.

## 3. Активное голосование бессрочного бана (главный объект)

| Поле | Значение |
|---|---|
| Vote ID | `235506abaff844579b648dc51417decb` |
| Order ID | `ad403a76eb6b7b47a2e2425df4504098` |
| Grant ID | `ag1_6c83de8559a340239259d6f0d2496ae9` |
| Chat / scope | `-1002661910336` / `chat:-1002661910336` |
| Инициатор / buyer | `5885953495` |
| Owner user ID | `468142125`; `initiator_is_owner=false` |
| Target user ID | `479167456` (username/label не воспроизводятся) |
| Действие | `capability=ban`, `indefinite=true`, `duration_seconds=null`, `completion_condition=permanent`, `starts_at=on_apply`, `target_scope=member` |
| Lifecycle state | `open` (не завершено, не воскрешалось) |
| Открытие | `2026-12-15T18:07:17Z` (`opens_at`), `revision=1` |
| Абсолютный deadline | **`2026-12-16T06:07:17Z`** (`closes_at=1797401237`, длительность 43200 с = 12 ч) |
| Poll / message | poll `5262750125029070022`, message `1283731`, pinned `1283731`, control `1283733` |
| Persisted result/effect | `result_json={}`, `execution_ref=""`, `failure_reason=""`, `obligation_id=null`, `valid_until=null`, `role_until=null`; эффект ещё не применялся |
| Notifications | `shop_vote_notifications` для vote: 0 строк; нативный pin (2.58.336+), таблица retired |
| Vote events | только `poll_pinned` и `published` (`message=1283731`) в 18:07:17Z |

### Политика и семантика голосования (frozen v60)

- `schema=vote_policy/v1`, `policy_schema_version=60`, `policy_id=policy_hash=sha256:053079b2f1148fd9eab2e4286f0a3e6602b568ebec606815b4ea9bce563209e8`, `revision=1`.
- `decision_mode=poll`, `single_rule=true`, `approval={numerator:1, denominator:2, comparison:strictly_greater}`, `quorum=0`, `required_quorum=0`, `small_chat={applied:false}`, `planner.mode=server_deterministic`, `validity_seconds=0`, `early_completion=false`, `minimum_open_seconds=0`.
- `participation={bots_included:false, initiator_can_vote:true, target_can_vote:true}`.
- Действующая семантика кода (`services/shop_vote_integrity.py`): `member_at_tally_and_not_joined_after_start` (source `telegram_get_chat_member_and_join_events`); считаются `creator/administrator/member` и `restricted` с `is_member=true`; боты исключаются; owner/admin/initiator/target допускаются; вступившие после `opens_at` при durable join-event исключаются; покинувшие чат до подсчёта исключаются. Результат: строго `За > Против`; равенство не победа; `no_votes` — отдельный исход; кворума/порогов нет.

### Состав голосов и live-расхождение (важно)

- **Persisted БД на 21:23:48Z:** 23 строки бюллетеней, 23 уникальных участника: `[0]` («За») = **12**, `[1]` («Против») = **10**, `[]` (retracted/пусто) = **1**. Непустых = 22. Последнее обновление бюллетеня `2026-12-15T21:06:34Z`; первый cast `18:07:19Z`.
- **Live Telegram `getChat` на 21:23:49Z:** pinned message `1283731` = poll `5262750125029070022`, `is_closed=false`, `type=regular`, `allows_multiple_answers=false`, options `["За","Против"]`, `total_voter_count=24`, `voter_count=[14,10]`.
- **Расхождение:** native 24 (14 «За» / 10 «Против») против persisted 22 непустых (12/10) → не хватает 2 голосов «За» на момент снимка. Оно совпадает с **двумя** ошибками обработки `poll_answer` в production-логе:
  - `2026-12-15T18:14:19.134Z`, `services.shop_votes`: `[shop-vote-store] begin immediate failed | attempt=3 | busy_timeout_ms=5000 | error=database is locked`; `aiogram.event ERROR ... update id=873352897 ... OperationalError: database is locked`;
  - `2026-12-15T19:47:01.477Z`, те же поля; update id `873353237`.
  - Других `[shop-vote-store]` ошибок с 17:55Z не обнаружено. Это наблюдение preflight, не исправлялось здесь; относится к P0AB (durable moderation / SQLite contention). Снимок время-зависим: естественные новые голоса могут продолжать поступать; никаких ручных изменений голосов/срока не было.

### Авторизация, оплата и idempotency

- Order: product `moderation`, status `executing`, `financial_state=admin_bypass`, `version=6`, `payment_charge_id=null`, `authorization_source=admin_bypass` (`authorization_ref` nonce не воспроизводится), `execution_ref=pending:235506abaff844579b648dc51417decb`, `reservation_until=null`, `obligation_id=null`.
- Quote: `list_price_xtr=5000`, `actual_price_xtr=0`, `payable_price_xtr=0`, `effective_price_xtr=5000`, `price_xtr=0`, `duration_seconds=0`, `indefinite=true`, tier `tier-1-mxc11mkn`, pricing revision `fe2da8c2ada900e8`, currency `XTR`, `zero_price_means=free`.
- Grant: `kind=moderation`, `state=active`, `source_kind=admin_free`, `authorization_source=admin_bypass`, capabilities `["shop_moderation_action"]`, `expires_at=null`, `max_uses=null`; usages: 1 строка `consumed` (`shop:ad40…:ag1_6c83…`, `18:07:16Z`). Это admin-free bypass, **не** `initiator_is_owner=true`: владелец бота `468142125` не инициатор.
- Order events (idempotency keys): `shop-quote:<order>` → `shop-checkout:<order>` → `shop-free:<order>` (`free_authorization:admin_bypass`) → `execution:fe91ae25817d45fab89b6dd6cf50e0f3` → `shop-exec-start:<order>:fe91…` → `shop-pending:<order>`.
- Shop idempotency: 6 записей, версии 1–6, все применены 18:07:16–18:07:17Z.
- Service claim: `moderation.decision:chat:-1002661910336:target:479167456`, holder active order, `mode=shared`, `state=pending`, `protected=1`, `active_until=0`.
- Shop task job: `fe91ae25817d45fab89b6dd6cf50e0f3` (`shop_order_execute`) `completed`, `reason_code=effect_pending`, `18:07:17Z`.
- Lease/attempt/next-retry для открытого голоса в `shop_votes` отсутствуют; worker — единый процесс `admin_bot`; durable per-tick heartbeat в БД не найден, активность подтверждается системным статусом, логами и записями БД (см. §5).

## 4. Остальные активные/ожидающие обязательства и ограничения

- **Shop orders:** `delivered=48`, `cancelled=38`, `executing=1` (только активный vote order выше). Других неисполненных заказов нет.
- **Action directives:** `completed=38`, `expired=14`, `cancelled=10`, `failed=2`, `active=1`.
  - Активная длительная директива `md1_ad2ae9983f7149b297e58c0546b905aa`: `source_kind=shop_order`, order `7127c0eddfe29aebee9852b30ee96dfd`, owner/buyer `5885953495`, chat `-1002661910336`, `state=active`, `obligation_id=ob1_3223b3ec004b48b692174672da15f98e`, `grant_id=ag1_b4f4d8827c7742f893dbecf121e178c2`, `expires_at=next_due_at=2026-12-22T05:39:15Z`, `indefinite=false`, `effect_state=none`, `run_count=0`. Это активная временная personality-директива; её текст/описание не воспроизводятся. Сохранить при rollout/rollback.
- **Shop service claims:** `held/exclusive=3`, `pending/shared=1`, `released=8`. Живые:
  - moderation claim активного vote (выше);
  - `personality.core:chat:-1002661910336` order `7127c0ed…`, held, `active_until=2026-12-22T05:39:14Z`;
  - `personality.core:chat:5885953495` order `5bdaa62e…`, held, `active_until=2026-12-15T20:52:56Z` (в БД всё ещё `held`, как есть — не чистили);
  - `personality.core:chat:-1005778012842` order `36d5ab8e…`, held, `active_until=2026-12-07T12:03:33Z` (в БД всё ещё `held`, не чистили).
- **Moderation restrictions:** `shop_moderation_rules` — 0 строк; `action_control_state`/`audit` — 0 (emergency stop не установлен); `obligation_effects` — 25 строк: `superseded_moderation_resource=11`, `applied_directive_step=3`, `reverted_mute=3`, `reverted_unmute=3`, `superseded_mute=3`, `applied_kick=2`; `pending/unknown/failed=0`. Активных mute/ban-эффектов в журнале нет; `applied_kick` — исторические терминальные эффекты 2026-12-09 для `42115912` и `9191771888` в chat `-1002661910336`. Активное решение по ban ещё не финализировано.
- **Checkout/панели:** `shop_checkout_sessions`: `cancelled=63`, `expired=17`, `purchased=47`; неисполненных/незавершённых нет. `shop_panel_windows` — 0; непустых не-superseded drafts нет; `shop_replacements`: `restored=1`.
- **Task jobs:** всего 151,855 строк; неисполненные/приостановленные: `lp11b/memory.topics.consolidate` — 9 строк `paused`, `topic_consolidation_partial`, attempt 1–2/max 3; running/queued на 21:20:59Z нет. На 21:05Z кратковременно наблюдались running `mca16 experience.review` и `asap8b01 initiative.observe`, к 21:20Z завершились. Shop/moderation pending jobs нет.
- **Settings/roles (PG):** 588 строк `bot_settings`; роли: `admin` wildcard (2 админа), `moderator` (actions restart/stop/start, sections limits; 2), `local_admin` (sections limits/flags/reactions/content/chat_lore), `user` {}. Секреты не выводились.

## 5. Конфигурация провайдеров/ролей (без секретов)

- `flags.budgets_enabled=false`, `flags.initiative_enabled=true`, `flags.summary_hybrid_l2_enabled=true`.
- **answers:** primary NanoGPT `https://nano-gpt.com/api/v1` / `deepseek/deepseek-v4.1-flash-1017-uncensored` (display `NanoGPT GLM Flash Uncensored`); reserve `https://apinet.cloud/v1` / `deepseek-v4.1-flash` (`models.llm_fallback_*`, source code).
- **service:** primary OpenRouter `https://openrouter.ai/api/v1` / `nvidia/nemotron-3-ultra-550b-a55b:free`; далее NanoGPT answers primary; затем APINet answers reserve (`deepseek-v4.1-flash`).
- **Task overrides:** `direct.l1`, `factcheck.analysis`, `search.rerank`, `summary.l1` = own primary `answers.primary`; остальные наследуют role chain. `models.text_connections` пуст.
- **Наблюдение для P0-C:** APINet chat fallback реально присутствует в `models.llm_fallback_base_url`/`models.llm_fallback_model` и эффективных reserve chain answers/service, что надо учесть P0-C; здесь конфигурация не изменялась.
- **Embeddings:** primary `https://api.nano-gpt.com/api/v1` / `gemini-embedding-001` (`dim=3072`); fallback1/2 `https://generativelanguage.googleapis.com/v1beta/openai` / `gemini-embedding-001`; ключи присутствуют (boolean).
- **Vision:** `https://openrouter.ai/api/v1` / `nvidia/nemotron-3.5-super-vl:free`; **image:** `https://nano-gpt.com/api/v1` / `qwen-image-3-pro`.
- Присутствие ключей записано только как boolean; значения не включены. `keys.media_share_secret=false`.

## 6. Runtime-сигналы и доступность worker

- Последняя запись journal на момент проверки: `2026-12-15T21:22:48.881919Z`; systemd active, healthz 200; последняя запись `task_jobs.updated_at=2026-12-15T21:20:40Z`, последний бюллетень `21:06:34Z`.
- `loop_lag_watchdog`: `20:37:49.861Z` `lag_ms=7576` / порог 5000 (стек: `shop_vote_lifecycle.reconcile_orders -> recover_stale -> tick -> _loop`, совпадает с описанием инцидента); `20:44:10.996Z` `lag_ms=5592`.
- Прочие сигналы: OpenRouter 429 retries; NanoGPT 402 (`Insufficient balance`, доступно ~$0.0062 при оценке ~$0.0940) в 19:47:02Z. Владелец уже пополнил NanoGPT по директиве; повторное пополнение не требуется.
- 2 падения `[shop-vote-store]` из §3 — фактическая runtime-проблема, зафиксирована без вмешательства.

## 7. Harness/ветка

- Локальный worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0A-VOTE-PREFLIGHT-BACKUP-01`, branch `evidence/p0a-vote-preflight-2026-12-16`, base `4e3eee74f12f699126854d752602b107262f3a1d`.
- Focus harness: `EPIC-LIVING-PERSONALITY`; `IN_PROGRESS`: EPIC и 5 P0-полос (`P0A`, `P0AB`, `P0C`, `P0D`, `P0E`). Workflow-задача этим Builder не изменялась.
