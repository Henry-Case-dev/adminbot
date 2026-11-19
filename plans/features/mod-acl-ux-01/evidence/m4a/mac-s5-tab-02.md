# MAC-S5-TAB-02 — «Основные настройки»: evidence на 2.58.220

| Поле | Значение |
|---|---|
| Строка | `MAC-S5-TAB-02` (M4A) |
| Acceptance (verbatim) | «Основные настройки: живые поля каталога по смыслу, effective-source там, где нужно, явное сохранение.» |
| Дата | 2026-11-20 |
| База/выкат | `d03027b1` (2.58.220, content `8e05e9a4`, schema 48, DDL 0) |
| Тестовый коммит | `c6514c26c` — e2e + node guard (product-код не менялся) |
| Артефакт прогона | `w2b-evidence/w2b-evidence-run.json`, flow `w2b_tab02_settings` |
| Вердикт | **evidence produced** (не VERIFIED; статус карты не менялся) |

## 1. Наблюдаемый результат

Прогон `#/modules/embeddings/settings`, 1440×900, chat scope, реальные
`web/index.html`/`web/app.js` из `d03027b1`:

- вкладки ровно `['overview','settings']`; «Основные настройки» активна;
- две реальные группы каталога в порядке каталога:
  `keys_llm` «Основная нейросеть» — **9** полей,
  `models_embeddings` «Отпечатки текста и длина» — **16**; итого **25**;
- поиск по параметру `embedding_dim` сужает набор до **1** поля, без пустого блока;
- пустой панели нет (`[data-empty-tab]` отсутствует);
- секреты — компонент `.secret-field`: **8** полей с
  `data-secret-configured="1"`, маска `••••••••0000` и `••••••••7A9F`;
  сырого ключа в DOM нет;
- effective-source показан там, где применимо: в chat scope одновременно
  присутствуют «Источник: заводское значение (наследование)» и
  «Источник: настройки чата» (payload с `source=default` / `source=chat`);
- явное сохранение: generic-поля пишут на `change`
  (`web/index.html` 7703–7705, 8057–8059; select 7758–7760), блочные формы —
  кнопкой «Сохранить» (5163–5168). Dirty/409-механика — отдельная строка
  `MAC-S5-SAVE-01` и здесь повторно не присваивается.

Скриншоты: `w2b-evidence/w2b-tab02-settings-full-1440.png` (25 полей),
`w2b-evidence/w2b-tab02-settings-1440.png` (поиск `embedding_dim` → 1).

## 2. Код (d03027b1)

- `web/app.js` 26474–26501 — `_workspaceGroupsFor` (реальные группы вкладки);
- `web/app.js` 26541–26589 — `workspaceTabHasContent`, включая `settings`;
- `web/app.js` 18839–18866 — `configSourceLabel`/`configSourceTitle`
  (chat/global/default, без догадки UI);
- `web/app.js` 29454–29476 — `itemAdvanced`/`basicItems`/`advancedItems`;
- `web/index.html` 5701–5708 — поиск; 7594–7638 — карточка группы;
  7738–7752 — `secret-field`; 8017–8028 — зона advanced;
- `services/param_catalog.py` — `GROUPS` `keys_llm`/`models_embeddings`,
  `TAB_RULES` `mod_embeddings`.

## 3. Проверки

| Команда | Результат |
|---|---|
| `python tools/ui_mod_acl_m4_catalog_e2e.py` | `M4A-CATALOG-E2E OK`, failures=0; flow `w2b_tab02_settings` |
| `node tests/js/mod_acl_ux_m4_module_params_test.js` | 64 проверки, exit 0 |
| `node tests/js/mod_acl_ux_m4_catalog_test.js` | 207 проверок, exit 0 |
| `pytest ... test_mod_acl_ux_01_m4_*` | 19 passed, exit 0 |
| mandatory-386 (24 файла 2.58.220) | 386 passed, exit 0 |

## 4. Границы

- Прогон — Playwright на точном checkout; Browser Use недоступен
  (`browse` relay `paired-offline`), живой TMA не заявляется.
- Синтетическими остаются только значения/состояния, не вёрстка: каталог,
  группы, права и `param_catalog` — реальные. «Явное сохранение» в части
  dirty/409 относится к `MAC-S5-SAVE-01`; здесь доказан состав полей, групп,
  поиска, источника и маскирования.
- Product-код, API, схема, флаги и `requirements-map.json` не менялись;
  `MAC-S5-TAB-02` не переведена в VERIFIED.
