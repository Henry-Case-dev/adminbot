# MODERATION-UNBAN-BANNED-FIX-01 — результат Builder

- **Задача:** известный участник с текущим live-статусом `kicked`/`banned` должен разрешаться как цель обратного действия (разбан/размут/возврат медиа), а не отдаваться как «участник сейчас не в чате».
- **Итог:** дефект исправлен в каноническом directory и во всех затронутых точках входа, включая пропущенную ранее точку «голый Telegram ID в ответ на вопрос о цели». Целевые и смежные тесты зелёные; RED/GREEN подтверждён.
- **Границы этого прогона:** реальный Telegram/Stars и живой семантический прогон не выполнялись — в контейнере нет настроенной продуктовой LLM/PG и Telegram-доступа. Это не выдаётся за live-приёмку.

## 1. Идентичность

| Параметр | Значение |
|---|---|
| Ветка | `fix/moderation-unban-347` |
| Worktree | `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-UNBAN-BANNED-FIX-01-7e77bd9c2eb1-3477a06a` |
| База (parent) | `0b9a2004dab16369a6f8db365929aabf1f60c3b2` / tree `fb731455e2fae3081498fa189b98b2ad944b07be` |
| Code-кандидат | `e7c4d68b36b9e46521042c246550e77b9755d89b` / tree `03f35057ca486bc75d9f20efe92f20b829c30629` |
| Тип изменения | код + тесты + evidence; без миграций, настроек и production-эффектов |
| Python / pytest | 3.12.16 / 9.2.0 (`/scratch/oc-abvenv312/bin/python`) |
| Модель/Telegram/Stars | не использовались в этом контейнере |
| Секреты | не читались и не добавлялись |

Точный tip ветки — коммит этого evidence-пакета поверх code-кандидата `e7c4d68b3`; code-кандидат стабилен и указан выше.

## 2. Причина дефекта

`participant_directory` при live-проверке `getChatMember` считал любую комбинацию `is_member=false` или `status in (left, kicked)` отсутствием участника и возвращал `not_member` ещё до того, как обратное действие получало идентичность. Для бана это правильно (человека нет в чате), но для разбана текущий `kicked` — это и есть состояние, которое покупается для снятия. В результате превью отвечало `target_not_member`, и последующая проверка `verify_target(reverse=True)` уже не могла ничего исправить: до неё не доходило, потому что `target_user_id` оставался пустым.

Дополнительно тот же разрыв сохранялся на отдельной точке входа: если бот сам спросил цель, а пользователь ответил голым числовым Telegram ID, `_describe_moderation` разрешал ID без reverse-допуска. Первый вариант фикса (`d9e3f1fad`, локальный pre-amend) исправил именованные пути и L1-план, но не этот ответ; код-кандидат `e7c4d68b3` содержит оба исправления. RED воспроизводится откатом одного hunk в `services/shop_moderation_intake.py` (см. `git show e7c4d68b3 -- services/shop_moderation_intake.py`).

## 3. Что изменено

1. `services/participant_directory.py`
   - `resolve_username`, `resolve_display_name`, `resolve_user_id`, `resolve_explicit` получили opt-in `allow_banned` (по умолчанию `False`).
   - Допускается **только** live-подтверждённый статус `kicked`/`banned`; `left`, неизвестный пользователь, невалидный/изменённый username, бот и отсутствие прав сохраняют прежние честные ответы.
2. `services/addressee_resolution.py`
   - `resolve_explicit_identity` прокидывает `allow_banned` в канонический directory.
3. `services/shop_moderation_intent.py`
   - `is_reverse_capability(capability)` определяет обратное действие по формальному набору `moderation_interaction.REVERSE_ACTIONS` с нормализацией совместимых алиасов; без таблиц фраз и ключевых слов.
   - `_materialize_target` / `resolve_explicit_target` / `parse_intent` включают reverse-допуск только для обратного действия.
4. `services/shop_moderation_intake.py`
   - L1-план цели использует действие плана (`unban`/`unmute`/возврат медиа) для reverse-допуска.
   - Превью, редактирование и подтверждение передают `reverse=` в `verify_target`, чтобы текущий бан не считался отсутствием участника.
   - **Наше дополнение:** точка входа «голый числовой ID в ответ на вопрос о цели» вычисляет действие сессии и передаёт тот же `allow_banned`; раньше здесь оставался `target_not_member`.
5. `tests/test_moderation_unban_banned_target_347.py`
   - 8 исходных регрессов (именованные пути, L1-план, forward-отказ, owner-scope, `verify_target`).
   - 3 новых регресса на numeric-ответ: reverse-разбан проходит, forward-мут по забаненному ID отказывает, выбывший участник не «оживает».

Никакие промпты, настройки владельца, цены, ACL, оплата и внешние эффекты не менялись.

## 4. Матрица поведения

| Состояние цели | Reverse (unban/unmute/media_allow) | Forward (ban/mute/media_restrict/delete) |
|---|---|---|
| `kicked`/`banned`, известен чату | разрешается, доходит до превью | `target_not_member` |
| `left` | `target_not_member` | `target_not_member` |
| неизвестный username/имя | `unknown_user`/`unresolved`, не «оживает» | то же |
| обычный `member`/`restricted` (`is_member=true`) | разрешается как раньше | разрешается как раньше |
| вызов без `allow_banned` (по умолчанию) | прежний `not_member` для `kicked` | прежний `not_member` |

Права, self/own-bot, protected-target, shop-origin обратного действия и оплата остаются отдельными серверными проверками и этим изменением не ослаблены.

## 5. Команды и результаты

Рабочая среда: `PYTHONPATH=$PWD PYTHONDONTWRITEBYTECODE=1 /scratch/oc-abvenv312/bin/python -m pytest`.

| Проверка | Команда (набор) | Результат | Лог |
|---|---|---|---|
| Целевой регресс | `tests/test_moderation_unban_banned_target_347.py` | **11 passed** | `pytest-unban-347.log` |
| Смежные | `test_moderation_natural_target_resolution.py`, `test_shop_moderation_intake.py`, `test_shop_moderation_intent.py`, `test_moderation_342_regressions.py`, `test_addressee_resolution.py` | **215 passed** | `pytest-adjacent-347.log` |
| Все moderation | `tests/test_moderation_*.py tests/test_shop_moderation_*.py` | **567 passed, 5 failed** (pre-existing) | `pytest-all-moderation-347.log` |
| RED/GREEN numeric-пути | 3 numeric-теста: кандидат с откатанным numeric-hunk → кандидат | **1 failed / 2 passed → 3 passed** | `RED-GREEN-numeric-path.log` |
| Baseline тех же 5 | те же 5 тестов на базе `0b9a2004d` | **5 failed** — идентично | `baseline-failures-347.log` |

5 pre-existing failures полного прогона: `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window` и 4 live-dispatcher теста (`test_moderation_interaction_live_01/220/230`). Они падают одинаково на базе до кандидата и на варианте без numeric-hunk, к изменённым файлам и контракту разбана не относятся; в этой задаче не исправлялись.

## 6. Границы и незакрытые проверки

- **Реальный Telegram/Stars:** не использовались. Официальный клиент, доставка и платежи не проверялись.
- **Живой семантический прогон:** не выполнялся в контейнере: `has_product_llm()=False`, PostgreSQL недоступен, Telegram-сессии нет. `runner/` содержит подготовленный стенд для VPS; он компилируется, но здесь не запускался, и его наличие не является доказательством PASS.
- **Reference RED-приёмки:** `evidence/moderation-owner-ban-347/RESULT.md` (коммит `70aaa4c8d` основного дерева) воспроизвёл natural-unban gap на `6bc4810a`; текущий кандидат устраняет именно этот контракт на уровне разрешения цели и подтверждает RED/GREEN детерминированными тестами.
- **Что не доказано:** фактический live-разбан в настоящем Telegram и повторный естественный прогон с реальной моделью. Для полной продуктовой приёмки нужен запуск на VPS с настроенной моделью/PG и тестовым Telegram.

## 7. Сохранённые артефакты

- `README.md`, `RESULT.md` — этот пакет.
- 4 небольших текстовых лога (всего ~20 КБ) — команды и счётчики, без секретов и приватных данных.
- `runner/run_owner_ban.py`, `runner/run_unban_347.py` — семантический стенд, подготовленный прерванной сессией; сохранён для запуска на VPS, здесь не исполнялся.
- Пустые каталоги `raw/` и `screenshots/` удалены как неиспользованные.
