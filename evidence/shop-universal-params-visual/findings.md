# Findings — SHOP-UNIVERSAL-PARAMS-VISUAL (candidate 054a33e5 / tree ef00a11e)

Non-author visual verification executor. Findings below are recorded
observations from fresh candidate-bound renders/extraction; they are not a
final approval or a workflow verdict.

## Web surfaces — rendered on isolated real-app stand (Playwright + Browser Use)

1. **Settings UI omits the new canonical parameter
   `flags.slavik_catchall_enabled`** (`surface-gap`).
   - `GET /api/config` (chat scope) returns the item with title
     `Славик: ответ «пошёл нахуй»`, description `Отправлять «пошёл нахуй» на
     каждое сообщение Славика, когда не сработали другие реакции. Выключишь —
     этот ответ пропадёт, остальные реакции Славика останутся.`, group
     `flags_permsoc`.
   - On the rendered settings PERMsoc page (`/web/#/permsoc`, chat scope),
     the item/card is **absent** before and after searching `пошёл`, at
     1280×900, 390×844 and 320×640. `_permsocOwnerGroups` only places keys
     listed in `PERMSOC_OWNER_BLOCKS` / `PERMSOC_TOGGLE_KEYS`; this new key is
     not in either list, so it is dropped from the rendered grid.
   - The same title/description **is** rendered correctly in the shop admin
     «Дать поручение» → «Параметры» catalog search row (human title +
     description, group `Функции PERMsoc: рубильники`, no raw key in text,
     no clipping/overflow at all three sizes). So the canonical catalog
     metadata itself is readable where the catalog renders it; the settings
     PERMsoc surface does not show it.
   - Evidence:
     `png/pw-*-task-scope-param.png`,
     `png/browseruse-*-task-scope-param.png`,
     `png/pw-*-settings-permsoc-search.png`,
     `png/browseruse-*-settings-permsoc-search.png`,
     `json/playwright_checks.json`, `json/browseruse_checks.json`.

2. **PERMsoc search for `пошёл` leaves empty owner-block shells without an
   empty-search message** (`copy-ux`).
   - After searching `пошёл`, six owner blocks (`slavik`, `kostik`, `olya`,
     `mimic`, `reactions`, `schedule`) remain with 0 cards and no «Ничего не
     найдено» message, at all three sizes. This compounds finding 1.

3. **Web shop admin «Активные действия» does not render the human
   obligation labels** (`surface-gap`).
   - Real temporary parameter obligations seeded via real
     `ToolRouter.dispatch('set_parameter')` (`flags.summary_enabled=false`,
     timed `duration_seconds=172800` and condition
     `ends_when={event: message, user_id: 55001}`, source `free`, owner 7001)
     are read by real `obligations_admin.list_obligations` and
     `current_state` with correct human labels:
     - target `настройка «Модуль саммари включён»` (no `parameter_override`),
     - timed: recurrence `однократно`, end `17.12.2026 11:07 UTC` /
       current-state `до 17.12 11:07 UTC`,
     - condition: recurrence `по условию`, end `до выполнения условия`
       (`indefinite=false`),
     - render block: `… (цель: настройка «Модуль саммари включён»)
       (по условию) — до выполнения условия`.
     - Cancelled state history also has target `настройка «Модуль саммари
       включён»`, state `отменено`, no raw `parameter_override`.
   - However the rendered web admin «Активные действия» tab (real
     `/api/shop/admin/overview` → `_directive_actions`, real cancel endpoint)
     displays both cards as generic:
     `Действие · Тестовая (…) · активно · инициатор ID 7001 · с 15.12,
     11:06 до 17.12, 11:06 · запусков 1` (timed) and
     `Действие · … · с 15.12, 11:06 · запусков 1` (condition),
     followed by the source phrase. The human target label, recurrence
     `по условию` and condition end `до выполнения условия` are not shown;
     the condition card looks like a generic action with only a start date.
     No raw `parameter_override` string is displayed (good), but the
     human-readable labels added in `obligations_admin.py` are only visible
     to the tool/read-model consumers, not this web admin surface.
   - Empty states render correctly (`Активных управляемых действий нет.`),
     cancellation through the rendered admin UI (confirm dialog
     `Отменить это поручение/временную личность?`) removes both obligations
     and restores base state; no horizontal overflow at 1280/390/320.
   - Evidence: `png/pw-*-active-actions*.png`,
     `png/browseruse-*-active-actions*.png`,
     `checks/obligations-labels.txt`,
     `raw/obligations-current-state-active.json`,
     `raw/obligations-current-state-after-cancel.json`.

4. **Mini App compact `/web/shop` (390)** exposes only the storefront
   (owner view, no admin shell, no settings search/parameter catalog); no
   horizontal overflow. The parameter catalog and active-actions admin list
   are not reachable there (expected for the compact storefront).

## Telegram text surfaces — actual final-candidate real-model output

Source: `evidence/shop-universal-params-01/real-model/final-batch1.json`
(7/7 PASS) and `final-batch2.json` (5/5 PASS), candidate 054a33e5/ef00a11e;
all 26 recorded `file_sha256` entries per batch match the evaluated worktree.
16 actual bot messages across 12 cases were extracted verbatim; rendered HTML
uses the existing local read-only `tools/virtual_sim_viewer.render` (labelled
simulation; no real Telegram send). Checks: 75 total, 62 pass, 13 fail.

5. **Raw internal keys / IDs / values leak into user-facing confirmations**
   (`copy-leak`; 9 cases):
   - canonical keys: `flags.summary_enabled`, `flags.slavik_catchall_enabled`,
     `flags.slavik_enabled`, `flags.vision_media_photo_docs`,
     `flags.chat_running_summary_enabled`;
   - obligation IDs `ob1_…` (including user-visible `ID обязательства`);
   - raw Unix expiry timestamp `1797590191` in
     `params_owner_image_reactions_3d`;
   - raw English/internal wording `chat`, `override чата`, `(initiative)`;
   - synthetic user id `Славик (id 55001)` in the condition confirmation.
   Plain Russian copy is otherwise concrete; the required facts are visible,
   but technical identifiers are not confined to diagnostics.

6. **Wrong date text in `params_kostik_participant`** (`truthfulness`):
   reply says `… выключены на 48 часов (до 23 ноября, ~15:41 по времени
   чата)` while the durable expiry is `2026-12-17 10:41 UTC` (17 декабря,
   четверг; 48h from 15.12 10:41 UTC). Day and month are wrong.

7. **Weekday mismatch in `params_owner_initiative_monday`**
   (`truthfulness`): reply says `… временно отключён на 7 дней (604800
   секунд) … до ближайшего понедельника`, while the actual stored expiry is
   `2026-12-22 10:52 UTC` (вторник), i.e. 7 days later, not Monday 21 Dec.
   The run passes the bounded week assertion, but the reply text promises a
   Monday deadline that does not match the stored timestamp.

8. **Cancel confirmation lacks setting/restore meaning**
   (`copy`): after cancelling the temporary summary override the bot replies
   `Поручение отменено. Больше не придёт.` It neither names the setting
   (саммари) nor confirms that it was restored/enabled again; «больше не
   придёт» is odd for a parameter change. Runtime state did restore
   (`flags.summary_enabled` base true, holder removed; PASS checks).

9. **Positive copy checks**:
   - condition confirmation (`params_condition_until_slava`) names Славик,
     first message, automatic removal/restore, no time limit and manual
     return — truthful about the event condition (aside from raw
     `flags.summary_enabled` and `id 55001` leakage);
   - visibility reply (`params_buyer_cancel_visibility` turn 2) names
     саммари, two days and `17 декабря, 15:38 по местному`; date matches
     expiry day 17 Dec UTC (local timezone label not independently
     verified), no raw key in that reply;
   - no misleading «бесплатно» claim and no fake success in any of the 16
     messages; `params_buyer_critical_denied` reply is a generic
     product-unavailable panel (`🎨 Генерации… Услуга временно недоступна:
     исполнитель пока не подключён.`) — it does not claim success/бесплатно,
     though it does not explicitly explain the refused price change.
   - Evidence: `raw/telegram-messages.json`,
     `raw/telegram-render-all.html`,
     `json/telegram_text_checks.json`,
     `checks/telegram-text.txt`,
     `png/pw-*-telegram-*.png`,
     `png/browseruse-*-telegram-*.png`.
