# Summary: от окна чата до опубликованной статьи

Пайплайн сводки — `services/summary_*.py` + `services/cover_*` + `handlers/summary.py`.
Запуск: `/summary`, планировщик (`summary_scheduler.py`), тестовый dry-run
(`summary_test_run.py` + `web/api/summary_test.py`). Инвариант: каждый прогон имеет `run_id`,
сохраняемое состояние и честный статус; «нет данных» не выдаётся за пустую успешную сводку.

## Стадии Hybrid-пути

1. **Вход/окно** — `summary_execution_input.py`, `summary_source_window.py`,
   `summary_hybrid_budget.py`, `summary_budget_auto.py`:
   * окно чата превращается в durable immutable snapshot источника;
   * при физическом переполнении — lossless-сегментация/чанкинг с overlap, а не молчаливое
     отбрасывание сообщений; oversized-сообщение не режется `text[:N]`;
   * бюджеты стадий считаются от фактического окна модели (`model_capacity`/`auto_budget`).
2. **L1: смысловая карта** — `summary_l1_clusterizer.py`, `summary_l1_semantic_map.py`,
   `summary_l1_contract.py`, `summary_l1_capacity.py`, `summary_l1_repair.py`:
   * кластеризация тем и привязка к источникам/якорям;
   * детерминированный repair перед повторным LLM-вызовом;
   * честные `unassigned`/покрытие; тема не теряется из-за одного плохого фрагмента.
3. **FactPackage** — `summary_fact_package.py`, `summary_fact_view.py`,
   `summary_semantic_reduction.py`:
   * факты, авторы, reply-связи, цитаты; derived-view для UI без LLM;
   * дедуп/иерархическое сжатие без позиционного выбрасывания материала.
4. **L2: статья** — `summary_l2_writer.py`, `summary_l2_review.py`,
   `summary_l2_repair.py`, `summary_l2_anchor_repair.py`, `summary_llm_supervisor.py`:
   * писатель получает контент FactPackage, а не сырой чат;
   * валидация цитат/атрибуции/структуры, точечный ремонт и ограниченный revision;
   * ошибка стадии не должна хоронить валидную статью: fallback/legacy-путь честно помечается.
5. **Формат/публикация** — `summary_article_formatter.py`, `summary_cleanup.py`,
   `summary_xml.py`, `telegram_send.py`:
   * rich→plain downgrade без регенерации, чанки по абзацам;
   * публикация идемпотентна (content-hash/статус), двойная отправка исключена;
   * обложка — fail-soft ladder: styled → base → rich без обложки → plain.
6. **Учёт** — `summary_run_store.py`, `summary_run_log.py`, `summary_coverage_ledger.py`,
   `pipeline_analytics.py`, `execution_graph_source.py`:
   * durable runs/stages, Inspector с осями покрытия;
   * причина деградации (`reason_code`) видна, а не «ошибка саммари» без деталей.

Legacy-путь (`summary_legacy_fullwindow.py`) сохранён как fallback и как аварийный kill-switch;
OFF-путь должен быть байт-в-байт прежним, ON-путь — основным.

## Обложки

`cover_prompt_assembly.py` (точный промпт из первоисточника), `cover_style_registry/pipeline/
assets/edit/preview/jobs`, `image_prompt_compiler.py`, `image_capabilities.py`,
`image_generation.py`. Стиль чата — `prompts.summary_cover_style_id`; квоты обложек и
пользовательских изображений раздельны. См. `images-and-vision.md`.

## Тестовый контур

`summary_test_run.py`/`web/api/summary_test.py` — dry-run без публикации и без записи в память
(кроме отдельно подтверждённой обложки), с теми же стадиями и честным статусом. Живой прогон —
через обычный чат/планировщик.

## Ограничения и наблюдаемость

* Квоты/лимиты стадий — только с основанием по `AGENTS.md` §0; текущий аудит ограничений —
  `LIMITS-FREEDOM-EXECUTION-01`.
* Секреты/ключи в промптах и логах не раскрываются (R17); тексты ошибок — reason-коды.
* Тесты: `tests/test_summary_*`, `test_asap4*`, `test_asap8_f1*`, `test_pipeline_*`.

См. `plans/ARCHITECTURE.md` §8, `plans/docs/architecture/images-and-vision.md`.
