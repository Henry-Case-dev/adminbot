# SHOP-AGENTIC-EXECUTION-01 — исправление F1/F2/F3 по ревью 60235

База: `d2665fcafbefd9e75cd072ab8e5f857dd31c38bf`, tree
`16079c936b81c37f477b77dca27b04cf75ceb3b3`.
Продуктовый кандидат: `255a8d143cc13b577590b9c6b2e68048c35c23a0`, tree
`9cbfeee4714e0618afab65b8c645c86826d53c1a`.
Пакет evidence добавлен поверх этого кандидата; сам продуктовый diff не
меняет web, схему БД, очередь, deploy или production.

Проверяемый REVIEW: `evidence/shop-agentic-60235-review/REVIEW.md`
(кандидат `60235b4aa`, вердикт NEEDS_FIXES).

## Что исправлено

### F1. Ложное обещание в предпросмотре платного поручения

Было в `services/shop_panel.py`: для платного поручения выводилось
«Оплата звёздами Telegram. При ошибке или отмене звёзды не списываются.»
После оплаты частичное или неуспешное выполнение закрывается
`failed` + `refund_attention`: звёзды уже списаны, возврат требует ручной
проверки, поэтому прежний текст противоречил новому уведомлению.

Стало (видимая копия, без внутренних идентификаторов и em dash):

> Оплата звёздами Telegram. Звёзды спишутся при оплате счёта. Если оплата
> не пройдёт или вы отмените оформление до неё, списания не будет. Если
> поручение выполнится не полностью, напишите /paysupport. Оплату проверим.

Бесплатное поручение по-прежнему не упоминает оплату, звёзды, возврат и
`/paysupport`. Owner-free путь использует ту же ветку бесплатного
поручения. Общий fallback для будущих товаров больше не обещает отсутствие
списания после реального платежа.

Тесты: `tests/test_shop_task_preview_truth_60235.py`
(`test_paid_task_preview_does_not_promise_stars_are_never_taken`,
`test_free_task_preview_has_no_payment_or_stars_copy`,
`test_partial_execution_notice_is_truthful`).

### F2. Candidate-bound рендер предпросмотра и уведомления

`render.py` на кандидате строит реальные `preview_view` (платное, бесплатное
и поручение со сроком) и реальный частичный заказ. Скриншоты 320/1280:

- `preview-paid-320.png`, `preview-paid-1280.png` — «Срок: каждые 2 минуты,
  3 раза, последний запуск по расписанию …», «Масштаб: ≈ 3 запуска …»,
  стоимость 7 ⭐, новая честная копия оплаты, кнопки подтверждения;
- `preview-free-320.png`, `preview-free-1280.png` — «Стоимость: Бесплатно»,
  оплата и звёзды не упоминаются;
- `preview-deadline-320.png`, `preview-deadline-1280.png` — срок «до …»,
  последний запуск «около …», число запусков показано как «≈» с оговоркой
  о моменте запуска (это оценка срока, а не точное обещание 3);
- `partial-notice-320.png`, `partial-notice-1280.png` — реальный заказ:
  1 из 3 запусков, `failed`/`refund_attention`, текст «выполнено не
  полностью», «оплата проверяется», `/paysupport`, статус «Проверяю
  состояние платежа»; ложного «Выполнено» нет.

Проверки overflow: на 320 и 1280 `scrollWidth` равен ширине viewport,
элементов с горизонтальным overflow нет (`rendered.json.viewports`).
Тексты и результаты проверок — `rendered.json`. Рендер выполнен Playwright
(Chromium); Browser Use не использовался. В контейнере нет emoji-шрифта,
поэтому отдельные пиктограммы в PNG показаны квадратами; фактический текст
с ⭐ и эмодзи зафиксирован в `rendered.json` и HTML. Поле `dirty: true` в
`rendered.json` относится только к ещё не закоммиченным файлам evidence на
момент рендера; продуктовое дерево зафиксировано в
`candidate_head`/`candidate_tree` и совпадает с кандидатом выше.

### F3. Точный `max_runs=3` при поздней оплате

Это не продуктовый дефект для shop-пути. Комбинация `until` + точный
`max_runs` не доходит до ложного `delivered`:

1. **Планнер отклоняет несогласованный объём до оплаты.** Для `until`,
   в который помещается меньше запусков, чем `max_runs`, возвращается
   `schedule_inconsistent`; тест
   `test_planner_rejects_exact_count_that_deadline_cannot_fit`.
2. **Подтверждение перерисовывает план до списания.** `task_plan_is_current`
   учитывает достижимость точного числа в `until`, поэтому панель
   перекомпилирует карточку, а не берёт плату за устаревшее расписание;
   `tests/test_shop_calendar_schedule_contract_r12.py::
   test_confirm_after_delay_rerenders_without_charging`.
3. **Проверка перед выставлением счёта.** `start_purchase`/`authorize_free`
   отказывают с `TaskScheduleUnreachable` до создания заказа/счёта;
   `tests/test_shop_calendar_schedule_contract_r12.py::
   test_service_refuses_unreachable_plan_before_any_invoice` и
   `test_web_style_free_quote_cannot_execute_unreachable_plan`.
4. **Backstop после оплаты.** Если принятый план всё же дошёл до
   материализации, когда слотов меньше `max_runs`, эффект падает с
   `task_schedule_unreachable`, директива не создаётся, заказ не получает
   `delivered`; тест
   `test_late_payment_cannot_materialize_three_runs_into_one_slot`.
5. **Точное число без срока не уменьшается от поздней оплаты.** План
   `max_runs=3` без `until` после поздней оплаты сохраняет обещание 3 и
   выполняет ровно 3 запуска; тест
   `test_count_only_three_runs_survives_late_payment`.
6. **`promised=1` относится к until-only оценке без `max_runs`.** Такая
   карточка показывает «Срок: … до …» и «≈ …», а не «3 раза»; тест
   `test_until_only_estimate_has_no_false_three_run_claim`. Прежний тест
   `test_delayed_payment_reduces_the_promise_instead_of_shortfalling`
   дополнен явной проверкой, что в плане нет `max_runs`.

## Тесты

Кандидат `255a8d14`, дерево `9cbfeee4`. Skip/xfail не добавлялись.

| Набор | Результат | Лог |
|---|---|---|
| r11 + новые F1/F3 + core + web + ui_backend + durable + managed | 281 passed | `logs/pytest-required.log` |
| r12 + r7 + r6 + interval term + delivery state + panel + lifecycle + visual + owner-free | 205 passed | `logs/pytest-affected-surfaces.log` |
| База `d2665fca` + новый тест-файл | 1 failed, 7 passed | `logs/base-repro-preview-truth.log` |

Base-reproduction: на базе падает ровно
`test_paid_task_preview_does_not_promise_stars_are_never_taken`
(старый текст «При ошибке или отмене звёзды не списываются»); остальные
F3-тесты на базе проходят, то есть F3-ветка уже была закрыта в `d2665fca`,
а новый пакет фиксирует это отдельными тестами.

## Изменённые контракты и риски

- Меняется только пользовательская копия предпросмотра платного поручения и
  комментарий fallback. Callback-данные, цены, права, оплата, расписание,
  ledger и статусы не менялись.
- Бесплатное и owner-free поведение сохранено; тесты owner-free проходят.
- Реальный Telegram-клиент, настоящие Stars, фактический возврат и
  `/paysupport`-эффект не проверялись: это виртуальный HTML-рендерер.
- Web/Mini App не менялись; их общий серверный контракт расписания покрыт
  r12-тестами.
- Browser Use не использовался; Playwright достаточно для этой копии и
  вёрстки. Эмодзи в PNG отсутствуют из-за шрифта контейнера.

## Файлы evidence

- `README.md` — этот файл.
- `identity.txt` — база/кандидат/tree и хеши изменённых файлов.
- `candidate.diff` — полный diff базы к продуктовому кандидату.
- `render.py`, `rendered.json` — воспроизводимый рендер и факты проверок.
- `preview-*.png`, `partial-notice-*.png` — скриншоты 320/1280.
- `preview-*.html`, `partial-notice.html` — отрисованные страницы.
- `logs/` — сырые логи pytest, base-reproduction и рендера.
- `SHA256SUMS` — контрольные суммы файлов пакета.
