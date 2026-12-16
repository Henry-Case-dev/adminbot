# P0-VOTE-SELFCLOSE-OUTCOME-FIX-01 — self-close fail-closed и согласованность ошибок исполнения

Исправление поверх combined-релиза 2.58.353 (ветка `release/2.58.353-lp`,
база `5dbc7c410`, product-коммит `2da21ea8e`). Production не изменялся и не
разворачивался; версия остаётся **2.58.353**, схема — глобальный
`user_version 65` / shop schema `56`, prompt identity
`FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`.

## Первопричина production-дефекта

Факты из `evidence/p0a-live-vote-outcome-01` (production 2.58.352):

1. В 06:07:18Z `stopPoll` получил `TelegramBadRequest`, потому что опрос уже
   самозакрылся по `open_period`. Сохранённого closed-снимка не было,
   `_stop_poll` вернул `closed_source=self_closed`, `total_voter_count=None`.
2. В `_finish_finalizing` ветка `v60` при `native_total is None` и
   `now >= closes_at` безусловно выбирала
   `tally_source=durable_period_ballots` и считала durable-бюллетени, **не
   запуская native/durable reconciliation**. Поэтому известное до дедлайна
   расхождение native `15/10` против durable `12/10/1` не было обнаружено;
   после исключения ушедшей цели durable-подсчёт дал `11/10` и
   `approved=true`.
3. Опрос был создан до появления гарантии lossless durable capture (в
   durable intent нет маркера), но отсутствие native-снимка трактовалось как
   разрешение доверять durable-бюллетеням. Это нарушает контракт «никакого
   исполнения модерации без достоверного подтверждения».
4. Исполнение упало на `target:target_not_member`, но прямой путь ошибки
   цели обходил общий terminal-boundary: grant остался `active` (usage
   `vote:...:execute` уже consumed), а `_result_facts` выводил исход
   `approved` из tally даже при терминальном `state=failed`; публичный
   результат сообщал «принято / эффект ожидает исполнения», хотя действие
   уже не будет выполнено. `_pending_result` также мог потерять уже
   отправленный marker `public_result.sent` при передаче нового result.

## Исправление

### 1. Self-close / потерянные native-обновления

- При **публикации** нового опроса в неизменяемый `intent` пишется маркер
  гарантии захвата `durable_capture = "write_ahead_spool_v1"` (write-ahead
  spool + fsync + удержание polling offset до durable-записи).
- Если `stopPoll` завершился без `native_total`/`native_options` и без
  closed-снимка:
  - **до дедлайна** — durable ожидание closed-update до grace-окна, как и
    раньше; досрочный подсчёт не выполняется;
  - **в/после дедлайна** — durable-бюллетени принимаются как итог
    **только** при наличии маркера `durable_capture` (новый опрос,
    созданный под гарантией);
  - pre-marker/legacy-опрос без снимка и native-данных **не угадывается**:
    терминальный `VOTE_FAILED` с `failure_reason=incomplete_ballots`,
    `result.reason=incomplete_ballots`, `unverified_durable_tally=true`,
    без `approved`, без эффекта/бана; grant отзывается, заказ
    отменяется (бесплатный) или уходит в refund-attention, публичный
    результат сообщает о недостоверном итоге.
- После `_stop_poll` выполняется перечитывание строки: closed-update,
  сохранённый во время гонки с `stopPoll`/finalize, подхватывается и
  используется вместо потери снимка. Поздние/повторные closed-update после
  терминального состояния игнорируются; повторная финализация не создаёт
  второго эффекта/события.
- Существующая строгая fail-closed сверка при наличии native-данных
  сохранена без ослабления: positive native yes mismatch →
  `VOTE_FAILED incomplete_ballots`; exact match → обычный tally;
  legacy quorum/threshold mismatch и malformed native — fail-closed;
  spool/write-ahead/fsync/update gate/native_options не менялись.

### 2. Терминальная согласованность ошибки исполнения

- Все постоянные ошибки исполнения одобренного голосования (включая
  `target:target_not_member`, недоступную цель/права, `pin_unconfirmed`,
  `bot_cannot_restrict`, отказ/истечение grant, ошибку применения личности и
  др.) проходят через `_fail_execution`: CAS-переход `APPROVED/EXECUTING →
  FAILED`, отзыв grant, cleanup опроса, отмена/refund заказа, затем
  терминальный публичный результат. Повторный вызов при уже терминальном
  состоянии не повторяет события/возвраты/сообщения.
- `_fail_undecidable` и `_expire_proposal` также отзывают grant после
  терминального failed-перехода.
- `_result_facts` для `VOTE_FAILED` с положительным tally/подтверждением
  владельца формирует `outcome=execution_failed` («голосование прошло, но
  действие не выполнено»), а не `approved`/ожидание; для `VOTE_CANCELLED`
  — `outcome=cancelled`. Статус, факт-блок Writer и детерминированный
  fallback явно сообщают, что действие не применено и не ожидает
  исполнения; Writer получает запрет писать про ожидание исполнения.
- `_pending_result` сохраняет уже отправленный durable marker
  `public_result.sent` (message_id) даже если новый result его не содержит.
  `_announce_terminal` при наличии уже отправленного сообщения редактирует
  именно его in-place (исправляя устаревший approved/pending текст), не
  отправляя дубль; при обычном пути отправляется одно сообщение.
- Деньги/ledger не дублируются: бесплатный заказ отменяется, платный идёт
  в refund-pending/outbox (target unavailable) либо attention
  (incomplete_ballots); фактический бан/эффект не применяется.

## Проверки (`checks/`)

- `pytest-vote-suite.txt`: **347 passed** — новый файл
  `tests/test_p0_vote_selfclose_outcome_fix_01.py` (7 тестов: production-shape
  legacy self-close 12/10/1 без native-снимка бесплатный и платный; новый
  маркированный self-close; гонка closed-update во время finalize +
  игнор поздних/повторных; target_not_member consistency; in-place
  исправление ранее отправленного pending-результата; отмена с честным
  публичным результатом) + `test_p0_vote_integrity_audit_01.py`,
  `test_shop_vote_lifecycle.py`, `test_shop_vote_lifecycle_adaptive.py`,
  `test_shop_vote_result_delivery.py`, `test_p0ab_durable_moderation_recovery.py`,
  `test_vote_simulation_acceptance.py`, `test_virtual_telegram_sim_vote.py`,
  все `test_shop_vote_*.py`.
- `pytest-law13-result-intent.txt`: **89 passed, 1 failed** —
  `test_b_paid_kick_through_shop_panel` падает на устаревшем ожидаемом тексте
  панели («Предложи административное действие» вместо фактического
  «Предложи действие в отношении участника…»); `services/shop_panel.py` и
  тексты панели этим коммитом не изменялись (базовый независимый дефект,
  не связанный с голосованием). Остальные 89 тестов law13/result/intent
  прошли.
- `prompt-audit.txt`: **12 passed**; `FACTORY_SET_SHA256_12=1ade908a92cc`,
  `seal_integrity={}`.
- `compileall.txt`: exit 0; `diff-check.txt`: exit 0.
- `version-schema.txt`: `APP_VERSION 2.58.353`, `SHOP_SCHEMA_VERSION 56`,
  `user_version 65`, prompt seals без изменений.

## Границы и остаточные риски

- Production-доставка/рестарт не выполнялись; реальные Telegram-сообщения не
  отправлялись. Историческое production-голосование, заказ и сообщение
  `1284361` не изменяются (задача прямо запрещает их трогать).
- Маркер `durable_capture` появляется только у новых публикаций после
  развёртывания исправления; уже активные pre-marker голосования при
  self-close без native-снимка после дедлайна завершатся fail-closed
  `VOTE_FAILED incomplete_ballots` (refund/attention), а не будут угаданы.
- При развёртывании поверх 2.58.352 новые опросы получают обычный
  self-close-подсчёт; закрытые/терминальные строки не переоткрываются.
- Проверка UI/рендера не требовалась: публичный текст результата изменён в
  тех же серверных фактах/fallback и покрыт тестами; фактический Writer на
  production-модели в этой задаче не вызывался.
