# M4B B3 review-r1 — addendum (focused B3-R1-01 re-review)

- Дата: 2026-11-21. Reviewed tip: 237bf6103d03cb603ca6e02b634c374431ef8654 (parent 933ffc4e2, base 1cc019ad55bd26f465353ba97588cfc28ead859b).
- Исходный артефакт: review-r1.md (master d5b5cfa78); этот addendum заменяет его вердикт для 237bf6103, история NEEDS_FIXES сохраняется.
- Проверялся только seam B3-R1-01 (lessons empty-state) + EB-1 (title/aria). Продукт/тесты/карта/progress_scope/workflow_state не редактировались; deploy/SSH/прод/БД/LLM не вызывались.

## Вердикт

APPROVED_FOR_RELEASE_PREPARATION. Исходный блокер B3-R1-01 закрыт: при 503/loading/idle дорожка «Уроки» не утверждает «Уроков пока нет»; last success выводится из experienceLessonsAt; «Уроков пока нет» остаётся только после успешного пустого ответа. EB-1 закрыт title/aria (полный timestamp доступен AT; шрифтовая обрезка на 360/390 сохранена и не является блокером). Новых блокеров нет. SCN-01 остаётся READY_FOR_LIVE/RFL, не VERIFIED.

## JSON verdict

{
  "schema": "m4b-b3-review-r1-addendum",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_tip": "237bf6103d03cb603ca6e02b634c374431ef8654",
  "parent_tip": "933ffc4e26ff1855794c39bef3688fa0b0627175",
  "base_commit": "1cc019ad55bd26f465353ba97588cfc28ead859b",
  "original_finding": "B3-R1-01",
  "original_finding_status": "resolved",
  "scope": {
    "delta_files": ["web/app.js", "web/index.html", "tests/js/m4b3_experience_feed_test.js", "tools/ui_mod_acl_m4b3_status_e2e.py"],
    "css_services_config_handlers_api_changed": false,
    "ddl": 0,
    "new_flags_or_routes": 0,
    "app_version": "2.58.226 (не менялся)"
  },
  "checks": [
    {"id": "delta", "result": "4 файла только seam; CSS/services/config/handlers/API — пусто; DDL/флаги/маршруты — пусто; APP_VERSION 2.58.226"},
    {"id": "node-syntax", "result": "node --check web/app.js exit 0"},
    {"id": "node-tests", "result": "12/12 exit 0; §8b 6 подкейсов + мутация"},
    {"id": "pytest", "result": "focused 6 файлов: 65 passed, 1 warning"},
    {"id": "e2e-b3", "result": "B3 131/131 M4B-B3-STATUS-E2E-OK; served app.js=37fd2f0c…, index.html=d3e3d2b0…, app.css=b6675a10…; snapshot synthetic_stub 9573eeb7…; 8 screenshots; console clean"},
    {"id": "e2e-b1-b2", "result": "B1 138/0; B2 92/0"},
    {"id": "b3-states", "result": "lesson_503=unavailable; lesson_loading=loading; lesson_empty=empty; lesson_after_ok=unavailable + last success; все lesson_* чеки true"},
    {"id": "mutation", "result": "temp copy: unavailable title -> «Уроков пока нет»; node test упал ERR_ASSERTION actual 'Уроков пока нет' expected 'Состояние уроков неизвестно' — мутация ловится"},
    {"id": "browser-use", "result": "503: «Состояние уроков неизвестно — уроки недоступны … успешных ответов … ещё не было — это не «уроков нет»»; loading: «Уроки загружаются… — идёт запрос … последний успешный ответ … ещё не было»; empty: «Уроков пока нет — активных или проверенных уроков нет — это не ошибка»; EB-1 360 title=«14.10.2026, 01:55:00», aria=«Последнее обновление: 14.10.2026, 01:55:00» (clipped 147/119 остаётся, AT получает полное)"},
    {"id": "all-mode", "result": "all+unavailable: partial_unavailable/«Состояние ленты неизвестно» + last success (тест e); all+loading: title «Состояние ленты неизвестно», reason experience-причина (не «Уроков пока нет»); all+idle: experience-only title; ложного «Уроков пока нет» нет"}
  ],
  "nonblocking": [
    {"id": "B3-R1-NB1", "status": "closed", "note": "title/aria полного timestamp добавлены (EB-1); font clipping 360/390 остаётся документированной ограниченностью"},
    {"id": "B3-R1-NB2", "status": "backlog", "note": "«Убеждения» — глобальный beliefs_active, facts/expired — chat-scope; подписи scope нет"},
    {"id": "B3-R1-NB3", "status": "backlog", "note": "окно #record для experience/lesson показывает нерелевантные graph_facts-поля «нет данных» и raw applied"},
    {"id": "B3-R1-NB4", "status": "backlog", "note": "e2e-report.screenshots перечисляет 8 файлов; остальные state-скриншоты не связаны явно; SCN-01 RFL"},
    {"id": "B3-R1-NB5", "status": "backlog / not a blocker", "note": "all+loading не выводит last success и использует experience-причину; title «Состояние ленты неизвестно» честный; transient"}
  ],
  "limitations": [
    "Живая TMA-сессия и натуральный 503 не создавались; served-байты + TMA stub + детерминированные стабы.",
    "Production-derived snapshot не снимался; SCN-01 — READY_FOR_LIVE/RFL, не VERIFIED.",
    "NB-2/NB-3/NB-4 остаются backlog; NB-1 закрыт только доступностью полного значения.",
    "Широкий sweep 3033/40 полностью не перепрогонялся; focused-наборы выполнены.",
    "Никаких production/SSH/DB/LLM действий, деплоя, правок продукта/тестов/карты/progress_scope/workflow_state не выполнялось."
  ],
  "row_disposition": {
    "verified_now": [],
    "candidate_bound_review": ["MAC-S6-308", "MAC-S6-MEM-01", "MAC-S6-REST-01", "MAC-S7-FEED-04", "MAC-S7-FEED-01", "MAC-S7-FEED-02", "MAC-S7-FEED-03", "MAC-AC-18", "MAC-S6-311", "MAC-S6-310", "MAC-S15-04", "MAC-S15-05", "MAC-S15-07", "MAC-S15-11"],
    "ready_for_live_rfl": ["MAC-S6-SCN-01"],
    "pending_d2": ["MAC-S6-345", "MAC-AC-15"],
    "rfl_untouched": ["MAC-S6-307", "MAC-S15-03", "MAC-S6-FEED-03", "MAC-S6-346"],
    "note": "14 строк — candidate-bound REVIEW (не VERIFIED до deploy); SCN-01 — READY_FOR_LIVE/RFL; D2 — PENDING; 4 RFL не тронуты."
  },
  "release_recommendation": {
    "prepare_2_58_228": true,
    "reason": "B3-R1-01 resolved; EB-1 closed; focused suites green; no new blockers.",
    "deploy_now": false,
    "after_release": "После фактического deploy — production-bound evidence и привязка 14 строк; SCN-01 остаётся RFL; VERIFIED только по deploy evidence."
  }
}

## 1. Что проверено

- Исходный блокер: 503 lessons теперь unavailable/«Состояние уроков неизвестно» + ошибка + experienceLessonsAt; loading -> «Уроки загружаются…»; idle -> «Уроки ещё не загружались»; empty -> «Уроков пока нет» только после loaded && !error; all unavailable -> «Состояние ленты неизвестно» + last success.
- Last success: _lessonsFeedStateOf читает experienceLessonsAt (ms) и выводит «последний успешный ответ ленты уроков: …» / «успешных ответов ленты уроков ещё не было»; e2e lesson_after_ok и Browser Use lesson503 подтверждают.
- EB-1: web/index.html добавил title на значение и aria-label на карточку; Browser Use 360 title/aria содержат полное «14.10.2026, 01:55:00»; визуальная обрезка 147/119 остаётся, AT получает полное значение.
- Тесты: §8b — 6 разных состояний (unavailable/loading/empty-ok/idle/all-unavailable/global-503) и мутация; мутация «вернуть Уроков пока нет при ошибке» падает на actual/expected; e2e 131 включает lesson_503, lesson_loading, lesson_empty, lesson_after_ok; B1/B2 зелёные.
- All: all+unavailable — unknown + last success; all+loading — title unknown, reason experience-причина (не «Уроков пока нет»); all+idle — experience-only title; новых ложных «Уроков пока нет» нет.

## 2. Что осталось

- SCN-01: READY_FOR_LIVE/RFL, не VERIFIED; production-derived snapshot/TMA не снимались.
- D2: MAC-S6-345, MAC-AC-15 — PENDING; не в этом фиксе.
- RFL: MAC-S6-307, MAC-S15-03, MAC-S6-FEED-03, MAC-S6-346 — не тронуты.
- Backlog: NB-2 (смешанный scope убеждений), NB-3 (лишние поля в #record), NB-4 (screenshot binding), NB-5 (all+loading reason/last success — transient, не блокер).
- VERIFIED: ни одна строка не VERIFIED до фактического deploy; 14 строк — candidate-bound REVIEW.

## 3. Релиз

2.58.228 можно готовить к release preparation: исходный блокер закрыт, B3 131/131, B1 138/0, B2 92/0, node 12/12, pytest 65/0; новых блокеров нет. Deploy в этом ревью не выполнялся; SCN-01 остаётся RFL; продукт/тесты/карта не менялись.

## 4. Ограничения

- Все состояния — served-байты кандидата + TMA stub + детерминированные API-стабы; живая TMA/натуральный 503 не создавались.
- Production-derived snapshot не снимался; SSH/прод/БД/LLM не вызывались.
- NB-2/NB-3/NB-4 остаются backlog; NB-1 закрыт только доступностью полного значения, не mobile-раскладкой.
- Артефакт — только этот addendum (исторический review-r1.md не переписывался).
