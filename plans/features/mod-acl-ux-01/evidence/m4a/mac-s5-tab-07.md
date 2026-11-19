# MAC-S5-TAB-07 — «Расширенные»: guard и подпись (2.58.220)

| Поле | Значение |
|---|---|
| Строка | `MAC-S5-TAB-07` (M4A) |
| Acceptance (verbatim) | «Расширенные: только реальные технические настройки с объяснением воздействия и внятной группировкой.» |
| Дата | 2026-11-20 |
| База/выкат | `d03027b1` (2.58.220, content `8e05e9a4`, schema 48, DDL 0) |
| Тестовый коммит | `c6514c26c` (e2e + node guard; product-код не менялся) |
| Артефакт прогона | `w2b-evidence/w2b-evidence-run.json`, flows `w2b_tab07_*` |
| Вердикт | **evidence produced** (не VERIFIED; статус карты не менялся) |

## 1. Guard: зона ⇔ видимый advanced-параметр

Node-тест `tests/js/mod_acl_ux_m4a_w2b_evidence_guard_test.js` (**27 проверок**,
exit 0) на реальном `web/app.js`:

- `itemAdvanced` истинно только для `progressive_level === 'advanced'`;
  параметр без уровня и `basic` в advanced не попадают;
- `advancedItems(grp)` считает **только видимые** advanced: скрытый ролью
  `x.hidden_role` исключён; группа только из скрытого advanced даёт `[]`;
- `basicItems(grp)` не смешивает advanced и скрытые;
- статический шаблон `web/index.html` содержит ровно guard
  `v-if="advancedItems(grp).length > 0"` и счётчик
  `({{ advancedItems(grp).length }})`; статического пустого `(0)` нет.

E2E на `d03027b1`:

| Проба | Наблюдение |
|---|---|
| `#/modules/search/limits` | `limits_search` advanced: подпись `Расширенные системные (1)`, ключ `limits.search_context_messages`, зона раскрывается |
| `#/modules/search/settings` | группа `flags_module_search` без advanced — `details.advanced` не рендерится |
| тот же маршрут, advanced-ключ удалён из `/api/config` | зоны нет, `(0)` нет — скрытый/неприсланный параметр не считается |
| `#/modules/summary/limits` | `limits_summary`: `Расширенные системные (3)`, ровно 3 advanced-ключа |
| все модульные вкладки прогона | вторая подпись «Расширенные настройки» не встречается |

Скриншот: `w2b-evidence/w2b-tab07-advanced-1440.png`.

## 2. Код (d03027b1)

- `web/app.js` 29454–29476 — `itemAdvanced` / `basicItems` / `advancedItems`;
- `web/app.js` 36564–36566 — `isAdminIdHidden` (единственный клиентский
  hidden-фильтр; серверные hidden просто не приходят в `configItems`);
- `web/index.html` 8017–8028 — generic-зона модульной вкладки: `v-if` по
  `advancedItems(grp).length > 0`, заголовок «Расширенные системные» и счётчик
  из того же предиката; 7632–7635 — комментарий/поведение «скрытые не
  рендерятся»;
- `web/index.html` 8520 — отдельная подпись «Расширенные настройки» в
  кастомном блоке вне generic-вкладок модулей; нормализация этой косметики
  остаётся W2c-полировкой (бриф W2b §4 разрешал перенос), на acceptance
  «внятная группировка» не влияет.

## 3. Проверки

| Команда | Результат |
|---|---|
| `node tests/js/mod_acl_ux_m4a_w2b_evidence_guard_test.js` | **27 проверок**, exit 0 |
| `python tools/ui_mod_acl_m4_catalog_e2e.py` | `M4A-CATALOG-E2E OK`, failures=0; `w2b_tab07_search/hidden` |
| `node tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | 141 проверка, exit 0 (регресс W2a) |
| `pytest ... test_mod_acl_ux_01_m4_module_params.py` | 19 passed, exit 0 |
| mandatory-386 | 386 passed, exit 0 |

## 4. Границы

- «Скрытый» в e2e смоделирован отсутствием параметра в `/api/config`
  (серверный hidden/роль), а не CSS-скрытием; именно это и есть контракт
  «hidden не считается».
- Живой TMA и реальные роли — W3 (`MAC-S10-16`); product-код, API, схема,
  флаги и карта не менялись; VERIFIED не заявлен.
