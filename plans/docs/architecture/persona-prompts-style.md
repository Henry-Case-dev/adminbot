# Персона, речь, стиль и промпты

## Реестр и сборка промптов

* `services/prompt_registry.py` — единый реестр речевых инструкций (ключи, версии, источник).
* `services/prompt_factory.py` — заводские редакции, возврат к default, история.
* `services/prompt_migrations.py` — `PROMPT_MIGRATIONS`/`PREV_*`: автоперенос канонов в PG.
  Правка активного канона — только с `PREV_`-снапшотом и байт-тестами; ручные авторские
  правки не перезаписываются миграцией.
* `services/prompt_composer.py` — один владелец сборки речи: Core + Style + Expression +
  контекстные блоки; не допускает локальных квот, вытесняющих управляющие инструкции.
* `services/chat_prompts.py`, `*_prompts.py` — модульные каноны конкретных подсистем;
  эталоны также в `plans/docs/canon/architecture.md` и `plans/docs/canon/backlog.md`.

## Персона и самосознание

* `services/bot_persona.py` — персона бота: origin `bot_self_reply`, черты, состояние,
  FIFO-ротация черт (модель «общий характер», не утечка между чатами).
* `services/self_reflection.py` — LLM-извлечение сути собственных ответов (роль `reflection`;
  пустые dedicated-настройки → основная модель, ошибка → fallback).
* `services/mca_self_model.py` — self-model snapshot и субъектные настройки.
* `services/mca_sample_library.py` — few-shot библиотека примеров; `mca_style_scope.py` —
  scoped-просьбы по стилю/темам.
* `persona_dossier_overrides` (PG) — ручные правки досье; writer пишет только производные
  `graph_facts`, ручное не перезаписывает.

## Стиль и выражение

* `services/style_policy.py` — типизированные правила формы письма (без смысловых списков слов).
* `services/mca_expression.py` — единственный владелец слоя «Выражение» (манера речи).
* `services/mca_humor_craft.py`, `mca_humor_feedback.py` — ситуационные приёмы юмора и
  обратная связь; часть существующего Experience, не второй контур.
* `services/mca_authorial_speech.py` — авторские тексты (сны/ностальгия/лор/истории).
* `services/negative_constraints.py` — детектор ИИ-клише и validator-loop.
* `services/mca_style_scope.py` — запрошенный пользователем стиль в пределах чата.

Смысловые решения (уместность, сарказм, выбор манеры) — LLM; код отвечает за структуру,
приоритеты, сохранение авторских настроек и запрет утечек.

## Авторские настройки и пределы

* Personality Core, Style/Expression, авторские примеры и функциональные системные инструкции
  не редактируются ради прохождения тестов или в несвязанных фиксах (`AGENTS.md` §3).
* Запрещены самостоятельные квоты в prompt builder'ах, обрезающие управляющие инструкции при
  достаточном окне; при смешанном лимите исправляется квота инструкций, а не вытесняется Core
  (`AGENTS.md` §4).
* Промпты и ответы не должны содержать секретов/ключей; R17-маскировка действует и в логах
  провайдеров.

## TMA/API

`web/api/speech.py` («Речь и характер»), `web/api/routes.py` (`/api/persona*`),
`web/api/chat_lore.py` (досье/лор). UI показывает источник/версию промпта и честный статус
(active/withheld/rollback), а не «сохранено», если запись не удалась.

## Тесты

Байт-тесты канонов и миграций (`tests/test_*prompt*`, `test_asap_w1_semantics*`,
`test_soul*`, `test_mca08*`, `test_mca09*`). Любая правка канона требует проверки, что
`PREV_*` и `PROMPT_MIGRATIONS` не сломаны, а авторские значения сохранены.

См. `plans/ARCHITECTURE.md` §8, `plans/docs/architecture/direct-response-pipeline.md`.
