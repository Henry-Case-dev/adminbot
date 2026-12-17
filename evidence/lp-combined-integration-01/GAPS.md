# GAPS — что не подтверждено этим пакетом

- Production deploy/restart, production writes и реальный Telegram/Stars/
  провайдерные вызовы не выполнялись; production не затронут.
- `plans/workflow.db`, `AGENTS.md` и статус задачи не изменялись; independent
  Reviewer/Orchestrator сохраняет отдельную приёмку.
- Живой исход активного голосования P0A-LIVE-VOTE-OUTCOME-01 остаётся
  отдельным отложенным follow-up до естественного дедлайна; не затрагивался.
- Реальный APINet/LLM smoke не выполнялся (нет предоставленных live credentials
  в этом контейнере); P0C/capability/circuit проверены изолированными
  deterministic тестами.
- Новый rendered browser-прогон combined UI не повторялся; used approved
  branch rendered evidence (shop/prompt) + Python/JS/node/compile checks.
  Auto-merged `web/app.js` покрыт targeted JS markers и full JS suite; новых
  JS-падений 0.
- Base-identical падения из `BASE-FAILURES.md` не исправлялись: они
  воспроизводятся на неизменённой базе/утверждённых base-ветках и не относятся
  к merged контрактам. BOM в `services/image_stars_credits.py`, stale v48 pin
  в v39-тесте, fake `_FakeLLM.generate(role=...)` и прочие перечисленные
  дефекты — существующий долг вне объёма этой интеграции.
- P0A vote preflight evidence, shop/prompt/P0 functional evidence остаются в
  своих evidence-пакетах; здесь сохранены только combined checks/identity.
