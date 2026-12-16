# P0-MODERATION-FEASIBILITY-01 — исследование и дизайн (read-only)

**Роль:** Builder investigator (read-only). **Worktree:** `/scratch/worktrees/b09e23f3a1543f6e/P0-MODERATION-FEASIBILITY-01`, ветка `evidence/p0-moderation-feasibility-20261216`, база `5dbc7c410b1343cf5d2c8a0f85687aeb1e09c70d`, product runtime `7eecf71820609f7858388f5bc44c37f8c6405b0c` (`2.58.353`).
**Режим:** только исследование/дизайн. Продуктовый код, тесты, `AGENTS.md`, workflow, production не изменялись. Единственные изменения — файлы `evidence/p0-moderation-feasibility-20261216/`.

## Главные выводы (коротко)

1. **Модерация отсутствующего участника.** Внутренние проверки `verify_target` (`services/shop_moderation_intent.py:2838`) и `moderation_interaction._classify_indefinite/_classify_finite/classify` (`services/moderation_interaction.py:674,767,861`) отклоняют `status=left` как `target_not_member` до Telegram. По документации Bot API/TDLib и фактической семантике `banChatMember` в супергруппах пользователь может быть забанен для блокировки повторного входа, даже если он не участник (`USER_NOT_PARTICIPANT` для супергрупп не исключает бан; для остальных случаев возможен явный отказ). Поэтому минимальный корректный путь: для ban не отклонять вызов заранее по членству, сначала попытаться `ban_chat_member` (под существующей authority/journal границей), подтвердить `status=kicked/banned`; при явном отказе Telegram `USER_NOT_PARTICIPANT`/user-not-participant сохранить долговременное обязательство отложенной модерации на существующем durable-хранилище (`action_directives` + vote/order/claim/journal) без параллельного планировщика.
2. **Правомерность текущего production-решения.** По сохранённым бюллетеням (`12 За / 10 Против / 1 retracted`, 23 строки до deadline) и действующему правилу `member_at_tally_and_not_joined_after_start` при подсчёте исключён 1 не-участник (из recorded «За»): `eligible=21`, `valid=21`, `yes=11`, `no=10`. Зафиксированная политика `strictly_greater`, `quorum=0`, `single_rule=true` даёт `11 > 10` → **approved**. Нативные снимки Telegram до deadline (`14/10` в 21:23:49Z, затем `15/10` total25) показывают расхождение только по «За»: два потерянных `poll_answer` («За») коррелируют с двумя `database is locked`; нативные «Против» = 10 совпадают с durable. Недостающие голоса не создают возможного отказа; строгое большинство сохраняется и при их учёте, и при исключении. **Честные ограничения:** финальный closed-snapshot Telegram недоступен (GAP Bot API), индивидуальные идентификаторы исключённого и двух утраченных бюллетеней в evidence отсутствуют, поэтому нельзя утверждать кто именно исключён/утрачен; бюллетени не подделывать и правила задним числом не менять. Восстановление исходного обязательства правомерно и должно быть идемпотентным, с сохранением аудита `failed`/`cancelled`, без нового голосования/заказа/оплаты.
3. **Достоверность подсчёта голосов.** Текущий код смешивает нативные и локальные данные в `shop_votes.result_json`, не хранит историю промежуточных/финальных нативных снимков отдельно, не принимает открытые `poll`-обновления, а ветка self-close без `native_total` обходит reconciliation (`services/shop_vote_lifecycle.py:1245-1280,1469-1516`). Дополнительно: `ShopVoteLifecycle.record_member_join` (`:5666`) вызывает отсутствующий `ShopVoteStore.record_member_join`, нигде не подключён; `chat_join_request` не входит в `allowed_updates`/обработчики. Дизайн раздельного durable-представления нативных снимков, бюллетеней, исключений/утрат, достоверности и канонических фактов для Writer/инструментов — в `DESIGN.md` (§B).

## Файлы evidence

- [`FINDINGS.md`](FINDINGS.md) — результаты обследования (срочные пункты a–d, карта кода, дефекты, пробелы, риски/блокеры).
- [`DESIGN.md`](DESIGN.md) — минимальный конкретный план hotfix (файлы/функции/модели/handlers/allowed_updates/reuse), дизайн отложенной модерации, restoration path, активные услуги/отмена, достоверность голосов и структурированные факты.
- [`PROOF.md`](PROOF.md) — доказательство правомерности текущего решения, production-факты, план идемпотентного восстановления, честные неопределённости.
- [`MATRIX.md`](MATRIX.md) — минимальная целевая матрица тестов/симулятора по §1/§5 владельца и точечные тесты hotfix.
- `SHA256SUMS` — контрольные суммы файлов этого каталога.

## Использованные источники

- Директивы владельца: `plans/owner_inputs/2026-12-16-p0-moderation-durable-enforcement.md` (в master worktree), `plans/owner_inputs/2026-12-16-p0-production-recovery-durable-moderation.md`.
- Предыдущее evidence: `.evidence-p0a-live-vote-outcome-01/evidence/p0a-live-vote-outcome-01/{OUTCOME.md,verification-matrix.md,production-snapshot-after-deadline.json,telegram-readonly-status.json,checks/*}` (production read-only snapshot 06:18:15Z, Telegram GET 06:16:07Z).
- Production preflight: `evidence/p0a-vote-preflight-2026-12-16/{production-snapshot.md,production-snapshot.json}` (21:23:48Z).
- Код в worktree `5dbc7c410` / product `7eecf7182` (ссылки на строки — по этому base); production deployed `2.58.352` / `c943afe93` (см. `PROOF.md`).
- Установленный `aiogram 3.34.0`: `BanChatMember`/`RestrictChatMember` docstrings; официальный Bot API (`https://core.telegram.org/bots/api#banchatmember`), GramIO method reference (ошибка `USER_NOT_PARTICIPANT`: для супергрупп пользователь всё ещё может быть забанен для блокировки повторного входа).

## Ограничения

- В рабочем чате баны/тесты не выполнялись; Telegram-семантика подтверждена документацией/API-контрактом и наблюдаемым production GET `getChatMember` (`status=left`, бот — администратор с `can_restrict_members=true`). Фактический вызов ban на production — только в рамках авторизованного восстановления после hotfix.
- Production не мутировался; идентификаторы конкретного пользователя/чата используются только для диагностики и плана штатного восстановления, не для продукта/промптов/миграций.
