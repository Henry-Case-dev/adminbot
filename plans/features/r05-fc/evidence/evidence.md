# R05-FC — фактчек (FC-01..FC-05): evidence (round 10 / live 2.58.375)

## Раунд 10 — blocking `fc-envelope-round3` (snippet-only и opened relevance)

- Продуктовый кандидат: `f2e599531d3ee5184e3335d16e55c9e75b0d1313`
  (предыдущий `fc1a8a376c989ae8f94ad8d95e878ca68346dc01`; база
  `090e3257`).
- Вход проверки:
  `/workspace/adminbot/evidence/review-source-inputs-adminbot-r05/fc-envelope-round3/`
  (`scripts/{independent_probes,verify_envelope,verify_adversarial_round8,probe_opening_variant}.py`).

### Исправления

- **Planner:**
  * `_is_standalone_commentary`: короткая восклицательная реплика/слоган/CTA
    без имён, чисел и тире с `<=1` содержательным ключом — структурная
    реакция, а не тезис; фактические короткие утверждения с `!` сохраняются.
  * `_passage_matches_claim`: существенный пересказ требует покрытия
    `>=0.7`; ведущий субъект и анкеры исключены из содержательного
    совпадения; два именованных/метрических анкера или анкер + метрика
    принимаются; документ об именованном субъекте без заявленной метрики
    даёт конкретный пробел «сумма/число»; страница о другом действии/объекте
    отклоняется.
  * `_finalize_claim`: подтверждение и опровержение требуют URL из
    `run.opened_urls`; противоречие и числовое расхождение сниппета остаются
    сигналом conflict/пробела, но не доказанным фактом; смешанные
    сниппет-конфликты честно показываются как `conflicting_evidence`.
  * `run_retrieval`: если открытая тематически подходящая страница не
    совпадает с тезисом по существу, ранее привязанный сниппет этого URL
    снимается (`off_topic`); полностью посторонняя страница-заглушка не
    отменяет сниппет как навигацию, но открытой опорой он не становится.
- **Renderer:** colon lead-in отбрасывается, если он не подтверждён
  проверенным корпусом, не является авторской критикой и не согласованной
  сводкой вердикта/пробела; сводка `insufficient_evidence` разрешена только
  при наличии supported-части.
- **Тесты:** `tests/test_r05_fc_factcheck.py` — **92 passed** (+3 теста
  round 10: реакции vs фактические восклицания, matcher-негативы,
  snippet-only не подтверждает, чужие открытые страницы без supports,
  конкретный number-gap). В 5 существующих контрактных файлах ожидания
  подтверждения переведены на открытый документ, а conflict/расхождение
  сниппета сохранены (FC-03).

### Проверки кандидата `f2e599531`

- `tests/test_r05_fc_factcheck.py`: **92 passed** (файл в
  `round10_focused_contracts_candidate.txt` вместе с focused-набором).
- Сфокусированные контракты (`r05_fc + factcheck_subject_contract +
  fc_trust_render + fc_trust_acceptance + factcheck_fc_r1_fix +
  evol_fc_evidence_style + rlr_numeric + ur26`): **265 passed, 7 skipped**
  (`round10_focused_contracts_candidate.txt`).
- Adjacent A (`round8_adjacent_A_files.txt`, 52 файла): **1258 passed,
  9 skipped, 0 failed** (`round10_adjacent_A_candidate.txt`).
- Adjacent B (`round8_adjacent_B_files.txt`, 62 файла): **1405 passed,
  12 failed, 9 skipped** (`round10_adjacent_B_candidate.txt`; summary —
  `round10_adjacent_summary.txt`). Все 12 падений совпадают с baseline
  `round9_adjacent_B_baseline_4ea3.txt`: 6 voice01, 1 admission, 3 rlr
  numeric, 2 ur26.
- `verify_envelope.py`: **42 PASS, 0 FAIL, OVERALL: PASS**
  (`round10_verify_envelope.txt`), включая snippet-only not confirmed и
  non-court open article confirmed.
- `independent_probes.py`: все `FORBIDDEN_PRESENT=[]`; matcher pairs
  соответствуют ожиданию; `unrelated company+10` и `Kamchatka+44` —
  `insufficient_evidence opened=0 evidence=[]`; `snippet-only offline` —
  `partially_confirmed opened=0`; `genuine paraphrase` —
  `partially_confirmed opened=1`; `English anchor bridge` — `confirmed
  opened=1` (`round10_independent_probes.txt`).
- `verify_adversarial_round8.py`: exit 0; `CONTRADICTORY_PROSE_PRESENT=[]`,
  реакции исключены, genuine claims сохранены, eastrussia `opened=0`,
  English bridge открыт (`round10_adversarial.txt`).
- `probe_opening_variant.py`: police — `insufficient_evidence opened=0`,
  eco — `partially_confirmed opened=1 supports` (`round10_opening_probe.txt`).
- Live search (`ADMINBOT_R05_FC_LIVE_SEARCH=1`): 2 попытки завершились
  внешним `ddg: empty results` / `refs_collected=0` при `queries_used>0`
  (`round10_live_search_attempt1_failed.txt`,
  `round10_live_search_attempt2_failed.txt`); это внешняя недоступность
  поисковой выдачи, не изменённый обработчик. Live model — **1 skipped**
  (нет LLM-конфигурации в контейнере, `round10_live_model_blocked.txt`);
  обычный запуск — 2 skipped (`round10_live_skipped.txt`).
- `git diff --check`, `py_compile` изменённых файлов — OK.

### Остаточные ограничения

- Production real-model live для `envelope_temporal` — **pending** до deploy
  `2.58.376` (deploy/version bump не выполнялись).
- Vision provider external server error остаётся внешним ограничением;
  живой Telegram/Mini App, gateway/profile/root evidence не запускались.
- Внешняя нестабильность поисковой выдачи в контейнере не позволила
  подтвердить live-search в этом раунде; детерминированные и независимые
  проверки открытия/релевантности пройдены, прежний live-search PASS
  сохранён в `round9_live_search_candidate.txt`.

## Раунд 9 — blocking B1/B2/B3 по `fc-envelope-round2`

- Продуктовый кандидат: `fc1a8a376c989ae8f94ad8d95e878ca68346dc01`
  (предыдущий `b4f2239a2783449fccde44be940c5a587067e1df`, HEAD проверки
  `4ea3be5fc5f36672acaf28d58713dc2df452b172`, база `090e3257`).
- Вход проверки:
  `/workspace/adminbot/evidence/review-source-inputs-adminbot-r05/fc-envelope-round2/validation.md`
  и `scripts/{verify_envelope,verify_adversarial_round8,probe_opening_variant}.py`.

### Исправления

- **B1 (blocking) `services/factcheck_renderer.py`:**
  * substantive grounding для colon lead-in: требуется `>=2` совпавших
    содержательных термина и покрытие `>=60%` проверенного корпуса (одно
    generic-слово вроде `присяжные` больше не оправдывает вывод);
  * общий запрет полностью неподкреплённой prose-констатации сохранён;
  * согласованные с итогом voice-сводки допускаются только как lead-in:
    `supported`+positive verdict-voice и `insufficient_evidence`+negative
    критика (сохраняет существующие case3/sc10 без открытия положительным
    противоречиям при недостатке данных).
  * Проверка adversarial: A1/A2/A3/A4 (`всё верно решили`, `суд всё решил
    верно`) удалены во всех позициях, A5 grounded lead-in сохранён.
- **B2 (blocking) `services/factcheck_planner.py`:**
  * сигнатура без эмодзи распознаётся только по очень короткому
    латинскому/цифровому маркеру 1–2 символа перед тире (`W — значит White.`);
    фактические copular-клаймы (`Илон Маск — основатель Tesla.`,
    `OpenAI — разработчик ChatGPT.`, `Apple — американская компания.`,
    `Москва — столица России.`) сохранены;
  * короткие standalone-реакции/междометия/слоганы/emoji/подписи
    исключаются в любой позиции общим структурным правилом
    (`_is_standalone_commentary`), но фактические короткие утверждения
    (`Работы завершены.`, однословное имя `Маша`) сохраняются; явный вопрос о
    подписи/авторе сохраняет подпись и названную реакцию.
- **B3 (blocking) `services/factcheck_planner.py`:**
  * `_passage_matches_claim` переведён на `stem_word` + чередование основы
    (`снизила/снижение`, `выбросы/выбросов`, русские и английские флексии),
    плюс собственные структурные анкеры (число/метрика/сущность): принимается
    существенный пересказ (>=2 термина и >=50% активных основ), либо >=2
    собственных анкера (Tesla + 12 / S&P + 2.1), либо анкер + содержательный
    термин (10% + выбросы). Посторонняя eastrussia-страница без собственных
    анкеров/существенного совпадения по-прежнему отклоняется; англоязычный
    якорный мост сохранён.
- **Тесты `tests/test_r05_fc_factcheck.py` (+7, всего 89):** shared-generic
  lead-in в первой/средней/последней позиции; genuine dash/короткие факты;
  standalone-реакции во всех позициях + explicit signature ask; морфологические
  пересказы RU/EN и структурные анкеры; реальный `run_retrieval` с открытием
  перефразированной статьи vs snippet-only. На чистом `4ea3be5fc` новые
  round-9 тесты — **7 failed** (`round9_new_tests_baseline_summary.txt`).
- **Гигиена evidence:** исправлен `round8_new_tests_baseline_summary.txt`
  (фактический baseline f2e11: **5 failed / 2 passed**), удалён лишний
  blank line в EOF `round6_b1_cause_after.txt`; `git diff --check
  090e3257..HEAD` после коммита — clean.

### Проверки кандидата `fc1a8a37`

- `tests/test_r05_fc_factcheck.py`: **89 passed** (`round9_unit_candidate.txt`).
- Сфокусированные контракты: **262 passed, 7 skipped**
  (`round9_focused_contracts_candidate.txt`).
- Adjacent A (точный список в `round8_adjacent_A_files.txt`, 52 файла):
  **1255 passed, 9 skipped, 0 failed** (`round9_adjacent_A_candidate.txt`);
  baseline `4ea3be5fc`: **1248 passed, 9 skipped**
  (`round9_adjacent_A_baseline_4ea3.txt`; +7 новых тестов).
- Adjacent B (`round8_adjacent_B_files.txt`, 62 файла):
  **1402 passed, 12 failed, 9 skipped** (`round9_adjacent_B_candidate.txt` +
  `round9_adjacent_summary.txt`); baseline `4ea3be5fc`: **1395 passed, те же
  12 failed, 9 skipped** (`round9_adjacent_B_baseline_4ea3.txt`).
- `verify_envelope.py`: **42 PASS (41 check + OVERALL), 0 FAIL**
  (`round9_verify_envelope.txt`), включая 5b/5c.
- `verify_adversarial_round8.py`: A1–A4 `CONTRADICTORY_PROSE_PRESENT=[]`,
  A5 grounded сохранён, leading/middle reactions исключены, genuine mixed/Latin
  dash и `Работы завершены.` сохранены, eastrussia `opened=0/supports=False`,
  English anchor bridge открыт (`round9_adversarial.txt`).
- `probe_opening_variant.py`: `Компания снизила выбросы на 10%.` →
  **partially_confirmed, opened=1, supports** (`round9_opening_probe.txt`).
- `ADMINBOT_R05_FC_LIVE_SEARCH=1`: **1 passed** (23.49 s,
  `round9_live_search_candidate.txt`); live model — **1 skipped** (нет LLM
  конфигурации в контейнере), обычный запуск — 2 skipped; `git diff --check`,
  `compileall` — OK.

### Остаточные ограничения

- Production real-model live для `envelope_temporal` **pending до deploy
  2.58.376** (deploy/version bump не выполнялись).
- Vision provider external server error в `live-fc-375` Case 3 остаётся
  внешним ограничением.
- Промпты/личность/владельческие настройки, root evidence/gateway и production
  не затрагивались.

---

## Раунд 8 — устранение blocking B1 по независимой проверке `fc-envelope-verify`

- Продуктовый кандидат: `b4f2239a2783449fccde44be940c5a587067e1df`
  (предыдущий `8d7fd1a08016926b6c1803f3836baf32bfbbe4b1`, HEAD проверки
  `f2e11e24494eeaf2d3a44bafed31cb4acc5d4133`).
- Вход проверки:
  `/workspace/adminbot/evidence/review-source-inputs-adminbot-r05/fc-envelope-verify/validation.md`
  и `logs/verify_envelope.txt` (§5b/5c — воспроизведение B1).

### Исправления

- **B1 (blocking) `services/factcheck_renderer.py`:**
  * удалена позиционная поблажка `grounded_lead_in` (`position != last_position`):
    любой colon lead-in без реального пересечения с проверенным корпусом
    отбрасывается в первой/средней/последней позиции;
  * добавлен общий запрет полностью неподкреплённой prose-констатации
    (`len(terms)>1 and not (terms & corpus)`), кроме авторской критики,
    exact-part-support и согласованного verdict-voice; поэтому
    `Итого: суть новости верная, заголовок жизнеспособный.` не отправляется
    рядом с bullet `данных недостаточно` ни в одной формулировке/позиции;
  * после reorder нормализуются пустые/хвостовые разделители предложений
    (перенесённое последнее предложение с `sep=""` получает пробел перед
    следующим), пунктуация/сокращения не переписываются: устранена склейка
    `...по ст. 105 УК РФ.Итого: ...`.
- **FC-02 (nonblocking) `services/factcheck_planner.py`:**
  * самостоятельные хвостовые реакции (`\n\nНет слов.`) исключаются тем же
    структурным tail-reaction правилом, что и вложенные последние предложения
    (без словаря фраз); standalone-абзац более не становится тезисом;
  * подпись без ведущей эмодзи-декорации (`W — значит White.`) распознаётся
    структурно (короткая строка с тире + смешанные алфавиты/короткий латинский
    маркер); явный вопрос о подписи по-прежнему её сохраняет.
- **FC-03 (nonblocking) `services/factcheck_planner.py`:**
  * открытый HTML-документ засчитывается как `opened`-доказательство только
    при содержательном совпадении с тезисом (`_passage_matches_claim`):
    ≥2 собственных содержательных термина части либо ≥2 собственных
    структурных анкера (сущность/иноязычный термин/метрика, напр. Tesla + 12);
    общий регион/контекст материала/короткие слова (`мать`, `год`, `почти`,
    `5`) не превращают чужую статью сайта в `supports`. Англоязычный якорный
    мост и обычные российские открытые статьи сохранены; API/тесты 1248/1395
    это подтверждают.
- **Тесты `tests/test_r05_fc_factcheck.py` (+7, всего 82):**
  реальный `run_factcheck` с ungrounded lead-in в первой/средней/последней
  позиции, grounded lead-in сохраняется, reorder без склейки, standalone
  реакция/подпись без запроса о подписи и с запросом, посторонняя открытая
  страница не становится opened-supports, live-фикстуры 1425/1430 уже
  покрыты `TestR05EnvelopeLiveShape` (exact `LIVE_FCP01_TEXT`/`LIVE_FC02_CAPTION`).
  На чистом `f2e11` новые тесты дают 5 failed / 2 passed
  (`round8_new_tests_baseline_summary.txt`).
- **Воспроизводимость смежных тестов:** сохранены точные списки файлов и
  команды `round8_adjacent_A_files.txt`/`round8_adjacent_B_files.txt`;
  сводка — `round8_adjacent_summary.txt`.

### Проверки кандидата `b4f2239a`

- `tests/test_r05_fc_factcheck.py`: **82 passed** (`round8_unit_candidate.txt`).
- Сфокусированные контракты: **255 passed, 7 skipped**
  (`round8_focused_contracts_candidate.txt`).
- Adjacent A (точный список в `round8_adjacent_A_files.txt`, 52 файла):
  **1248 passed, 9 skipped, 0 failed** (`round8_adjacent_A_candidate.txt`);
  baseline `f2e11`: **1241 passed, 9 skipped** (+7 новых тестов).
- Adjacent B (точный список `round8_adjacent_B_files.txt`, 62 файла):
  **1395 passed, 12 failed, 9 skipped** (`round8_adjacent_summary.txt`);
  baseline `f2e11`: **1388 passed, те же 12 failed, 9 skipped** — паритет,
  новых падений нет.
- `verify_envelope.py` (независимый скрипт проверяющего): **42 PASS, 0 FAIL,
  OVERALL PASS** (`round8_verify_envelope.txt`), включая §5b/5c.
- `ADMINBOT_R05_FC_LIVE_SEARCH=1`: **1 passed** (19.66 s,
  `round8_live_search_candidate.txt`); `ADMINBOT_R05_FC_LIVE=1` модельный
  тест — **1 skipped** (`no effective product LLM configuration`), обычный
  запуск — 2 skipped. `git diff --check`, `compileall` — OK.

### Остаточные ограничения

- Production real-model live acceptance для `envelope_temporal` остаётся
  **pending** до deploy `2.58.376` (в этой задаче deploy/version bump не
  выполнялся; production 2.58.375 — старый `live-fc-375`).
- Vision provider external server error в `live-fc-375` Case 3 не относится к
  этому исправлению и остаётся внешним ограничением; caption-only путь
  проверен детерминированно.
- Промпты/личность/владельческие настройки не изменялись; gateway/root
  evidence/production не затрагивались.

---

## Раунд 7 — живой FC-дефект production 2.58.375 (`envelope_temporal`)

- Продуктовый кандидат: `8d7fd1a08016926b6c1803f3836baf32bfbbe4b1`.
- Предыдущая база/кандидат: `090e3257dab72a0fbc6dc79f376340762538ed69` /
  `dfbd5f913353cc972cd75ff1bb1fa7261d03df8f`; HEAD перед раундом:
  `742aa789e0d609bd92aeb846b0eed4a4cb0b6b0d`.
- Живой вход/выход и разбор: `evidence/review-source-inputs-adminbot-r05/live-fc-375/`
  (`fc01_sent_text.txt`, `fc02_caption.txt`, `validation.md`, raw response 1425/1430).
- Диагноз production: единый `orchestrator_v2` / `v2:envelope_temporal`;
  envelope-декомпозиция использовала наивный split (склеенный заголовок+абзац,
  подписи `Нет слов.`/`⚪ W — значит White.` как тезисы), retrieval возвращал
  сырой HTML/скрипты Lenta вместо полного текста статьи и не переиспользовал
  открытый материал для соседних частей, Writer не получал открытые выдержки,
  финальный renderer пропускал неподкреплённую мотивацию/медицинскую связку и
  противоречащий итог через широкий lead-in/attribution bypass.

### Изменения кандидата

- `services/temporal_factcheck.py`: envelope `decompose_claim` переиспользует
  границы planner (`_claim_unit_fragments`: заголовок/абзац/цитата/подпись,
  dedupe, сохранение source_fragments); аварийная деградация сохраняет
  границы абзацев/предложений; 32 — порция, хвост 40 предложений сохранён.
- `services/factcheck_planner.py`:
  * составной запрос для merged-первой части (заголовок + повтор/итог) по
    региону/сущностям/возрасту-числам/отношению-обвинению из частей; обычные
    независимые планы 2.58.200 сохранены (точные query-тесты зелёные);
  * case-insensitive регион после предлога, расширенные термины уточнений;
  * основной текст HTML — через существующий `trafilatura` (REUSE), без
    `<script>/<style>/<nav>/cookie` и teaser-лент; fallback — штатный разбор
    абзацев; лимит открытия 64КБ→1МБ (RIA/RG/агентства открываются целиком);
  * passage — непрерывный релевантный диапазон абзацев, внутренние абзацы
    (период/квалификация/основание/обжалование) не теряются;
  * один открытый документ проверяется против частей без кандидатов только
    при содержательном совпадении (≥2 терминов) и relevance; части с
    техническим сбоем/дедлайном не маскируются.
- `services/factcheck_service.py`: `merge_claim_coverage` публикует части по
  серверному покрытию в его порядке, стабильные `claim_id`/`part_id` и
  канонический текст тезиса, отбрасывая лишние/старые части модели; payload
  вербализатора получает открытые проверенные выдержки `evidence` с
  провенансом (поле существующего контракта без изменения промптов/личности).
- `services/factcheck_renderer.py`: финальный guard строже к неподкреплённой
  атрибуции/заключительному итогу и relation-связям (мотив, ложная медсвязка),
  snippet-only не становится доказательным корпусом при наличии claim-покрытия,
  URL не дублируется между body и bullet-строками, порядок/статусы частей
  сохранены.
- `tests/test_r05_fc_factcheck.py`: +6 envelope live-shape тестов (реальный
  `run_factcheck` + реальный `FactCheckService`: decompose, composite-запрос,
  открытый passage/скрипты/навигация, кросс-частичное открытие, sent-message
  с inline-ссылкой и guard от мотива/медсвязки/итога/подписей, caption-фикстура
  FC-02, prose-vs-bullet). `tests/test_r05_fc_live.py`: live-search проверяет
  открытый полный текст статьи (не сырой HTML/скрипт, не только сниппет).

### Проверки кандидата `8d7fd1a0`

- `tests/test_r05_fc_factcheck.py`: **75 passed** (`round7_unit_candidate.txt`).
- Сфокусированные затронутые контракты (`r05_fc + factcheck_subject_contract +
  fc_trust_render + fc_trust_acceptance + factcheck_fc_r1_fix +
  evol_fc_evidence_style + rlr_numeric + ur26`): **248 passed, 7 skipped**
  (`round7_focused_contracts_candidate.txt`).
- Смежный набор фактчека (`test_factcheck*`, `test_fc_*`, `test_r05_fc*`,
  `test_*temporal*`, `tests/factcheck_acceptance/`): **1381 passed, 12 failed,
  9 skipped**; на чистом архиве HEAD `742aa789` — **1375 passed, те же 12
  failed, 9 skipped** (`round7_adjacent_candidate.txt`; +6 новых тестов).
  Все 12 совпадающих падений — существующие контейнерные/config/порядковые
  (6 voice-composer, 1 admission, 3 rlr numeric при общем прогоне, 2 ur26 при
  общем прогоне); в отдельных прогонах соответствующие файлы зелёные.
- `ADMINBOT_R05_FC_LIVE_SEARCH=1 pytest tests/test_r05_fc_live.py::test_live_search_and_open_are_separate`:
  **1 passed** (`round7_live_search_candidate.txt`); реальный поиск/open
  воспроизвёл открытые статьи (RIA/RG/KamchatkaMedia/региональные) с 105/156,
  периодом, неустановлением события и обжалованием, без скриптов/навигации;
  компактный probe — `round7_live_retrieval_probe.txt`.
- `ADMINBOT_R05_FC_LIVE=1 ...::test_live_full_search_and_model`: **1 skipped** —
  блокер тот же: `no effective product LLM configuration` в контейнере
  (`round7_live_model_blocked.txt`); обычный запуск `test_r05_fc_live.py` —
  2 skipped. Живой production-реролл — после R05-RELEASE/deploy, не в раунде 7.
- `git diff --check`, `compileall` — OK.

### Остаточные ограничения

- Живой модельный/Telegram-реролл в production не выполнялся (нет LLM
  конфигурации в контейнере и deploy вне задачи); проверена вся детерминированная
  и поисковая часть на реальных границах поиска/сети, LLM-граница —
  детерминированный data-only двойник.
- Промпты/личность/настройки владельца не изменялись; production/VPS,
  version bump, root evidence/gateway не затрагивались.
- Сырые production-выдержки/вердикты в `/tmp/opencode/r05_prod_*` и
  `/tmp/opencode/basecheck` — временные, не входят в Git; evidence содержит
  только обезличенные результаты.

---

## История раундов 1–6 (сохранено)

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `dfbd5f913353cc972cd75ff1bb1fa7261d03df8f`.
- Ветка: `feature/r05-fc-factcheck`, worktree
  `/scratch/worktrees/b09e23f3a1543f6e/R05-FC-4b9dbec86ddc-6cb15e4b`.
- Дата проверки: 2026-12-21.
- Изменены только `services/factcheck_planner.py`,
  `tests/test_r05_fc_factcheck.py` и этот evidence-каталог. Промпты, личность,
  renderer, секреты, права/цены, web и данные не изменялись; deploy/version bump
  не выполнялись; root evidence/gateway не затрагивались.

## Воспроизведение на базе и результат кандидата

- `baseline_pytest_090e3257.txt`: актуальный файл
  `tests/test_r05_fc_factcheck.py` (69 тестов) на чистом извлечении базы
  `090e3257` — **41 failed, 28 passed**.
- `fixed_pytest_candidate.txt`: он же на кандидате — **69 passed, 1 warning**.
- `factcheck_contracts_candidate.txt`: смежный набор
  (`test_factcheck*.py`, `test_fc_*.py`, `tests/factcheck_acceptance/`,
  `test_r05_fc_factcheck.py`) — **1138 passed, 7 skipped**.
- Дополнительно clean-run: `test_evol_factcheck_critical` 11,
  `test_evol_vision_sync_wave2` 27, `test_rc_target_media_evidence` 31,
  `test_evol_fc_evidence_style` 24, `test_cfg07_egress_dictionary` 67,
  `test_cfg07_guard_tail` 29, поисковые `test_search_*` 16/20/35.
- `git diff --check`, Python compileall и `node --check web/app.js` — OK.

## Закрытие блокеров раунда 6

### B1 · FC-02: полный токен аргументов и гейт для всех merge-веток
- `_dedupe_args` больше не использует `term_key` с обрезкой до 6 символов:
  аргументы сравниваются по полному нормализованному токену
  (`_dedupe_token`). Коллизии `гражданина/гражданку`,
  `материалы/материю`, `Иванова/Ивановича` устранены.
- `_object_person_gate_compatible` применяется ко всем веткам слияния
  `_dedupe_args_compatible`, включая ветку точного равенства объектов;
  ветка `norm in old_norm` также проходит `_dedupe_args_compatible`.
  При наличии уверенного человек-термина требуется уверенный термин того же
  рода; неизвестные/собственные/неодушевлённые формы не смешиваются с людьми.
- Разделяются (n=2, src=1): `гражданина/гражданку` (оба порядка, в т.ч.
  `Оправдали гражданку`, `Гражданина/Гражданку оправдали`), `гражданина
  виновным / гражданку виновной`, `материалы/материю` (в т.ч. subjectless),
  `Иванова/Ивановича`, `компанию виновной/виновным`, а также все ранее
  закрытые пары `инженер/врач`, `мужчину/женщину`, `Иванова/женщину`,
  `банк/мужчину`, `фирму/мужчину`, `мужчину/гражданку`, `Братова/мужчину`,
  `материалы/женщину`.
- Сохранены истинные дубли (n=1, src=2, исходные фрагменты): `инженера/
  инженера`, `банк`, `материалы`, `Иванова`, `Иванова/Иванова оправдали`,
  `Братова`, `мать→женщина`, `брат→мужчина`, `сестра→женщина`,
  `гражданин→мужчина`, `гражданка→женщина`, `Присяжные ... мать /
  Женщину оправдали`, `KAMCHATKA_POST` (один оправдательный тезис, src=2).

### B2 · FC-03: строгая английская датовая структура
- Принимаются только настоящие английские даты:
  * `Month D, YYYY` (запятая + сразу год): `on May 5, 2024`, `Mar 5, 2024`;
  * `D Month YYYY` (день + месяц + сразу год): `5 November 2024`;
  * `Month YYYY`: `In March 2025`, `Sept 2024`;
  * `preposition + Month` (опционально год): `during March`, `in May`,
    `in May 2025`;
  * периоды `From May 2024 to June 2025`, `between May and June 2024`,
    `Between 5 May and 6 June 2024`.
- Больше не принимаются `Month + число` без запятой и непосредственного года,
  `march 3 miles`, `March 5 steps/workers/soldiers`, `March 3` в имени
  `The band called March 3 performed`, `May 5 kilometers ...` и далёкий год
  из другого предложения. `March 5 steps forward in 2025.` и
  `March 5 workers to the site in 2025.` дают только `tf='2025'` (обычный
  fallback по явному году), `event_at=None`; `March 5 soldiers...`,
  `The band called March 3...`, `May 5 kilometers...` — `tf=''`.
- Строчные `march/may` (глагол/модальность) по-прежнему не являются месяцем;
  `The runners will march 3 miles in May 2025.` → `tf='in May 2025'`,
  `event_at=None`, без `march 3` в запросе.
- Русские точные словоформы/границы/диапазоны и query-бюджет сохранены.

### B3 и ранее закрытое
- `factcheck_renderer.py` не менялся: relation/causal-проверка, формат,
  ссылки, snippet-only, c2 gap, Interfax и chunking сохранены.
- `round6_reviewer_probe_after.txt` — вывод
  `fc-round6/scripts/round6_probe.py`; `round6_b1_cause_after.txt` — вывод
  `round6_b1_cause.py`; `round6_after_probes.txt` — компактный журнал.

## Live и остаточные ограничения

- Live без флагов (полный файл `test_r05_fc_live.py`): **2 skipped**
  (`live_checks_candidate.txt`).
- `ADMINBOT_R05_FC_LIVE_SEARCH=1` (отдельный search-тест): **1 passed**
  (21.69 s, `live_search_candidate.txt`).
- `ADMINBOT_R05_FC_LIVE=1` (отдельный model-тест): **1 skipped, not PASS** —
  `blocked: no effective product LLM configuration
  (base_url/api_key/model) in this container` (`live_model_candidate.txt`).
  Живой Telegram/Mini App, gateway/profile/root evidence и production не
  запускались.
- `same meaning reprint KAMCHATKA-like` (`На Камчатке присяжные оправдали
  мать. / Женщину оправдали на Камчатке.`) остаётся n=2 — неблокирующий
  остаток.
- Неуверенные/собственные/неодушевлённые объекты и английские даты вне
  перечисленных строгих форм намеренно не угадываются: слияние только при
  точном совпадении объекта (консервативно).
- `render_factcheck/render_plain` с `verdict=None` без проверенных частей —
  passthrough по контракту; основной `CheckedVerdict` поток валидируется.
- Внешний лимит `SafeFetcher` (`too_many_bytes`) не ослаблялся.
