# Независимое ревью CL-02 close-out (docs-only)

**Reviewer:** независимый Reviewer, docs-only. **Время:** 2026-11-20 09:42 +12:00.
**Проверенный кандидат:** отчёт `plans/features/self-diag-01/corrective-2026-11-13/closeout-report-2026-11-13.md`, commit `15f6cb80794f6b64cc60ba9d030094d2d192066b`, sha256 `b83c592062050c8706868a4acbba58b1794af518a8b14d9e57e26a6e11831004`, 102 строки.
**Контекст:** readiness `plans/features/self-diag-01/evidence/readiness-2026-11-20.md` (sha256 `d92499ae9272d76fe76e762020feaaff8384426676e08edf710424825a39e532`): 165 VERIFIED / 40 RFL / 1 PENDING / 0 REVIEW; карта `8775afe643584246965b250ea1d52df42caaf8be9cb26f8f77867aa4d3e1a21e` привязана к 2.58.199, production - 2.58.220.
**Scope:** только отчёт и цитированные им артефакты. Продукт/тесты/SSH/UI не затрагивались, corrective-код повторно не ревьюился, карта/`progress_scope` не менялись, коммит не создавался.

## Вердикт

**Approved** для привязки `SD1-COR-CL-02` к этому отчёту + настоящему review-артефакту. Заявлений `CL-02=VERIFIED`, `delivery=PASS`, `DONE` в отчёте нет; CL-02 остаётся `PENDING` до действия PM. После привязки ожидаемо `engineering_delivery=PASS`, `acceptance=PENDING_FUTURE_EVIDENCE`, 40 deferred RFL.

## 1. Четыре обязательных пункта §9

| Пункт §9 | Раздел отчёта | Проверенные локусы | Результат |
|---|---|---|---|
| (a) почему первоначальная приёмка не выявила неработающий пользовательский сценарий | §1 | `evidence/final/review-final-454727ed.md` §Limits; `evidence/final/binding-final-454727ede7a2577b80dbef1b5d9c1ce3c4a3342d.md` §8; `architecture-corrective.md` (a),(c); owner input §0 и §9 (строка 910); map `deployment_2_58_197` | Покрыт по существу: приёмка была predeploy-проверкой `454727ed`, реальные Telegram/production-сценарии не выполнялись, дефект лежал в одиночном `llm.generate` без tool-loop. |
| (b) какие изменения устранили причину | §2, таблица причин и изменений | `review-core-76fcb829.md` ledger rows 1, 3-7; `ag-traces-76fcb829.json` routes B-F; `journal-access-evidence.md` §§4-5; `release-2.58.199/identity-journal.md`; `release-2.58.199/deploy.md` §Deploy sequence; `requirements-map.json` `corrective_2026_11_13_accounting` | Покрыт: 25cc299e (tool-loop/continuation/L1), 76fcb829 (typed decision/Writer), ea9e9f2a (identity/counters), 1f2156ea (journal evidence), d20a7f73 (release train). DDL/migrations 0 и новые флаги/настройки 0 подтверждены accounting-блоком. |
| (c) чем доказано отсутствие лексического хардкода | §3, три слоя | `anti-hardcode-audit-76fcb829.md` §§2-3; `semantic-live-76fcb829.json`/`.md`; `review-core-76fcb829.md` ledger и «Три независимые опоры» | Покрыт: механический скан + закрытые typed-enum + независимый trace; semantic live 2x9 (4/4 positive, 5/5 negative, единственный флип `neg_external` только в `target`). |
| (d) какие реальные действия выполнил бот | §4, трассы A-G + production-проверки | `ag-traces-76fcb829.json` (A-G); `release-2.58.199/deploy.md`; `identity-journal.md`; `postdeploy-read.txt` | Покрыт: harness-трассы с реальными ToolRouter/БД/Writer-путём, отдельно read-only production-проверки 2.58.199; Telegram/LLM в smoke не заявлены. |

## 2. Хэши и наличие артефактов

- sha256 самого отчёта совпадает с commit `15f6cb80` (проверено чтением blob из Git и рабочего файла): `b83c592062050c8706868a4acbba58b1794af518a8b14d9e57e26a6e11831004`.
- Все **16/16** sha256 из §7 совпали с фактическими файлами; все пути существуют.
- Дополнительно цитируемый `binding-core-76fcb829-semantic-utf8.md` существует (sha256 `6f2271c84eecf4ebbfe6ebd145131a3f5eeca0c8952b8b23330f6f9bb8ae1e42`), но в §7 не включён. Корректный локус для row 4 - `binding-core-76fcb82962592a8e099239cd11e6c34ff13cf407.md` §2 (sha256 `142604893a0147512de3a375add25814fefe83b0c20606f4ff8f9b3d4e9a32ae`), см. §4 ниже.

## 3. Границы и отсутствие завышения статуса

- Harness не равен production: отчёт прямо отделяет трассы A-G от production-проверок; journal-ступень локально - fixture, semantic live - локальный провайдер, production Telegram/LLM не заявлены.
- 40 уникальных RFL не выданы за проверенные; `REVIEW` - 0, `PENDING` - 1 (`SD1-COR-CL-02`); `DONE`/`VERIFIED` не заявляются.
- Карта остаётся на 2.58.199; production 2.58.220; перепривязка не заявлена.
- Родительский эпик не переоткрывается (owner input §9, строка 918).
- `review-core-76fcb829.md` честно раскрыт как PM-фиксация вердикта Reviewer (оригинальный reviewer-файл отсутствовал); `binding-core-*` - PM-привязка, не независимое ревью; механический скан - вспомогательный.

## 4. Независимая проверка и наблюдения (non-blocking)

**Проверки, выполненные независимо:** пересчёт 16 хэшей; `git diff --name-only/--numstat 23477658..76fcb829` по product-поверхности - 11 файлов, 670 добавленных строк; в добавленных строках 0 новых `import re`/`re.compile`, 0 новых `KEYWORDS|PHRASES|SYNONYMS|TRIGGERS =`, 1 ложное срабатывание `texts = [text for text in texts if text]`; semantic JSON - 2 серии x 9, 4/4 positive с `tool.status=ok/verified=true`, 5/5 negative без tool call, флип только `neg_external.target`; map - 212 required records / 206 unique, 165 VERIFIED / 40 RFL / 1 PENDING / 0 REVIEW, 41 RFL-запись (19 manual + 22 inventory, из них 21 unique); сверка полей трасс A-G; точечная проверка кода `_diagnostic_guard` (pre-dispatch) и `_diagnostic_output` (перед возвратом); `_bot()` в тесте - `AsyncMock`, модельный провайдер - `_FlowLLM` fixture.

**Non-blocking errata (не меняют вердикт, но должны быть учтены при следующем docs-touch):**

1. **Неверная вторичная ссылка в §2, row 4.** `binding-core-76fcb829-semantic-utf8.md` §4 - это «Test status (unchanged candidate)», а не описание typed-decision дефекта. Корректный локус - `binding-core-76fcb82962592a8e099239cd11e6c34ff13cf407.md` §2 «BLOCKER 1 - continuation now reaches Writer and delivered answer». Утверждение уже поддержано основной ссылкой `review-core-76fcb829.md` row 4, поэтому дефект несущественный для приёмки, но ссылку следует исправить/добавить в §7 при правке.
2. **§4, фраза «Production-действия (read-only...)».** Read-only относятся к проверкам; сам deploy 2.58.199 включал запись `.deploy/release.json` и `systemctl restart admin_bot` (`deploy.md` §Deploy sequence, §2 отчёта это тоже описывает). Формулировку лучше разделить: «production verification (read-only checks); deploy - отдельная mutation-операция». На выводы по четырём пунктам не влияет.
3. **§5, «31 corner-case §15».** Это число повторяет формулировку `SD1-D7-02` в карте, но фактическая таблица §15 источника содержит 29 строк кейсов. Это pre-existing расхождение карты/источника, а не доказательство CL-02; карту по этому отчёту перепривязывать нельзя. PM следует учесть отдельно.
4. **§7 назван «индекс цитированных артефактов», но не содержит `binding-core-*`.** После исправления п. 1 добавить его хэш или переименовать индекс в «индекс основных артефактов»; иначе индекс неполон.
5. **§4, row C: steps `l1_planner, orchestrator, orchestrator, l2_writer`.** В `ag-traces` после `l2_writer` есть завершающий `null`; список в отчёте его опускает. Косметика, на смысл не влияет.
6. **«Реальные ... Writer/send» в §4** означают production-путь кода; транспорт - `FakeBot`/`AsyncMock`, модель - `_FlowLLM` fixture. Отчёт это смягчает фразой «harness-окружение» и «production-эквивалентность не заявляется», но при следующей правке стоит назвать оба fixture явно.

## 5. Остаточные пределы доказательства

- Corrective-код и тесты повторно не ревьюились (вне scope по заданию); настоящий артефакт проверяет только полноту и честность close-out-отчёта.
- Трассы A-G - harness: journal-ступень fixture, модельный провайдер детерминированный; реальная Telegram-доставка и production-LLM не проверялись.
- Semantic live - локальный `nano-gpt.com` / `deepseek/deepseek-v4.1-flash`, не production route/model/context.
- Production smoke 2.58.199 - read-only проверки; deploy включал manifest/restart; Telegram-сообщение, тело промпта и LLM-вызов в smoke не выполнялись.
- 40 RFL остаются postdeploy/future evidence; карта 2.58.199, production 2.58.220; DONE/полный VERIFIED не достигаются этим отчётом.
- `review-core-76fcb829.md` - PM-транскрипция вердикта независимого Reviewer, а не авторский файл Reviewer; это раскрыто в отчёте и не выдаётся за первоисточник.

## 6. Итог

Отчёт закрывает обязательство `SD1-COR-CL-02` по существу: все четыре пункта §9 раскрыты, ключевые утверждения имеют проверяемые локусы, 16/16 хэшей совпадают, границы honest, статусы не завышены. Указанные errata non-blocking; они не создают нового требования и не отменяют приёмку. **Approved** для привязки PM. Настоящий артефакт не заявляет `VERIFIED`, `delivery=PASS`, `DONE` и не меняет карту/`progress_scope`.
