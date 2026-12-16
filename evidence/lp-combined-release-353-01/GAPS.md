# GAPS — что не подтверждено этим пакетом

- Production deploy/restart, production writes и реальные Telegram/Stars/
  провайдерные вызовы не выполнялись; production не затронут.
- Combined rendered visual acceptance (Playwright + независимый Browser Use на
  combined candidate) в этом шаге не повторялся; UI-код от combined-базы не
  менялся, сохранены approved slice evidence. Это обязательный шаг до
  production deploy по integration review.
- Фактический исход активного production P0-голосования после дедлайна —
  отдельный follow-up; контракт fail-closed проверен симуляцией/тестами
  (production shape 12/10 vs native 14/10 → honest VOTE_FAILED, no ban).
- Production backup adopt/cleanup не выполнялись; штатный шаг после доставки.
- Реальный Telegram live check/APINet/LLM/Stars smoke не выполнялся.
- `plans/workflow.db` и deploy-статус не изменялись; независимая приёмка/
  review и deploy остаются отдельными шагами.
- 9 base-identical падений `test_round1025_f8_registry.py` в нетронутых
  param-registry артефактах не исправлялись и не ослаблялись.
