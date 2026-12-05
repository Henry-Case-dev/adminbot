# Изображения, обложки и зрение

## Генерация изображений

`services/image_generation.py` (оркестрация), `image_prompt_compiler.py` (P0/P1/P2,
capability-aware), `image_capabilities.py` (возможности модели: generate/edit/reference,
единицы chars/tokens/bytes), `image_normalize.py` (bounded-нормализация перед Vision),
`image_context_memory.py` (память о сгенерированных изображениях).

* Провайдер/модель и ключи резолвятся через настройки (BYOK/per-chat/глобально);
  секреты не логируются.
* Реальная генерация — внешний платный вызов; тестовая приёмка симулирует **только границу
  генератора** (`AGENTS.md` §5.1), продуктовый маршрут не меняется.
* Ошибки провайдера классифицируются (402/429/неверная модель/модальность/таймаут);
  «не рисую» не маскируется под успех. Квота/лимит — с основанием §0.
* Пост-генерационное описание (`postgen_vision.py`) видит фактический bitmap, а не промпт.

## Обложки Summary

`cover_prompt_assembly.py` собирает точный промпт из первоисточника;
`cover_style_registry.py`/`pipeline.py`/`assets.py`/`edit.py`/`preview.py`/`jobs.py` —
стили, референсы, job-ы, предпросмотр; `cover_style_*` таблицы PG — durable-состояние.
Порядок: style resolve → base cover → style edit (если модель умеет edit) → публикация.
Fail-soft: styled → base (без повторной base-генерации) → rich без обложки → plain.
Стиль и квоты обложек отделены от пользовательских изображений.

## Зрение (Vision)

* `services/mca_vision.py` — worker/контракт распознавания медиа; очередь `task_jobs`,
  claim/уборка bounded, повтор гранулы идемпотентен.
* `image_normalize.py` — приведение изображения к допустимому размеру/формату.
* `image_context_memory.py` — связь изображения с сообщением/контекстом.
* `postgen_vision.py` — описание сгенерированного изображения.
* Ошибки типа/ключа/модальности различаются; временные ошибки не кешируются как приговор.
  Состояние — per-chat; чужой чат не получает ключи/состояние другого.

## TMA/API

`web/api/cover_styles.py` (стили, референсы, preview-compile, test-style, connections),
`web/api/routes.py` (`POST /api/images/test`, `/api/vision/test`, `/api/vision/state`),
`web/api/analytics.py` (квоты/расходы). Тестовые изображения помечаются TEST/SIMULATED
и не смешиваются с реальной выручкой/кредитами.

## Безопасность и ограничения

* Prompt/изображение пользователя не должно попадать в логи/evidence в открытом виде,
  если содержит секреты; ключи — только `{configured,last4}`.
* Capability (модель не умеет edit/reference) — явное сообщение, API не вызывается впустую.
* Размеры/таймауты — технические пределы внешнего API; при достижении границы — понятная
  деградация, а не обрезание задачи.

Тесты: `tests/test_extra_image*`, `test_extra_cover_style*`, `test_asap5*`, `test_mca19*`,
`test_postgen*`, `test_cover_*`, `test_vision_*`. См. `summary-pipeline.md`,
`plans/ARCHITECTURE.md` §8.
