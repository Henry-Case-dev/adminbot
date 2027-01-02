# M4B «Статус» — последний вызов и ссылка на трассу — candidate `85ced0a318d4eeef8d93bab74060903e65863749`

Дата: 2026-12-25. Ветка: `mod-acl-ux-01-resume-2027-01-02`.
Инструмент: `tools/ui_mod_acl_m4b2_status_e2e.py` (реальные
`web/index.html`, `web/app.js`, `web/static/app.css` кандидата; `/api/*` —
синтетические Playwright-стабы, production не используется). Отчёт:
`ui/status-report.json`; скриншоты: `ui/status/status-b2-*.png`.

## MAC-S6-345 и MAC-AC-15

Отчёт: `ok=true`, `checks=93`, `failures=[]` (см. также лог
`/tmp/opencode/status_e2e.out`; результат прогона на кандидате:
`{"ok": true, "checks": 93, "failures": []}`).

Подтверждены и проверены реальным рендером:

- **Строка последнего вызова**: `data_model` (`deepseek-v4`), `data_tokens`
  («4 000» / «600»), `data_latency` («812» мс), `data_error` (`timeout`),
  `data_cost_known` (`$0.00174` при известной цене) и `data_cost_unknown`
  («нет данных» для строки без цены) — `viewports.desktop_1440.execText`
  содержит обе строки: успешный вызов с токенами/стоимостью и ошибочный
  `timeout` без цены.
- **Ссылка на трассу**: в `Технических деталях` есть
  `correlation_id: corr-b2` (`data_correlation_id=true`) и ссылка
  «Открыть полную трассу →» с `data-exec-trace-link`
  (`data_trace_link_text=true`, `data_trace_link_href=true`); href строится
  как `#/oversight?tab=models&correlation=corr-b2` (`web/app.js`
  `execPreviewTraceHref`) и открывает существующую карту вызова/Аналитику →
  «Модели и расходы» для этого correlation.
- **Пустое состояние**: `empty_state`, `empty_checked_at`, `empty_reason`,
  `empty_compact`, `empty_not_stretched`, `empty_no_zero_zero`,
  `empty_console_clean` — без пустого квадрата и без `0/0`.
- **Недоступность/503**: `fail_state`, `fail_checked_at`,
  `fail_reason_honest`, `fail_no_zero_zero` — честное неизвестное состояние,
  не выданное за «нет вызова».
- **Только изображение**: `image_state_ok`, `image_named_separately`,
  `image_cost_visible`, `image_no_zero_zero` — image-only вызов отделён от
  текстового LLM-вызова.
- **Scope/аудитория**: `data_scope_global`, `scope_chat_named`,
  `scope_active_intents`, `scope_console_clean` — глобальная аналитика не
  смешивается с чатовыми бюджетами, при активном чате scope назван явно.
- **Viewport**: 1920/1440/1280/768/390/320 — все проверки `six_kpis`,
  `no_funnel`, `two_entities`, `top_reasons`, `recent_decisions`,
  `no_conversion_note`, `domains_explain`, `exec_state_ok`, `no_h_overflow`,
  `health_observed` истинны.
- **Секреты/промпты**: стаб содержит только идентификаторы/числа; в
  отрендеренных данных нет промптов и секретов, консоль чистая;
  `limitations` отчёта прямо указывают, что это синтетический Playwright
  API-стаб и served-байты кандидата, а не живая TMA-сессия.

Backend-часть запроса по correlation подтверждена тестами
`tests/test_webapp_analytics_api.py::TestAnalyticsLatest::test_admin_latest_by_correlation_200`,
`test_admin_latest_missing_correlation_is_honest_empty`,
`test_admin_latest_requires_admin` (в составе `test-output/pytest-m1.txt`) на
реальном FastAPI-приложении: корреляция возвращает вызов, отсутствующая —
честный пустой ответ, обычный пользователь — 403.

## MAC-AC-15

Тот же прогон подтверждает формулировку строки: без данных — компактное
«нет данных» с временем проверки и причиной; при данных — модель, время,
латентность, токены, честная стоимость (известная/неизвестная) и ссылка на
трассу; пустой квадрат и фиктивный `0/0` отсутствуют.

## Команда

```
E="$PWD/plans/features/mod-acl-ux-01/evidence/resume-2027-01-02"
MOD_ACL_M4B2_STATUS_SHOTS="$E/ui/status" \
MOD_ACL_M4B2_STATUS_REPORT="$E/ui/status-report.json" \
MOD_ACL_M4B2_STATUS_PORT=8797 \
/scratch/r05-venv312/bin/python /tmp/opencode/run_ui_tool.py tools/ui_mod_acl_m4b2_status_e2e.py
```

Результат: `M4B-B2-STATUS-E2E-OK`, `ok=true`, 93 проверки, 0 failures.

## Ограничения

- Rendered UI-проверка на локально поданных байтах кандидата с
  синтетическим API-стабом; не живая TMA-сессия и не production-запрос.
- Для строк с `live_required=true` в gate стадии `review` требуется proof
  type `live|ui|provider`; здесь использован честный тип `ui` для
  rendered-части и `test` для backend-части; `live` не подменялся.

## Перепроверка 2027-01-02 (интеграция с production-базой 2.58.392)

Кандидат пересобран merge-коммитом `85ced0a318d4eeef8d93bab74060903e65863749`
поверх production-базы `2fac582f4a396117e5c48cc0f217fe62ec74eadc` (2.58.392,
`release/2.58.392-p0`) с сохранением всех прежних коммитов ветки; добавлен
production activity provider для MAC-S2-AX-05 (см. `m2-activity-provider.md`).
Все команды ниже перепройдены на `85ced0a31`; актуальные логи — в
`test-output/` этого каталога. Исходные ограничения о симуляции и отсутствии
production live сохраняются. Статусы карты, разделение обязательной
симуляции и опционального live, а также оставшиеся REVIEW/PENDING —
в `reconciliation-2027-01-02.md`.
