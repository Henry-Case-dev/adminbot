# MR-COMPLETE-03 FRONTEND — произвольные переиспользуемые подключения

Дата: 2026-12-01
Ветка: `feat/mr-complete-03-frontend`
База (parent): `41b7fba375d4974029d234d5df6d80d6633d4118`
Рабочее дерево: `mr-complete-03-frontend-fbf4671f3b70-9f9e9ff2`

## Что сделано (frontend/harness scope)

Страница «Модели и подключения» (`#/ai/llm`) получила карточку
**«Подключения»** в секции «Текстовые модели»:

- список произвольных подключений: имя, модель · провайдер, endpoint,
  состояние ключа (`has_key`, только последние 4 символа), какие задачи
  используют (`in_use_by`);
- действия «Добавить подключение», «Изменить», «Удалить» (удаление — с
  подтверждением);
- модальная форма: имя, `base_url`, модель, API-ключ (`type="password"`;
  при редактировании пустой ключ сохраняет прежний); ошибки API (422
  `detail`) показываются в форме;
- редактор назначения задачи: основная и резервная модели теперь включают
  базовые группы/специализированные профили и произвольные подключения как
  `connection:<id>` (сгруппированы отдельно, дубликаты не показываются);
  резерв остаётся только при `supports_reserve`; фактическая цепочка в
  предпросмотре и в реестре задач показывает модель подключения;
- после create/edit/delete снимок маршрутизации обновляется, открытый
  редактор задачи приводится в согласованное состояние (удалённая ссылка
  → наследование).

Секреты не рендерятся: в DOM/списке только `has_key` и `key_last4`.

## Заглушка API (harness)

`tools/ui_model_center_matrix.py` расширен реальным стабом:

- `GET /api/model-routing` → `connections` с `in_use_by`;
- `POST /api/model-routing/connections`;
- `PUT /api/model-routing/connections/{id}` (пустой `api_key` сохраняет ключ);
- `DELETE /api/model-routing/connections/{id}` (ссылки задач очищаются к
  наследованию);
- назначения задач принимают `connection:<id>` как primary и/или reserve.

Допущения по контракту: `id` подключения может быть числом; клиент строит
ref как `connection:<id>` и дедуплицирует, если бэкенд уже вернул такие
ref в `task.choices`. Если ответ мутации не содержит полный снимок с
`connections`, клиент перечитывает `GET /api/model-routing`.

## Измеренные проверки

`python tools/ui_model_center_matrix.py` → `"status": "PASS"`, `"failures": []`
(десктоп 1440×900 + мобильный 390×844, Chromium/Playwright):

- карточка подключений отрисована (`connections_card=1`), пустое состояние;
- 422-валидация API показана в модальной форме, форма не закрылась;
- create: имя/модель/endpoint/`last4` видны, полный секрет отсутствует в
  тексте (`connection_secret_hidden=true`);
- edit с пустым ключом: имя обновилось, `last4` сохранён
  (`connection_edit_key_kept=true`);
- назначение primary `connection:<id>` и reserve `connection:<id>`:
  оба ref присутствуют в списках, строка задачи показывает «Своя модель» и
  цепочку `conn-a-model → conn-b-model`, использование отражено в обеих
  карточках;
- удаление primary: подтверждение вызвано, задача вернулась к
  «Наследует служебную», редактор открывается в режиме наследования,
  пустое состояние подключений восстановлено;
- мобильный viewport: карточка подключений есть, горизонтального
  переполнения 0 px, ошибок консоли нет.

`python -m pytest tests/test_model_routing_ui.py tests/test_model_routing_render.py -q`
→ `10 passed`.

`node --check web/app.js` → 0; `python -m compileall tools/ui_model_center_matrix.py`
→ 0; `git diff --check` → 0.

Скриншоты: `models_desktop_connections.png`, `models_mobile_390x844.png`,
`models_desktop_1440x900.png`; машинный результат —
`matrix-frontend.json`.

## Границы

Backend (`services/`, `web/api/`) не менялся. Реальные сетевые вызовы к
прод-бэкенду не выполнялись (задача frontend/harness).
