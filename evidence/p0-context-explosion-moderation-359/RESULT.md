# P0 — переполнение контекста, блокировка SQLite и естественный вход модерации (2.58.359)

Кандидат: `fix/2.58.359-context-overflow-moderation` (база `fba06461e`, 2.58.358).
Код-коммит исправления после ревью: `580729cb1` (явное разрешение
registry-only медиа вне окна); финальный evidence-коммит отличается только
evidence-файлами.
Изменённые продуктовые файлы: `services/media_references.py`, `services/direct_chat_service.py`,
`services/database.py`, `services/shop_moderation_intake.py`, `config/settings.py`.

## Подтверждённые причины и исправление

1. **~2.9M символов контекста.** `_db_media_candidates_async` выбирал ВСЕ строки
   `mca_media_assets` чата (в production 21 708) и `render_media_references_block`
   добавлял их в секцию `[МЕДИА]` L1/L2. Секция была preallocated/protected и
   обходила аллокатор/бюджет. Теперь кандидаты медиа ограничены реальным окном
   переписки (`get_smart_window` / переданные Direct ids окна + текущее/reply
   сообщение); старые явные ссылки по asset_id разрешаются прежним хранилищем.
   Production-sized прогон: полный реестр 21 708 кандидатов = 3 430 130 символов
   старого блока; окно 500 сообщений / 203 медиа = 32 340 символов нового блока,
   L1 user content 65 668 символов (system+L1 total 101 618), без переполнения.
   Явный/tool resolver (ensure_artifact_for_reference, resolve_deliver_media,
   hydrate_candidate) ищет registry-only ассет по chat_id + asset_id / message_id
   независимо от окна; регрессия подтверждает гидрирование старого ассета без
   sidecar и его отсутствие в обычном prompt-сборе.
2. **Адаптивное восстановление при context_length_exceeded.** L1 при ошибке
   переполнения один раз пересобирает тот же контекст под доказанным лимитом
   `model_capacity` (бюджет минус system prompt), при необходимости укладывая
   секцию медиа в этот бюджет без выдуманного глобального лимита. L2 при
   отсутствии раскрытого числового лимита у провайдера использует разрешённый
   бюджет стадии (`primary_budget_tokens`/`fallback_budget_tokens`) для одного
   перепака через существующий fallback adapter.
3. **SQLite write-lock leak.** `write_transaction(commit_if=...)` при `False`
   возвращался без commit/rollback; `UPDATE` с 0 строк оставлял неявную
   транзакцию на общем соединении (инцидент: `touch_graph_facts` skipped=2 →
   `shop_votes BEGIN IMMEDIATE` и `slot_claims` получали `database is locked`).
   Теперь no-op транзакция закрывается rollback'ом под WriteGate (owned и
   baseline пути). Регрессия: второе соединение сразу получает `BEGIN IMMEDIATE`.
4. **Естественная модерация ответом.** Свежий L1-план с каноническим действием и
   проверяемой целью (reply/username/label/ref) открывает существующий
   intake/checkout без второго вызова специализированного парсера; недостающий
   срок спрашивается существующей карточкой/вариантами. Серверная проверка цели,
   голосование, оплата и привилегия владельца сохранены.

## Инженерные проверки

Команда (Python 3.12 venv): см. `tests-summary.txt`.
Итог: 436 passed; 1 pre-existing unrelated failure
`tests/test_ur_d_writer.py::TestUnifiedWriterPath::test_initiative_window_from_shared_selection_no_hard_cap`
(инициативный путь, не затронут изменениями; падает и изолированно). Все новые и
затронутые проверки, включая регрессии SQLite/медиа/overflow/модерации, проходят.

## Реальная семантическая приёмка (населённый виртуальный Telegram + реальный LLM)

Артефакт: `REAL_MODEL_ACCEPTANCE.json` (candidate_commit `580729cb1487d11f8f3234623e0cd477882098fd`), скрипт: `scripts/run_acceptance.py`.
Изолированная SQLite-БД, виртуальный Telegram, реальный продуктовый LLMClient
(`nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`), без production
записи; конфиг читался read-only. Наполнение: 50 000 сообщений истории, 21 708
медиа-ассетов, окно 500 сообщений с 203 медиа; фоновый писатель выполнял
`touch_graph_facts` (0 строк) + реальные `write_transaction` параллельно сценариям:
5 482 операций, 0 ошибок, 0 потерянных записей.

Сценарии (41/41 проверок PASS):
- короткий обычный диалог через Direct L1 + Writer: ответ доставлен;
- `"бот забань его"` ответом на сообщение: checkout открыт одной L1-стадией,
  0 вызовов специализированного парсера и 0 Writer; недостающий срок спрошен,
  продолжение `"на час"` → preview → оплата 75 ★ → poll → исполнение бана
  (target kicked) → заказ delivered, ledger 75;
- `"Бот, замуть @u5006 на час"` от владельца: preview сразу из L1 (0 parser),
  бесплатная авторизация admin_bypass без счёта → poll → мут применён
  (`can_send_messages=false`) → delivered, ledger 0;
- `"Бот, разбань @violator"`: свободная авторизация → poll → unban применён
  (target member) → delivered;
- `"Бот, кикни @u5007"`: natural preview/бесплатная цена/кнопка голосования.
  Полное исполнение kick в этом виртуальном стенде не проверялось: виртуальный
  Telegram возвращает участника в member при unban, тогда как продукт требует
  фактическую отсутствие после kick; нативный путь подтверждён отдельными
  тестами модерации.

## Остаточные замечания

- Production delivery и live-проверка реального Telegram выполняются отдельным
  контролируемым шагом после независимого ревью; этот артефакт не заявляет
  production-деплой.
