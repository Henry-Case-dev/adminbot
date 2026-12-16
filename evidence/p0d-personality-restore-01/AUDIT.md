# AUDIT — проверка P0D и объединённого кандидата 2.58.352 по Law 14

Основание: owner directive 2026-12-16 (`master@3e7041f33`) и канонический
Law 14 (`master@953c0689b`). Проверялись изменения P0D (`4e3eee74f..1e22471b`
плюс evidence) и изменения объединённого кандидата относительно 2.58.350
(`4e3eee74f..07235661b`) в областях личности, промптов, фраз, fallback,
постпроцессинга, тестов и визуальных/Reviewer-критериев.

## Метод

1. Полный diff изменённых production-файлов P0D и combined-кандидата.
2. Сравнение SHA256 ключевых владельческих файлов личности/речи с 2.58.350.
3. Поиск в добавленных строках изменённых production-файлов признаков
   нейтрализации/смягчения/цензуры/токсичных фильтров/LLM-судей.
4. Сверка изменений промптов и UX-текста с owner inputs 2026-12-14/15/16.
5. Проверка тестовых ожиданий и активных релизных документов.

## Результаты по областям

| Область / файлы | Что проверено | Вывод |
|---|---|---|
| P0D `services/direct_chat_service.py` | import, error-ветки, выбор фразы, условия, события | **Подтверждено нарушение:** P0D заменил `CHAT_ERROR_PHRASES` на нейтральный `CHAT_LLM_DOWN_PHRASES` в `_deliver_error_fallback` и переписал docstring/комментарии как «нейтральный/не агрессивный». Исправлено в `18b39bb3b`; технические части сохранены. |
| P0D `services/response_freshness.py`, `services/smart_cache.py` | атомарный claim и SQLite UPSERT | Изменений текста/личности/fallback нет; полезные технические фиксы сохранены. |
| P0D тесты (`test_direct_chat.py`, `test_p0d_reply_duplication_quality.py`, `test_rlr_no_second_author.py`) | критерии аварийных ответов | **Подтверждено ошибочное ожидание:** требовали `CHAT_LLM_DOWN_PHRASES`; возвращены проверки `CHAT_ERROR_PHRASES`, добавлены регрессии на дословный набор/random.choice/повтор одинаковых реплик. Содержательные проверки не ослаблены. |
| P0D evidence (`evidence/p0d-reply-duplication-quality-01`, `...-visual`) | REPORT/README/REVIEW/скрипты/скриншоты | Исторический пакет для старого кандидата `1e22471b`; не переписывается (фиксация факта прежнего прогона), помечен как перекрытый этим пакетом. Активные ожидания исправлены в коде/тестах/CHANGELOG. |
| P0A/B/C/E изменения 2.58.351 | moderation/durable, provider routing/LLM, experience/vision | Diff не затрагивает `smartmodule_phrases.py`, `bot_persona.py`, `mca_expression.py`, `style_policy.py`, авторские промпты/персонажность; изменений личности/нейтрализации не найдено. |
| `services/smartmodule_phrases.py`, `services/bot_persona.py`, `services/mca_expression.py`, `services/style_policy.py` | SHA256 base 2.58.350 vs HEAD | **Идентичны** (хеши в `TESTS.md`/`identity.json`); наборы фраз, Personality Core/Expression/Style не тронуты. |
| `services/direct_l1.py`, `services/initiative_observer.py` | удаление остаточных 200-символьных ограничений (owner limits directive §7) | Только функциональная схема/канон-текст без изменения характера/тональности; подмена личности отсутствует. |
| `services/chat_prompts.py` | добавления L1 для approved универсальных поручений (unusable-ответы магазина, parameters_write/behavior_modules_write, self-source diagnostics, service_id `personality_vote`/`avatar`) и снятие artificial goal-length wording | Функциональные инструкции по owner inputs 2026-12-14/15, не изменение индивидуальности/тональности; нейтрализующих/токсичных постпроцессоров нет. |
| `services/checkup_prompts.py` | скрытый diagnostic addendum | Изменён по owner input 2026-12-15 (prompt library/checkup): окончательный ответ определяет действующий пользовательский промпт, tool-данные — материал анализа. Авторский `prompts.checkup_system_prompt` не переписывался; это не нейтрализация личности. |
| `services/dream_prompts.py` | parser/caps/format functions | Строки промптов не изменены; только технические лимиты/парсинг по owner budgets-off directive. |
| `services/prompt_migrations.py`, `prompt_registry.py`, `prompt_release_policy.py` | миграции/печати/наследование/идемпотентность F01 | Только утверждённые ступени и технические контракты; fingerprint `1ade908a92cc`, `seal_integrity {}`, audit `401/96/94/2/0` сохранены. |
| `handlers/direct_chat.py` | media metadata/notification args | Тексты/характер не изменены. |
| `handlers/slavik.py` | per-chat toggle «пошёл нахуй» | Добавлен настройка default ON по owner input 2026-12-14; исходная фраза сохранена, не нейтрализована. |
| `services/managed_directives.py` | правила финального ответа для confirmation/parameters | Функциональная точность названий/сроков из серверного confirmation; не меняет характер свободной речи. |
| Shop/Web/Mini App UI copy в combined 2.58.352 | изменения shop UX/checkout/ошибок | Функциональные UI-тексты по owner inputs; не являются речью персонажа и не содержат признаков самовольной нейтрализации личности. |
| Тесты combined-кандидата | новые/изменённые тестовые ожидания | Других критериев «исключительно нейтрального» ответа/обязательной вежливости кроме P0D не найдено; P0D-ожидания исправлены. |

## Итог аудита

- Подтверждённое самовольное изменение личности в проверенном объёме: **одно** —
  нейтрализация Direct Chat error fallback в P0D. Исправлено.
- Других подтверждённых изменений/нейтрализации авторских реплик, промптов,
  Personality Core, тональности или Writer/UI-характера под техническими
  исправлениями в P0D и combined 2.58.352 не обнаружено.
- Обязательная грубость/мат не навязываются: восстановлено ровно исходное
  поведение выбора из авторского пула; обычная речь остаётся в рамках
  действующих Core/Expression/Style/Writer и настроек владельца.
