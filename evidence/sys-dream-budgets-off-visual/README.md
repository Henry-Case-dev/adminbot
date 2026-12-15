# SYS-DREAM-BUDGETS-OFF-01 — визуальная перепроверка (non-author executor)

Не-авторский исполнитель визуальных доказательств. Проверялся точный
продуктовый кандидат **`9c8c3b0cef549394ef7dd810a56a2fd282f51055`**
(tree `16e9257973cf46e34ffc24223c849de3a4bc19ac`), база
`03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`.

Работа выполнена только в
`/scratch/worktrees/b09e23f3a1543f6e/SYS-DREAM-BUDGETS-OFF-VISUAL` на ветке
`evidence/sys-dream-budgets-off-visual` (HEAD
`4bd2402764cdf12a5be5836222e14d537a2fbb90` = кандидат + предыдущий пакет
`evidence/sys-dream-budgets-off-01/**`). Изменены только новые файлы
`evidence/sys-dream-budgets-off-visual/**`. Продуктовый код, тесты, workflow,
production, версия и `AGENTS.md` не изменялись. Точная привязка — в
`identity.json` и `checks/identity.txt`.

Зарегистрированный visual_scope: **«Админка: диагностика сна и памяти —
человекочитаемый статус пропуска «сон выключен для этого чата» и связанные
состояния»**.

## Стенд и границы

Поднят локальный изолированный HTTP-стенд (`scripts/stand_server.py`): он
отдаёт **реальные файлы кандидата** `web/index.html`, `web/app.js`,
`web/static/*` из этого worktree (sha256 совпадает с git-блобом кандидата) и
синтетические JSON-ответы только на границе `/api/*`. База/PG, Telegram,
LLM и production не подключались; внешние эффекты и секреты отсутствуют.
Сценарии фиксированы по портам (47981–47985), все ответы стенда — 200
(`raw/stand-requests-summary.json`).

Сценарии `web/app.js` (4 карты подписей: `DREAM_STATUS_LABELS` /
`dreamStatusLabel`, `oversightDeepReasonLabel`, `emptyReasonLabel`,
`lastAttemptLabel`):

- `gate_disabled` — новый статус автопропуска по выключенному фича-гейту:
  карточка «Сон / Глубокий сон», пустые ленты «Убеждения», «Парадигмы»,
  «Эволюция характера», обзор и журнал модуля «Сон»;
- `gate_reason` — причина пустого состояния `paradigms_reason=gate_disabled`
  без последней попытки (fallback `emptyReasonLabel`);
- `budget_skip` — настоящий бюджетный пропуск (`budget_skip`), чтобы
  проверить правдивость подписей и отсутствие подмены на «сон выключен»;
- `legacy_origin` — историческая строка `skipped/budget_skip` с
  `cluster_id IS NULL` рядом с настоящим `budget_skip` (cluster_id=77) и
  новым `gate_disabled`;
- `all_statuses` — все 15 известных статусов + неизвестный `some_new_code`,
  длинное название чата (проверка переносов/адаптивности), фильтр статусов.

## Итог

| Поверхность | Инструмент | Проверки | PNG | Результат |
|---|---|---:|---:|---|
| Админка (локальный стенд) | Playwright Chromium | 868: 867 pass / 1 residual | 28 | PASS по подписям; 1 остаточный дефект вёрстки |
| Админка (локальный стенд) | независимый MCP Browser Use `browser_exec` (свой Chromium, отдельная CDP-вкладка, не Playwright) | 618: 617 pass / 1 residual | 28 | PASS по подписям; тот же 1 остаточный дефект |
| Методы подписей `app.js` | Chromium-контекст кандидата | 40 / 40 | — | PASS |

Всего **1526 проверок**, **56 PNG**. Подтверждённых дефектов, внесённых
кандидатом, не обнаружено. Найден один **остаточный адаптивный дефект
существующего компонента** (не внесён кандидатом): на 320×640 в
`#/modules/sleep/history` при длинном варианте в фильтре статусов
`<select id="module-history-filter">` шире карточки (352px против 304px) и
обрезается справа. Подробно — `RESULT.md`; это не блокирует вывод о
проверяемых подписях, но честно фиксируется как остаточный дефект.

## Что подтверждено

- `gate_disabled` везде отображается по-русски «сон выключен для этого
  чата», а не enum-ключом: в результате глубокого сна, причинах пустых
  лент, «Сейчас»/строках обзора и журнала модуля «Сон», опции фильтра; в
  основном тексте нет `gate_disabled`.
- `budget_skip` правдив и отличим: «пропущено по бюджету» (последняя
  попытка), «пропущено: дневной лимит» (журнал), «дневной бюджет фоновых
  задач исчерпан» (пустое состояние); нигде не подменён на «сон выключен».
- `legacy_origin`: историческая строка `budget_skip` с `cluster_id IS NULL`
  не выдаётся за новый `gate_disabled` (подпись остаётся
  «пропущено: дневной лимит»); различие origin в UI не показывается —
  отдельное наблюдение O-1.
- Остальные 14 известных статусов и неизвестный код (`some_new_code` — по
  контракту честный raw) отрисовываются без регрессии; `ok` не показывает
  лишнюю причину.
- Вёрстка проверена на 1280×900, 390×844, 320×640 в обоих драйверах:
  подписи видимы, внутри контейнеров/вьюпорта, без обрезки/перекрытий;
  длинное название чата не даёт горизонтального скролла страницы.
- Клавиатура/доступность: мобильные вкладки «Мониторинг Интеллекта» —
  `role=tablist`, `aria-selected`, `tabindex`, переключение ArrowRight с
  переносом фокуса; у кнопок обновления есть `aria-label`; у фильтра есть
  связанная подпись «Статус:»; подпись статуса — текст, а не только цвет.
- Ошибок консоли/страницы в сценариях не зафиксировано; все запросы стенда
  — 200.

## Состав пакета

- `README.md`, `RESULT.md` — описание и результаты/наблюдения.
- `identity.json`, `checks/identity.txt` — привязка candidate/tree/base/HEAD,
  sha256 UI-файлов, diff `web/app.js` base→candidate.
- `checks/playwright.txt`, `checks/browseruse.txt`,
  `checks/label-methods.txt` — сводки прогонов.
- `json/playwright_checks.json`, `json/playwright_captures.json`,
  `json/browseruse_checks.json`, `json/browseruse_captures.json` — проверки и
  снятые состояния DOM/геометрии (по драйверам).
- `png/playwright-*.png` (28), `png/browseruse-*.png` (28) — свежие
  скриншоты 1280×900 / 390×844 / 320×640.
- `raw/stand-meta.json`, `raw/stand-requests-summary.json`,
  `raw/app-js-diff-base-candidate.patch`, `raw/label-methods.json`.
- `scripts/` — воспроизводимый стенд и проверки.

## Воспроизведение

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/SYS-DREAM-BUDGETS-OFF-VISUAL
PY=/scratch/oc-abvenv312/bin/python
mkdir -p /tmp/opencode/sys-dream-budgets-off-visual
$PY evidence/sys-dream-budgets-off-visual/scripts/stand_server.py --all \
  --meta /tmp/opencode/sys-dream-budgets-off-visual/meta.json \
  --log /tmp/opencode/sys-dream-budgets-off-visual/requests.jsonl &
# дождаться READY строк; затем:
$PY evidence/sys-dream-budgets-off-visual/scripts/playwright_checks.py \
  --meta /tmp/opencode/sys-dream-budgets-off-visual/meta.json \
  --out evidence/sys-dream-budgets-off-visual
# Browser Use (в MCP browser_exec):
#   os.environ['BU_META']='/tmp/opencode/sys-dream-budgets-off-visual/meta.json'
#   os.environ['BU_OUT']='.../evidence/sys-dream-budgets-off-visual'
#   exec(open('.../scripts/browseruse_checks.py').read())
$PY evidence/sys-dream-budgets-off-visual/scripts/label_methods_probe.py
$PY evidence/sys-dream-budgets-off-visual/scripts/record_identity.py
sha256sum -c SHA256SUMS
```

## Честные ограничения

- Это **локальный изолированный стенд**, а не production: реальные
  авторизация админки, API/PG, Telegram-клиент/WebView и LLM не
  проверялись; production не разворачивался и не изменялся.
- Проверка охватывает зарегистрированный visual_scope и затронутые
  поверхности/состояния; ландшафт, планшет и fullscreen-режим отдельно не
  прогонялись.
- `oversightDeepReasonLabel` в текущем `web/index.html` не используется
  шаблоном; проверен прямым вызовом в Chromium-контексте кандидата
  (`checks/label-methods.txt`), а не как видимая панель.
- Итогового одобрения (approval) не выносится; workflow-задача не
  изменялась и не закрывалась.
