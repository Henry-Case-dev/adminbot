# MAC-S5-TAB-03 — «Промпты»: evidence на 2.58.220

| Поле | Значение |
|---|---|
| Строка | `MAC-S5-TAB-03` (M4A) |
| Acceptance (verbatim) | «Промпты: список реальных промптов, текущая ревизия, редактор, единая история версий, сравнение, восстановление и права.» |
| Дата | 2026-11-20 |
| База/выкат | `d03027b1` (2.58.220, content `8e05e9a4`, schema 48, DDL 0) |
| Тестовый коммит | `c6514c26c` (e2e + node guard; product-код не менялся) |
| Артефакт прогона | `w2b-evidence/w2b-evidence-run.json`, flows `w2b_tab03_*` |
| Вердикт | **evidence produced** (не VERIFIED; статус карты не менялся) |

## 1. Наблюдаемый результат

Прогон `#/modules/search/prompts`, 1440×900, реальные ассеты `d03027b1`:

- список: `[data-prompt-tree]` содержит **реальный** ключ каталога
  `prompts.search_system_prompt` (из `param_catalog.REGISTRY`, не копия);
- редактор: `[data-prompt-editor]` + `[data-prompt-textarea]`;
- текущая ревизия: `[data-pv-state]` = «Действует глобальная версия ·
  наследуется чатом», `[data-pv-history-count]` = **2**;
- единая история: `[data-prompt-history-toggle]` открывает панель
  `[data-pv-panel]`; в списке ровно `rev-2` («Действует») и `rev-1`;
- выбор `rev-1` открывает экран деталей, дословный текст
  `[data-pv-view-body]` = «РЕВИЗИЯ ТЕКСТА»;
- сравнение: `[data-pv-row-compare]` → `[data-prompt-history-diff]`
  с `-old prompt` и `+new prompt`;
- восстановление: `[data-pv-row-activate]` («Применить») отправляет
  `POST /api/prompts/prompts.search_system_prompt/activate` с `revision_id=rev-1`;
  ответ подтверждён `[data-prompt-history-result]` = «Сервер подтвердил…»,
  после перечитывания `rev-1` помечена «Действует»;
- права: во втором контексте (роль с `sections=["flags"]`, без права
  редактирования промптов) видны `[data-pv-readonly]` = «Только чтение: у вашей
  роли нет права редактировать этот промпт», `textarea.readOnly=true`,
  `[data-pv-save].disabled=true`.

Скриншоты: `w2b-evidence/w2b-tab03-prompts-1440.png`,
`w2b-evidence/w2b-tab03-history-1440.png`,
`w2b-evidence/w2b-tab03-diff-1440.png`,
`w2b-evidence/w2b-tab03-readonly-1440.png`.

## 2. Код (d03027b1)

- `web/index.html` 5227–5424 — master-detail «Промпты»: дерево, редактор,
  `prompt-version-card`, метаданные и права;
- `web/index.html` 18573–19056 — шаблон `prompt-version-card`: ревизии,
  «Сейчас действует», diff, «Применить», «Вернуть исходную из кода»,
  read-only причина;
- `web/app.js` 42902+ — компонент версий; 43607–43738 — подписи/активная
  ревизия/причины; 43833–43878 — сравнение; 43939–43980 — активация;
- `web/api/routes.py` 6061–6144 — `GET /api/prompts/{key}/versions`
  (ревизии/активации/capabilities/права), 6147–6200 — activate,
  5961–5985 — `/source`; тот же журнал используется и в библиотеке промптов.

## 3. Проверки

| Команда | Результат |
|---|---|
| `python tools/ui_mod_acl_m4_catalog_e2e.py` | `M4A-CATALOG-E2E OK`, failures=0; `w2b_tab03_prompts/history/diff/apply/readonly` |
| `node tests/js/mod_acl_ux_m4a_w2b_history_test.js` | 356 проверок, exit 0 |
| `pytest ... test_mod_acl_ux_01_m3_module_routes.py` и M4/M4A-набор | 19 passed, exit 0 |
| mandatory-386 | 386 passed, exit 0 |

## 4. Границы

- Ответы `/versions`, `/source`, `/diff`, `/activate` — синтетические по форме
  реального контракта: проверяется поведение **UI** и отправляемые запросы, а
  не наличие ревизий в production-БД. Живой TMA/403-матрица — W3
  (`MAC-S10-16`), не эта строка.
- «Права» доказаны UI-состоянием read-only; серверное принуждение
  (`can_read=false` не отдаёт данные) — `MAC-S2-84`/W3.
- Восстановление проверено через «Применить» сохранённую ревизию; кнопка
  «Вернуть исходную из кода» присутствует и использует существующий
  `/factory/restore` (в этом прогоне не нажималась, чтобы не смешивать два
  восстановления в одном synthetic state).
- Product-код, API, схема, флаги и карта не менялись; VERIFIED не заявлен.
