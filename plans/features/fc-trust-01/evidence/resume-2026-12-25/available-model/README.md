# FC-TRUST-01 resume — available-agent-model simulation evidence

Дата: 2026-12-25. Результаты получены на product-коммите
`e8f3c253b650075dd8bbc26535d82064afbb0801` (база
`58faeb54c26427776b8c2d4135cf98453d986b98`, production 2.58.389
`ab2b593493f696f68d4428effcf4dc09876a016c`). Follow-up
`4b1e4ac0b089d3290437112400434351f37d75fd` (UI/CSS/docstring) и
`b5d1dda523413798a09799954b6c2e23e9d7e0a4` (человекочитаемые метки
`part_reasons`/`failure_reasons` в сводке) логику фактчека/агрегатов не
меняют.

## Что именно выполнялось

Использован существующий P0 available-model runner
`evidence/p0-factcheck-acceptance-2026-12-24/run_factcheck_available_model.py`
(копия в этой папке расширена только выбором сценариев/папки материалов,
поиском корня репозитория и append-ответами pending-запроса).

Реальный продуктовый путь: Observer/виртуальный Telegram-вход, Dispatcher,
FactCheckService, envelope-пайплайн, planner, semantic scope/assessment,
temporal verdict/validator/verbalize, semantic writer verification,
renderer/доставка и запись durable run/evidence/stage trace. Внешние границы
управляемо заменены для изолированного прогона:

* поиск/фетч — `ControlledSearch` и `SafeFetcher` по локальным controlled
  материалам из `materials/` (синтетические фикстуры, явно помечены
  `TEST/SIMULATED` / `Controlled acceptance material (Law 15 local simulation,
  not live web)` в `materials/sources_metadata.json`, с sha256/размером);
* Vision недоступен — продукт честно пишет ограничение распознавания;
* LLM-ответы — ответы доступной модели (агентской), зафиксированные в
  `responses/*.responses.jsonl` и воспроизведённые в реальном пайплайне
  (не live-вызов провайдера).

Это **не** live E2E с реальными поисковыми API/ключами и не реальный Telegram:
внешние поисковые ключи/живой авторизованный Telegram в этой среде
недоступны. FCT-175/FCT-223 остаются честно открытыми.

## Новые сценарии (FCT-150/151/169/220/503)

`scenarios_resume.json`:

* `R1_mironov_forward_calendar` — пересланный пост Миронова 10.11.2026 с
  изображением календаря 2027; проверяет установление факта предложения,
  отделение предложения от решения, даты публикации от периода 2027,
  отсутствие USD/RUB и ника участника в evidence/трассе, честное ограничение
  распознавания изображения.
* `R2_mironov_text_only` — тот же пост без изображения.
* `R3_future_rule_document` — документ, опубликованный 21.12.2026, о
  предлагаемом с 01.01.2028 сборе; будущее действие не выдаётся за
  состоявшееся.
* `R4_mironov_paraphrase` — независимая перефразировка без буквального
  совпадения; поиск находит альтернативный материал и устанавливает
  предложение, а не хардкодит исходную новость.

## Команды воспроизведения

Replay исходных P0-сценариев на кандидате:

```bash
/scratch/r05-venv312/bin/python plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/run_factcheck_available_model.py \
  --replay \
  --scenarios evidence/p0-factcheck-acceptance-2026-12-24/scenarios_p0_full.json \
  --materials-dir evidence/p0-factcheck-acceptance-2026-12-24/materials \
  --responses-dir evidence/p0-factcheck-acceptance-2026-12-24/responses \
  --work-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/work \
  --transcript-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/replay-transcripts \
  --results-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/replay-results \
  --case A1 --case A14 --case H1_reverse --case A2
```

Новые сценарии — pending/append-цикл (каждый запрос модели фиксировался в
`responses/R*.responses.jsonl`; повторный запуск без `--append-answer` идёт по
записанным ответам и завершает сценарий):

```bash
/scratch/r05-venv312/bin/python plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/run_factcheck_available_model.py \
  --scenarios plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/scenarios_resume.json \
  --materials-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/materials \
  --responses-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/responses \
  --work-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/work \
  --transcript-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/transcripts \
  --results-dir plans/features/fc-trust-01/evidence/resume-2026-12-25/available-model/results \
  --case R1_mironov_forward_calendar   # и R2/R3/R4
```

## Результаты (все `status=completed`, `errors=[]`)

| Кейс | Результат | Ключевая проверка |
|---|---|---|
| `replay A1` | подтверждается | правильный тезис не «разнесён»: «Тут разносить нечего: друг прав…»; полная `claim_trace` + `deliver` digest |
| `replay A2` | не подтверждается | ложный тезис про Гагарина/Луну опровергнут по NASA (Armstrong, Apollo 11), активный разбор без шаблонного монолога |
| `replay A14` | смешанный/без фактчека | вкус отделён от прогноза; будущее утверждение не объявлено проверенным фактом |
| `replay H1_reverse` | подтверждается частично | дата открытия Сиднейского оперного театра 1973 подтверждена, версия 1972 опровергнута, ограничение поиска названо |
| `R1` | подтверждается | Миронов предложил перенос новогодних выходных на май 2027; решение не принято; 10.11.2026 отделено от 2027; USD/RUB и `mironov_chat`/`Аня` отсутствуют в evidence/трассе; распознавание изображения честно не заявлено; доставлено 550 симв. |
| `R2` | подтверждается | текст без изображения проверен не хуже R1; ограничение медиа не выдумано; доставлено 395 симв. |
| `R3` | подтверждается частично | публикация 21.12.2026 подтверждена, введение сбора с 01.01.2028 не выдано за состоявшееся; доставлено 319 симв. |
| `R4` | подтверждается | перефразировка нашла альтернативный материал (`example.org/news/2026-11-11-mironov-may-holidays`) и установила предложение; решение не приписано; доставлено 345 симв. |

Машиночитаемая сводка и leak-проверки:
`../raw/available-model-summary.json`. Сырые результаты и транскрипты:
`results/`, `replay-results/`, `transcripts/`, `replay-transcripts/`.

## Наблюдения и ограничения (честно)

* `R1`/`R2`/`R4`: в evidence/трассе/сохранённом run нет `USD/RUB`,
  `mironov_chat`, `anya`, `Аня`; в самом prompt-запросе декомпозиции
  `<material_author>` был заполнен отображаемым именем запросившего
  («Аня»), а не автором пересланного поста — это существующее поведение
  продукта вне проверяемого acceptance (в evidence и публичный ответ не
  попало).
* `R3`: нерелевантный USD/RUB-документ открыт; в evidence row `ev-2` его
  `relation=null`, а отклонение `no_relation` и digest rationale записаны в
  `claim_trace.semantic_relations` (не в evidence row); в вердикт и публичный
  ответ это не попало — это соответствует аудиту отвергнутых evidence.
* `claim_trace` хранит digest/размеры/якоря/коды, разрешённый текст запросов
  и URL кандидатов/выдачи; сырые claim/Writer payload/rationale/quote и
  промпты в трассе не сохраняются. Полный run row намеренно хранит
  проверяемый `claim_text`/`verdict_text` и evidence `support` с маскировкой
  секретов для админ-аудита (существующий контракт панели).
* Vision/OCR в симуляции недоступен; продукт не выдал распознавание за факт.
* Live-поиск с реальными ключами и реальный Telegram не выполнялись;
  controlled-материалы синтетические, а не снятые из live-выдачи.
