# MOD-ACL-UX-01 — M4B «Статус» и M4C «Доступы → Роли и права»: scoping brief

- Дата: **2026-11-20**, PM, read-only планирование. Продукт, тесты, `requirements-map.json`,
  `workflow_state.md`, `progress_scope.json` не изменялись; коммитов нет.
- База: production **`26b8880c64283457434fdbec58f65e0dd3eafd25` / 2.58.222**
  (content `03abd668`, branch `release/mod-acl-w2c-2.58.222`, schema 48, DDL 0).
- Точки входа карты: mandatory **288 = 89 VERIFIED / 24 REVIEW / 7 READY_FOR_LIVE / 168 PENDING**
  (`counts_2026_11_20_w2c_deploy`). M4A: 35 = 24/6/2/3. **M4B: 41 PENDING. M4C: 28 PENDING.**

Хеши артефактов, на которые опирается brief (проверены в planning checkout):

| Артефакт | sha256 |
|---|---|
| `plans/features/mod-acl-ux-01/requirements-map.json` | `283085b851661327cdcc77a4c070ea7780da31313c17568cfde19547b7f44656` |
| `plans/features/mod-acl-ux-01/design-m3-2026-11-16.md` | `91d60e5b1bacebc389d52b9069d78127c26728d9fe133c9c09d5ab57ee181692` |
| `plans/features/mod-acl-ux-01/slice-graph.json` | `c90a48b1d228742cd50a82f9a6c7ed25d7865c54eac436891c43b7e4a81df9e7` |
| `plans/owner_inputs/2026-11-09-mod-acl-ux-01.md` | `ba6cf3d68b9e4babd181c2ac0439cc80a8e127341a48ad76200bb2bde6ff92a7` |
| `plans/features/mod-acl-ux-01/plan.md` | `49699fd9c1705a0be51f828874dc2308bd7582ec4a8743e1ea93b734d0fa86da` |
| `plans/features/mod-acl-ux-01/evidence/readiness-2026-11-20.md` | `7f65bdc16221e60f1005e4a251ed438abf57470d7bc665d1fbe13526ffa5294f` |

Замечание: readiness-2026-11-20 ссылается на хеш карты `a157bda9…` — это состояние до привязки
W2c; текущий хеш карты другой. Привязки строк от этого не меняются.

---

## 0. Главный вывод

M4B и M4C — **не greenfield**: почти все данные и половина визуальных поверхностей уже
выкачены в 2.58.222. M4B в основном требует **переноса/дедупликации досье, честной компоновки
воронки, компактного «Последнего вызова» и живой ленты «Опыта»**; M4C — **превращения
модалки в страницу** и нового read-контракта на effective-права.

Ключевые факты deployed-дерева:

1. На «Статусе» уже **четыре** живые ленты в одном виджете (`facts/beliefs/paradigms/traits`,
   `v-sfeed`, `SFeed`), а досье живёт **отдельной нижней карточкой** `.status-dossier`.
2. «Новые факты» и нижняя «Живая лента досье» читают **один и тот же** `/api/oversight/dossier_feed`;
   то есть сейчас на странице две проекции одного потока. M4B обязан это развести, а не скопировать.
3. Наблюдатель уже получает человеческий вердикт (`activity.title/warning/recommendation/reasons`),
   последние решения/отказы/доставки и безопасную проверку — данные **загружаются на «Статусе»**,
   но подаются как техническая простыня и «воронка», которой не доказана когорта.
4. «Последний вызов» уже компактен и читает реальные токены/стоимость, но **латентность, error и
   ссылка на трассу отсутствуют в API** (`durationMs: null`, `status: 'unknown'` в
   `web/static/execution_graph.js`). AC-15/MAC-S6-345 в текущем виде **не закрываются только UI**.
5. «Роли и права» — модалка `max-w-2xl` с ролями и матрицей; backend `/api/roles`,
   `/api/roles/tree`, `/api/access/param_permissions` реален, но **нет** effective-права для
   Actor+Scope, чтения чатовых override, ревизии/409 и audit trail.

Рекомендуемый первый инкремент: **B1 — пятая лента «Досье» + удаление нижней копии + сетка
3+2 / 2+2+1 / 1**. Это минимальный, полезный и проверяемый шаг: он закрывает 7 строк M4B
полностью и 2 частично и устраняет фактический дубль данных. M4C не начинать до выката M4B;
M4C требует Architect.

---

## 1. Точный список строк M4B (41, все PENDING)

`live_required` — поле карты; класс: `есть` = текущий код удовлетворяет (нужно evidence),
`UI` = только фронтенд, `API` = требуются аддитивные backend-данные, `GAP` = источника нет,
`LIVE` = нужен наблюдаемый прогон/среда.

| # | req_id | acceptance (сжато, по карте) | live | класс | куда |
|---|---|---|---|---|---|
| 1 | MAC-S0-11 | «Статус» — информационная панель: пустой «Последний вызов» сворачивается, воронка объяснима, досье рядом с живыми лентами | нет | UI | B1+B2+B3 |
| 2 | MAC-S6-306 | Первый блок — компактная health-лента: бот/процесс, сервер, ошибки, deployed revision, момент наблюдения | да | UI (revision+checked-at) | B2 |
| 3 | MAC-S6-307 | Пять живых потоков: факты, убеждения, парадигмы, эволюция, досье; досье перенесено, без второго API | да | UI | B1 |
| 4 | MAC-S6-308 | Сводка здоровья памяти компактна, ведёт к причинам/истории; нет ведомости чисел у правого края | да | UI | B3 |
| 5 | MAC-S6-309 | Блок инициативы/наблюдателя — краткая сводка с корректной воронкой и причинами, не простыня | да | UI | B2 |
| 6 | MAC-S6-310 | Порядок: сон, последний LLM-вызов (динамический размер), бюджеты | да | есть (проверить) | B3 evidence |
| 7 | MAC-S6-311 | Аналитика/истории/QRNG/опыт по смысловым связям; «Опыт» — компактная лента под метриками | да | UI (опыт) + есть | B3 |
| 8 | MAC-S6-331 | KPI-строка ≤5–6 чисел, у каждого окно «24ч/всего/сейчас», scope, timestamp | да | UI | B2 |
| 9 | MAC-S6-332 | Путь «Увидел→…→Доставил» только для одной когорты с corr ID; иначе параллельные счётчики | да | UI + LIVE | B2 |
| 10 | MAC-S6-333 | Намерения и публикации — две независимые сущности; «0 намерений при доставках» объяснён | да | UI | B2 |
| 11 | MAC-S6-334 | Топ причин молчания 3–5 кликабельных строк; блок «Почему сейчас ничего не опубликовано?» | да | UI (данные есть) | B2 |
| 12 | MAC-S6-335 | Последние решения/публикации 3–5 строк: дата, action, причина, статус доставки; полный ledger в раскрытии | да | UI (данные есть) | B2 |
| 13 | MAC-S6-336 | «Проверить инициативу»: что проверяет, mock vs real send, dry-run не выдаётся за отправку | да | UI | B2 |
| 14 | MAC-S6-344 | Нет достоверного LLM-вызова → компактная строка «нет данных» + время проверки + причина, без min-height 300–500 | да | UI | B2 |
| 15 | MAC-S6-345 | При вызове: 1–2 строки «время, модуль, модель, результат/задержка», токены, cost если известен, error, ссылка на трассу | да | UI + API + GAP | B2 + решение D1/D2 |
| 16 | MAC-S6-346 | Вызов изображения назван отдельно; «изображений 0/0» не доказательство LLM; per-chat не смешивать с global costs | да | UI + LIVE | B2 |
| 17 | MAC-S6-347 | Сетка «Сон / Последний вызов» по независимым высотам; пустой блок не растягивается | да | UI (CSS) | B2 |
| 18 | MAC-AC-14 | Воронка без псевдоконверсий из разных окон/единиц; причина молчания понятна без ledger; дата/источник решений | да | UI | B2 |
| 19 | MAC-AC-15 | «Последний вызов» без данных не оставляет пустой квадрат; при вызове — модель/время/латентность/токены, unknown стоимость честно | да | UI + API | B2 + D1 |
| 20 | MAC-AC-16 | Лента досье перенесена к четырём потокам с теми же scroll/pause/resume/detail/provenance; нижняя копия удалена, дублей нет | да | UI | B1 |
| 21 | MAC-AC-18 | Компактная лента опыта/уроков под индикаторами: реальные события, опыт ≠ урок, backlog/partial и причины нуля, ручная прокрутка | да | UI | B3 |
| 22 | MAC-S15-01 | Без истории вызовов «Последний вызов» — compact unknown, не крупный «0/0» | да | UI | B2 |
| 23 | MAC-S15-02 | «0 намерений» при N публикациях: backend объясняет разницу доменов, не арифметическая ошибка | да | UI + API | B2 + D3 |
| 24 | MAC-S15-03 | Переключение scope не смешивает чаты с/без досье и не показывает чужую личную историю | да | есть (chat_id) + UI | B1 |
| 25 | MAC-S15-04 | Пять лент выдерживают длинные имена, неизвестные даты, ручной скролл, hover, touch, reduced-motion, потерю фокуса, новые элементы без скачков | да | UI + тесты | B1/B3 |
| 26 | MAC-S15-05 | 1000 эпизодов / 0 кандидатов: UI отличает недостаток доказательств от технического молчания worker | да | UI (semantic_lag) | B3 |
| 27 | MAC-S15-07 | Урок другого чата не показывается в статусе этого чата как активный | да | есть (scoping) + тест | B3 |
| 28 | MAC-S15-11 | 503 не превращается в «нулевой опыт»/«нет последнего вызова»; unknown показывает время последнего успеха | да | UI | B3 |
| 29 | MAC-S15-15 | События вне окна не помечаются «сегодня», timezone не искажается | да | UI | B1/B3 |
| 30 | MAC-S6-FEED-01 | Общий компонент; ≥1280 — 3+2 или карусель, 768–1279 — 2+2+1, mobile — 1 колонка; без 5 узких столбцов и h-скролла страницы | да | UI (CSS) | B1 |
| 31 | MAC-S6-FEED-02 | Одинаковые правила пяти лент; detail — полный текст, даты, тип, чат, автор, источник | да | UI | B1 |
| 32 | MAC-S6-FEED-03 | Досье через `/api/oversight/dossier_feed` с ACL, без shadow-проекции; пустой чат — информативная строка; фильтр чата работает | да | есть (API) + UI | B1 |
| 33 | MAC-S6-MEM-01 | Индикаторы памяти (активные факты, перепроверка, просрочено, убеждения, последнее обновление), 24ч/7д если хранятся; техсостояние отдельно; «0» ≠ неудачный запрос | да | UI + GAP | B3 |
| 34 | MAC-S6-FUN-01 | Числа не рисуются линейной конверсией без совпадения окна, набора событий, chat_id, единицы и parent→child | да | UI | B2 |
| 35 | MAC-S6-FUN-02 | StatusPanel: заголовок+диапазон, KPI-row, одна смысловая диаграмма, отдельная секция причин; локальная ошибка токенами | да | UI | B2 |
| 36 | MAC-S6-REST-01 | Бюджеты/ключи/активность/истории/случайность/опыт без дублей; QRNG: выбран/фактически/запас/последний успех, детали — в «Случайности» | да | есть + малый UI | B3 |
| 37 | MAC-S6-SCN-01 | Desktop 1440/1920, mobile 390/360: полезное в первом экране, 5 лент без трёх вложенных скроллов, досье не в прежнем месте, без h-скролла; скриншот привязан к API snapshot и scope | да | LIVE | B3 |
| 38 | MAC-S7-FEED-01 | Лента опыта/уроков в блоке «Опыт» под показателями, две дорожки или фильтр, высота 112–160 px, без h-скролла на mobile | да | UI | B3 |
| 39 | MAC-S7-FEED-02 | Запись опыта: время, тип/смысл, стадия, статус, доказательство; запись урока: правило, status, время, scope, подтверждённые основания; llm_hypothesis не активное правило | да | UI | B3 |
| 40 | MAC-S7-FEED-03 | Механика — общий компонент: вертикальное движение, pause/resume, раскрытие, provenance, без дублей при обновлении и без записи при отрисовке | да | UI | B3 |
| 41 | MAC-S7-FEED-04 | 8-стадийная воронка остаётся в настройках/аналитике; на «Статусе» — 5 ключевых стадий + «Развернуть цепочку» и период | да | UI | B3 |

Сводка по классам (пересечения возможны, часть строк требует и UI, и данных):

- `есть` (нужно evidence/малая правка): MAC-S6-310, MAC-S15-03, MAC-S15-07, MAC-S6-FEED-03
  (API-часть), MAC-S6-REST-01 (почти всё).
- `UI`: MAC-S6-306, MAC-S6-307, MAC-S6-308, MAC-S6-309, MAC-S6-311, MAC-S6-331, MAC-S6-332,
  MAC-S6-333, MAC-S6-334, MAC-S6-335, MAC-S6-336, MAC-S6-344, MAC-S6-346, MAC-S6-347,
  MAC-AC-14, MAC-AC-16, MAC-AC-18, MAC-S15-01, MAC-S15-02 (UI-часть), MAC-S15-04, MAC-S15-05,
  MAC-S15-11, MAC-S15-15, MAC-S6-FEED-01, MAC-S6-FEED-02, MAC-S6-MEM-01, MAC-S6-FUN-01,
  MAC-S6-FUN-02, MAC-S7-FEED-01, MAC-S7-FEED-02, MAC-S7-FEED-03, MAC-S7-FEED-04, MAC-S0-11.
- `API` (аддитивно, DDL 0): MAC-S6-345, MAC-AC-15, MAC-S15-02 (объяснение доменов).
- `GAP`: MAC-S6-MEM-01 (нет общего числа активных фактов и last update), MAC-S6-345
  (error/трасса), MAC-AC-15 (латентность без D1).
- `LIVE`/RFL: MAC-S6-332 (нет доказанной когорты), MAC-S15-03/05/07/11, MAC-S6-346,
  MAC-S6-SCN-01.

Ни одна строка M4B не может быть закрыта без независимого Reviewer и evidence на кандидате;
VERIFIED заранее не заявляется.

---

## 2. Точный список строк M4C (28, все PENDING)

| # | req_id | acceptance (сжато) | live | класс | куда |
|---|---|---|---|---|---|
| 1 | MAC-S0-10 | Матрица — рабочая страница, не модалка; гранулярные права и гранты сохранены | нет | UI | C1 |
| 2 | MAC-S4-175 | Без разрешений — основание ограничения и безопасная часть; 403 не выдаётся за пустую БД | нет | UI | C1 |
| 3 | MAC-S4-176 | Отзыв прав в середине долгого запроса перепроверяется до публикации; смена чата не оставляет чужие значения | нет | API + тест | C3 |
| 4 | MAC-S5-293 | Гранулярные группы прав не удаляются ради упрощения матрицы | нет | есть (инвариант) | C1 |
| 5 | MAC-S5-294 | 403 не скрывается заменой на пустую таблицу | нет | есть | C1 |
| 6 | MAC-S8-501 | Роли готовые/кастомные, тип, кому назначена; protected superadmin и последний админ защищены | да | UI + есть (guards) | C1 |
| 7 | MAC-S8-502 | Разделы Статус/Модули/ИИ/Память/Аналитика/Доступы/PERMsoc + protected subroutes; «видеть страницу» отдельно от чтения данных | да | UI | C1 |
| 8 | MAC-S8-503 | Действия read/write/run/delete/rebuild/restart/test/export/see_history соответствуют API; человеческие подсказки | да | UI | C1 |
| 9 | MAC-S8-504 | Параметры связаны с param_catalog и модулем-владельцем; дерево Раздел→Модуль→Группа→Параметр; поиск RU+key | да | UI + GAP (owner) | C1 |
| 10 | MAC-S8-505 | Наследование и override (кто/когда), effective право для Actor+Scope; membership ≠ право на параметр | да | API | C2 |
| 11 | MAC-S8-506 | Dirty state и список изменений, подтверждение, 409, обновление из backend, audit trail; без тихих массовых перенастроек | да | API + UI | C3 |
| 12 | MAC-S8-520 | Реальные effective permissions для global/local/moderator/user/custom/DM owner на нескольких админах и чатах | да | API + LIVE | C2 |
| 13 | MAC-S8-521 | Все пункты доступны поиском и деревом; при открытии — понятные группы; нет одного длинного scroll | да | UI | C1 |
| 14 | MAC-S8-522 | Поиск key → ресурс, владелец, состояние для роли; «Сбросить в наследование» не переписывает общую роль | да | UI + данные | C1/C3 |
| 15 | MAC-S8-523 | Смена роли/scope обновляет preview; сохранение через реальные API; смена прав в долгом запросе перепроверяется | да | UI + API | C3 |
| 16 | MAC-S8-524 | Embeddings: тот же guard для UI и backend, негативные тесты local admin и без сессии | да | тест/LIVE | C3 |
| 17 | MAC-S10-17 | Отзыв прав/смена scope во время запроса — повторный ACL check до выдачи результата | да | API + тест | C3 |
| 18 | MAC-AC-13 | «Доступы → Роли и права» — страница; ключи сгруппированы; поиск покрывает все пункты; preview показывает путь решения | да | UI | C1/C2 |
| 19 | MAC-S15-08 | Смена роли/чата при открытии матрицы перепроверяет данные; сохранение запрещено при отзыве прав | да | UI + API | C3 |
| 20 | MAC-S15-09 | Устаревший ключ param_permissions не удаляется без подтверждённого плана миграции | нет | есть | C1 |
| 21 | MAC-S15-13 | Право чтения вкладки не даёт менять ключ или видеть чужую настройку | да | UI + тест | C3 |
| 22 | MAC-S15-1-08 | Поиск/виртуализация не читают всю историю на символ и не размножают запросы; оптимизация не скрывает отсутствующие права | да | UI | C1 |
| 23 | MAC-S8-PAGE-01 | Самостоятельная страница «Роли и права»; модалки — только подтверждение удаления/одного гранта | да | UI | C1 |
| 24 | MAC-S8-PAGE-02 | Route/deep link + Back; bot_roles/bot_admins/chat_admins/param_permissions/permissions.py/access.py и история сохранены; второго ACL/storage нет | да | UI | C1 |
| 25 | MAC-S8-LAY-01 | Роли 220–280 px, справа flex-grid с поиском/collapse; один основной скролл; максимум один виртуализированный список | да | UI | C1 |
| 26 | MAC-S8-PREV-01 | «Проверить доступ»: разрешено/запрещено, путь роль→грант чата→параметр/операция→backend guard, источник и момент; preview не выдаёт закрытые данные | да | API + UI | C2 |
| 27 | MAC-S8-LEG-01 | Diff-инвентарь section/action/param против реальных guarded endpoints; legacy не удалять без доказательств | нет | API/скрипт + evidence | C3 |
| 28 | MAC-S8-SEC-01 | Mobile: switcher над деревом, группы по одной, save bar не перекрывает клавиатуру, нет horizontal overflow; initData+RBAC, 401/403/404/503 разные, секреты замаскированы | да | UI + тест | C1/C3 |

Сводка: `есть` — MAC-S5-293, MAC-S5-294, MAC-S15-09; `UI` — MAC-S0-10, MAC-S4-175, MAC-S8-501,
MAC-S8-502, MAC-S8-503, MAC-S8-504 (кроме owner-поля), MAC-S8-521, MAC-S8-522, MAC-S15-1-08,
MAC-S8-PAGE-01, MAC-S8-PAGE-02, MAC-S8-LAY-01, MAC-S8-SEC-01 (частично), MAC-AC-13 (частично);
`API+UI` — MAC-S8-505, MAC-S8-506, MAC-S8-520, MAC-S8-523, MAC-S8-PREV-01, MAC-S10-17,
MAC-S15-08, MAC-S4-176, MAC-S15-13, MAC-S8-524 (тест), MAC-S8-LEG-01 (инвентарь).
Ключевой вывод: M4C **нельзя** сделать только UI — C2/C3 требуют нового read-контракта и
семантики 409/audit.

---

## 3. Фактическая база на `26b8880c` / 2.58.222

Номера строк — указатели деплой-дерева `26b8880c` (planning `master` для продукта не является
базой, см. §7).

### 3.1. Что уже есть на «Статусе»

| Блок | Где | Источник | Состояние |
|---|---|---|---|
| Health-лента: ошибки/предупреждения + сегменты Бот/Сердцебиение/Сервер | `web/index.html:14886–15090` | `/api/status.bot/server/uptime`, `/api/status/logs` (счётчики) | есть; **нет** deployed revision и checked-at в первом блоке (`statusData.bot.version`, `statusData.uptime.generated_at` доступны) |
| 4 живые ленты (факты, убеждения, парадигмы, эволюция) | `index.html:15421–15544` | `/api/oversight/dossier_feed`, cognition (`/api/memory/cognition/status`, `/api/memory/deep-sleep`) | есть; единый компонент `v-sfeed`/`SFeed`, 168 px, 4 колонки ≥1100, 2 до 1100, mobile — вкладки |
| Нижняя «Живая лента досье» | `index.html:16389–16451` | `/api/oversight/dossier_feed?limit=16` (+`chat_id`) | есть; отдельная карточка, `dossier-ticker`, дублирующий клон для бесшовного цикла, `openFeedDossier` |
| «Мониторинг интеллекта»: 4 секции + «Здоровье памяти» | `index.html:15396–15600` | cognition + `/api/memory/health` + `/api/memory/expired-overview` | есть; здоровье памяти — вертикальная ведомость `mem-kv__row` с числами у правого края |
| Инициатива/наблюдатель | `index.html:15690–15958` | `/api/status.intents` (chat-scope), `/api/memory/intel-funnels`, `/api/memory/initiative-vitality`, `POST /api/memory/initiative-check` | есть данные; подача — 8-cell `funnel-grid` как «воронка», причины бейджами без лимита, решения без даты/доставки, проверка с trace |
| Сон | `index.html:16025+` | cognition/dream | есть |
| «Последний вызов» | `index.html:16197–16216` | `/api/analytics/usage/latest` через `ExecutionGraph.fromTrace` | есть; компактный, но no-data «Нет данных: вызовов ещё не было» без checked-at/причины; нет латентности/error/трассы |
| Бюджеты | `index.html:16233+` | `/api/status.context`, `/api/workers/budget` | есть |
| Доступность ключей (strip) | `index.html:16519–16538` | `/api/status.llm` | есть |
| Источник случайности (QRNG top block) | `index.html:16550–16708` | `/api/status.random` | есть: выбран/фактически/запас; «последний успех» явно не выведен |
| Квантовая недетерминистика | `index.html:16719+` | `/api/status.quantum` | есть |
| «Опыт» | `index.html:16765–16950` | `/api/status.experience`, `/api/oversight/experience/funnel?days=1/7`, `/api/memory/intel-funnels` | есть 8 стадий, окна 24ч/7д, список записей; **нет** компактной live-ленты под индикаторами и 5-стадийного вида |
| Истории памяти (preview) | `index.html:16458+` | `/api/stories/summary` | есть |
| Логи | конец «Статуса» | `/api/status/logs` | есть, один экземпляр |

Механика лент: `SFeed` (`web/app.js:45064`) — чистое ядро `step`, pause/resume после ручного
скролла, hover/focus/modal паузы, reduced-motion, `window.__StatusFeed` для тестов; директива
`v-sfeed` (`web/app.js:45471`). Это переиспользуемый компонент, второй писать нельзя.

### 3.2. Что уже есть в «Доступах»

| Элемент | Где | Источник | Состояние |
|---|---|---|---|
| Модалка «Роли и права» | `index.html:11412–11600+` | `/api/roles`, `/api/roles/tree`, `/api/access/param_permissions`, `/api/admins` | есть; `max-w-2xl`, вложенные скроллы, роли + матрица + поиск + audit-строка (кто/когда/scope) |
| Список ролей | там же | `/api/roles` (`role_name`, `permissions`, `is_custom`, `role_type`) | есть; protected superuser disable уже реализован |
| Матрица параметров | там же | `/api/access/param_permissions` (view/edit roles, default, nav/tab/group/title/secret) | есть; правка user/moderator/local_admin через PUT/DELETE; чатовые override — только запись |
| Назначения админов | `#/access/admins`, `#/access/local` | `/api/admins`, `/api/access/chats/{id}/admins` | есть; 409 на последнего админа/wildcard |
| Guard-ы | `web/api/routes.py:3341/3369/3388/3426/3444/3507/3548/3586`, `web/api/access.py:152…686` | `requires_permission("access")`, `roles.access_for`, `permissions.match_permission` | есть; второй ACL не нужен |
| «Проверить доступ» | — | — | **нет** |
| Effective Actor+Scope | — | — | **нет**: матрица роль-центрична, не актор-центрична |
| Чтение чатовых `perm_overrides` | — | `services/access.py`, `routes.py` читают внутренне | **нет GET-эндпоинта** |
| 409/revision | — | у `bot_roles` нет `updated_at`; у `param_permissions` поле `updated_at` есть, но PUT/DELETE его не используют и GET не отдаёт | **нет контракта ревизии/409** |
| Audit role/param | — | `chat_lore_history` пишется для части грантов | **нет полноценного audit trail** |

Уточнение: per-chat **значения** параметров видны через `GET /api/config?chat_id` (`chat_source=chat`,
`global_value`, `updated_at`/`chat_updated_at`), но per-chat **права** (`perm_overrides`) наружу не
отдаются — только пишутся. Для M4C это разные сущности: значение ≠ грант.

### 3.3. Реальный API-инвентарь (проверено по коду)

Есть и пригодно для M4B (все read-only, global admin, кроме `/api/status`):

- `/api/status` — bot (`version`, `uptime_seconds`, `state`, `errors_total`), server, llm, intents
  (chat-scope), experience, random, quantum, uptime (`generated_at`).
- `/api/memory/health` — beliefs active/archived, resurrections, decay runs, `last_decay_at`,
  `facts_overdue`, `facts_unconfirmed`, `smart_messages_total`, `storage` (БД/диск).
- `/api/memory/expired-overview` — expired total/searchable, needs_recheck, superseded.
- `/api/memory/intel-funnels` — durable counters инициативы/опыта, события 24ч/7д, liveness,
  `experience.semantic_lag` (watermark, pending, `lag_rows`, `backlog_rows`, `lag_seconds_source`).
- `/api/memory/initiative-vitality` — `activity` (state/level/title/warning/recommendation/reasons,
  health≠outcome, counters, silent_streak), `gates`, `decisions[]` (`ts`, `action`, `reason_label`,
  `delivery`, `delivery_kind`, `outcome`, `correlation_id`), `refusals[]`, `sends[]`, `funnel`,
  `quantum`.
- `POST /api/memory/initiative-check` — безопасный прогон до mock send; `published`,
  `publish_disabled_reason`, `trace[]`, `mock_send.preview`, `llm_calls`.
- `/api/oversight/dossier_feed` — `items[]` graph_facts: `id`, `kind`, `created_at`,
  `message_timestamp`, `last_confirmed_at`, `text`, `excerpt`, `origin`, `tg_message_id`,
  `attribution_method`, `user_id`, `user_name`, `chat_id`; `limit` 1–40, `chat_id` фильтр.
- `/api/oversight/runs`, `/api/oversight/experience/funnel` — runs/воронка опыта.
- `/api/analytics/usage/latest` — последний `correlation_id`, `steps[]` (`ts`, `module`, `step`,
  `model`, `input/output_tokens`, `tokens_estimated`, `cost_usd`, `price_known`), total.
  **Нет** latency/status/error.
- `/api/analytics/execution/latest?run_id=` — граф прогона; узлы LLM из PG, filter/format/publish
  из in-memory снапшота Summary; `durationMs: null`, `status: 'unknown'` для LLM-узлов.

Есть и пригодно для M4C (read/write, access-permission):

- `/api/roles` (list), `/api/roles/tree?role_name=` (sections→params/keys + actions, `checked`).
- `POST /api/roles` (upsert, 422 неизвестное право, 409 последний wildcard), `DELETE /api/roles/{name}`,
  `POST /api/roles/{name}/rename`.
- `/api/admins` GET/POST, `/api/admins/remove` (409 последний админ/wildcard).
- `/api/access/me`, `/api/access/chats`, `/api/access/chats/{id}/admins` POST/DELETE.
- `/api/access/param_permissions` GET (эффективная матрица default ⊕ override), PUT/DELETE
  (глобальный override), POST `/chats/{id}/param_permissions/{key}` (чатовый override).
- `/api/access/diagnostic_policy*` — 8 эндпоинтов SELF-DIAG политики (вне M4C, не ломать).

### 3.4. «Есть / нужно доработать / нет источника»

**Есть (только evidence/малые правки):**

- health-лента, SFeed и 4 ленты, досье-тикер, observer-данные (vitality/intel-funnels),
  безопасная проверка, сон/бюджеты/ключи/QRNG/квант/логи, память (health+expired), «Опыт»-данные.
- В «Доступах»: роли, дерево, матрица, назначения, guard-ы, protected-superuser UI, 409 последнего
  админа, маскирование секретов.

**Нужно доработать (UI, без backend):**

- 5-я лента «Досье» в том же виджете; удаление нижней карточки; сетка 3+2 / 2+2+1 / 1.
- KPI-row с окном/scope/timestamp; отказ от «воронки» без доказанной когорты; лимит 3–5 причин и
  человеческий блок «Почему сейчас ничего не опубликовано?»; последние решения с датой/доставкой;
  пояснение проверки mock vs real.
- Компактный no-data «Последний вызов» + checked-at + независимые высоты; version/checked-at в health.
- 5 стадий опыта + «Развернуть цепочку»; компактная live-лента «Опыта» (112–160 px, две дорожки или
  фильтр); честные причины нуля (backlog vs недостаток доказательств); per-block unknown на 503.
- Компактная сводка памяти со ссылками; QRNG «последний успех» из `last_batch.created_at`
  (с честной подписью, если был только fallback).
- Страница «Роли и права» вместо модалки, route/Back, левая колонка 220–280, searchable tree,
  один основной скролл, virtualization; «Проверить доступ» (после контракта).

**Нет источника (нельзя выдумывать; строки остаются PENDING/RFL):**

1. Per-call latency/status/error в `/api/analytics/usage/latest`: `_step_row` их не отдаёт,
   `execution_graph.js` ставит `durationMs: null`, `status: 'unknown'`. В БД есть
   `llm_usage_events.plan_meta.latency_ms` и `l1_failure_mode`/`l1_finish_reason`
   (write-whitelist `services/usage_events.py:48–78`), но API их не раскрывает.
2. Ссылка «на полную трассу» по `correlation_id`: отдельной трасс-страницы для произвольного
   LLM-вызова нет; `#/oversight?view=runs&run_id=` относится к pipeline-прогонам Summary.
3. «Активные факты» (общее число), «Последнее обновление» фактов и сохранённые ряды 24ч/7д памяти:
   `/api/memory/health` отдаёт `facts_unconfirmed`/`facts_overdue`/`beliefs_*`, но не total/last
   update; временных рядов памяти нет.
4. «Последний успех» QRNG: батч-успех выводим из `last_batch.created_at` (provider/длина/
   `config_matches`), но отдельного универсального success-маркера для PRNG/fallback нет —
   подпись должна быть честной, без «успеха», если был только fallback.
5. M4C: effective-право Actor+Scope и путь решения; чтение чатовых `perm_overrides`; контракт
   ревизии/409 (у `bot_roles` нет версии; у `param_permissions` есть `updated_at`, но он не
   используется как ревизия); audit trail ролей/параметров; владелец-модуль параметра
   (group/tab/nav есть, module owner — нет).

### 3.5. Расхождения design ↔ deployed (фиксируются, не «исправляются» молча)

| Design | Код 2.58.222 | Следствие |
|---|---|---|
| §4.7: пять лент, досье пятое | 4 ленты + нижняя карточка досье | B1: перенос + дедупликация |
| §4.7: «Память» отдельным блоком | здоровье памяти внутри intel-карточки | B3: решить, оставить внутри или вынести; не ломать SFeed |
| §6.1: `GET /api/memory/overview` в списке существующих | эндпоинта нет; есть health/expired-overview/intel-funnels | не изобретать маршрут; использовать фактические |
| §4.8/§8: страница прав | модалка `#/access/roles` | C1: страница + route/Back |
| §5.4: 409 с `current_updated_at` | для `/api/config` есть; для ролей/param_permissions нет | C3: контракт ревизии (D5) |
| §6.1/§11: `/api/roles` «матрица/preview» | роли и дерево есть, preview/effective нет | C2: новый read-контракт |

---

## 4. M4B: нарезка B1–B3

Общие правила для всех инкрементов:

- Продуктовая база — **`26b8880c`** (release line), не planning `master`. Ветка создаётся от
  `26b8880c`; база/rollback — `26b8880c`/2.58.222, schema 48, DDL 0.
- Sequential: B1 → B2 → B3. Общие файлы `web/app.js`, `web/index.html`, `web/static/app.css` —
  один writer, без параллельных UI-правок.
- Backend/DDL только при доказанной необходимости; D1/D3 — единственные кандидаты (аддитивные
  read-only поля, DDL 0), требуют решения Orchestrator до dispatch.
- После каждого инкремента — независимый Reviewer, затем deploy на точный SHA, затем binding
  строк на deployed bytes. Owner QA не требуется.

### 4.1. B1 — «Пять лент»: досье, дедупликация, сетка (минимальный первый шаг)

**Строки:** MAC-S6-307, MAC-AC-16, MAC-S6-FEED-01, MAC-S6-FEED-02, MAC-S6-FEED-03,
MAC-S15-03, MAC-S15-04 (компонентная часть), MAC-S0-11 (частично), MAC-S15-15 (даты лент).

**Пользовательский результат:** на «Статусе» пять лент в одном компоненте; «Досье» — пятая
лента, нижняя карточка удалена; на desktop 3+2, на планшете 2+2+1, на mobile одна лента + вкладки;
все ленты листаются, паузятся, раскрываются и показывают provenance одинаково.

**Write scope:** `web/app.js`, `web/index.html`, `web/static/app.css`,
`tests/js/**` (новый + 4 существующих), `tools/ui_*` (расширение статусного e2e),
`plans/features/mod-acl-ux-01/evidence/m4b/b1/**`. Backend не трогать.

**Ключевое проектное решение (PM):** пятая лента — **person-centric проекция** тех же
`/api/oversight/dossier_feed` строк (группировка по `user_id`, fallback по `name`; последняя
запись, число записей, чат), а не 1:1 копия нижнего тикера. Причина: «Новые факты» уже читают
этот же endpoint; 1:1 перенос создал бы видимый дубль и нарушил AC-16 «нет дублей». Клик по
карточке открывает существующее окно записи (`openStatusRecord('fact', …)`), вторичное действие
— существующее «Досье участника» (`openFeedDossier`). Новых API/DDL нет. Если `user_id` не
резолвится — честная строка «участники не определены», без выдуманных имён.

**Входит:** 5-я секция `data-intel-section="dossier"`; `statusRibbonTabs` + «Досье»;
CSS `.cognition-ribbons` 3 колонки ≥1280, 2 колонки 768–1279, 1 колонка ≤640 с вкладками;
удаление `index.html:16389–16451` и мёртвого `dossierFeedLoop`/`dossierFeedSpeed` (если не
переиспользуются); сохранение `openFeedDossier`; единые `statusRowDateLabel`/`statusRowTitle`;
пустые состояния по фактической причине; a11y (tablist, 44 px, aria-current).

**Не входит:** воронка, «Последний вызов», «Опыт», память, QRNG, M4C; backend; правки
`SFeed.step`; новые API; изменение 4 существующих лент.

**Ожидаемый diff (оценка):** 3 продуктных файла, ≈ +110/−95; тесты ≈ +170; e2e ≈ +180.
Фактические точки: `index.html` 15421–15544 (вставка 5-й секции), 16389–16451 (удаление),
`app.js` 6584 (tabs), 12702 (factsFeed), 12987–13027 (тикер), 21558 (openFeedDossier),
`app.css` 1488–1502 (сетка), 6625 (высота), 7615 (тикер).

**RED на базе `26b8880c`:** новый тест (5 секций, отсутствие нижней карточки, 3 колонки при
1440) падает на базе; существующий `asap_ui02_status_ribbons_test.js` краснеет после первого
коммита, пока его инвариант 4→5 не обновлён осознанно; e2e падает на 5 секциях.

**Тесты:**
- Node: новый `tests/js/mod_acl_ux_m4b_feeds_test.js` (5 секций, person-проекция, дедуп,
  пустое состояние, даты); обновить `tests/js/asap_ui02_status_ribbons_test.js` (4→5 и
  breakpoints 3/2/1), `tests/js/round1024_dossier_feed_test.js` (тикер → проекция),
  `tests/js/round1025_f11_status_grid_test.js` (нет `.status-dossier`, порядок),
  `tests/js/soul1_w5_initiative_panel_test.js` (маркеры не задвоены).
- Мутации: убрать 5-ю секцию → fail; вернуть 4 колонки на 1440 → fail; оставить нижнюю карточку
  → fail; убрать person-группировку (1:1) → fail на дублях; убрать `chat_id` из запроса → fail
  на S15-03.
- Playwright: расширить `tools/ui_asap8_v63_w3_status_e2e.py` или новый
  `tools/ui_mod_acl_m4b_status_e2e.py`: 1440/1920/1280/768/390/320, 5 лент, 3+2/2+2+1/1,
  `scrollWidth <= innerWidth + 1`, pause/resume, detail, пустой чат; скриншоты в evidence.
- Browser Use: реальный Chrome на `tools/ui_mod_acl_m4_catalog_serve.py` (или его аналоге) с
  теми же байтами; зафиксировать limitation (локальный стенд, не живая TMA).
- Visual diff: `tools/ui_cmv_perf_parity.py` 320–1440; baseline нужно пересобрать, потому что
  B1 намеренно меняет сетку (не «протаскивать» старый threshold молча).

**Live-ограничения:** пустой чат без досье может отсутствовать в production (3 чата) —
детерминированный fixture на стенде; если Reviewer потребует натуральное событие, строка
S15-03 уходит в RFL.

**Выход:** кандидат B1 → Reviewer → deploy (2.58.223) → binding строк; MAC-S0-11 и S15-04
остаются открытыми до B2/B3 соответственно.

### 4.2. B2 — «Обзор»: объяснимая воронка, решения, проверка, компактный последний вызов

**Строки:** MAC-S6-306 (revision/checked-at), MAC-S6-309, MAC-S6-331, MAC-S6-332, MAC-S6-333,
MAC-S6-334, MAC-S6-335, MAC-S6-336, MAC-S6-FUN-01, MAC-S6-FUN-02, MAC-AC-14, MAC-S15-02,
MAC-S6-344, MAC-S6-345, MAC-S6-346, MAC-S6-347, MAC-AC-15, MAC-S15-01, MAC-S0-11 (частично).

**Пользовательский результат:** observer читается за 10 секунд: короткая KPI-строка с окном и
scope, честное «это не конверсия» вместо псевдо-воронки, человеческая причина молчания, 3–5
последних решений с датой/доставкой; «Проверить инициативу» объясняет mock vs real. Пустой
«Последний вызов» — одна компактная строка, соседний «Сон» не задаёт ему высоту.

**Write scope:** `web/app.js`, `web/index.html`, `web/static/app.css`, тесты/e2e, evidence
`m4b/b2/**`. **Опционально (решение D1):** `web/api/analytics.py` — аддитивно отдать
`latency_ms` и `l1_failure_mode`/`l1_finish_reason` из существующего `plan_meta` в
`/api/analytics/usage/latest` (DDL 0). Без решения D1 файл не трогать.

**Входит:**
- KPI ≤6: «Входящие события», «Реальные поводы», «Решения», «Написано», «Опубликовано»,
  «Активные намерения» (в global scope — «Создано намерений» с явной подписью; chat-scope —
  `statusData.intents.active`). У каждого — окно/scope/timestamp.
- Визуальный путь **не рисуется**: доказанной единой когорты с corr ID и общим окном нет;
  вместо него параллельные счётчики с подписью «это независимые числа, не конверсия».
- Две сущности: блок «Активные намерения (долговременные)» и «Публикации (инициативные
  сообщения)» с текстом, что 0 намерений при доставках — нормальное состояние домена.
- Топ причин: `activity.reasons` (максимум 5 кликабельных строк), «Все причины» — раскрытие;
  блок «Почему сейчас ничего не опубликовано?» — `activity.title` + `warning` + `recommendation`.
- Последние решения: `decisions.slice(0,5)` с `ts`, `action`, `reason_label`,
  `delivery`/`delivery_kind`; «Полный журнал» — существующие refusals/sends + ссылка в Аналитику.
- «Проверить инициативу»: одна кнопка (`data-initiative-check`), пояснение что проверяется,
  `w5CheckNote` различает real/mock/axis off; trace остаётся в раскрытии.
- «Последний вызов»: no-data — «нет зарегистрированных данных» + checked-at + причина
  (gate/PG/пустая история, что известно клиенту); data — 1–2 строки `время | модуль | модель |
  токены`, cost только при `price_known`, метка `tokens_estimated`, `correlation_id` в
  «Технических деталях»; image-вызов (`source=image`) называется отдельно; per-chat/global не
  смешивать. CSS: `align-self:start`/`align-items:start`, никаких min-height.
- Health: `Версия: statusData.bot.version` и `Проверено: uptime.generated_at` в первом блоке.

**Не входит:** лента «Опыт», память, QRNG, M4C; новые таблицы; второй поллер; изменение
`activity`/`funnel` семантики backend.

**Ожидаемый diff (оценка):** 3 файла ≈ +275/−140; при D1 +6/−1 в `analytics.py`; тесты ≈ +200;
e2e ≈ +200. Точки: `index.html` 15690–15958 (observer) и 16197–16216 (last call), `app.js`
10524–10583 (w5-проекции), 9122/15824 (execPreview), `analytics.py:159` (`_step_row`),
`_SELECT_STEPS_SQL`.

**RED:** новый тест падает на отсутствии KPI-строки с окном/scope, на `.funnel-grid` в observer,
на решении без даты, на no-data без checked-at, на растянутой высоте. e2e
`ui_asap8_v63_w3_status_e2e.py` сейчас утверждает 8 `.funnel-cell` — обновить осознанно,
сохранив проверки observed 420 и liveness-штампа.

**Тесты:** node новый `m4b_observer_test.js` + `m4b_lastcall_test.js`; сохранить/при
необходимости обновить `soul1_w5_initiative_panel_test.js` (ровно один
`data-initiative-independent`, ровно один `data-initiative-check`); мутации: вернуть funnel-grid
→ fail; снять лимит причин → fail; убрать checked-at → fail; задать min-height → fail;
смешать per-chat/global → fail.
Playwright: 5 viewport, no-data и data сценарии, 503 (route intercept), image-only (stub).
Python: если D1 — targeted `tests/` на форму `steps[].latency_ms` (nullable).

**Live-ограничения:** image-only последний вызов и 503 — детерминированные stub-состояния
(натуральные события не фабрикуются); latency появляется только при наличии `plan_meta`;
если D1 отклонён — AC-15/S6-345 остаются PENDING с названным gap.

### 4.3. B3 — «Опыт» и остаточная компактность

**Строки:** MAC-S6-308, MAC-S6-310 (evidence), MAC-S6-311, MAC-S6-MEM-01, MAC-S6-REST-01,
MAC-S6-SCN-01, MAC-AC-18, MAC-S7-FEED-01, MAC-S7-FEED-02, MAC-S7-FEED-03, MAC-S7-FEED-04,
MAC-S15-04 (полный), MAC-S15-05, MAC-S15-07, MAC-S15-11, MAC-S15-15, MAC-S0-11 (полный).

**Пользовательский результат:** «Опыт» — 5 ключевых стадий + «Развернуть цепочку»; под
индикаторами компактная живая лента (112–160 px, две дорожки или фильтр
`Всё / Опыт / Уроки`), реальные события, честные причины нуля (backlog vs недостаток
доказательств); ошибка 503 не превращается в «0»; память — компактные индикаторы со ссылками,
технические счётчики отдельно; QRNG показывает последний успех из `last_batch.created_at`.

**Write scope:** `web/app.js`, `web/index.html`, `web/static/app.css`, тесты/e2e, evidence
`m4b/b3/**`. Backend не трогать (кроме уже решённого D1 в B2).

**Входит:**
- 8 стадий → 5 ключевых (`expPipelineView.stages`), ссылка «Развернуть цепочку» в аналитику
  «Опыта»; период у метрик.
- `v-sfeed`-лента опыта/уроков под индикаторами: две дорожки или фильтр; запись опыта
  (время, тип, стадия, статус, доказательство) и урока (правило, status, scope, подтверждённые
  основания); `llm_hypothesis` не подаётся как активное правило; provenance; без дублей при
  refresh; read-only.
- Причины нуля: `intelFunnels.experience.semantic_lag.backlog_rows/pending/lag_rows` — «semantic
  backlog» vs «недостаточно доказательств»; не выдавать «работает» без исходов.
- 503/ошибка блока: unknown + время последнего успеха; `null` ≠ `[]`; не показывать «записей нет».
- Дата: `statusRowDateLabel` для лент; вне окна — не «сегодня»; timezone только серверный.
- Память: компактные индикаторы (просрочено/перепроверка/вытеснено/убеждения/последнее
  обновление) + ссылки «Причины»/«История»; технические счётчики в `<details>`; если рядов 24ч/7д
  нет — честная подпись «история не хранится», без нулей.
- QRNG: «последний успех» — из `last_batch.created_at` (успешно полученный квантовый батч),
  fallback-события — отдельной подписью; если батча не было, честное «—», без «работает».
  Детали не ломают VMQ-ONTO-01.
- Финальный сценарный прогон: 1440/1920/390/360, 5 лент без трёх вложенных скроллов, каждый
  скриншот привязан к API snapshot и scope.

**Не входит:** M4C, M5, M6, umbrella, live TMA; новые API; изменение `experience_snapshot`
семантики; вторые ленты.

**Ожидаемый diff (оценка):** 3 файла ≈ +300/−165; тесты ≈ +180; e2e ≈ +200. Точки:
`index.html` 16765–16950 (опыт), 15545–15600 (память), 16550–16708 (QRNG), `app.js`
10584+ (`expWindows`), 12987+ (SFeed-проекции), `app.css` 6625/7615.

**RED:** новый тест падает на 8 стадиях, отсутствии `data-experience-feed` в `v-sfeed`,
отсутствии 5-стадийного вида, на «0» при 503, на «сегодня» для старой даты.

**Тесты:** node новый `m4b_experience_feed_test.js` + `m4b_honest_empty_test.js`; мутации:
вернуть 8 стадий → fail; заменить `null` на `[]` → fail; убрать причину backlog → fail;
показать `llm_hypothesis` как active → fail; убрать pause/resume → fail.
Playwright: 5 viewport, backlog/no-data/503/чужая-lesson сценарии (fixture + scoping test),
скриншоты в evidence.

**Live-ограничения:** 1000 эпизодов/0 кандидатов и урок другого чата — fixture + тест scoping
(`experience_snapshot` уже фильтрует чужой чат); если Reviewer требует натуральное событие —
RFL с approved wait.

---

## 5. M4C: prerequisites, порядок и решение Architect

### 5.1. Нужен ли Architect

**Да.** M4C вводит новый read-контракт и семантику записи, а не только вёрстку:

1. **Effective permission для Actor+Scope** (роль → чатовый грант → параметр/операция →
   backend guard, с источником и моментом). Данных для этого сейчас нет; нужен серверный
   read-model (или строго определённая клиентская композиция из `/api/roles/tree`,
   `/api/access/param_permissions` и чатовых override). Это контракт, а не косметика.
2. **Чтение чатовых `perm_overrides`**: сейчас есть только запись; без read нельзя показать
   наследование/override.
3. **409/revision**: у `bot_roles` нет версии; у `param_permissions` есть `updated_at`, но
   API его не использует как ревизию. Нужен контракт «базовая ревизия» (хэш/ETag без DDL) или
   использование/расширение `updated_at` (второй вариант может потребовать DDL для ролей).
   Выбор влияет на DDL и совместимость.
4. **Audit trail**: что считать источником (существующий `chat_lore_history` частично; новый
   журнал = DDL) и как не создавать второй ACL/storage.
5. **Границы**: `param_catalog` владелец-модуль, `ACTIONS_TREE`, `permissions.py`/`access.py`
   остаются единственной политикой; запрещён второй ACL.

Без этих решений C2/C3 нельзя честно принять: строки S8-505/S8-520/S8-506/S8-PREV-01 уйдут
в «сделали вид». Если Orchestrator уже запустил Architect-контракт M4C — переиспользовать его,
не открывать второй.

### 5.2. Порядок (после выката M4B)

- **C1 (read-only страница):** route `#/access/roles` как страница + Back; левая колонка
  220–280 px; searchable tree разделов/параметров/действий; роли + тип + назначения; защита
  superadmin/последнего админа (существующие guards); 403/401/404/503 разные; секреты
  маскированы; mobile switcher. Строки: S0-10, S4-175, S5-293/294, S8-501/502/503/504/521,
  S15-1-08, S15-13 (частично), S8-PAGE-01/02, S8-LAY-01, S8-SEC-01 (частично), AC-13 (частично).
- **C2 (effective/preview, после Architect):** серверный read-model Actor+Scope + «Проверить
  доступ» с путём до guard, без выдачи закрытых данных; наследование/override/кто-когда.
  Строки: S8-505, S8-520, S8-522, S8-PREV-01, AC-13 (полностью).
- **C3 (запись):** dirty state + список изменений, 409 по контракту, обновление из backend,
  audit trail, recheck ACL/scope до выдачи защищённого результата, legacy-инвентарь без удаления,
  финальный mobile/negative. Строки: S4-176, S8-506/523/524, S10-17, S15-08/09, S15-13,
  S8-LEG-01, S8-SEC-01.

### 5.3. Риски и ограничения

- **Второй ACL/storage запрещён.** Любое решение Architect должно переиспользовать
  `bot_roles`, `bot_admins`, `chat_admins`, `param_permissions`, `permissions.py`, `access.py`.
- **Whole-object upsert роли:** `POST /api/roles` принимает весь `permissions`; UI обязан
  отправлять полный объект, иначе молча потеряет права. 409-контракт не должен ломать этот путь.
- **Секреты:** preview и матрица не должны отдавать raw key; только `configured/last4`.
- **DM owner / local admin:** в production 3 администратора (`slice_releases[0].live_facts`:
  2 moderator + 1 global_admin) и 3 чата (`m21_postdeploy_readonly`); реальных local_admin/user
  может не быть → S8-520/S8-524 останутся RFL/негативными тестами, не owner QA.
- **Долгий запрос:** S10-17/S15-08/S4-176 требуют реального сценария отзыва прав; на стенде —
  детерминированный тест, в production — RFL/наблюдение.
- **Write scope:** slice-graph M4C перечисляет `web/api/access.py`, `services/permissions.py`,
  `services/access.py`; фактически могут понадобиться `services/roles.py` и `config_cache.py`.
  Это дельта к write scope, её утверждает Orchestrator после решения Architect; не «тихое»
  расширение.

---

## 6. Явные исключения

Не входят в B1–B3 и C1–C3 и не должны «прилипнуть» к dispatch:

- **M5 (M5A/M5B/M5C/M5L/M5L-OBS)** — отдельная опыт-полоса; не трогать
  `services/mca_experience*.py`, `services/memory_maintenance.py`.
- **M6** — финальная live-приёмка TMA, скриншоты пяти viewport, deploy/rollback; выполняется
  после M4B+M4C, не внутри них.
- **Umbrella `MAC-M4-01`** — закрывается только после M4B и M4C; в брифе не поднимается.
- **Live TMA** — B1–B3 проверяются Playwright/Browser Use на байтах; живая TMA-сессия не
  обязательна и не является owner QA.
- **W3** (`MAC-S10-16`, `MAC-S2-84`) — отдельная read-only полоса; M4B её не закрывает и не
  блокирует.
- **S2-90** (factory ON) — отдельное наблюдение; не менять флаги.
- **Backend/DDL** — только D1 (аддитивные поля `analytics.py`, DDL 0) и D3 (объяснение доменов,
  DDL 0) при явном решении; M4C DDL по умолчанию 0 (ревизия через хэш), `updated_at` только
  если Architect докажет необходимость.
- **Второй API/registry/ACL/lesson store/prompt store** — запрещены.

---

## 7. Base, rollback, branch, release

| Параметр | Значение |
|---|---|
| Product base | `26b8880c64283457434fdbec58f65e0dd3eafd25` (2.58.222, content `03abd668`) |
| Rollback | вернуться на ветку `release/mod-acl-w2c-2.58.222` (`26b8880c`) + restart; DDL 0, schema 48, backup `predeploy-258222-20261120T041615Z.db` (из deploy-записи) |
| Schema expectation | **48**, DDL **0** для B1–B3 и C1–C2; C3 — только по решению Architect |
| B1 branch/target | `release/mod-acl-m4b1-2.58.223`, target **2.58.223** |
| B2/B3 | следующие версии (+1 каждая) в той же линии; при батчинге — один релиз, но последовательные кандидаты и отдельные review/evidence |
| Worktree | новый под `WorkspaceData/worktrees/` через `workflow_housekeeping.py worktree-path` + `git worktree add` + `register-worktree`; не создавать рядом с репозиторием |
| Planning checkout | `C:\Code\Python\adminbot` (master `16f6e2a5`); карта/гейт — только отсюда, `--candidate <release SHA>` |

**Важно:** planning `master` содержит **другую** продуктовую линию: `master:web/app.js` —
24 857 строк (последняя правка 2026-10-24), deployed `26b8880c:web/app.js` — 45 077 строк;
merge-base `3193b657`. Нельзя делать branch/merge от master и нельзя «синхронизировать» UI из
master: это откатит W2a/W2b/W2c и M4A. Продуктовая работа — только от release tip.

Owner QA не назначается: проверки — Playwright, Browser Use на тех же байтах, node/pytest,
независимый Reviewer. Владельцу — только реальный продуктовый выбор, если он возникнет.

---

## 8. Строки, которые останутся live/future evidence (и почему)

### M4B

| Строка | Почему не закрывается сразу |
|---|---|
| MAC-S15-03 | нужен чат без досье и чат с досье; в production 3 чата, состояние данных не гарантировано → fixture или RFL |
| MAC-S15-05 | «1000 эпизодов / 0 кандидатов» — искусственное состояние данных; только fixture, иначе RFL |
| MAC-S15-07 | нужен реальный урок другого чата; scoping доказан кодом/тестом, натуральное событие может отсутствовать → RFL |
| MAC-S15-11 | натуральный 503 не создаётся намеренно; UI-состояние проверяется перехватом, при требовании живого 503 — RFL |
| MAC-S6-346 | последний вызов «только изображение» — не управляемое событие; fixture, иначе RFL |
| MAC-AC-15 / MAC-S6-345 | латентность/error/трасса отсутствуют в API; без D1/D2 остаются PENDING с названным gap |
| MAC-S6-SCN-01 | финальный визуальный прогон 1440/1920/390/360 на выкаченных байтах (LIVE) |
| MAC-S15-04 | полный набор resilience-сценариев проверяется на B1+B3; до B3 — частично |

### M4C

| Строка | Почему не закрывается сразу |
|---|---|
| MAC-S8-520 | нет реальных local_admin/user/DM owner в нужном наборе (3 админа) → RFL после C2 |
| MAC-S8-524 | негативный local admin/без сессии — тест + доступный 401; реальный local admin может отсутствовать → RFL |
| MAC-S8-506 | реальный 409 двух окон — детерминированный тест; натуральный конфликт — RFL |
| MAC-S10-17, MAC-S15-08, MAC-S4-176 | нужен реальный долгий запрос + отзыв прав; тест на стенде, live — RFL |
| MAC-S8-PREV-01 | зависит от контракта C2; live после выката |
| MAC-S8-LEG-01, MAC-S15-09 | инвентарь/инвариант без удаления; evidence, не UI-приёмка |

Правило: ни одна из этих строк не блокирует B1/B2/B3 и C1; они парковятся как RFL с
`approved_postrelease_wait` только после явного решения Reviewer, а не по умолчанию.

---

## 9. Решения, которые нужны до dispatch

| ID | Решение | Рекомендация PM | Если «нет» |
|---|---|---|---|
| D1 | Аддитивно отдать в `/api/analytics/usage/latest` поля `latency_ms`, `l1_failure_mode`, `l1_finish_reason` из существующего `plan_meta` (DDL 0, read-only) | **Да**, в B2; иначе AC-15/S6-345 честно не закрыть | строки остаются PENDING с gap; M4B не может быть полностью VERIFIED |
| D2 | «Ссылка на полную трассу» для произвольного LLM-вызова | **Нет источника**; принять «Технические детали + correlation_id», строку S6-345 не VERIFIED, отдельный intake не открывать в этом эпике | новый intake на трасс-страницу (вне M4B) |
| D3 | Серверное объяснение «0 намерений vs N публикаций» | **Да**, одна строка `explain`/`domains` в `/api/memory/intel-funnels` (DDL 0) | UI-текст на основе `activity`; S15-02 остаётся PENDING |
| D4 | Семантика пятой ленты «Досье» | **Person-centric проекция** того же endpoint (см. B1); Reviewer принимает, Architect не нужен | 1:1 перенос тикера создаёт дубль с «Фактами» и нарушает AC-16 |
| D5 | M4C: effective Actor+Scope, чтение `perm_overrides`, 409-ревизия, audit | **Architect обязателен** до C2/C3; DDL 0 по умолчанию (хэш-ревизия) | C1 можно делать read-only; C2/C3 без контракта не начинать |

Порядок dispatch: **B1 (2.58.223) → B2 → B3 → Architect M4C → C1 → C2 → C3**. M4B не должен
пересекаться по `web/app.js/index.html/app.css` с другими UI-писателями; M4C — после выката B3.

---

## 10. Источники

- Карта: `plans/features/mod-acl-ux-01/requirements-map.json` (текущий sha256 `283085b8…`),
  `counts_2026_11_20_w2c_deploy`, `current_production_2026_11_20_w2c`;
  `slice_releases[0].live_facts` (3 `bot_admins`), `m21_postdeploy_readonly` (3 чата).
- Design: `plans/features/mod-acl-ux-01/design-m3-2026-11-16.md` §4.7–4.8, §5, §6, §7, §8, §11.
- Граф: `plans/features/mod-acl-ux-01/slice-graph.json` (M4B depends M4A; M4C depends M4B;
  сериализованные `web/app.js`, `web/index.html`, `web/static/app.css`).
- ТЗ владельца: `plans/owner_inputs/2026-11-09-mod-acl-ux-01.md` §5.7, §6.1–6.7, §7.5, §8,
  AC-07/08/10/13–16/18.
- Deployed-факты: `plans/features/mod-acl-ux-01/evidence/m4a/w2c/release-2.58.222/deploy-2.58.222.md`
  (base/rollback `d03027b1`, schema 48, DDL 0, Browser Use limitation, disk/backup).
- Readiness: `plans/features/mod-acl-ux-01/evidence/readiness-2026-11-20.md` (историческая
  точка; её хеш карты устарел после привязки W2c).
- Код 2.58.222: `web/index.html` (14886–16950, 11412–11600), `web/app.js`
  (6584, 9122, 10524–10583, 12702, 12987–13027, 15824, 16537–16566, 21558–21705, 45064–45486),
  `web/static/app.css` (1488–1502, 5325, 6625, 7615), `web/static/execution_graph.js`
  (`normalizeStep`), `web/api/oversight.py:380`, `web/api/oversight_router.py:263/383`,
  `web/api/memory_overview.py:224/250/278`, `web/api/initiative_vitality.py:131/180`,
  `web/api/analytics.py:159/213/301`, `web/api/access.py:152–686`, `web/api/routes.py:3341–3642`,
  `services/initiative_diagnostics.py:173/616/767`, `services/status_service.py:642/1108`,
  `services/usage_events.py:48–78`, `services/experience_diagnostics` (не трогается).
- Тесты/инструменты базы: `tests/js/asap_ui02_status_ribbons_test.js` (утверждает ровно 4 ленты),
  `tests/js/round1024_dossier_feed_test.js`, `tests/js/round1025_f11_status_grid_test.js`,
  `tests/js/evol001_005_widgets_test.js`, `tests/js/soul1_w5_initiative_panel_test.js`,
  `tools/ui_asap8_v63_w3_status_e2e.py` (утверждает 8 `.funnel-cell`),
  `tools/ui_mod_acl_m4_catalog_serve.py`, `tools/ui_cmv_perf_parity.py`,
  `tools/ui_mod_acl_w2c_card_height_e2e.py`.

Проверка базовой линии: на `26b8880c` node-тесты
`asap_ui02_status_ribbons_test.js`, `round1024_dossier_feed_test.js`,
`evol001_005_widgets_test.js`, `soul1_w5_initiative_panel_test.js` — зелёные
(`ASAP-UI02-RIBBONS-OK`, `DOSSIER-FEED-OK`, `EVOL-001-005-OK`, `SOUL1-W5-PANEL-OK`), то есть
RED для B1–B3 должен быть новым, а не «сломанной базой».

---

## 11. Возврат Orchestrator (delta, не изменение карты)

| Поле | Значение |
|---|---|
| Feature | MOD-ACL-UX-01, queue 8, P0, `blocked_by=[]` (по текущему `workflow_state.md`) |
| Следующее реальное действие | dispatch **B1** (Builder UI) от `26b8880c`, ветка `release/mod-acl-m4b1-2.58.223` |
| Priority | M4B — следующий продуктовый шаг эпика; не P0-инцидент; не прерывает queue 1/3/7 |
| blocked_by B1 | нет (M4A-остатки — evidence-only W3/RFL; код M4B от них не зависит) |
| blocked_by B2 | B1 выкачен (общие `app.js/index.html/css`; sequential) + решение D1/D3 (иначе строки с gap) |
| blocked_by B3 | B2 выкачен (та же UI-полоса) |
| blocked_by M4C | B3 выкачен + Architect (D5) по effective/409/audit |
| Open IDs (решения) | D1, D2, D3, D4 (PM-frozen, Reviewer), D5 (Architect) |
| Open rows | M4B 41 PENDING, M4C 28 PENDING; ни одна не VERIFIED этим brief |
| Существующая доказательная база | deploy-2.58.222.md, W2c review r2, node/e2e результаты на `26b8880c` (см. §10) |
| Что НЕ делать | не менять карту/`workflow_state`/`progress_scope` этим brief; не начинать M4C/B2 до выката B1; не расширять write scope молча |

Если Orchestrator не согласен с D4 (person-centric досье), B1 разблокируется только после
явного решения: либо согласиться с проекцией, либо вернуть «1:1 перенос + удаление нижней
копии» с признанием визуального дубля и иным обоснованием AC-16.
