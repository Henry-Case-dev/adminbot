# GAPS — что не подтверждено этим пакетом

- Production deploy/restart, production writes и реальные Telegram/Stars/
  провайдерные вызовы не выполнялись; production не затронут.
- Combined rendered visual acceptance (Playwright + независимый Browser Use на
  combined candidate: shop checkout lifecycle, prompt inheritance/version card,
  status/system UI, save/reopen/reload/errors, desktop/mobile/Mini App) в этом
  packaging-шаге не повторялся. UI-код относительно базы не менялся;
  сохранены approved slice evidence, targeted JS и `node --check`; по review
  `REVIEW.md` это обязательный шаг до production deploy.
- Живой исход активного P0-голосования P0A-LIVE-VOTE-OUTCOME-01 остаётся
  отдельным отложенным follow-up до естественного дедлайна.
- Production backup adopt/cleanup (единый постоянный проверенный снимок БД)
  не выполнялись на production; выполняется штатным `manage.py backup adopt`
  / `disk audit|cleanup` после доставки по runbook.
- Реальный APINet/LLM smoke не выполнялся; prompt/schema проверки —
  изолированные и version-contract.
- `plans/workflow.db`, `AGENTS.md` и статус задачи не изменялись; независимая
  приёмка/review и deploy остаются отдельными шагами.
- 9 base-identical падений `test_round1025_f8_registry.py` в нетронутых
  param-registry артефактах не исправлялись и не ослаблялись: вне объёма
  version/docs bump и запрета менять поведенческий код.
