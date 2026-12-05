# Прямой ответ: контекст → L1 → инструменты → доставка

Путь обращения к боту: `handlers/direct_chat.py` → `services/direct_chat_service.py`.
Точки входа (reply/mention/«бот, …»/автономный триггер) решают **только** доставлять ли
апдейт в этот путь; смысл запроса и выбор действия определяет LLM.

## Стадии

1. **Сборка контекста** — `direct_context_composer.py`, `model_capacity.py`, `auto_budget.py`,
   `context_middleware.py`, `canonical_context.py`.
   * окно модели определяется фактической моделью/провайдером; неизвестная модель не получает
     молчаливый маленький потолок как нормальный путь;
   * бюджет стадии рассчитывается от окна за вычетом обязательных блоков и reserve на вывод;
   * блоки: RAG-факты, thread, global summary, target/protected, время чата, отношения;
     при усечении заголовок контекстной строки сохраняется, режется только тело;
   * физическое переполнение обрабатывается сжатием/разбиением и честной деградацией.
2. **L1-план** — `direct_l1.py`, `response_extent.py`:
   * решение REPLY / REACT / SILENT, структура и полнота (краткий/подробный/отчёт);
   * принудительный REPLY по формальному префиксу — единственный жёсткий short-cut;
   * `SILENT`/реакция не запускают вербализатор.
3. **Инструменты** — `tool_schemas.py` (JSON Schema), `tool_loop.py`, `tool_router.py`,
   `tool_result.py`, `direct_execution.py`, `direct_capabilities.py`:
   * инструменты описаны статически и вызываются моделью;
   * цепочки/повторы ограничены механизмом целостности, а не «экономией»: константы
     `TOOL_MAX_ROUNDS` и лимиты исполнения должны проходить проверку `AGENTS.md` §0;
   * ошибки/пустые результаты возвращаются как типизированные `ToolResult`-статусы,
     а не выдаются за успех; медиа-доставка подтверждается фактом отправки.
4. **Синтез и стиль** — `system2_handoff.py`, `negative_constraints.py`, `style_policy.py`,
   `prompt_composer.py`, `reply_postprocess.py`:
   * Stage-1 синтезатор получает факты инструментов; Stage-2 вербализатор видит валидированный
     смысл и стиль, но не сырые секреты;
   * анти-клише — валидатор/повтор, а не смысловой словарь;
   * `ResponseDocument` отделяет смысл от формата доставки.
5. **Доставка** — `outgoing_guard.py`, `public_speech_guard.py`, `telegram_send.py`,
   `response_document.py`, `summary_article_formatter.py`:
   * rich→plain downgrade без повторной генерации;
   * чанки по границам абзацев, без молчаливой обрезки;
   * защита от двойной отправки/эха; логи без секретов и URL (R17).

## Идентичность, reply и цитаты

`services/message_identity.py` (логическое сообщение), `canonical_messages.py`,
`quote_resolver.py`, `thread_chain.py`, `target_marking.py` определяют, на какое сообщение
отвечаем, кого цитируем и чей факт приписываем. Атрибуция (speaker ≠ subject) проверяется
`claim_envelope.py`/`provenance.py`; выдуманные цитаты и числа — fail-closed.

## Режимы и деградация

* `direct_execution.py` содержит режимы simple/adaptive и бюджет цепочки. Бюджет — механизм
  целостности; его значения и поведение на границе обязаны соответствовать §0 (текущий аудит —
  `LIMITS-FREEDOM-EXECUTION-01`, см. `plans/reports/`).
* `llm_circuit_breaker.py` — защита от лавины ошибок провайдера.
* Нет ключа/бюджета — детерминированный отказ с фактическим остатком (`sandbox_reply.py`,
  `chat_usage`), а не тишина.

## Наблюдаемость

`execution_graph_source.py` публикует план/факт прогона для «Аналитики»; `agentic_events.py`
и `mca_events.py` — структурированные события; `pipeline_analytics.py` — стадии. В TMA
это `GET /api/analytics/*` и Inspector.

## Тесты и приёмка

Контрактные тесты — `tests/test_direct_*`, `tests/test_asap*`, `test_system2*`; живые сценарии —
через Telegram E2E (`docs/runbook-telegram-e2e-browser-runner.md`). Для агентных возможностей
Reviewer использует формулировки, которых не было в тестах Builder.

См. также: `plans/docs/architecture/telegram-and-routing.md`,
`plans/docs/architecture/memory-graphrag.md`, `plans/ARCHITECTURE.md` §5.
