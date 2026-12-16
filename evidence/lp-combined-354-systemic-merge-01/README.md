# LP-COMBINED-354-SYSTEMIC-MERGE-01 — systemic moderation/membership merge

Merge of review-approved systemic branch
`fix/20261216-systemic-moderation-membership` tip
`42a35bae0c9e62e883675f2032008b59fe72ed91` (product
`a3f783bec2b82caa349a7efda86272402006ecfd`, including systemic 12+4 fixes
and `evidence/systemic-moderation-membership-20261216/REVIEW.md`) into
combined `release/2.58.354-lp`.

| | |
|---|---|
| Base / previous evidence HEAD | `7ae4f3dcea52a1f6a7975ade21719289396d436f` (product `39b94cda0` with M-01 + fc7 off-loop/rollback) |
| Systemic branch tip | `42a35bae0c9e62e883675f2032008b59fe72ed91` |
| Systemic product | `a3f783bec2b82caa349a7efda86272402006ecfd` |
| Systemic review | `evidence/systemic-moderation-membership-20261216/REVIEW.md` (APPROVED / READY_TO_SHIP for merge) |
| Merge base | `b7af15f4dfa8b43f67c1960cb0a29d1b41f72018` |
| Product candidate (merge) | **`c14067c2da9160f0bd863d94dc60af9224dfd406`** |
| Branch | `release/2.58.354-lp` |
| APP_VERSION | `2.58.354` (unchanged) |
| Schema | global `user_version` **65**, shop schema **56**, shop votes schema **55** (unchanged) |
| Prompt identity | factory `1ade908a92cc`, seal `{}`, audit pin **405/96/94/2/0** (unchanged) |
| Rollback baseline | code-only on current production **2.58.353 moderation hotfix** (product `3962dfa1b`, ref `61a764dac` on 2.58.352) after writer quiesce, additive v65 ignored by old code; no DB restore over accepted votes/orders, no vote/moderation rollback without forward-fix; 2.58.351 older history only |

## Что вошло из systemic-ветки

- Единый durable join guard `moderation_deferred` для `ban`/`mute`/
  `media_restrict`, включая уже применённые ограничения и legacy
  `moderation_indefinite`/`moderation_renewal`; отсутствие цели не отменяет
  действующее обязательство и не откатывает исходный срок.
- Разбан/размут/`media_allow` отсутствующей цели отменяют отложенную
  обязанность и не дают старому ограничению восстановиться; ручное снятие у
  присутствующего участника не воскрешается reconcile.
- Опубликование одобренного заказа не отменяется уходом цели; kick
  отсутствующей цели остаётся одноразовым, не превращается в deferred ban;
  delete/warn/reverse отсутствующей цели обрабатываются честно.
- Long-finite renewal и periodic occurrence: authority привязан к окну
  occurrence; отсутствие цели пропускает окно без потери остатка; каждый
  успешный occurrence получает guard на своё окно; legacy renewal без guard
  мигрирует guard перед завершением skipped occurrence.
- Временная потеря прав бота/недоступность Telegram в periodic/renewal —
  skipped/retryable (`retry_at`), не терминальный отказ; protected/self/
  own-bot/wrong-chat остаются честным постоянным отказом.
- Durable join evidence: `member_joined` event идёт через существующий
  write-ahead vote spool off-loop (без искусственного `limit=None`),
  переигрывается worker перед tally/finalize; возврат/вступление после
  `opens_at` исключает бюллетень по frozen policy и не смешивает оставшихся
  в чате с нативным количеством.
- Канонические факты `current_state`/`obligations_admin` показывают
  отложенное обязательство, срок/бессрочность и цель без технического
  `moderation_deferred`.
- Все combined LP/universal/shop/T01/F01/P0D+Law14/selfclose/vote fail-closed/
  memory/backup/watchdog/vision/dream/latency/checkup/sqlite, hotfix
  `3962dfa1b` (universal confirmation/deferred/join/restoration), M-01
  public-result reconciliation и fc7 off-loop/rollback сохранены.

## Конфликты и документация

См. `CONFLICTS.md`: два содержательных конфликта (`moderation_deferred.py`
signature limit/lifecycle; `shop_vote_lifecycle.py` recover_stale limit/
lifecycle) и auto-merge `shop_votes.py` (public-result tracking + member join
spool), теста/документации. `README.md` получил systemic-описание модерации;
`CHANGELOG.md` 2.58.354 дополнен systemic-пунктом; комментарий `APP_VERSION`
в `config/settings.py` дополнен systemic-сводкой при сохранении версии
`2.58.354` и rollback-базы `2.58.353 hotfix 3962dfa1b / ref 61a764dac`.

## Проверки

Подробно — `TESTS.md`, логи — `checks/`.

- systemic focused: **26 passed**; focused systemic + hotfix + P0AB: **97 passed**
  (было 94 на базе systemic до combined: +1 off-loop regression и +2 M-01
  regressions); hotfix focused: **34 passed**; M-01 regressions: **2 passed**;
  hotfix affected: **160 passed**; vote/selfclose/T01: **35 passed**.
- moderation suite: **741 passed** при 4 deselected (2 известных base-identical
  live01/live220 и 2 известных base-identical live230); raw-лог с 2
  base-identical live230 failures сохранён (`moderation-suite.txt`).
- vote suite: **340 passed**; contracts: **146 passed**; current_state:
  **33 passed**; handlers: **9 passed**.
- version/schema/factory/prompt audit: **2.58.354 / v65 / shop56 / votes55 /
  factory 1ade908a92cc / seal {} / IMPORT_OK**, prompt **12 passed** (405/96/
  94/2/0); `compileall`, `node --check web/app.js`, `git diff --check`: exit 0.
- known pre-existing UI failures `live_01::test_bot_mention...` и
  `live_220::test_real_dispatcher...` воспроизводятся как на systemic base
  `b7af15f4d` (и в evidence systemic); `live_230` pair — base-identical из
  `evidence/lp-combined-integration-01/BASE-FAILURES.md`.

## Пробелы

См. `GAPS.md`: fresh final combined visual acceptance на точном merged
candidate выполняется после этого результата; финальное ревью и deploy
отдельны; production/workflow не затрагивались; ограничения systemic (offline
exit+return без события членства для applied mute/media, intake не продаёт
forward-модерацию отсутствующему, O-01 вне scope) сохранены.
