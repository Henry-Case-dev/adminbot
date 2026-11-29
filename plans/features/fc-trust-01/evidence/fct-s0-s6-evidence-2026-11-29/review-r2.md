# Независимое ревью r2 — FC-TRUST S0/S6 evidence + FCT-222 (2026-11-29)

**Кандидат.** Точный tip `8f152fb719f4531d1ae6c5d58c4fd0ceab1352ca`, база
`07eb6302d`; продуктовые байты релиза 2.58.275 = `8daef97c8`. Проверялся тот же
candidate worktree. Этот r2 — новый review-артефакт; `review-r1.md`, карта
требований и продуктовые файлы не изменялись. Деплой не выполнялся и не
заявляется.

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION.** F-E1 закрыт evidence-only
правкой и независимо подтверждён. Пять строк FCT-011 теперь имеют достаточное
доказательство для `APPROVED_FOR_BINDING/VERIFIED`. Сохранены ранее найденные
partial-состояния FCT-136, FCT-194, FCT-211 и FCT-906; FCT-906 остаётся
отдельным P2 product corrective, а не скрывается evidence-статусом.

## 1. Независимые проверки кандидата

- `git rev-parse HEAD` → `8f152fb719f4531d1ae6c5d58c4fd0ceab1352ca`.
- `git merge-base --is-ancestor 07eb6302d HEAD` → **0**.
- `git diff --name-only 8daef97c8 HEAD -- services handlers config web tools SmartModule` → **0 файлов** (product diff = 0).
- `git diff --exit-code 20105a9bf -- plans/features/fc-trust-01/evidence/fct-s0-s6-evidence-2026-11-29/review-r1.md` → **0**; r1 неизменён.
- `git diff --name-only HEAD -- plans/current_task.md plans/features/fc-trust-01/requirements-map.json` → пусто.
- `SHA256SUMS`: **33/33** записей совпадают; missing/bad = 0.
- Repo-wide tracked scan контрольных маркеров в `services handlers config web tools SmartModule` → **0 product files**; runtime scan пробы читает 586 файлов, sentinel `limits.factcheck_search_text_chars` найден.
- В пробе `REPO = Path(__file__).resolve().parents[6]`; обязательные directory guards требуют `services`, `handlers`, `config`, `web`, `tools`, `SmartModule`; исключения `.git`, `plans`, `WorkspaceData`, `node_modules`, кэши и virtualenv заданы явно.

### F-E1 boundary check

Независимый контрпример из evidence: временное добавление контрольной URL
`https://tass.ru/obschestvo/28300527` в `services/factcheck_planner.py` дало
**RED, exit 1** (`raw/red-f-e1-planner-control-link.txt`). После отката файл
вернулся к SHA-256
`ec49ca27fe14a4745fe0ededf7947b3b7335d1336274ea8e977394a8f9a08c3c`; повторный
скан дал **GREEN, exit 0** (`raw/green-f-e1-planner-control-link-rollback.txt`).
Это закрывает r1 finding F-E1: неправильный корень больше не может дать
вакуумный зелёный результат, а контрольная ссылка действительно ломает пробу.

## 2. Тестовая проверка

Независимый повтор exact candidate с `PYTHONDONTWRITEBYTECODE=1` и
`-p no:cacheprovider`:

- `test_fct_s0_s6_evidence.py` → **5 passed**, exit **0**.
- `test_fct_s6_settings_admin.py` → **8 passed**, exit **0**.
- Итого **13/13**, exit codes **0/0**. Получены только некритичные warnings:
  неизвестные pytest options `timeout`/`timeout_method` и Starlette/httpx
  deprecation; ни один тест не skipped/xfail.

Ранее сохранённые r1 проверки 443 existing tests, raw logs и остальные
мутации остаются частью exact evidence bundle и не были переписаны. Этот r2
повторяет только исправленный F-E1 boundary и две affected probe suites.

## 3. Построчная классификация

| # | req_id | Независимый результат | Вердикт / статус |
|---|---|---|---|
| 1 | FCT-011 L00033 | F-E1 закрыт: непустой repo-wide runtime scan, 4 ссылки/маркеры отсутствуют; semantic retrieval и off-topic negative controls проходят; RED на контрольной ссылке подтверждён | **APPROVED_FOR_BINDING / VERIFIED** |
| 2 | FCT-011 L00034 | то же acceptance и тот же независимый boundary evidence | **APPROVED_FOR_BINDING / VERIFIED** |
| 3 | FCT-011 L00035 | то же acceptance и тот же независимый boundary evidence | **APPROVED_FOR_BINDING / VERIFIED** |
| 4 | FCT-011 L00036 | то же acceptance и тот же независимый boundary evidence | **APPROVED_FOR_BINDING / VERIFIED** |
| 5 | FCT-011 MAN-FCT-11 | то же acceptance и тот же независимый boundary evidence | **APPROVED_FOR_BINDING / VERIFIED** |
| 6 | FCT-135 | r1: 177 targeted regression tests passed на deployed bytes | **APPROVED_FOR_BINDING / VERIFIED** |
| 7 | FCT-136 | r1: 112 tests passed; независимая повторная проверка изменённых контрактов остаётся review-boundary, не объявляется закрытой этим r2 | **REVIEW / PARTIAL** |
| 8 | FCT-194 | r1: read-only aggregate/API checks; live panel render и post-deploy v2 run отсутствуют | **REVIEW / PARTIAL** |
| 9 | FCT-211 L00008 | r1: snapshot полон, но timestamp «до реализации» ретроспективно не доказуем snapshot'ом после реализации | **REVIEW / PARTIAL** |
| 10 | FCT-211 MAN-FCT-06 | то же основание | **REVIEW / PARTIAL** |
| 11 | FCT-317 | r1: 5 targeted tests passed; раздельные настройки, cooldown и budget wiring проверены | **APPROVED_FOR_BINDING / VERIFIED** |
| 12 | FCT-906 | r1: P2 правдивости admin meta подтверждён: master OFF, runtime budget fields `None`, meta остаётся `active`; нужен отдельный product corrective | **REVIEW / PARTIAL** |
| 13 | FCT-222 | r1: 2 tests, 5 durable/text states, M3/M4 RED→rollback→GREEN | **APPROVED_FOR_BINDING / VERIFIED** |

## 4. Открытые findings и scope

**FCT-906 / FCT-906-CORRECTIVE (P2, сохраняется).** При
`flags.budgets_enabled=false` административная effective metadata показывает
`active`, хотя runtime budget fields не применяются (`None`). Это дефект
правдивости UI/API и требует отдельной продуктовой правки с тестами для master
OFF/ON и per-chat OFF. Он не является дефектом F-E1 и не делает evidence
bundle недействительным, поэтому не понижает этот evidence verdict ниже
`APPROVED_FOR_RELEASE_PREPARATION`; FCT-906 не переводится в VERIFIED.

**Ограничения evidence.** Живые search/LLM providers, новый production
factcheck run, live browser render Status/Analytics и deployment verification
не выполнялись и не заявляются. FCT-136/194/211 остаются partial согласно r1;
это не скрытые approvals и не утверждение production behavior.

## 5. Итог

F-E1 исправлен в точном candidate scope, его boundary independently red/green
проверен, 13 affected probes green, evidence hashes complete, product diff и
r1 integrity чисты. Candidate может перейти к подготовке release; этот документ
не является deployment или production verification.
