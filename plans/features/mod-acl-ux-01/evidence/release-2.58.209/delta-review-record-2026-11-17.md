# MOD-ACL-UX-01 M2.1 — запись о вердиктах для 2.58.209 (Approved for deploy + correction Approved)

**Дата записи:** 2026-11-17
**Релиз:** `37f6c76f7820bce1574e5e9d1cb2d83aa663614c` (content `e45335c2`), 2.58.209, ветка `release/mod-acl-m21-2.58.209`
**База / откат:** `a32624033f04820792bcb44bc701c2d252a2bd8b` (2.58.208)
**Deployed:** да, 17.11.2026 (см. `deploy.md` в этом каталоге)

## 1. Происхождение записи

Это **PM-запись привязки переданных вердиктов**, а не текст ревьюера. Независимый Reviewer выдал:

- **correction `aa130334` — Approved** для подготовки релиза M2.1 (observer +16, тесты +100/−13; ровно 2 файла);
- **delta review точного `37f6c76f` — Approved for deploy** (content `e45335c2`, 0 merges).

Вердикты переданы Оркестратором в PM 2026-11-17; они же зафиксированы в `plans/workflow_state.md` (записи «The 2.58.209 delta review returned Approved for deploy…» и «M2.1 correction is complete at `aa130334` … Approved for M2.1 release preparation», блок «2.58.209 is deployed at `37f6c76f`»). Текста ревью и сессии ревьюера в репозитории нет — единственный источник вердикта — передача Оркестратора. Эта запись не приписывает себе авторство ревью и не заменяет его.

## 2. Вердикты и объём

- **Correction `aa130334` (Approved).** `status == "disabled"` в `InitiativeObserverRunner` даёт `capability_blocked += 1` и ровно одно `initiative_publication_cancelled` (`stage=capability:entry`, `reason_code=capability_off`), claim освобождается, `initiative_decided` не пишется; после-генерационная ветка остаётся на `publish_guard` (`stage=capability:off`). Мутации M1/M2/M3 дискриминирующие.
- **Delta review `37f6c76f` (Approved for deploy).** 0 merges; шесть из семи product/test patch-id идентичны исходным коммитам, седьмой (`9b78b6ab` → `991caf12`) отличается только удалёнными устаревшими evidence-файлами; `mca_events`/`resolve_capability`/`publish_guard` байт-идентичны базе; per-chat гейт и терминальный `disabled`-исход прогоняются mid-flight тестами; ACL проверяется до per-chat гейта (не ослаблен); UI-ассеты не менялись. Bump/catalog/schema/manifest корректны; все девять падений тестов воспроизводятся на `a3262403`.
- **Backlog only (не блокер):** два прямых потребителя `draw_index` (`goodmorning_relay`, `mca_experience_jobs`) не смотрят на per-chat effective random при `memory.random_enabled=false`; дефолт ON, влияния на безопасность нет, отдельный аудит.

## 3. Что PM перепроверил по артефактам (без повторного ревью)

- `git rev-list --count a3262403..37f6c76f` = **9**, merges = **0**; линейный список коммитов совпадает с `assembly.md`.
- `git patch-id --stable`: `be8e8ecf→0a47f16a`, `def84275→eb556b51`, `b278a547→1e068dcc`, `1a417917→64cd6f5f`, `bd92838d→79a03b3a`, `aa130334→68c82c80` — **идентичны**; `9b78b6ab→991caf12` — отличается, и `git diff --name-status` обоих патчей показывает разницу только в `evidence/m21/pytest-green.{txt,xml}` (в релизной линии устаревший evidence удалён).
- `git diff a3262403 37f6c76f -- services/mca_events.py` пуст (байт-идентичен).
- `services/chat_params.py`: изменена только `resolve_param_capability` (добавлены `global_value`/`global_source`); `resolve_capability` в диффе отсутствует.
- `git diff --name-only a3262403 37f6c76f -- web/` = только `web/api/stories.py` (ACL-проверка перед per-chat гейтом); UI-ассетов нет.
- Bump `e45335c2`: 30 файлов, +31/−31; `APP_VERSION = "2.58.209"`.
- Копии пяти релизных evidence-файлов в этом каталоге **побайтово** равны блобам `37f6c76f` (`git hash-object` = `git rev-parse 37f6c76f:<path>`).
- `tests-2.58.209.json`: batch `m2-m21-suites` — 118 passed / 0 failed на точном `37f6c76f`, включая переписанные mid-flight тесты; 9 падений вне M2.1 воспроизведены на базе.

## 4. Что вердикты НЕ покрывают

- Живые пары GLOBAL/CHAT на задеплоенном SHA, реальная Telegram OFF-публикация и реальный фоновый тик при GLOBAL OFF + CHAT ON **не наблюдались**; в production нет чата с явным CHAT OFF и нет пары GLOBAL OFF + CHAT ON. `deploy.md` §«M2.1 postdeploy» фиксирует это как honest gap, а не как приёмку.
- `summary`/`sleep`/`memory` в M2.1 не перепроверялись (их per-chat адаптация относится к M2); живая смена GLOBAL для этих потребителей остаётся открытой.
- **Отсрочка live-доказательств этим вердиктом не одобрена.** Ревьюер не записывал `approved_postrelease_wait`; поэтому `READY_FOR_LIVE`-строки M2.1 означают «инженерия доставлена, postdeploy-доказательство ожидается», а не delivery/acceptance. Для delivery-чекпоинта независимый Reviewer должен одобрить точные `postrelease_wait` объекты.

## 5. Ограничения

- Текст ревьюера в репозитории отсутствует; сессия/артефакт ревьюера в передаче не указаны.
- PM не переоценивал семантику кода и не повторял ревью; проверки §3 — только воспроизводимые по Git/артефактам факты.
- Backlog §2 (два `draw_index`-потребителя) не исправлялся и не входит в приёмку 2.58.209.
