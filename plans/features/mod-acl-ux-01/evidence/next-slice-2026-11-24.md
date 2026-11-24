# MOD-ACL-UX-01 — следующий срез после M5C (2026-11-24)

**Роль:** PM-предложение. Это не dispatch, не новая очередь и не новый gate; допуск и назначение
остаются за Orchestrator. Леджер не менялся.

**Проверено против:** `requirements-map.json` (279 inventory / 288 scoped / 102 manual),
`slice-graph.json`, `plan.md`, `evidence/m5c/*`, `plans/progress_scope.json`,
`plans/workflow_state.md`, git `b81ec52aa..6123a1469`.

**Прод на момент проверки:** 2.58.239 @ `6123a1469` (`plans/workflow_state.md`, «Deployment»);
база/откат `b81ec52aa` / 2.58.238.

**Пересечения с UR-C-CLOCK нет:** ни один файл ниже не входит в его write-scope
(`services/chat_clock.py`, `tool_router.py`, `meme_initiative.py`, `search_service.py`,
`web_summarizer_service.py`, `youtube_summarizer_service.py`, `handlers/{search,web,youtube}.py`,
`summary_*`, `tests/test_ur_c_clock.py`, `tests/test_ur26_other_routes_payloads.py`).

---

## 1. Итог

1. **M6 начинать нельзя.** Контракт M6 не двусмыслен: `depends_on [M4C, M5C]`; M4C закрыт
   полностью (28/28 VERIFIED), а M5C имеет **6 REVIEW/RFL** и `MAC-M5-01` **PENDING**.
   Карта фиксирует `m6_gate.open=false` (`binding_2026_11_23_m5c`).
2. **M5C 15 V / 6 REVIEW / 0 PENDING — подтверждено** (`counts_2026_11_23_m5c.m5c = 21/15/6/0/0`).
3. **Продуктового кода P0/P1, готового к параллельному старту, нет** (см. §6). Критический путь
   проекта сериализован: следующий P0-код (`pvr-fc-corrective-01`) заблокирован текущим
   `unified-reply` (queue_position 11, `blocked_by: ["unified-reply"]`).
4. **Единственный инкремент, который можно стартовать сегодня без внешнего ресурса, без записи
   в прод и без конфликта** — read-only остаток `M5C-R1-01` по строке `MAC-S7-407` (§5).
5. **Хвост эпика упирается в один отсутствующий ресурс** — отдельный тестовый чат (§4).

---

## 2. Состояние M5C (цитаты)

`plan.md:532-535`:

> **M5C 15 V / 6 R / 0 P из 21.** REVIEW (write-dependent, не наблюдалось): `MAC-S7-407`
> (id zero-proposed/all-time/per-rule grounds), `MAC-S7-408` (live Writer application),
> `MAC-S7-451` (restart/write-refusal), `MAC-S7-454` (OFF/GLOBAL-пара, env stop),
> `MAC-S15-1-07` (live CRUD/delivery), `MAC-AC-17` (агрегат RFL).

| Строка | Статус | Чего не хватает | Источник |
|---|---|---|---|
| `MAC-S7-407` | REVIEW | exact id zero-proposed job, all-time counts, per-rule independent grounds | `evidence/m5c/review-r1.md:89,110` |
| `MAC-S7-408` | REVIEW | живого Writer-применения (`applications=0`), маршрут доказан только render | `review-r1.md:96,111` |
| `MAC-S7-451` | REVIEW | рестарта и отказа записи кандидата | `review-r1.md:112` |
| `MAC-S7-454` | REVIEW | OFF/GLOBAL-пары и env stop (нужна запись настроек) | `review-r1.md:115` |
| `MAC-S15-1-07` | REVIEW | live CRUD/delivery в тестовом чате | `review-r1.md:117` |
| `MAC-AC-17` | REVIEW | агрегат: write failure/restart/live Writer/OFF-пара | `review-r1.md:119` |

`MAC-M5-01` (срез M5A) — PENDING: закрывается последним, после M5B/M5C
(`binding-2026-11-23.md:78-79`). `MAC-EXP-08` (M5B) — REVIEW/RFL.

---

## 3. Что требует M6 (контракт, дословно)

`slice-graph.json`, узел M6:

> `depends_on`: `["M4C", "M5C"]`
> `acceptance`: «Настоящий TMA проверен для global admin, chat admin и user на двух чатах;
> скриншоты desktop 1440/1280, tablet, mobile 390/320 и сценарии каталога, модуля, прав,
> «Статуса», ошибки, GLOBAL OFF + CHAT ON и Global Admin access приложены; новые функции
> включены по умолчанию без перезаписи сохранённых OFF; rollback доказан.»

`plan.md:65`:

> | **M6** | Live acceptance в TMA, пять viewport, deploy и rollback | Reviewer + DevOps | M4C, M5C | R1 |

`evidence/m5c/review-r1.md:133-135` (§8):

> Slice graph: `M6 depends_on ['M4C','M5C']`; `join: M6 после M4C и M5C`. M5C имеет 6 REVIEW/RFL
> строк и `MAC-M5-01` PENDING; `MAC-EXP-08` (M5B) REVIEW/RFL. **M6 открывать нельзя** — только
> после закрытия M5C (или формального accepted-RFL решения, которого нет). Strict: M6 не
> открывается на M5C REVIEW/RFL.

**Строки M6: 28, все PENDING** (22 inventory + 6 manual; umbrella `MAC-M6-01`, `MAC-S9-BL-01..11`,
`MAC-S9-REV-01`, `MAC-S9-SHOT-01/02`, `MAC-S13-REV-01`, `MAC-AMD-02`, `MAC-AC-10/11/12/19`,
`MAC-S0-09`, `MAC-S2-109`, `MAC-S10-18`, `MAC-S17-726/727/728/730`). **M6 rows PENDING = все 28;
REVIEW среди строк M6 нет** — M6 не начинался, его собственного частичного прогресса не существует.

**M4C закрыт:** 22 inventory + 6 manual = 28/28 VERIFIED. Значит единственная открытая ветка
зависимости M6 — M5C (внутри него `MAC-M5-01`).

**Чего M6 дополнительно требует и что уже есть:** deploy на реальном кандидате + rollback (DevOps),
реальный TMA (глобальный админ / чат-админ / user), пять viewport, GLOBAL OFF + CHAT ON.
OFF/GLOBAL-пара — это запись настроек, то есть ровно то, что M5C не выполнил.

**Амбивалентности контракта нет.** Двусмысленность не в M6, а в ресурсе (§4).

---

## 4. Что конкретно блокирует хвост M5C → M6

`evidence/m5c/binding-2026-11-23.md:148-159`:

> **Основной кандидат — контролируемый M5C write-dependency тест** (закрывает 407/408/451/454/
> S15-1-07/AC-17 и открывает M6): тестовый чат с явным OFF, рестарт, отказ записи, live Writer
> application, live CRUD/delivery, затем rollback.
> …Что нужно: разрешённый тестовый чат без реальных участников; обратимые settings writes
> (GLOBAL OFF / chat ON-OFF), зафиксированный план отката; DevOps + Reviewer; один реальный
> LLM-вызов Writer в тестовом чате.
> …Блокеры: нет готового чата с явным OFF; нужен явно выделенный тестовый чат и окно DevOps.

Проверка факта «нет тестового чата»: доступны только **реальные** чаты —
`plans/project.md:5` («супергруппа -1002661910336») и
`plans/owner-obs-diagnostics-2026-10-21.md:5` («старый `-1002661910336`, новый `-1004482340693`,
личный владельца `5885953495`»). Публикация/запись в них запрещена самим контрактом
(`binding-2026-11-23.md:157-158`: «публикация в реальный чат запрещена — только тестовый»).

**Точное условие разблокировки:** существование отдельного чата без реальных участников, где бот
состоит участником, плюс окно DevOps на рестарт и обратимые settings writes. Создать такую группу
может только владелец (бот групп не создаёт; пользовательской Telegram-сессии у агентов нет).
Это **единственный** owner-only элемент в хвосте эпика; вопрос владельцу формулирует Orchestrator
через нативный `question`. PM новый Human Gate не создаёт и не расширяет.

Как только чат есть — **один** прогон закрывает 6 строк M5C + `MAC-EXP-08` (M5B) + `MAC-M5-01`,
и M6 открывается. До этого M6 остаётся закрытым; ослаблять M6 нельзя.

---

## 5. Выбранный срез: `M5C-R1-01` — read-only остаток по `MAC-S7-407`

**Goal.** Довести единственную write-независимую строку M5C до решающего факта: либо точные
идентификаторы/счётчики, которых не хватило Reviewer'у, либо доказанная недоступность этих данных
(тогда — формальное accepted-RFL решение, а не VERIFIED).

**Почему именно это.** Гэп `MAC-S7-407` чисто аналитический: exact id единственного zero-proposed
job, all-time counts, per-rule independent grounds (`review-r1.md:89`). Ни один из трёх фактов не
требует записи, рестарта, LLM-вызова или тестового чата — только read-only SQL на deployed базе.

**Write scope (files).**
- `plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-24-407.md` (новый)
- `plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-24-407.json` (новый)
- `plans/features/mod-acl-ux-01/evidence/m5c/review-r2-407.md` (независимое ревью, новый)
- строки `MAC-S7-407` / evidence в `requirements-map.json` — **только** на шаге binding, после
  APPROVED-ревью, силами PM/Orchestrator (не исполнителя пробы).

Продуктовые файлы не пишутся. Прод не изменяется (read-only, 1 SSH-окно по правилам fail2ban
из `AGENTS.md`: один recon + один основной прогон).

**Acceptance rows (req_ids):** `MAC-S7-407` — единственная строка среза. `MAC-AC-17` **не**
закрывается этим срезом (агрегат требует write-теста).

**Dependencies.** Deployed `b81ec52aa`/2.58.238 был базой пробы M5C; на 2.58.239 backend
experience-контура не менялся — `git diff b81ec52aa..6123a1469` по
`services/mca_experience_jobs.py`, `mca_experience.py`, `mca_gates.py`, `chat_params.py`,
`memory_maintenance.py`, `web/api/memory_agi.py`, `web/static/app.css` пуст (изменились
`web/app.js`, `web/index.html`, `services/param_catalog.py`). Поэтому проба валидна и на 2.58.239,
но **обязана записать фактически наблюдённый SHA**; привязка `MAC-S7-407` идёт к этому SHA, а
`binding_2026_11_23_m5c` остаётся исторической записью для 2.58.238.

**Evidence needed.**
1. exact job id единственного zero-proposed job + окно, в котором он zero-proposed.
2. all-time counts по причинам отказа (не только 24 ч) — с явным указанием источника/таблицы.
3. per-rule independent grounds (`independent_sources` по правилам) — запрос + результат.
4. read-only-подтверждение: `settings_writes=0`, `acl_writes=0`, `product_writes=0`, `llm_calls=0`,
   число SSH-сессий, окно UTC.
5. независимое ревью с вердиктом (Reviewer, не автор пробы).

**Exit criteria (оба исхода честные).**
- Факты получены → `MAC-S7-407` VERIFIED после APPROVED-ревью; M6 остаётся закрытым (5/6 строк
  ещё write-dependent).
- All-time/per-rule данные не сохраняются → в артефакте фиксируется «unavailable», строка
  остаётся REVIEW, и Orchestrator получает готовый материал для accepted-RFL решения по этой
  строке. VERIFIED в этом исходе не заявляется.

**Не делает:** не открывает M6, не меняет M6-контракт, не закрывает `MAC-AC-17`, не создаёт
новый gate, не пишет в прод.

---

## 6. Почему не альтернативы (проверено по файлам)

| Кандидат | Факт | Вердикт |
|---|---|---|
| mod-acl **M6** | `depends_on [M4C, M5C]`; M5C 6 REVIEW; `m6_gate.open=false` (`binding:96-99`) | **заблокировано** контрактом карты |
| mod-acl **M5C write-test** (закрывает всё) | нет чата без реальных участников (`binding:159`); доступны только реальные чаты | **заблокировано** отсутствующим owner-only ресурсом |
| VMQ **QAN-REC-IBM-01/02/03** | `status_note`: «blocked_external … API key/CRN ещё не переданы»; `external_checks_2026_11_24` = `pending_credentials` | **заблокировано** внешним credential владельца |
| VMQ **QAN-REC-REPORT-01** | `status_note_2026_11_19`: отчёт §14 выпущен и привязан, «не хватает только независимого approval»; `live_required=false` | **стартуемо** как вторая read-only полоса (ревью отчёта), но ничего не разблокирует |
| VMQ **MEM/RC1–RC7** | `counts_2026_11_23_vmq_mem_rc7`: «corrective train parked candidate-bound», статусы не менялись (16 V/12 R/6 L/36 P) | запарковано (кандидат-привязка, не новый код) |
| VMQ **MEM-07 re-measure** | read-only, но зависит от доступности embedding-провайдера (`EMBED_API_FAILED`) | второй кандидат; слабее §5 (внешняя зависимость) |
| **unified-reply UR-C-SCHED / UR-D** | порядок срезов `UR-C → UR-C-CLOCK → UR-C-SCHED → UR-D`; reply-путь и один writer | **сериализовано** за текущим срезом |
| **pvr-fc-corrective-01** (P1) | `blocked_by: ["unified-reply"]` | **заблокировано** текущей работой |
| **self-diag-01** | `execution_state=queued`, delivery gate PASS, 40 unique RFL deferred | инженерного среза нет (RFL) |
| **p0-nostalgia-rework / add-exp / release-then-migrate** | PENDING-строки без `req_id`/`acceptance` (неразмеченный inventory) | нужен PM-intake, а не implementation slice |

---

## 7. Границы честности

- PM не вызывал SSH, прод, LLM и не перезапускал тесты; все утверждения выше — из файлов и git.
- `MAC-S7-407` не объявлена VERIFIED этим документом; VERIFIED возможен только после пробы и
  независимого APPROVED-ревью.
- M6 остаётся **закрытым**; в карте это уже зафиксировано (`binding_2026_11_23_m5c.m6_gate`).
- Прод 2.58.239: карта mod-acl верхнеуровнево привязана к 2.58.238 — это историческая привязка
  M5C, а не ошибка; перепривязка верхнего уровня — на шаге release binding, отдельно.
- Найденное расхождение (не блокирующее): `binding_2026_11_23_m5c.scope` говорит «7 VERIFIED»,
  тогда как `changed_rows.verified` перечисляет 10 (S7-456 + PROD-01..03 добавлены PM по
  `review-r1.md:62`), а `counts_2026_11_23_m5c` даёт +10 (5→15). Значимый источник — `changed_rows`
  и counts; `scope` — описательная строка. В `plans/backlog.md` не вынесено: это правка формулировки
  внутри существующей привязки, а не backlog-работа.
