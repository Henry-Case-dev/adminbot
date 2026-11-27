# MOD-ACL-UX-01 — узкий корректив по D1–D6 (2026-11-27)

> **Актуальность:** разделы про **D2** (§1, «записей в журнале») и **D3** (§1/§2, «дефекта нет»)
> устарели — их исправило ревью F1–F3. Действующее состояние и доказательства:
> `corrective-f1f3-2026-11-27.md` (кандидат `5be35bcf5`).

- **Ветка:** `fix/mod-acl-corrective-2.58.258`, база — выложенный `9516c912554bb1062f62a63b6689f418c1cb5425` (2.58.257).
- **Кандидат:** `13fc717c78cd4918e50be816b2c8ad5e05b0fe0e` (push без force, `origin` = тот же SHA).
- **Scope:** `web/app.js`, `web/index.html`, `web/static/app.css`, 5 файлов тестов. `services/**`, карты, `progress_scope.json`, `workflow_state.md` не менялись; деплоя не было; в Telegram ничего не отправлялось.
- **Предмет:** только D1–D6 из приёмки (`acceptance-2026-11-27/index.md`, sha256 `3b827233…`). Соседний UI, 10 непроверенных строк и D3/D6-«фиксы» не расширялись.

## 1. Результат по дефектам

| ID | Строки | Статус | Что сделано |
|---|---|---|---|
| `D1` | `BL-03` | **Исправлено** | `web/index.html`: удалены оба блока `data-workspace-phrase` (страница модуля и экран «Время»); описание остаётся в карточке каталога (`module-card-phrase`). Дословного повтора «каталог ↔ шапка» больше нет. |
| `D2` | `BL-09`, `AC-11` | **Исправлено** | `web/app.js::historyEnvelopeText` + шаблон `[data-overview-history-count]`: счётчик назван тем, чем он является («записей в журнале: N (есть записи / записей нет / функция выключена)»), серверный код `implemented` больше не печатается, перед счётчиком стоит разделитель — склейка «активен» + «уроков: 100» невозможна. |
| `D3` | `BL-11`, `S10-18` | **Не воспроизводится — фикс не нужен** | Тач-цель 22-px tri-state расширена псевдоэлементом `::after { inset: -11px 0 }` до эффективных 44 px; кнопка «Открыть» (24 px) — тем же приёмом. Доказано `elementFromPoint`: на ±10 px от центра попадание идёт в ту же кнопку (`on`), горизонтальные инсеты 0 — соседние кнопки не перекрываются. Визуальная компактность карточки (M4A W2c) сохранена. Инвариант закреплён тестом. |
| `D4` | `S10-18` | **Исправлено** | `web/static/app.css`: `@media (prefers-reduced-motion: reduce) { .spinner { animation: none; } }`. Живая проверка: `animationName === 'none'`, индикатор остаётся видимым статично. |
| `D5` | `BL-04` | **Исправлено** | Чипы осей рендерятся самодостаточными формулировками copy-inventory (`Исполняется`, `Готовность не проверяется`, `Измерение не подтверждено`) без дубля подписи; при `observed=null` состояние модуля больше не утверждает про «работу»: «Включено · измерение не подтверждено» (формулировка оси observed из copy-inventory §5.1). |
| `D6` | `S7-454`, `S17-728` | **Не воспроизводится на выложенной линии — фикс не нужен** | На `9516c9125` уже стоит единый резолвер: `learning_state()` → `chat_params.resolve_param_capability(...)` (GLOBAL — наследуемый дефолт, явный CHAT ON исполняется), `review_enabled()` зависит только от env K1/K3. Ссылки `mca_experience_jobs.py:563-564,600` из приёмки — это **master-дерево**, а не выложенное: коммит `429184f39` (M2) есть в релизной линии и отсутствует в `master`. Регрессионный набор `test_mod_acl_ux_m5b_shared_review.py` (GLOBAL OFF + CHAT ON, CHAT OFF, inert pass, env-оси) + `test_asap8_f5_module_truth.py` — **30 passed**. |

### Правка приёмки (обязательно к учёту)

Приёмка опиралась на `services/mca_experience_jobs.py` из master-дерева (`c553e4ff`) и на высоту DOM-бокса контролов. На выложенном `9516c9125` резолвер уже исправлен, а тач-цель расширена псевдоэлементом. D3 и D6 закрываются **доказательством**, а не кодом; в истории остаётся расхождение линий (master без `429184f39`) — это отдельный lineage-вопрос оркестратора, не дефект продукта.

## 2. RED → GREEN

- **RED (pre-fix tip `9516c9125`)**: `node tests/js/mod_acl_ux_m5c_corrective_test.js` → **18/43 провалов**, каждый называет дефект: D1 (2), D2 (7), D5 (8), D4 (1). Полный вывод — `raw/red-tip-9516c9125-unit.txt`. В том же прогоне инварианты D3/D6 **проходят** — это и есть доказательство «не воспроизводится на tip».
- **GREEN (кандидат)**: тот же файл → `40 checks OK`, `MODACL-CORRECTIVE-UNIT-OK` (`raw/green-unit.txt`).
- Обновлены устаревшие ожидания копирайта в четырёх существующих node-юнитах (не ослаблены, а приведены к исправленному тексту; добавлены проверки отсутствия «работа» при `observed=null`):
  `mod_acl_ux_m4_catalog_test.js` (207 проверок OK), `mod_acl_ux_m4a_w2a_tabs_freshness_test.js` (142 OK), `round1025_f4_module_store_test.js` (MODULE-STORE-OK — этот файл на tip падал), `mod_acl_ux_m4a_w2b_history_test.js` (D2-строки обновлены; см. предсуществующий B3 ниже).

### Живые числа, объясняющие D2 (production, read-only)

| Запрос | Значение |
|---|---|
| `GET /api/memory/lessons?chat_id=-1004482340693&limit=100` | `count=100`, строк 100, статусы `{active, suspended, superseded}` |
| `GET /api/experience/pipeline?chat_id=-1004482340693` | `counters.lessons.active=1`, `applications_total=0` |

То есть «100» — это **все возвращённые строки журнала**, а не «активных уроков». Старый рендер печатал «…· активен» (статус строки) и сразу «уроков: 100 / implemented» — визуально получалось ложное «активен уроков: 100».

## 3. Существующие наборы

| Набор | Результат |
|---|---|
| `tests/js/mod_acl_ux_m5c_corrective_test.js` (новый) | 40 checks OK |
| `tests/js/mod_acl_ux_m4_catalog_test.js` | 207 проверок OK |
| `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | 142 проверки OK |
| `tests/js/round1025_f4_module_store_test.js` | OK (на tip падал) |
| `tests/js/mod_acl_ux_m4a_w2b_history_test.js` | падает на **предсуществующем** `B3 не-админ: ни одного запроса к oversight API` — воспроизведено на чистом tip тем же node id (`raw/pre-existing-w2b-b3.txt`) |
| `pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py` | 30 passed (`raw/green-m5b-f5.txt`) |
| `pytest tests/test_mod_acl_ux_01_m4_catalog.py tests/test_mod_acl_ux_01_m3_module_routes.py tests/test_mod_acl_ux_01_m4_module_params.py` | 18 passed, 1 предсуществующий провал `…m4_module_params.py::test_js_fixture_matches_live_contract` (fixture drift, воспроизведён на tip) |
| `pytest tests/test_webapp_js_unit.py` | 41 passed, 7 предсуществующих провалов (routing_and_scope_guard, round1024_image_key, hotfix7/8/9/10 glass, f7_permsoc_local) — на tip было 8 (включая `round1025_f4_module_store`, который теперь зелёный) |

## 4. Визуальная проверка (реальный backend, без деплоя)

Исправленная сборка отдавалась браузеру через `context.route` (index.html / app.js / app.css из кандидата), все `/api/*` шли в production с owner-`initData` — read-only GET, ни одной записи.

| Проверка | 1440 | 390 | 320 |
|---|---|---|---|
| `[data-workspace-phrase]` | 0 | 0 | 0 |
| чипы | `Настройка: Включено` · `Исполняется` · `Готовность не проверяется` · `Измерение не подтверждено` · `Источник: общая настройка` | то же | то же |
| состояние шапки | `Включено · измерение не подтверждено` | — | — |
| журнал | `Сейчас: записей пока нет · записей в журнале: 0 (записей нет)`; `falseClaim=false`, `implemented=false` | то же | то же |
| горизонтальное переполнение | −15 (скроллбар) | 0 | 0 |
| hit-area tri-state | h=22, ±10 px → `on` | h=22, ±10 → `on` | h=22, ±10 → `on` |
| `prefers-reduced-motion` | `.spinner` → `animationName=none`, `duration=0s` | — | — |

Скриншоты: `shots/before-*` (выложенная сборка) и `shots/after-*` (кандидат). Ограничение: в стенде страница открывалась в GLOBAL-scope (у свежего профиля нет сохранённого чата), поэтому живой ненулевой счётчик (100) не отрисовался — формат с числами 1/100 проверен юнитом на production-контракте, а сами числа зафиксированы выше через API.

## 5. Что можно биндить

- `MAC-S9-BL-03` → D1 (кандидат `13fc717c7`, скриншоты before/after, unit).
- `MAC-S9-BL-09`, `MAC-AC-11` → D2 (причина с production-числами, unit 1 vs 100, живой рендер без ложного утверждения).
- `MAC-S9-BL-04` → D5 (чипы/состояние, unit + скриншоты).
- `MAC-S10-18` (reduced motion) → D4; (тач-часть и `BL-11`) → **доказано, что дефекта нет** (эффективная hit-area ≥44), нужен только ре-ревью этого доказательства.
- `MAC-S7-454`, `MAC-S17-728` → **доказано, что резолвер на выложенной линии соответствует design-m3:654** (30 passed); требуется ре-ревью плюс решение по lineage master↔release.

## 6. Ограничения

1. Деплоя не было: визуальная проверка — исправленная статика + production API через перехват, не выложенный артефакт.
2. Живой ненулевой счётчик журнала в стенде не отрисован (GLOBAL-scope); числа контракта сняты отдельно.
3. `D3` мерялся `elementFromPoint` (эффективная площадь), не реальным пальцем; keyboard overlay на устройстве недоступен.
4. `D6` проверен на выложенном коде + существующими тестами; живой сценарий GLOBAL OFF + CHAT ON требует записи настроек и остаётся непроверяемым read-only.
5. Предсуществующие провалы перечислены выше и не исправлялись (вне scope).

## 7. Воспроизведение

```bash
git checkout fix/mod-acl-corrective-2.58.258
node tests/js/mod_acl_ux_m5c_corrective_test.js          # 40 checks OK
node tests/js/mod_acl_ux_m4_catalog_test.js              # 207 OK
pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q   # 30 passed
# RED: git stash push -- web/ services/ && node tests/js/mod_acl_ux_m5c_corrective_test.js
```

Манифест: `sha256.txt`.
