# P0-ADMIN-SECRET-UX-2026-12-25 (P0-3) — единый механизм секретов админки

Ветка: `p0-admin-secret-ux-2026-12-29`  
База: `bf46aeb73`  
Продуктовый кандидат: `5d5635f1a` (`P0 secrets UX: unify secret field, atomic save, probe and revoke across admin`)  
Источник: `plans/owner_inputs/2026-12-25-p0-model-config-secrets-boot.md` §§4, 10, 13, 14.

## Что сделано

### Единый ввод/сохранение/отзыв/проверка

- Единый компонент `secret-field` во всех формах с секретами:
  - параметры моделей/провайдеров в `providerBlocks` (основная/резервная/служебные модели, L1, Vision, изображения, эмбеддинги, интеллект-модели, поиск, media-share);
  - динамические группы настроек (обычная и advanced ветки модулей, включая `keys_youtube` и `models_direct_l1`/`models_summary_hybrid`);
  - «Случайность»: ключ/CRN IBM, ключ ANU и динамические поля;
  - личный/чатовый BYOK-ключ (`data-own-key-editor`, `scope="chat"`);
  - редактор подключений и legacy-задача модели (тот же `secret-field`).
- В стандартной форме одно поле: маска сохранённого значения внутри поля (`••••••••last4` или полная маска), подсказка «Введите API-ключ» без сохранённого значения; новый ввод/вставка заменяет маску, не дописывается к ней; Backspace по маске не удаляет секрет; глаз доступен только для нового ввода; пустой ввод/очистка/отмена возвращают маску и не удаляют сохранённый секрет.
- Отдельная плашка «Ключ: ключ сохранён» скрыта у администратора, когда ключ уже показан маской в поле; лишние кнопки «Заменить»/«Удалить» в стандартной форме отсутствуют. Отзыв — только в «Управлении подключением»/отдельном подтверждаемом действии (`window.confirm`), вне поля ввода.
- Секреты и связанные параметры сохраняются одной операцией `persistItems` в своей области (чатовые — `/api/config` с `X-Chat-Id`, глобальные — глобальный `/api/config`; BYOK — `/api/config/keys/own`). После успеха черновик очищается, маска обновляется из `secret_states`/`loadKeyStatus` без перезагрузки; при ошибке/конфликте ввод сохраняется, ошибка показывается в форме.
- Сервер:
  - `secret_tail` не возвращает `last4` для коротких/маскированных секретов; маска и `secret_states` — только `{configured,last4}`;
  - `config_cache.set_many` при смене `models.llm_base_url` привязывает прежние BYOK-строки к старому origin; `chat_keys` хранит origin-хинт получателя, при смене сервера ключ не передаётся новому хосту (`RecipientChanged → NoApiKeyForChat('recipient_changed')`), аудит не копирует значения (`***`);
  - `/api/config/keys/own/test` проверяет только свой чатовый ключ основным адаптером (`answers.primary`), принимает черновик без записи либо сохранённый ключ, не использует глобальный ключ/резерв, не принимает маску, имеет rate-limit; право — тот же `_chat_key_editor` (DM-владелец/админ чата);
  - пустая запись ключа чата/глобального ключа через `/api/config/keys/own` → 422 (отзыв только явным DELETE/пустым сохранением через общий механизм);
  - конфликт секрета в `POST /api/config` не эхо-ит ни `your_value`, ни `server_value` (в т.ч. для любого `spec.secret`, не только категории keys);
  - YouTube-прокси: `proxy_settings` не переносит старые логин/пароль на новый домен/порт, но позволяет перейти на URL-прокси после очистки domain/port; `POST /api/youtube/proxy/test` принимает только известные поля черновика, проверяет маску и не кэширует черновую пробу;
  - проверки поиска/STT/аудио-чата в `llm_probe` проверяют фактический контракт ответа (не пустой 2xx как успех); `media_share` возвращает состояние «секрет задан, сетевая проверка не предусмотрена».
- `AGENTS.md` (Law 11) и ADR-1025-22/1024-12/1011-1 обновлены: возврат к плашке/«Заменить»/«Удалить»/глазу на сохранённый секрет/сырому секрету или маске в API запрещён; новые формы подключают общий `secret-field`.

## Проверки (фактически выполнены на кандидате 5d5635f1a)

- `node --check web/app.js`, `node --check tests/js/p0_secret_uniform_ui_test.js` — OK.
- JS-тесты (node): `p0_secret_uniform_ui_test.js`, `p0_model_keys_ui_test.js`, `p0_vision_ui_test.js`, `round1025_f9_secret_field_test.js`, `round1025_f9_savebar_visual_test.js`, `round1025_save_state_test.js`, `round1028_anu_taxonomy_p0_test.js`, `qrng_p4_random_ui_test.js`, `qrng_p5b_ibm_fields_test.js`, `round1037_random_source_test.js`, `asap8_f9_youtube_proxy_health_test.js`, `round1024_image_key_test.js` — все OK.
- Полный прогон `tests/js/*_test.js`: 25 падений; все 25 падают и на нетронутом снимке `HEAD` (`bf46aeb73`, 28 падений), новых падений нет; `round1028_anu_taxonomy_p0_test` на кандидате проходит (на базе падал). Это старые unrelated-тесты (стекло/навигация/истории/каталог и т.п.), не относящиеся к P0-3.
- Pytest (релевантный набор): **450 passed** — `test_p0_secret_ux.py`, `test_chat_keys.py`, `test_llm_probe_routing.py`, `test_webapp_api.py`, `test_byok_image_key_round1024.py`, `test_asap8_f9_youtube_proxy.py`, `test_p0_model_config_runtime.py`, `test_config_cache.py`, `test_routes_contract_barriers.py`, `test_round1025_f8_registry.py`, `test_save_state_machine_round1025.py`, `TestSecretFieldBehaviour`, `TestD4SingleComponent`.
  - На базовом снимке `HEAD` часть старых тестов падает независимо от P0-3 (например, `test_global_config_optimistic_round1025.py` из-за `SimpleNamespace` без `mode`, `test_round106_ia_smoke` счётчики/гейты, `test_mca10a_random_source_block_c_round1037`, инварианты F9); они не маскируются.
- `python -m tests.routes_contract --check` — OK (манифест включает новый `POST /config/keys/own/test` и уже существовавший `/llm/models`).
- `python tools/gen_param_registry_round1025.py --check` — OK (768 строк, R17-чисто, TSV/map идемпотентны).
- `python -m py_compile` затронутых серверных файлов и `git diff --check` — OK.
- UI (Playwright Chromium, локальный backend + временная SQLite + фейковый PG-пул из `tests/test_webapp_api.py` + перехват внешних HTTP через `httpx`; без Telegram/LLM/платных вызовов):
  - сценарии: личный/чатовый ключ (`USER_ID`, DM, `data-own-key-editor`) и интеграция вне ИИ (ANU в «Случайность», `data-random-provider="anu"`, `/api/random/test`);
  - размеры: 1440×900, 1280×900, 390×844, 320×760 — 8 сценариев, все 11 флагов `true` в `ui/checks.json`;
  - проверено: маска в поле, глаз только для нового ввода, замена маски вводом, отказ черновика без изменения рабочего ключа, сохранение, повторное открытие, успешная проверка сохранённого ключа, очистка/отмена черновика, Backspace по маске, явный отзыв с подтверждением и возврат к fallback, отсутствие сырых значений в HTML/тексте/URL/storage/ответах, отсутствие маски в POST/PUT, отсутствие горизонтального overflow;
  - скриншоты сняты с `prefers-reduced-motion: reduce` (стабильный кадр фоновой анимации); структура и поведение те же;
  - `ui/run.txt`, `ui/checks.json`, 16 PNG (сжаты до палитры, ~3 МБ); `test.db` удалён.
  - Запуск: `ADMINBOT_SKIP_DOTENV=1 PYTHONPATH=. /scratch/r05-venv312/bin/python evidence/p0-admin-secret-ux-2026-12-29/check_ui.py evidence/p0-admin-secret-ux-2026-12-29/ui`.

## Ограничения / что не проверялось

- Реальные Telegram, внешние LLM/поиск/QRNG/YouTube-прокси не вызывались: проверка идёт через локальный backend, мок HTTP-провайдера и временные хранилища; это симуляция, не подтверждение реальных API-провайдеров.
- Ветка не объединена с P0-1 и релизом 2.58.391, не развёрнута; production-настройки/ключи не менялись.
- Визуальная проверка — headless Chromium на указанных размерах; не проводилась проверка в нативном Telegram Mini App/устройствах.
- Старые failing-тесты вне P0-3 остаются в базе (см. выше); их исправление не входило в задачу.
