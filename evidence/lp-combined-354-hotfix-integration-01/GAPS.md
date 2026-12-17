# GAPS — что не подтверждено этим пакетом

- Production deploy/restart, production writes и реальные Telegram/Stars/
  провайдерные вызовы не выполнялись; production не затронут. Развёрнутый
  production 2.58.353 hotfix и очередь/workflow не изменялись.
- Combined rendered visual acceptance (Playwright + независимый Browser Use на
  combined 2.58.354 candidate) в этом шаге не повторялся; UI-код от combined
  базы не менялся, сохранены approved slice evidence. Это обязательный шаг до
  production deploy по review.
- Живое состояние production-бана/guard/восстановления (включая
  `P0-INCIDENT-BAN-VERIFY-02` и последующий возврат цели) и фактический исход
  активного production P0-голосования после дедлайна — отдельные follow-up;
  контракты проверены симуляцией/тестами.
- Production backup adopt/cleanup не выполнялись; штатный шаг после доставки.
- Реальный Telegram live check/APINet/LLM/Stars smoke не выполнялся.
- Независимое ревью combined 2.58.354, deploy и продуктовая приёмка остаются
  отдельными шагами; этот пакет — Builder handoff.
- 9 pre-existing base-identical падений `test_round1025_f8_registry.py` и
  известные base-identical падения RLR/prompt/checkup не исправлялись и не
  ослаблялись (см. `TESTS.md`, `evidence/lp-combined-integration-01/BASE-FAILURES.md`).
