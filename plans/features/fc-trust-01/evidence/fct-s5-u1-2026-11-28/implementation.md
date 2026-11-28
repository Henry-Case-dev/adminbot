# FCT-S5 U1 — даты в Writer payload (Builder, 28.11.2026)

Ветка: `feat/fct-s5-u1-writer-dates-2026-11-28`
База: выложенный **`9709b14af6d87a9de18a53825542f7c60c2ffe1f`** (2.58.267).
Продуктовый кандидат (до evidence-коммита):
**`a0a34dcd32a3c55004c0f4c1f88cc9b2283391ae`**.

Вход: `plans/features/fc-trust-01/evidence/fct-s5-s6-scoping-2026-11-28/
scoping.md` sha256 `e49fbf01…` (§S5, §4.1) + `decisions.md` **D-S5-1**
(`factcheck_service.py` можно; `factcheck_prompts.py` не трогать).

Карта/`progress_scope.json`/`workflow_state.md` не редактировались; дельта — §7.

---

## 1. Инженерная дельта: даты в Writer payload (FCT-801)

```
git diff 9709b14af..HEAD --stat -- services tests/test_fc_trust_s5_writer.py
 services/factcheck_service.py      | 122 ++++++++++++++++++++++++++++++++++
 tests/test_fc_trust_s5_writer.py   | 223 +++++++++++++++++++++++++++++++++++++
```

`_temporal_verbalize` получает аддитивный блок `dates` **только из уже
собранных** полей evidence U1 (никаких новых запросов, LLM/сети, `now()`):

```json
"dates": {
  "original_publication": "01.01.2025",          // если известна
  "evidence": [{
    "evidence_id": "ev-1",
    "published_at": "01.01.2026",
    "original_posted_at": "01.01.2025",
    "claim_period": "с 01.01.2026 по 02.01.2026",
    "retrieved_at": "03.01.2026",
    "timezone": "Europe/Moscow",
    "date_source": "со страницы",
    "date_confidence": "высокая"
  }]
}
```

Правила (детерминированные):

* `original_publication` — из `original_posted_at` evidence-строк с URL; если
  там пусто — из уже установленного `envelope.original_published_at`;
* `evidence[]` — по каждой строке с URL: `published_at` (реальная дата
  публикации), `original_posted_at`, период действия тезиса
  (`claim_valid_from/to` через существующий формат `period`), фактический
  момент получения (`retrieved_at`), `timezone`, происхождение даты
  (`published_at_source`/`timestamp_source` → человеческая подпись) и
  надёжность (`timestamp_confidence` → высокая/средняя/низкая);
* **неизвестное не подставляется**: нет даты — нет ключа; нет ни одной
  известной даты — нет всего блока `dates`; `retrieved_at` никогда не
  выдаётся за `published_at`;
* строки без URL (не проверяемое доказательство) дат не дают;
* технические коды (`json_ld`, `provider`, `date_parse_failed`, `unknown`)
  в payload не попадают — только человеческие подписи;
* формат дат — существующий в проекте `ДД.ММ.ГГГГ` (как `period`).

`factcheck_prompts.py` не изменён (см. §4).

## 2. Остальные строки S5 в 2.58.267 — уже покрыты (код не переписывался)

| req_id | Чем покрыто в 2.58.267 | Доказательство (прогон/тест) |
|---|---|---|
| **FCT-304** | чанкование без разрыва тегов/сущностей, без постфактум-обрезки | `test_factcheck_renderer_cfg06.py::test_long_markup_chunks_valid`, `::test_short_single_chunk`, `::test_html_long_reply_first_chunk_only`, `::test_bad_html_chunk_plain_degradation` — проходят на кандидате |
| **FCT-802** | канон промптов не перезаписан; слои Core/Expression/Style — одна точка | `test_factcheck_prompts.py` (пин байтов), `test_asap_fc_voice01_verbalizer.py`, наш `test_factcheck_prompts_bytes_unchanged` — проходят |
| **FCT-803** | вердикт/заголовок/метки серверные; один LLM-проход + validator | `test_factcheck_finalization.py::test_no_third_llm_stage_or_editor_and_voice_canon_bytes_kept`, `test_fc_trust_verdict.py`, `test_fc_trust_render.py` — проходят |
| **FCT-804** | заголовок по статусу; reason/`ev-N` не публикуются; ссылки только из EvidenceMap/cited | `test_fc_trust_render.py` (U3: технический статус, egress ID), `test_factcheck_renderer_cfg06.py::test_snapshot_refuted_with_links`, `::test_links_dedup_and_order` — проходят |
| **FCT-805** | оговорка один раз; partial-оговорка один раз; привязанные ссылки не дублируются | `test_factcheck_renderer_cfg06.py::test_notice_rendered_italic`, `test_fc_trust_render.py::test_partial_*`, `::test_notice_is_only_on_affected_part` — проходят |
| **L00076** (dup FCP-06) | один Writer-вызов, второго текстового агента нет | `test_factcheck_finalization.py::test_no_third_llm_stage_or_editor_and_voice_canon_bytes_kept` |
| **L00174** (dup FC-06/06.1/06.2) | тело Writer'а как есть; «первое предложение по существу» — только живая проза | код не менялся; live-часть — §6 |
| **MAN-FCT-23** (dup 804/805) | своего acceptance нет | покрыт FCT-804/805 |

Код этих строк в U1 **не переписывался** — только прогоны и фиксация.

## 3. RED / GREEN

Новый `tests/test_fc_trust_s5_writer.py` — **8 тестов**:
* известные даты доходят до payload (точный голден `dates`);
* `month`-confidence и source — человеческие подписи, коды не утекают;
* неизвестные даты: блока нет, `01.01.2026`/«сегодня» не подставляются;
* `retrieved_at` не заменяет `published_at`;
* строки без URL не дают дат;
* `original_publication` из envelope fallback;
* пин байтов `factcheck_prompts.py` (sha256);
* в system-промпте нет новых инструкций про даты.

| Прогон | База `9709b14af` | Кандидат `a0a34dcd3` | raw |
|---|---|---|---|
| `tests/test_fc_trust_s5_writer.py` | **4 failed / 4 passed** | **8 passed** | `raw/red-base-9709b14af.txt`, `raw/green-s5.txt` |
| обязательные 6 файлов (s5_writer + render + s4_evidence + verdict + retrieval + p0_fc) | — | **205 passed** | `raw/green-mandated-six.txt` |
| все 32 `tests/*factcheck*.py` + s5/render/s4/verdict/retrieval/target + post_release + corrective + evol-style + cfg07 + voice01 | — | **1000 passed** | `raw/green-broad.txt` |
| существующие S5-тесты (renderer + finalization + prompts + render) | — | **100 passed** | `raw/green-s5-existing-rows.txt` |

RED на базе — по правильной причине: `KeyError: 'dates'` (в payload нет дат),
а не падение фикстур. Прогон на базе: 4 failed (known/envelope/medium/
retrieval-not-substituted), 4 passed (guard-тесты «поля нет» и пин промптов).

## 4. Канон промптов не изменён

* `services/factcheck_prompts.py` в diff отсутствует;
* sha256 файла = **`4cd1e893d8c5fed8566ed242af1b1c54d90da91d71bd6dd7b782f1415dde1bb4`**
  (пин в `test_factcheck_prompts_bytes_unchanged`);
* все S5-изменения — данные payload `ВЕРДИКТ (JSON)`, system-промпт байт-в-байт
  прежний (проверено отдельным тестом).

## 5. Совместимость и границы

* Блок `dates` аддитивен: при неизвестных датах payload байт-в-байт прежний
  (существующие snapshot-тесты payload проходят).
* Новой LLM-стадии/инструкции/инструмента нет; Writer получает те же поля +
  даты.
* Ссылки/заголовки/оговорки публикации не менялись (U3).

## 6. Честные ограничения

1. «Первое предложение отвечает по существу» (L00174, FCT-802/803/805-проза) —
   живое наблюдение; в юните не проверялось.
2. `retrieved_at` трактуется как фактический момент получения строки evidence
   (существующее поле U1), а не дата публикации; в тесте это различие
   зафиксировано.
3. Для строк без URL даты намеренно не публикуются (непроверяемое
   доказательство).

## 7. Дельта по строкам S5 (предложение; карту не правил)

| req_id | было → стало | evidence.ref | остаток |
|---|---|---|---|
| FCT-304 | REVIEW → **VERIFIED** (test-only, код не менялся) | §2, `green-s5-existing-rows.txt` | — |
| FCT-801 | REVIEW → **VERIFIED** | §1/§3, `green-s5.txt` | — |
| FCT-802 | REVIEW → **REVIEW** (детерминированная часть доказана) | §2/§4 | живая пропорциональность голоса |
| FCT-803 | REVIEW → **REVIEW** (серверный статус доказан) | §2 | живая семантика прозы |
| FCT-804 | REVIEW → **VERIFIED** | §2 | — |
| FCT-805 | REVIEW → **REVIEW** (оговорки/ссылки доказаны) | §2 | живой жанр/типографика; RV-S4U3-01 — backlog |
| L00076 (dup FCP-06) | — → **VERIFIED** (покрыт одним Writer-проходом) | §2 | — |
| L00174 (dup FC-06) | — → **REVIEW** | §2 | живая проза |
| MAN-FCT-23 (dup 804/805) | — → покрыт FCT-804/805 | §2 | — |

## 8. Артефакты `raw/`

`red-base-9709b14af.txt` (4 failed/4 passed), `green-s5.txt` (8 passed),
`green-mandated-six.txt` (205 passed), `green-s5-existing-rows.txt`
(100 passed), `green-broad.txt` (1000 passed).
