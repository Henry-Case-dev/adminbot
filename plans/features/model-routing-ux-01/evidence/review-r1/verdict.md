# Независимое ревью MODEL-ROUTING-UX-01, review-r1

Вердикт: CHANGES_REQUIRED

Кандидат: `0a4a4890683eb43d6823a0b72fd0d38463b4dc1a`
Родитель: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
Источник требований: `C:\Code\Python\adminbot\plans\current_task.md`, §§0.2–0.6.

## Проверенный объём

Проверены resolver и транспортные маршруты, основные Direct L1/Writer/ReAct/tool-loop/history-segment call sites, worker routing, API/config ACL и секреты, модельный параметрический каталог, структура и настройки страницы Models & Connections, а также все изменённые или добавленные тесты. Подтверждены HEAD и родитель кандидата. Существующие незакоммиченные PNG в `plans/features/evol/audit/evidence/` оставлены нетронутыми.

## Блокирующие находки

### ROUTE-01 — обязательные текстовые роли не соблюдаются в реальных Direct-путях

Ожидается: каждая внутренняя текстовая стадия использует служебную цепочку, а конечный Writer — цепочку ответов. Успешный служебный вызов не расходует основную модель.

Фактически `services/direct_chat_service.py:7409-7420` передаёт `role="service"` в `chat_with_tools`. `services/tool_loop.py:2181-2192` сохраняет эту роль на каждом раунде, включая раунд без tool calls, который возвращает пользователю финальный текст. Таким образом успешный Direct ответ, построенный tool-loop, уходит на служебную модель. Это нарушает контракт конечного Writer и ведёт к неверному распределению расхода.

Также `services/direct_chat_service.py:8718-8719` вызывает Direct L1 без роли. Когда L1 работает через основную ногу (обычный путь без отдельного `direct_l1`), `services/direct_l1.py:1514+` разрешает `models.llm_*`, игнорируя новую служебную цепочку. Сегментатор исторической памяти `services/direct_chat_service.py:10471-10475` тоже вызывает `generate` без роли. Legacy-ветка ReAct `services/direct_chat_service.py:7187-7191` теряет `role="service"`, добавленный только в metadata-путь. `LLMClient.generate_with_metadata` сохраняет старый Answers transport для вызовов без явной роли (`services/llm_client.py:2451-2463`).

Независимый контрпример: при полностью заданных профилях Answers=`answers-model` и Service=`service-model` `resolve_text_profiles` вернул служебную цепочку `service-model → answers-model`, тогда как фактический Direct L1 resolver вернул `answers-model`, `source=main`, `dedicated=false`. Отдельный controlled-transport вызов показал, что одинаковый `step="react"` без role отправляется как `legacy-model`, а с `role="service"` как `service-model`. Значит выбор модели определяется наличием передачи роли, а не назначением стадии.

Влияние: служебные расходы продолжают идти через основную модель в части штатного Direct pipeline, а tool-loop конечный Writer расходует служебную модель. Ключевое требование §§0.2 и 0.6 не выполнено.

### ROUTE-02 — отсутствует реестр и настройка индивидуальных назначений

Ожидается по §§0.2–0.3 и 0.4: все реально конфигурируемые индивидуальные текстовые назначения отображаются в едином backend-реестре. Пользователь видит источник, может выбрать свою модель или наследование, задать резерв и сбросить override. Существующие Direct L1 и worker history/background/reflection сохраняют приоритет и доступны для управления.

Фактически `services/model_slots.py:75-136` разрешает только базовые `answers` и `service` профили. `collect_text_routing` (`:139-170`) отдаёт ровно две роли. В `services/param_catalog.py` добавлены только общие service primary/reserve поля. Страница `web/index.html:5746-5811` добавляет две overview-карточки поверх существующих provider-групп и редакторов. Поиск по candidate diff и новому API не обнаружил списка индивидуальных назначений, фильтра собственных моделей, editor выбора inheritance/override либо индивидуальных резервов. Реальный отдельный Direct L1 (`services/direct_l1.py:resolve_l1_model`) и legacy worker-профили `intel_history`, `intel_bg`, `intel_reflection` остаются отдельными скрытыми системами.

Влияние: сохранённые индивидуальные маршруты нельзя полноценно увидеть, менять или сбрасывать через требуемый единый UX. Backend UI и runtime не имеют общего источника истины для этих назначений. Проверенные новые тесты этот пробел не оспаривают. `tests/test_model_role_routing.py` содержит 375 строк, но не содержит тестов individual override, reset или stage registry.

### UI-01 — страница не перестроена по обязательному контракту §0.4

Ожидается: вкладки «Текстовые модели», «Медиа», «Эмбеддинги», «Надёжность», первый экран с двумя группами и индивидуальными назначениями, адаптивное отображение и доступные редакторы рядом с назначением.

Фактически кандидат вставляет две карточки в существующую страницу `activeTab === 'llm_providers'` (`web/index.html:5746+`), затем оставляет provider groups и legacy advanced details (`:5801+`, `:6606-6618`). Новых внутренних секций/вкладок для четырёх требуемых областей и индивидуального списка нет. Карточка «Настроить» лишь открывает прежний блок через `openTextRoleSettings` (`web/app.js:18025+`).

Влияние: основные обязательные пользовательские сценарии §0.4 недоступны из обещанного интерфейса. Это не косметическое отличие, а отсутствие требуемой структуры и операций.

## Независимые проверки и результат

- `uv run --offline pytest -q tests/test_model_role_routing.py tests/test_deep_sleep.py tests/test_webapp_api.py tests/test_param_catalog.py` — 267 passed. Появились предупреждения pytest о недоступных опциях `timeout` и `timeout_method` в выбранном окружении.
- Прочитаны assertions, fixtures и новые тесты в `tests/test_model_role_routing.py`, изменённые участки `tests/test_deep_sleep.py`, `tests/test_webapp_api.py`, `tests/test_param_catalog.py`. В diff нет удалённых тестов.
- API/config tests подтверждают credential masking, глобальный ACL и сохранение новых service-полей в тестовом cache. Они не доказывают работу individual routing или production persistence/runtime consumer paths.
- Прямой вызов `resolve_text_profiles` и `resolve_l1_model` с одной controlled-конфигурацией независимо подтвердил расходящийся маршрут Direct L1.
- Playwright не смог загрузить локальное приложение (`ERR_CONNECTION_REFUSED` на `127.0.0.1:8000`). Browser Use не нашёл CDP Chrome на `127.0.0.1:9222`. Поэтому обязательный rendered desktop/mobile осмотр и детерминированная проверка interaction/layout не состоялись. Визуальный контракт не подтверждён.
- Production/deployment не выполнялись.

## Границы проверки

Проверен только указанный commit. Реальные конфигурации и данные production не читались. Требуемые браузерные сценарии и production identity/effective-state не проверены. Эти пробелы не меняют вердикт, поскольку обнаруженные runtime и UX нарушения уже воспроизводимо противоречат исходным требованиям.
