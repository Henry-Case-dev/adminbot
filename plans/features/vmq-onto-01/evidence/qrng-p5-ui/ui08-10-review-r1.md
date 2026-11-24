# QRNG UI-08..10 — независимое ревью R1 (2026-11-25)

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": {
    "branch": "feat/qrng-ux-2026-11-25",
    "product_commit": "1871b40d4e729c62bdb814ba6474742bcabe39e6",
    "evidence_tip": "80b1f673e8d89ed546e33859bdd904099817d51f",
    "base": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6 (2.58.243)",
    "worktree": "C:/Users/main/.config/opencode/WorkspaceData/worktrees/c742e4de9e92c489/vmq-onto-01-3689dd92710d-89c834ad"
  },
  "covered_ids": ["QAN-REC-UI-08", "QAN-REC-UI-09", "QAN-REC-UI-10"],
  "rows": {
    "QAN-REC-UI-08": {
      "verdict": "PASS",
      "note": "Структура основного экрана и перенос технических представлений в закрытые details подтверждены."
    },
    "QAN-REC-UI-09": {
      "verdict": "FAIL",
      "blocking_findings": ["F-UI0810-R1-01", "F-UI0810-R1-02"],
      "note": "Наследование/отключение/пустой резерв/ключ≠проверка в целом различаются, но явный сохранённый порядок при наследуемом primary молча не действует, а причина переключения противоречит состоянию фактического провайдера."
    },
    "QAN-REC-UI-10": {
      "verdict": "PARTIAL",
      "note": "Компактность, закрытые details, 390/320 без горизонтального overflow и отсутствие дублирующих карточек подтверждены; сценарий владельца не проходит без внутренних кодов из-за F-UI0810-R1-01/02, а проверка keys_expand_zero_network тавтологична (F-UI0810-R1-04)."
    }
  },
  "findings": [
    {
      "finding_id": "F-UI0810-R1-01",
      "severity": "high",
      "disposition": "IN_SCOPE",
      "blocking": true,
      "source": "QAN-REC-UI-09; owner input §5, строка 119 (явное решение не подменяется заводской цепочкой молча)",
      "reproduction": "status: primary_setting_state=absent, primary_setting_raw='', fallback_order_raw=['lfdr','anu'], fallback_order_state=set, effective_order=['ibm_quantum','anu','lfdr'], effective_provider=anu. DOM/рендер 1440 и 390.",
      "expected": "Либо сохранённый порядок реально действует (например, при сохранении резерва фиксируется явный primary), либо основной экран прямо говорит, что при наследуемом primary действует заводская цепочка (как уже сделано для пустого резерва).",
      "actual": "Резервные источники показаны в сохранённом порядке LfDR→ANU, бейдж «сохранено вручную», подпись «Сохранён ваш порядок резерва.»; действующий порядок ANU→LfDR виден только в раскрытой «Диагностике». Backend: build_effective_order(None, ['lfdr','anu'], True) == ('ibm_quantum','anu','lfdr'); saveRandomFallbackOrder отправляет только random.fallback_order, primary не фиксируется.",
      "evidence": "временные артефакты ревью (не коммитились): probe2-cand-reorder.json, probe-cand-reorder-1440x900.jpg; mainText 1440; services/mca_random_source.py:4526-4596; web/app.js:32981-33360; web/index.html:7356-7468"
    },
    {
      "finding_id": "F-UI0810-R1-02",
      "severity": "high",
      "disposition": "IN_SCOPE",
      "blocking": true,
      "source": "QAN-REC-UI-09; owner input §5, строка 123 (устранить противоречия «действует / не проверено» и т.п.)",
      "reproduction": "Штатный mock: primary=IBM (unconfigured), effective=ANU, last_fallback_reason=provider_unconfigured. Открыть 1440 и 390.",
      "expected": "Причина переключения атрибутирована источнику: например «переключение: IBM Quantum не настроен», чтобы не читалась как состояние фактического ANU.",
      "actual": "В строке «Сейчас используется»: «ANU Quantum Numbers» + жёлтый бейдж «источник не настроен»; ниже в таблице ANU — «используется» + «проверено». Бейдж является последней причиной fallback (provider_unconfigured), но без субъекта и без слова «переключение» читается как «ANU не настроен».",
      "evidence": "mainText 1440/390 (временный probe); Browser Use 1440/390 screenshot; builder playwright-1440x900.jpg; web/app.js:33187-33223"
    },
    {
      "finding_id": "F-UI0810-R1-03",
      "severity": "low",
      "disposition": "IN_SCOPE",
      "blocking": false,
      "source": "QAN-REC-UI-08; owner input §5, строка 121 (убрать служебную терминологию)",
      "reproduction": "IBM entry.last_error != null, нет healthy check/smoke. Node-вызов randomProviderMainRows.",
      "expected": "Человеческая подпись ошибки подключения/проверки на основном экране; стадия — только в «Диагностике».",
      "actual": "shortLabels не содержит error, поэтому строка IBM показывает «ошибка стадии» (проверено Node-пробой: ibm_quantum = \"ошибка стадии\").",
      "evidence": "web/app.js:33229-33239, 33449-33511; одноразовая Node-проба (не коммитилась): ibm_quantum -> stateKey=error, stateLabel=ошибка стадии."
    },
    {
      "finding_id": "F-UI0810-R1-04",
      "severity": "medium",
      "disposition": "IN_SCOPE",
      "blocking": false,
      "source": "QAN-REC-UI-10 (качество доказательств, не продуктовое поведение)",
      "reproduction": "tools/ui_qrng_ux0810_e2e.py, _check_interactions: requests_before=report['api_requests']; report['api_requests'] обновляется только в _check_page на viewport-страницах, не на interaction-странице; checks['keys_expand_zero_network']=report['api_requests']==requests_before.",
      "expected": "Счётчик /api/ запросов слушает interaction-страницу и реально сравнивает до/после раскрытия; либо утверждение удаляется из evidence.",
      "actual": "Проверка всегда true и не может упасть; заявленное «раскрытие не делает запросов» этим гейтом не доказано.",
      "evidence": "tools/ui_qrng_ux0810_e2e.py:546-605; 627-678"
    },
    {
      "finding_id": "F-UI0810-R1-05",
      "severity": "low",
      "disposition": "BACKLOG_ONLY",
      "blocking": false,
      "source": "DOM hygiene",
      "reproduction": "web/index.html:7391 и 7780 — один и тот же data-random-setting-primary на подсказке основного экрана и в диагностике.",
      "expected": "Уникальный маркер или разные имена для разных представлений.",
      "actual": "Дублирующийся data-атрибут; визуального дубля нет, но селекторы неоднозначны.",
      "evidence": "web/index.html:7391, 7780"
    },
    {
      "finding_id": "F-UI0810-R1-06",
      "severity": "low",
      "disposition": "BACKLOG_ONLY",
      "blocking": false,
      "source": "Evidence hygiene",
      "reproduction": "Builder evidence: «pytest targeted set ... 283 passed», точная команда/набор не указаны.",
      "expected": "В evidence записана точная команда и список файлов; число воспроизводимо.",
      "actual": "Точный набор из 283 не воспроизведён; мой 12-файловый superset: 363 collected, 362 passed, 1 pre-existing failure (block_e), идентичный на базе. 283 правдоподобно для подмножества, но не проверяемо по evidence.",
      "evidence": "pytest run R1; tests/test_mca10a_random_source_block_e_round1037.py:104-119"
    }
  ],
  "residual": {
    "empty_reserve_inherited_primary": "accepted-RFL (RFL-UI08-2): бейдж «сохранено пустым» + явная подпись «сейчас действует заводская цепочка» + строки «в цепочке». Честно, не блокирует.",
    "non_empty_saved_order_inherited_primary": "blocking (F-UI0810-R1-01): тот же backend-механизм не раскрыт; основной экран утверждает «Сохранён ваш порядок резерва» и скрывает действующий порядок в диагностике."
  },
  "release_condition": "Устранить F-UI0810-R1-01 и F-UI0810-R1-02; исправить/убрать тавтологичную проверку F-UI0810-R1-04; добавить тест inherited primary + непустой сохранённый порядок и рендер-проверку атрибуции причины; повторить JS/pytest/Playwright/Browser Use и пройти независимое ре-ревью точного дельта. До этого деплой/релиз не выполнять. Live /api/status остаётся непроверенным (mock DTO, нет Telegram initData).",
  "proof_limitations": [
    "Mock-DTO существующих контрактов, не production /api/status.",
    "Browser Use: 35/35 — отчёт Builder; независимо осмотрен рендер 1440 и 390, полный 35-check прогон не повторялся.",
    "Точное число pytest 283 не воспроизведено; проверен superset 363.",
    "Сравнение высоты страницы с базой 10f7c0f5e выполнено на одном mock-DTO.",
    "SSH/деплой/production не использовались."
  ]
}
```

## 1. Контракт и кандидат

- Владелец: `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md` §5, строки 108–129; sha256 `6631186ccfbc3ba81c369f18bca6168a33ac20ad1e2f789cae3d34348ea8c73d` совпадает с `source_owner_input_sha256` в карте.
- Карта: `plans/features/vmq-onto-01/requirements-map-qrng-recovery-2026-11-17.json`, `additional_requirements` `QAN-REC-UI-08..10` (PENDING, blocked_by UI-06..UI-08), `source_ref` §5.
- Кандидат: product `1871b40d4`, evidence tip `80b1f673e`, base `10f7c0f5e` (2.58.243). Изменены только `web/index.html`, `web/app.js`, два JS-теста и новый `tools/ui_qrng_ux0810_e2e.py`; backend/API/БД/ParamSpec/флаги не менялись (`git diff --stat 10f7c0f5e..1871b40d4`).
- Деплой/SSH не выполнялись; продукт/тесты не редактировались; этот артефакт не коммитился.

## 2. Per-row verdict

### QAN-REC-UI-08 — PASS

- `node tests/js/qrng_ui08_main_screen_test.js` → `QRNG-UI08-10-OK`.
- Runtime 1440/390: ровно 1 `[data-random-primary]`, 1 `[data-random-fallback-toggle]`, 1 `[data-random-fallback-order]`; 3 строки `[data-random-provider-summary]`; 3 подробные карточки `[data-random-provider]` находятся в DOM, но 0 видимы (закрытый `data-random-provider-details`); 4 технических `<details>` закрыты по умолчанию (`detailsOpen=0`).
- Основной текст 1440/390 не содержит `adapter_not_implemented`, `адаптер не реализован`, `P5B`, `A. Источники`, `B. Применения`, `C. Активность`, `D. Дополнительно`, `keys.random`, `data-random`; сырые коды и `tech-key` — только в закрытых разделах. Единственное исключение — error-состояние IBM: `ошибка стадии` (F-03, low). Заголовочные QRNG-чипы/5 осей для `mod_random` не рендерятся (`moduleStateChips` возвращает [] только для `mod_random`; `moduleEffectiveBadge`/`moduleCheckedAt`/`moduleStateText` скрыты только для него).
- Остаётся общий workspace-shell: мастер-тумблер «Весь бот», чатовый tri-state, вкладки, поиск. Это функциональные контролы модуля, а не второе представление конфигурации источника; соответствует заявленному RFL-UI08-4 и не считается дефектом UI-08. Формулировка «main screen contains ONLY» верна для секции «Случайность», но не для всего shell.

### QAN-REC-UI-09 — FAIL

Подтверждены различимые состояния:

| Ситуация | Рендер |
|---|---|
| Наследование (нет строки) | основной «По умолчанию»; резерв `по умолчанию`; подпись «Показан заводской порядок; изменения сохраняются как ваш выбор.»; строки ANU/LfDR отмечены |
| Явное отключение | тумблер `выключено`; бейдж `резерв отключён`; подпись «Резерв отключён вручную: ... переключения не будет.» (Playwright interaction) |
| Наследуемый primary + сохранённый пустой резерв | бейдж `сохранено пустым`; строки не отмечены, badge `в цепочке`; подпись «... сейчас действует заводская цепочка ...» |
| Явный primary + сохранённый пустой резерв | бейдж `сохранено пустым`; строки `не в резерве`; подпись «Сохранён пустой резерв: переключений не будет.»; «Сейчас используется» = ANU, «основной источник доступен» |
| Ключ IBM/CRN есть, проверки нет | IBM в таблице `не проверено`, не `проверено`; ANU `используется`+`проверено`; LfDR `не проверено` |

Но два состояния нарушают контракт:

1. **F-UI0810-R1-01 (high, blocking):** inherited primary + непустой сохранённый порядок. Backend `build_effective_order(None, ['lfdr','anu'], True)` возвращает `('ibm_quantum','anu','lfdr')`; `saveRandomFallbackOrder` сохраняет только `random.fallback_order`, primary остаётся наследуемым. Основной экран показывает сохранённый порядок LfDR→ANU и «Сохранён ваш порядок резерва», действующий порядок ANU→LfDR — только в «Диагностике». Это молчаливая подмена явного решения заводской цепочкой (строка 119 owner §5).
2. **F-UI0810-R1-02 (high, blocking):** «Сейчас используется ANU Quantum Numbers [источник не настроен]» при таблице «ANU ... используется ... проверено». Это последняя причина fallback (`provider_unconfigured`), но без атрибуции читается как состояние ANU — прямое противоречие, которое owner §5 строка 123 требует устранить.

### QAN-REC-UI-10 — PARTIAL

- Компактность/адаптивность: 1440 основной карточки 405 px, docH 1077; 390 карточка 774 px, docH 844 (внутренний скролл shell), `scrollWidth=390/clientWidth=390`; 320 — без overflow (Playwright 125/125). База 10f7c0f5e на том же mock: docH 2294 при 1440 — кандидат страницу не раздувает.
- Технические разделы закрыты; раскрытие keys показывает IBM/ANU/LfDR; 0 видимых подробных карточек на основном экране.
- PARTIAL, потому что сценарий владельца «выбрать источник → изменить резерв → сохранить → увидеть фактический источник и причину» упирается в F-01/F-02, а `keys_expand_zero_network` — тавтологичная проверка (F-04), не доказывающая заявленное отсутствие запросов.

## 3. Структурный и state-аудит

Проверенные пути: `web/index.html:1239-1262, 7356-7975`; `web/app.js:122-142, 12979-13059, 25738-25746, 32803-33360, 33718-34060`; `services/mca_random_source.py:426-495, 4526-4596`; `tests/js/qrng_ui08_main_screen_test.js`; `tests/js/qrng_ui_state_test.js`; `tools/ui_qrng_ux0810_e2e.py`; evidence `ui08-10-2026-11-25.md`, `ui08-10-visual/*`.

- Ровно один редактор последовательности: `data-random-fallback-order` = 1, шаблон строки = 1, чекбокс = 1. Кнопки ↑/↓ и Save/Cancel — в одном контроле; черновик не делает POST, Save отправляет полный порядок, Cancel закрывает (Playwright interaction checks).
- Заводское значение — значение самого `select` (`IBM Quantum`) + «По умолчанию»; отдельные строки «Сохранённый/Заводской/Действующий/Действующая цепочка» вынесены в `data-random-diagnostics` (закрыт).
- Состояния провайдеров: `используется` только у фактического; `проверено`/`не проверено`/`не настроен`/`недоступен`/`нет данных`/`запас` — в таблице; наличие ключа не даёт «проверено» (IBM `saved_unverified`).
- «Последнее успешное получение» — один `data-random-last-batch`; при отсутствии — «ещё не было».
- Дубли: 0 видимых подробных карточек; 3 summary-строки; 3 подробные карточки в закрытом details. Повторного «Сейчас используется» на странице 1 (проверка e2e). Заголовочный state-бейдж «квантовый источник: ANU» остаётся кратким статусом модуля и не считается дублирующей карточкой (KEEP).
- Внутренние имена ключей/этапы/сырые коды на основном экране отсутствуют; `adapter_not_implemented` переведён в «источник ещё не подключён», сырой код остаётся в диагностике; неизвестный код → «причина не описана». Исключение: error-состояние IBM даёт `ошибка стадии` (F-03).

## 4. Тесты и доказательства (воспроизведено)

| Проверка | Результат R1 |
|---|---|
| `node --test "tests/js/*_test.js"` | 138 tests: **135 pass, 3 fail**; те же 3 падают на базе `10f7c0f5e` (`evol_cog_scene_test.js`, `round1025_ia_routing_test.js`, `ur_ui_settings_test.js`) — pre-existing, не регрессия |
| `node tests/js/qrng_ui08_main_screen_test.js` | `QRNG-UI08-10-OK`; RED на базе: `AssertionError: нет маркера data-random-diagnostics` |
| UI-06/07/P4/P5B/1037 JS | `QRNG-UI06-OK`, `QRNG-UI07-OK`, `QRNG-P4-UI-OK`, `QRNG-P5B-OK`, `MCA10A-RANDOM-OK` |
| `node --check web/app.js` | OK |
| pytest targeted superset (12 файлов: webapp JS unit, mca10a a–e + js, p5b admin, p5 adapter, p3, p2, p1) | **363 collected, 362 passed, 1 failed**: `test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only`; тот же fail на базе — pre-existing |
| Playwright `tools/ui_qrng_ux0810_e2e.py --out …` | **125/125 checks true**, 4 viewport, 0 page/console errors, 0 overflow, details closed, 1 used provider |
| Browser Use | Отчёт Builder: **35/35**; независимо: 1440/390 — 1/1/1 контролов, 3 summary-строки, 0 видимых подробных карточек, 4 details закрыты, 390 без overflow |

Точное число **283 pytest** из evidence не воспроизведено: точная команда/набор не указаны; мой superset даёт 363/362+1 pre-existing. Это ограничение доказательства (F-06), не продуктовый дефект; backend в кандидате не менялся.

### Мутации (не продукт; временные копии)

- M1: в основную карточку добавлена строка `<div data-random-effective-chain>Действующая цепочка: ...</div>` → новый тест падает: `на основном экране нет параллельного представления: Действующая цепочка:`.
- M2: `сохранено пустым` заменено на `по умолчанию` в `randomFallbackStateChip` → новый тест падает: expected `сохранено пустым`, actual `по умолчанию`.
- Вывод: новый тест реально убивает повторное появление дублирующего представления и схлопывание состояния пустого резерва; F-01 (inherited + непустой порядок) он не покрывает.

## 5. Остаточный риск (residual)

- **Пустой резерв при наследуемом primary — accepted-RFL (RFL-UI08-2), не блокирует.** Backend действительно строит заводскую цепочку (семантика не менялась), но UI говорит об этом явно: бейдж `сохранено пустым`, подпись «... сейчас действует заводская цепочка ...», строки не отмечены и помечены `в цепочке`. Это не молчаливая подмена; пользователь видит и решение, и фактическое поведение.
- **Непустой сохранённый порядок при наследуемом primary — blocking (F-01).** Тот же backend-механизм не раскрыт: основной экран утверждает «Сохранён ваш порядок резерва» и показывает сохранённый порядок; действующий порядок доступен только в «Диагностике». Это уже не RFL-UI08-2 (он описывает только пустой случай), а незакрытый класс UI-09.
- Вывод: остаточный риск в **точно описанном пустом случае** честен и принимается; класс «явное решение vs заводская цепочка» не закрыт, пока F-01 не исправлен.

## 6. Условие выпуска

1. Исправить F-UI0810-R1-01 (либо применять сохранённый порядок — например, фиксировать явный primary при сохранении резерва; либо явно раскрывать заводскую цепочку на основном экране для **любого** сохранённого порядка при наследуемом primary) и F-UI0810-R1-02 (атрибуция причины переключения источнику, без противоречия «используется/проверено» ↔ «не настроен»).
2. Исправить или убрать тавтологичную проверку F-UI0810-R1-04; добавить тест inherited primary + непустой сохранённый порядок и рендер-проверку атрибуции причины.
3. Решить F-UI0810-R1-03/F-05/F-06 (можно как отдельный backlog, но F-03 — в том же проходе, если правится основной экран; F-06 — записать точную pytest-команду).
4. Повторить `node --test`, targeted pytest, Playwright 125 и Browser Use; провести независимое ре-ревью **точного** дельта, а не всего проекта. Только после APPROVED — release/deploy по существующим гейтам.

Live `/api/status` в этом ревью не проверялся: mock-DTO существующих контрактов, Telegram initData владельца недоступен; production evidence не заявляется.

## 7. Мини-репродьюсеры (без коммита)

### F-UI0810-R1-01

```
status.random:
  primary_setting_raw = ""
  primary_setting_state = "absent"
  primary_provider = "ibm_quantum"
  fallback_order_raw = ["lfdr","anu"]
  fallback_order_state = "set"
  effective_order = ["ibm_quantum","anu","lfdr"]
  effective_provider = "anu"
```

Ожидаемый рендер после исправления: либо сохранённый порядок реально действует, либо основной экран явно пишет, что при наследуемом primary действует заводская цепочка (как для пустого резерва). Фактический R1: строки LfDR→ANU, бейдж «сохранено вручную», подпись «Сохранён ваш порядок резерва.»; действующий порядок ANU→LfDR — только в «Диагностике».

```python
from services.mca_random_source import build_effective_order
assert build_effective_order(None, ["lfdr","anu"], True) == ("ibm_quantum","anu","lfdr")
```

`saveRandomFallbackOrder` (web/app.js:33349-33359) отправляет только `random.fallback_order` и не фиксирует primary; поэтому сохранённый порядок остаётся недействующим при наследуемом primary.

### F-UI0810-R1-02

Штатный mock: primary IBM (unconfigured), effective ANU, `last_fallback_reason="provider_unconfigured"`. В 1440/390 основной текст содержит:

```
Сейчас используется
ANU Quantum Numbers
источник не настроен
...
ANU Quantum Numbers  используется  проверено  запас: 512
```

Причина должна быть атрибутирована источнику («переключение: IBM Quantum не настроен») или явно помечена как причина переключения, а не как состояние ANU.

### F-UI0810-R1-04

`tools/ui_qrng_ux0810_e2e.py:598-605`: `requests_before = report["api_requests"]`, затем `checks["keys_expand_zero_network"] = report["api_requests"] == requests_before`. `report["api_requests"]` обновляется только в `_check_page` (строка 653), а `_check_interactions` работает на другой странице; проверка тавтологична. Нужен listener на interaction-странице (как в `run()` для viewport-страниц) или удаление утверждения из evidence.

---

## r2 R1 re-review — 2026-11-25 (product `1cb9f3e3c`, evidence `d5c4f3bde`)

**Вердикт: NEEDS_FIXES.** Backend-семантика исправлена корректно; F-02/F-03/F-04 закрыты; остаётся один узкий дефект защитной UI-гарантии F-01 для пустого сохранённого резерва (R2-01) и необязательная чистка мёртвого `savedHint` (R2-02).

### Per-finding status

| ID | Статус r2 | Комментарий |
|---|---|---|
| F-UI0810-R1-01 | **PARTIALLY_FIXED** | Backend и текущий main исправлены: inherited primary + сохранённый `LfDR→ANU` реально даёт `effective LfDR→ANU`, main показывает LfDR используемым, бейдж `сохранено вручную`, без «заводской цепочки». Остаётся R2-01: пустой сохранённый резерв + непустой effective (старый/смешанный DTO) не детектируется guard-ом; main говорит «переключений не будет», хотя effective другой. |
| F-UI0810-R1-02 | **FIXED** | Причина: «переключение с IBM Quantum: источник не настроен»; `used` и состояние из `randomMainEffectiveProvider`; комбинация used + unconfigured/unavailable/disabled запрещена; модель и Playwright 144/144. |
| F-UI0810-R1-03 | **FIXED** | IBM error на main → «ошибка подключения»; тест f3; raw/стадия остаются в keys. |
| F-UI0810-R1-04 | **FIXED** | Listener `/api/` на interaction-странице; реальные `keys_expand_request_delta=0`, `keys_collapse_request_delta=0`; мутация с fetch даёт 1/1 и валит обе проверки. |
| F-UI0810-R1-05 | **FIXED** | Диагностический маркер переименован в `data-random-setting-primary-raw`; дубля нет. |
| F-UI0810-R1-06 | **RESOLVED** | Точный набор семи файлов: **285 passed**; прежние 283 были неверным/неполным счётом. |
| F-UI0810-R2-01 | **OPEN, IN_SCOPE, medium, blocking** | Guard не покрывает `saved=[]` vs `effective!=[]`: `randomFallbackEffectiveMismatch` делает `if (!saved.length) return false`, а chip/note проверяют empty-ветку раньше mismatch. Старый pre-fix DTO снова даёт ложное «переключений не будет». Тест `inheritedEmpty` изменён на `effective=['ibm']` и этот случай больше не проверяет; `mismatched` покрывает только непустой saved. |
| F-UI0810-R2-02 | **BACKLOG, low** | `randomFallbackOrderView.savedHint` и комментарий всё ещё говорят «сохранён пустой; действует заводская цепочка»; поле не рендерится (мёртвое), но тест `qrng_ui_state_test.js:233` фиксирует старую семантику. Убрать/переименовать при следующей правке. |

### Backend semantics (services/mca_random_source.py)

- Diff: только `build_effective_order` (25 строк) и `order_source` для `requires_resolution` в `resolve_selection`; reserve/refill/durable accounting/PRNG не тронуты.
- Проверенная матрица:
  - `(None, None, True) -> (IBM, ANU, LfDR)` — factory, как раньше;
  - `(None, [], True) -> (IBM,)` — явный пустой резерв = без резерва;
  - `(None, ['lfdr','anu'], True) -> (IBM, LfDR, ANU)` — сохранённый порядок действует;
  - `(None, [...], False) -> (IBM,)` — fallback off, как раньше;
  - explicit primary (`anu`/`lfdr`) с непустым/пустым списком — без изменений;
  - `requires_resolution` → factory tail, сохранённый порядок не применяется.
- Reserve floor, ANU/LfDr/IBM fallback contract, «no hidden PRNG» и durable reserve: код не менялся; `resolve_selection` reserve/PRNG-ветки те же; P1 `test_fallback_off_no_hidden_prng_rows` входит в 285. Empty reserve может уйти в PRNG только при явной `memory.random_fallback_to_pseudorandom`; main показывает `псевдослучайный (локальный)`, не скрывает.
- Замечание helper-контракта: `build_effective_order('anu', None, True)` теперь даёт `(anu, lfdr)` (default tail), тогда как старый helper давал `(anu,)`; единственный production-caller `resolve_selection` всегда передаёт список (`DEFAULT_FALLBACK_ORDER` при отсутствии строки), поэтому runtime-дельты нет. Прямых тестов helper-а с `(explicit, None)` нет — backlog-заметка, не блокер.
- P3: **53 passed** (2 новых inherited-теста); полный набор семи файлов: **285 passed**; block_a..e + js: **80 passed, 1 failed** — только pre-existing `block_e::test_reason_codes_additive_only`, идентичный базе.

### F-01 / F-02 / F-04 — что подтверждено

- F-01 fixed backend state: Playwright и Browser Use normal/inherited 1440/390 — select IBM + «По умолчанию», chip `сохранено вручную`, note «Сохранён ваш порядок резерва.», used только LfDR, ANU не used, reason атрибутирован. Явно пустой резерв в fixed backend: P3-тест `effective_order == ('ibm_quantum',)`, `effective_provider is None`; main note «переключений не будет».
- F-01 guard gap (R2-01): Node-проба со старым DTO `primary_setting_state=absent`, `fallback_order_raw=[]`, `fallback_order_state=set`, `effective_order=['ibm_quantum','anu','lfdr']` дала `randomFallbackEffectiveMismatch=false`, chip `сохранено пустым`, note «Сохранён пустой резерв: переключений не будет.» — при непустом effective. Это ровно pre-fix состояние; guard должен был поймать. В окне деплоя (`git pull` обновляет `web/app.js` на диске раньше рестарта backend) новый UI может получить старый DTO — это реальный, а не только гипотетический путь.
- F-02: model f2 + Playwright `reason_attributed`/`reason_not_unanchored` на всех 4 viewport; Browser Use normal и inherited — «переключение с IBM Quantum: источник не настроен», ANU/LfDR без пары used + не настроен.
- F-04: реальный listener; мутация «на summary click сделать fetch('/api/status')» в копии `web/app.js` дала `expand_delta=1`, `collapse_delta=1`, обе проверки false — гейт не тавтологичен. Исходный прогон: 144/144, delta 0/0.

### Counts r2

| Проверка | Результат |
|---|---|
| `pytest` семь файлов | **285 passed**, 1 warning |
| `pytest tests/test_qrng_p3_selector.py` | **53 passed** |
| block_a..e + js | **80 passed, 1 failed** (pre-existing block_e) |
| `node --test "tests/js/*_test.js"` | **138 tests, 135 pass, 3 fail** — те же pre-existing |
| QRNG JS suites | UI08-10 / UI06 / UI07 / P4 / P5B / 1037 — OK |
| Playwright | **144/144**, 4 viewport, 0 overflow, 0 page/console errors, deltas 0/0 |
| Browser Use | **26/26** builder; независимо normal + inherited 1440/390: 1 used, details closed, no overflow |

### Residual

- Mock-DTO, не production `/api/status`; live/TMA initData недоступен; evidence честно фиксирует RFL-UI08-1. Browser Use 26 на 1440/390; 1280/320 — Playwright.
- Backend ready; UI guard gap R2-01 remains. Dead `savedHint` R2-02 — не рендерится, не блокер.

### Условие выпуска

1. Исправить R2-01: убрать `if (!saved.length) return false`, проверять mismatch **до** empty-веток в `randomFallbackStateChip`/`randomFallbackNote`; для fixed empty (`effective=[]`) оставить `сохранено пустым`/«переключений не будет»; добавить тест `saved=[]` + `effective=['ibm_quantum','anu','lfdr']` с ожиданием `сохранено, не применяется` + warning.
2. Опционально R2-02: удалить/переименовать мёртвый `savedHint` и обновить `qrng_ui_state_test.js:233`; UI-текст не должен хранить старую семантику.
3. Повторить 285/JS/144/26; независимое ре-ревью точного дельта. До APPROVED — без release/deploy. Backend откатывать не нужно.

---

## r3 R2-01 confirmation — 2026-11-25 (product `dfb13deb0`, evidence `657650bae`)

**Вердикт: NEEDS_FIXES.** Пустой-vs-непустой guard исправлен и покрыт тестом (RED на `1cb9f3e3c`; мутация убита), `savedHint` удалён, backend не тронут. Но новый «total» guard даёт **ложное срабатывание в достижимом состоянии**: primary явно `ANU`/`LFDR` + сохранённой строки резерва нет (`fallback_order_state=absent`). «Выбор» для absent берётся как полный заводской хвост `['anu','lfdr']`, а effective tail уже исключает primary (`['lfdr']`/`['anu']`) — main рисует `сохранено, не применяется` и «Сохранённый порядок ещё не действует», хотя ничего не сохранено и заводской резерв корректен.

### Guard state space (by inspection + probe)

| saved/selection | effective | Результат r3 | Truthful? |
|---|---|---|---|
| `set`, `[]` | `[]` | mismatch false; chip `сохранено пустым`; note «переключений не будет» | да |
| `set`, `[]` | non-empty | mismatch true; chip «сохранено, не применяется»; warning before empty | да (R2-01 fixed, test) |
| `set`, non-empty | `[]` | mismatch true; warning | да (test) |
| `set`, non-empty | different order/length | mismatch true; warning | да (test) |
| `set`, non-empty | equal | mismatch false; `сохранено вручную` / «Сохранён ваш порядок» | да (test) |
| `absent` (factory), primary IBM | factory tail | mismatch false; `по умолчанию` / factory note | да |
| `absent` (factory), primary **ANU/LFDR** | effective tail excludes primary | **mismatch TRUE**; chip «сохранено, не применяется» + false saved warning | **нет — R3-01** |
| `requires_resolution` | any | mismatch false; chip/note «не применяется» before | да |
| fallback disabled | `[]` | chip/note «резерв отключён» before mismatch | да |
| missing `effective_order` | `fallback_order` non-empty | mismatch via `fallback_order`; test mixedDto | да (edge: generic saved wording for absent mismatch) |

### R3-01 (IN_SCOPE, medium, blocking)

- Repro (Node, real `web/app.js`): `primary_provider='anu'`, `primary_setting_state='set'`, `fallback_order_raw=null`, `fallback_order_state='absent'`, `effective_order=['anu','lfdr']`, `fallback_order=['lfdr']` → `randomFallbackEffectiveMismatch=true`, chip `{"label":"сохранено, не применяется"}`, note «Сохранённый порядок ещё не действует...».
- Same for primary `lfdr`, effective `['lfdr','anu']`, tail `['anu']`. Primary IBM is unaffected because the factory head is IBM.
- Reachability: `saveRandomPrimary` posts only `random.primary_provider` when no order row exists; `fallback_order` stays `absent`. Selecting ANU/LFDR as primary without ever saving a reserve reproduces the false warning on the main screen. It is a regression introduced by the total guard (r2 had `state !== 'set' -> false` and showed `по умолчанию`).
- Expected: for `state=absent`, selection = factory fallback **excluding the current primary** (mirror backend `build_effective_order` filtering), so primary ANU → `['lfdr']`, primary LFDR → `['anu']`; match with effective tail → `по умолчанию`/factory note. If an absent mismatch truly remains, use a truthful label/note («заводской порядок не применяется»), not «сохранено».
- Tests: absent test uses primary IBM only; mutation `if (state !== 'set') return false` survives both JS tests (UI08-OK, UI06-OK). New tests do not cover explicit non-IBM primary + absent order.

### What was verified / not re-run

- Empty-vs-nonempty both directions: **FIXED**; new tests `emptyVsEffective`, `effectiveVsEmpty`, `mixedDto`; mutation making guard ignore empty-vs-nonempty fails with `actual:false, expected:true` — test kills.
- `savedHint`/stale caption removed; no `savedHint` references remain; earlier sections unchanged.
- Backend untouched since r2: `git diff --name-only 1cb9f3e3c..dfb13deb0 -- services/` empty; only `web/app.js`, 2 JS tests, e2e (+evidence). Tree clean: only this review artifact untracked; no product edits by reviewer; no commit.
- Re-run: `node --test "tests/js/*_test.js"` → **138 tests, 135 pass, 3 fail** (pre-existing); `node tests/js/qrng_ui08_main_screen_test.js`/`qrng_ui_state_test.js` → OK; Playwright **144/144**, deltas 0/0, 4 viewports, 0 overflow/errors.
- Not re-run: pytest 285 / P3 53 / block 80+1 and Browser Use 26 — backend diff empty and r2 evidence unchanged for these; r3 product delta is web/tests/e2e only. Counts remain as r2: 285, P3 53, block 80+1 pre-existing; Browser Use 26/26.
- Residual unchanged: mock-DTO, not production `/api/status`; live/TMA not verified.

### Release condition

1. Fix R3-01: in `randomFallbackSelectionValue` for `state='absent'`, return the factory fallback filtered by the current primary (or otherwise normalize the comparison by primary); true absent mismatch must render a truthful non-saved label/warning.
2. Add tests for primary `ANU` and `LFDR` + absent order: mismatch false, chip `по умолчанию`, note factory; and a true absent-mismatch case if retained.
3. Re-run JS/Playwright and the 285 set; independent re-review of exact delta. No release/deploy before APPROVED; backend does not need changes.
---

## r4 R3-01 confirmation — 2026-11-25 (product `5a5dbd75f`, evidence `5a8984879`)

**Вердикт: NEEDS_FIXES.** Нормализатор корректен: `randomFallbackCanonical(order, primary)` применяется к обеим сторонам с одним primary, фильтрует primary/невалидные id/дубли и сохраняет порядок; absent primary IBM/ANU/LFDR и mixed duplicates больше не дают ложный mismatch, обе мутации убиты. Остаётся R4-01: **истинный** absent/factory mismatch всё ещё рисует `сохранено, не применяется` и «Сохранённый порядок…», хотя сохранённой строки нет; тест `absentDifferent` это фиксирует. Это нарушает требование r3 о truthful non-saved label.

### Normalizer / comparison audit

- `randomFallbackCanonical` (web/app.js:33109-33125): `order` array or [], filters `QRNG_PROVIDERS.indexOf(id) < 0`, `id === primary`, duplicates; preserves order. `primary` defaults to `randomPrimaryValue()`; comparison passes the same `primary` to `selection` and `effective`.
- `randomFallbackComparison` (33126-33158): `rawSelection` = saved for `set`, factory fallback for `absent`, null for `requires_resolution`; `rawEffective` = effective tail; both canonicalized with the same primary; mismatch only if `rawSelection !== null` and canonical lengths/order differ.
- Chip/note use `randomFallbackEffectiveMismatch()` and check mismatch before empty/default/saved confident branches; disabled/invalid/requires branches precede. No false positive for absent equal after primary filtering.
- Enumerated:
  - set empty ↔ effective empty: false, `сохранено пустым` / no switching;
  - set empty ↔ nonempty: true, warning (test);
  - set nonempty ↔ empty: true (test);
  - set nonempty ↔ different order: true (test);
  - set nonempty ↔ equal: false, saved (test);
  - absent equal, primary IBM/ANU/LFDR, mixed duplicates: false, `по умолчанию` (tests);
  - absent true different: true — badge/warning shown, but label says saved (R4-01);
  - requires_resolution: comparison false; chip/note `не применяется` first;
  - fallback disabled: disabled branch first;
  - old DTO missing effective_order: uses `fallback_order` (mixedDto test); both missing -> warning, not confident.
- `randomFallbackOrderView.savedHint` removed; no references. Backend untouched (`git diff --name-only dfb13deb0..5a5dbd75f -- services/` empty).

### R4-01 (IN_SCOPE, medium, blocking)

- Repro: primary `ANU`, `primary_setting_state='set'`, `fallback_order_raw=null`, `fallback_order_state='absent'`, `effective_order=['anu']`; `randomFallbackComparison` mismatch true; chip `{"label":"сохранено, не применяется"}`, note «Сохранённый порядок ещё не действует…». No saved row exists; `randomFallbackOrderView.savedLabel` for absent is the factory order, not a saved one.
- The test `qrng_ui08_main_screen_test.js` `absentDifferent` asserts this label; it was not updated to the r3 condition «truthful non-saved label/warning».
- Expected: for `state=absent` mismatch, chip e.g. `заводской, не применяется` / `не применяется` and note «Действующий порядок отличается от заводского; подробности в Диагностике», with a test asserting no «сохранено»/«Сохранённый порядок» for absent. The normalizer/primary fix itself is correct; this is a label/test correction.

### Mutations (re-run)

- `state !== 'set' -> false`: comparison guarded by `rawSelection !== null && st.state === 'set'` → test `absentDifferent` fails: `actual: false`, `expected: true` («absent с другим effective — реальное расхождение»).
- Empty-vs-nonempty ignore (one-way: `!selection.length && effective.length -> false`) → test `emptyVsEffective` fails: `actual: false`, `expected: true` («saved=[] против effective != [] — расхождение»). Broad both-way ignore also fails `absentDifferent`.
- Normal run: `node tests/js/qrng_ui08_main_screen_test.js` OK, `qrng_ui_state_test.js` OK.

### Counts / reruns

| Проверка | Результат r4 |
|---|---|
| `node --test "tests/js/*_test.js"` | **138 tests, 135 pass, 3 fail** (pre-existing) |
| `node tests/js/qrng_ui08_main_screen_test.js` / `qrng_ui_state_test.js` | OK / OK |
| Playwright `tools/ui_qrng_ux0810_e2e.py` | **144/144** on final run, deltas 0/0; two prior reruns 143/144 and 142/144 had transient e2e interaction flakes (`draft_closed_after_save`, `save_posts_full_order`), no page/JS errors; not product errors |
| pytest 285 / P3 53 / block 80+1 / Browser Use 26 | not re-run this pass; backend diff empty and r2 evidence unchanged for these |
| Backend | untouched: no `services/` diff from `dfb13deb0`; only `web/app.js`, JS test, evidence |
| Tree | clean: only this review artifact untracked; no product edits by reviewer; no commit |

### Release condition

1. Fix R4-01: distinguish `state='absent'` mismatch from saved mismatch in `randomFallbackStateChip`/`randomFallbackNote` (truthful non-saved label/warning), update `absentDifferent` test accordingly; do not weaken the normalizer or the two mutation-killed tests.
2. Re-run JS/Playwright and the 285 set; independent re-review of exact delta. No release/deploy before APPROVED. Backend does not need changes.
---

## r5 close — 2026-11-25 (product `9c6d74023`, evidence `eecfdd148`)

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION.** R4-01 закрыт: saved-mismatch и absent-mismatch разведены, absent больше не говорит о сохранённом решении, positive «переключений не будет» остаётся только при saved == effective. Backend не тронут.

### Four states — actual handlers / render

| State | Chip | Note | Saved claim? |
|---|---|---|---|
| saved mismatch (`set`, non-empty, different) | `сохранено, не применяется` | «Сохранённый порядок ещё не действует…» | да (решение сохранено) |
| absent mismatch (`absent`, factory selection different) | `действует заводской порядок` | «Действует заводской порядок: LfDR QRNG. Действующий резерв: —. Это расхождение…» | **нет** |
| absent equal (primary IBM/ANU/LFDR, mixed duplicates) | `по умолчанию` | «Показан заводской порядок из настроек по умолчанию.» | **нет** |
| saved equal/empty | `сохранено вручную` / `сохранено пустым` | «Сохранён ваш порядок» / «Сохранён пустой резерв: переключений не будет.» | да, и positive only saved==effective |

- Actual render check (Playwright, patched absent_diff status): chip `действует заводской порядок`; note `Действует заводской порядок: LfDR QRNG. Действующий резерв: —. Это расхождение настроек и runtime; подробности в «Диагностике».` — no `сохран`/`ваш порядок`.
- Tests cover absent equal for primary IBM/ANU/LFDR + mixed duplicates, absent mismatch, saved mismatch, saved empty/equal; `explicitEmpty` asserts no «ещё не действует», mismatch false, positive only equal. `emptyVsEffective` asserts no positive when empty-vs-nonempty.
- No state claims a saved decision that does not exist; absent mismatch explicitly states the factory order and the effective reserve, so nothing hides the factory chain.

### Mutation

Reverted the absent chip label to `сохранено, не применяется` in a temp copy → `qrng_ui08_main_screen_test.js` fails: `actual: 'сохранено, не применяется'`, `expected: 'действует заводской порядок'` (and no-`сохран` assertion would also fail). Test kills the label regression.

### Counts / tree

- `node --test "tests/js/*_test.js"` → **138 tests, 135 pass, 3 fail** (pre-existing); `qrng_ui08` / `qrng_ui_state` OK.
- Playwright not re-run this pass: label-only change, e2e unchanged; one render check done. Claimed 144/144 from r3/r4 stands; pytest 285/P3 53/block 80+1 and Browser Use 26 not re-run — backend diff empty.
- Backend untouched (`git diff --name-only 5a5dbd75f..9c6d74023 -- services/` empty); only `web/app.js` + JS test. Tree clean: only this review artifact untracked; no product edits by reviewer; no commit.
- Residual: mock-DTO, no live `/api/status`; unchanged.

### Backlog note (not blocking)

The absent-mismatch chip `действует заводской порядок` is positive while the same note can say `Действующий резерв: —`; the note explicitly labels it a discrepancy. This is a wording/polish edge in a mixed/old-DTO state, not a saved claim and not hiding the factory chain — **BACKLOG**, not a release blocker per the scope rule.

### Release condition

APPROVED_FOR_RELEASE_PREPARATION. Deploy/release through the existing gates; live `/api/status` remains a preprod/post-deploy check, not re-verified here. No UI blocker remains; optional backlog wording cleanup only.