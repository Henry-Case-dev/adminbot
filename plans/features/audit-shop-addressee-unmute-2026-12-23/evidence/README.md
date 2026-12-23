# Аудит 2026-12-23: адресаты, снятие наказаний, окна и магазин

## Кандидат
- База: `ef156bd5c` (production 2.58.381).
- Ветка: `feature/audit-shop-addressee-unmute-2026-12-23`.
- Checkpoint: `5524700d0`; addendum/owner: `296d4b65d`; combined checkpoint: `a97383255`; CRLF fix: `72013ac24`.
- Деплой/боевые записи/реальные Telegram/Stars не выполнялись.

## Что исправлено (первое ТЗ)
- Единый выбор цели через `services/addressee_resolution.py` и `shop_moderation_intent.py`: модель не выбирает `target_ref`/`target_refs`/номер без текстового/прямого основания; reply, `text_mention`, точный `@username`, явно введённый ID, подтверждённая кнопка различаются; спорные/неполные данные дают уточнение, а не случайного человека.
- Неактивные/удалённые алиасы не воскрешаются; имя/логин/алиас и совпадения по разным ID объединяются по Telegram ID; `match_roster` и проверки полноты справочника синхронизированы.
- `no_action`/история голосов/медиа/ошибки чтения и свежая проверка при исполнении; снятие мута/бана не продаётся повторно; условия длительности и бессрочности проверяются до счёта.
- Персональные окна: SQL NULL/0 для consumed, выбор контекста, проверка личной ссылки до consume, reuse/reissue, ephemeral-проверка, observer/private/public-hint, очистка terminal observers; Mini App отмена/`no_action`/revision.
- Инструкция Direct больше не обещает «не списано» там, где это не подтверждено.

## Проверки
- `tests/test_audit_addressee_unmute_shop_2026_12_23.py` — 32 passed.
- Смежные: `test_moderation_production_fix.py` 40 passed; `test_shop_private_windows_2026_12_23.py` — см. остаточные старые ожидания (наблюдательский текст, старое правило ref/неполного списка, конфликт явного @username).
- `test_shop_vote_lifecycle.py`, `test_shop_votes_handlers.py`, `test_shop_web.py`, `test_managed_directives.py`, `test_action_runtime_contract.py`, `test_action_runtime_e2e.py`, `test_shop_agentic_execution.py`, `test_shop_universal_media_events_01.py`, `test_shop_universal_params_01.py` — зелёные в итоговом целевом прогоне (кроме отмеченных устаревших/фоновых ожиданий).
