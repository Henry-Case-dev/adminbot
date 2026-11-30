# Независимое ревью frontend MR-COMPLETE-03 — произвольные переиспользуемые text-подключения

Вердикт: **APPROVED_FOR_RELEASE_PREPARATION** (frontend-only; совмещённая интеграция
backend+frontend проверяется отдельным ревью собранного релиза).

- Кандидат: `a234efef2df25dff6bbd86f4c5c6c682cd90df17` (parent `41b7fba375d4974029d234d5df6d80d6633d4118`).
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mr-complete-03-frontend-fbf4671f3b70-9f9e9ff2` (clean, HEAD = кандидат).
- Режим: read-only — deploy/SSH/push не выполнялись, продукт/тесты/общие планы не редактировались; создан только этот файл.
- Окружение: Windows, Python 3.12.0 (venv канонического checkout), pytest 9.1.1, Playwright Chromium, реальный браузер Brave через Browser Use.

## 1. Harness и тесты (воспроизведено самостоятельно)

| Команда | Результат |
| --- | --- |
| `python tools/ui_model_center_matrix.py --json-out ... --shot-dir ...` | `status=PASS`, `failures=[]`, exit 0 |
| `pytest tests/test_model_routing_ui.py tests/test_model_routing_render.py -q` | **10 passed** (22.37 s) |
| `node --check web/app.js` | exit 0 |
| `python -m compileall -q tools/ui_model_center_matrix.py` | exit 0 |
| `git diff --check HEAD~1 HEAD` / `git diff --check` | exit 0 / exit 0 |

Измерения harness (desktop 1440x900 / mobile 390x844): `body_text_len` 6718 / 6615,
`task_rows` 34 / 34, `mobile_horizontal_overflow_px` 0, `console_errors_*` пусты,
`conn_primary_source=Своя модель`, `conn_chain="conn-a-model → conn-b-model"`,
`connection_secret_hidden=true`, `connection_edit_key_kept=true`,
`connection_delete_confirmed=true`, `source_after_connection_delete=Наследует служебную`,
`connections_empty_after_delete=true`.

**RED-доказательство (не тавтологичность тестов).** Ассеты `web/` базы `41b7fba3` +
harness и тесты кандидата в отдельной временной копии: `pytest tests/test_model_routing_render.py`
→ **1 failed** (`crash: scroll_into_view_if_needed timeout`, плюс все connection-проверки
и `mobile: connections section missing`). То есть тест падает на отсутствующей реализации,
а не проходит на пустом месте.

## 2. Реальный браузер: Playwright и независимая Browser Use

Независимый Playwright-прогон (собственный скрипт, не harness) и реальный Brave
(viewport 1578x865, затем emulate 1440x900 и 390x844):

- desktop 1440x900: карточка `.model-connections` одна, `body_text_len` 6718 (Brave 6718/6742/6790),
  горизонтальное переполнение документа 0, переполнение карточки 0;
- mobile 390x844: карточка x=8, ширина 374, высота 528.6, внутреннее переполнение 0,
  кнопки «Изменить/Удалить» 44 px, строка карточки в одну колонку (`grid-template-columns: 344.667px`),
  модальная панель 390x844 (полный экран), кнопка «Добавить/Сохранить» 44 px в видимой области;
- модальное окно: `role=dialog`, `aria-modal=true`, `aria-label` «Новое подключение»/«Изменить подключение»,
  подписи полей «Название / Адрес сервера (base_url) / Модель / API-ключ», 520x468 на desktop,
  закрытие по «✕», «Отмена», клику по backdrop; без консольных ошибок;
- селекты назначения: optgroup «Модели и группы» (3) + «Дополнительные подключения» (2),
  значения `["", answers.primary, answers.reserve, service.primary, connection:1, connection:2]`,
  резервная выборка исключает primary (4 значения), предпросмотр цепочки
  «Провайдер BU · bu-model-7 → Резервный BU · bu-model-8 → общая служебная цепочка»;
- после сохранения: строка задачи «Своя модель», цепочка `bu-model-7 → bu-model-8`,
  обе карточки подключений показывают «Используют: Анализ инструментов и результатов»;
- удаление основной: нативный `confirm` с текстом «Удалить подключение «Провайдер BU»? Задачи,
  которые его использовали, снова будут наследовать группу.» → строка задачи «Наследует служебную»,
  цепочка `service-main → answers-main → answers-reserve`, оставшееся подключение «Не используется»;
- консоль реального браузера: только логи/предупреждения `telegram-web-app.js` (BackButton/Header color
  в версии 6.0), ни одной ошибки страницы; в Playwright `console_errors_desktop/mobile` пусты
  (единственный `error: 422` — намеренный тест ошибки API).

Скриншоты (временные, вне репозитория): `...\Temp\opencode\mrc03-r1\probe\bu_*.png`,
`d_*.png`, `m_*.png`. Проверены и штатные evidence-PNG: `models_desktop_connections.png` —
настоящий рендер (2 строки, только `••••1234/5678`, использование, строка задачи);
`models_mobile_390x844.png` показывает верх страницы (см. FR-4).

## 3. Контракт, деградация и граничные случаи (независимые probe)

Сверено с backend-доказательствами (`review-backend-r1.md`, `backend.md` кандидата `50eeeef7a`):
GET-снимок отдаёт `connections[]` с `id/name/provider/model/base_url/has_key/key_last4/in_use_by`;
`POST` → 201 credential-free view; `PUT` → 200 (view); `DELETE` → 200 +
`affected_tasks`/`affected_roles`; id — строка `c`+10 hex.

| Сценарий | Фактический результат |
| --- | --- |
| Ответы мутаций в реальной форме (single view / affected-list, без `connections`) | `applyRoutingMutation` → `GET /api/model-routing`, строка появляется; POST с вырезанным `connections` → запрос GET → 2 строки отрисованы |
| `DELETE` → `204` без тела | клиент перечитывает GET, строка исчезает, задача уходит в inherit, ошибок нет |
| `POST` → `500 {"detail":"boom"}` | текст «boom» в форме, модалка не закрывается |
| `POST` → `422` (валидация) | «Укажите адрес сервера», форма открыта, строки не меняются |
| GET без `connections` | карточка показывает пустое состояние, падения нет; строка задачи сохраняет «Своя модель» и цепочку; редактор остаётся `own`, селект показывает placeholder, «Сохранить» disabled — молчаливой перезаписи в inherit нет |
| строковый id `c0123456789` | строка рендерится (`data-model-connection="c0123456789"`), селект `value=connection:c0123456789`, DELETE уходит на `/api/model-routing/connections/c0123456789`, ошибок нет |
| `has_key=false` / `key_last4=null` | «Ключ не задан» / «Ключ: ••••», литерал `null` в DOM не попадает |
| редактирование с пустым ключом | PUT-тело `{"name","base_url","model"}` — поле `api_key` **отсутствует** (не пустая строка), `last4` сохраняется; новый ключ меняет `last4` на новый |
| дубликат подключения в `task.choices` (`connection:1`) | опция не дублируется (`connection:1` встречается один раз) |

## 4. Секреты

- поле ключа `type="password"`, `autocomplete="new-password"`, `getAttribute('value')` пуст;
- введённый ключ не появляется ни в `body.innerText`, ни в `documentElement.outerHTML`
  (ни во время ввода, ни после сохранения); в списке только `Ключ: ••••<last4>`;
- тела ответов GET/POST/PUT/DELETE не содержат `api_key` и полного ключа (`net_api_key_field_found=false`,
  `net_secret_found=false`); запрос содержит ключ только при его вводе (по контракту);
- в репозитории нет ни одного полного тестового ключа: `secret-aaaa1234`/`secret-bbbb5678`
  встречаются только как фикстуры harness (нужны для негативной проверки), в evidence-файлах их нет;
  evidence md/json в UTF-8 без искажений, `api_key` упоминается только в тексте контракта.

## 5. Scope и статика

`git diff --name-status HEAD~1 HEAD` — ровно 13 файлов: `web/app.js`, `web/index.html`,
`web/static/app.css`, `tools/ui_model_center_matrix.py`, `tests/test_model_routing_render.py`,
`tests/test_model_routing_ui.py` и 7 новых evidence-файлов. Изменений `services/`, `web/api/`,
settings/prompts/embedding/media нет. Новых библиотек, z-index-шкал, тем и искусственных лимитов нет
(CSS использует существующие `--glass-bg`, `--surface-border`, `--z-modal`, `--tx-tiny`).
Поведение review-r2 сохранено: проверки `_run_checks` не изменены (кроме сбора диалогов),
`source_after_save=Своя модель`, `source_after_reset=Наследует служебную`, `drawer_choices=3`;
изменение разметки селектов ограничено добавлением `data-model-task-primary/reserve`
(существующие селекторы `[data-model-task-editor] select` продолжают работать).
Ответственного HTML-инъекционного пути нет: значения только через `{{ }}`, `v-html` не используется,
`encodeURIComponent` для id.

## Non-blocking findings

- **FR-1 (test fidelity, важно для регрессионной сети).** Заглушка harness возвращает полный снимок
  на `POST/PUT/DELETE`, тогда как реальный backend отдаёт single view / `{affected_tasks, affected_roles}`.
  Поэтому «обновление после мутации» в тестах кандидата идёт по ветке `applyRoutingSnapshot`, а
  production-путь — `applyRoutingMutation` → `GET`. Реализация кандидата корректна (проверено независимо
  на реальной форме ответов), но реализация без fallback прошла бы закоммиченный harness.
  Ожидаемо: привести заглушку к реальным формам ответов; закрыть в проходе совмещённого релиза
  (он работает против настоящего backend). До этого harness нельзя считать доказательством
  пути «мутация → перечитка».
- **FR-2 (test fidelity, minor).** Заглушка использует целочисленные id и требует `api_key` при создании,
  а реальный backend — строковые id `c`+10 hex и допускает подключение без ключа. Код кандидата
  строково-безопасен (`String()`, `encodeURIComponent`) и корректно рисует `has_key=false`
  (проверено независимо), но эти формы в закоммиченных тестах не покрыты.
- **FR-3 (cross-scope UX/contract).** UI разрешает смешанное назначение (профиль в primary + подключение
  в reserve и наоборот), а заглушка запрещает смешивание собственным сообщением
  «в заглушке нельзя смешивать ссылки и профили», и harness этот случай не проверяет. Backend-ревью
  доказывает только «connection+connection» и отказ `reserve == primary`. Совмещённому ревью нужно
  зафиксировать: backend принимает смешивание (изменений фронта не нужно) либо UI должен фильтровать
  списки. Сейчас отказ backend показывается в редакторе задачи как ошибка и drawer не закрывается
  (проверено в реальном браузере) — деградация корректная, но выбор остаётся за пользователем.
- **FR-4 (minor, evidence/consistency).** (а) `modelTaskReserveChoices` стал мёртвым computed
  (шаблон использует `modelTaskReserveChoiceGroups`); (б) `in_use_by` показывает только задачи, поэтому
  подключение, назначенное роли (сегодня достижимо только через API), отображается как «Не используется»;
  (в) мобильный evidence-скриншот показывает верх страницы, а не новую карточку, а мобильная проверка
  harness — это счётчик в DOM; фактическую мобильную вёрстку подтверждают независимые измерения
  (374 px, переполнение 0, кнопки 44 px, модалка 390x844). Блокировкой не является.

## Остаточные допущения для совмещённого ревью

1. `GET /api/model-routing` обязан содержать `connections`; при его отсутствии карточка остаётся пустой
   (деградация без падения), но список назначений теряет ссылки — контракт соблюдает backend-кандидат.
2. `in_use_by` — идентификаторы задач, совпадающие с `text_tasks[].id` (UI превращает их в подписи задач).
3. Отсутствующий `api_key` в `PUT` = «не менять секрет» (UI именно так и отправляет).
4. Момент «ссылка удалена → inherit» обеспечивает backend; UI отражает присланный снимок
   (проверено на удалении и на `affected_tasks`).
5. `chain`/`source`/`assignment` в снимке — зона backend; UI только отображает их без пересчёта.

## Non-claims

- Frontend-only вердикт. Совмещённая интеграция с настоящим backend (реальные ответы мутаций,
  смешанные назначения, role-назначения, production identity) не подтверждается и проверяется
  отдельным ревью собранного релиза.
- Deploy, SSH, production health/effective-state, провайдерские вызовы и post-deploy проверки
  не выполнялись.
- Вывод относится строго к `a234efef2df25dff6bbd86f4c5c6c682cd90df17` и его базе `41b7fba3`.