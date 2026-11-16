# SMART-CORRECTIVE-01 P0 amendment (2026-11-16) — mapping note

Короткая записка к `requirements-map-p0-2026-11-16.json`. Ничего не
переоткрывает, не меняет основную карту, `progress_scope.json`,
`workflow_state.md` или код.

## Что это

Делта-карта к production-отчёту владельца 16.11.2026 (чекап не исследует
исходники и отчитывается как завершённый; reply владельца на доставленный
отчёт остаётся без ответа/🗿; сырой Markdown; LLM-транспорт 30/60, невидимые
настройки). Отчёт был исполнен как срезы S1–S8 и собран в релиз 2.58.207, но
в основной карте (224 строки, источник — owner_inputs 2026-11-14) этих
обязательств нет.

- Карта: `plans/features/smart-corrective-01/requirements-map-p0-2026-11-16.json`
- Источник инвентаря: `plans/features/smart-corrective-01/evidence/p0-2026-11-16/obligations-derived-2026-11-16.md`
- Строк: **42** (32 обязательных + 10 context: 5 provenance-строк и 5 заголовков разделов)
- Обязательных: **32** — A1–A6 reply, B1–B8 честность чекапа, C1–C5 Markdown, D1–D9 транспорт, E1–E4 живые наблюдения
- Слайсы: переиспользованы существующие S4-COMPLETION (18), S3-BUDGET (8), S8-REVIEW-RELEASE (5), S6-PROMPT (1); новых срезов нет

## Provenance (честный пробел)

`plans/owner_inputs/2026-11-16-*` отсутствует: дословное сообщение владельца
не сохранено. Перечень обязательств **выведен** из `evidence/p0-2026-11-16/`
(trace 2.58.205, `llm-transport.json`), `evidence/p0-checkup/implementation.md`,
`evidence/release-2.58.207/assembly.md` + `tests-2.58.207.json`,
`llm-transport-slice-2.58.206.md`, `llm-guard-ui-e2e.json` и коммитов
`612e6518`, `b9f5ec88`, `98338292`, `a9a32b8b`, `6c2ba4a4`, `d47a0cda`,
`bfa66930`, `c292a1cf`, `25df4f9e`, `bf10e3f0`, `411f8686`. Это не цитата и не
реконструкция owner-текста; полноту относительно исходного сообщения доказать
нельзя, и карта этого не заявляет (`provenance_gap`).

## Статусы (по факту, без VERIFIED)

| Статус | Строк | Что означает |
|---|---|---|
| REVIEW | 28 | код реализован и независимо одобрен по компоненту: S7/S7 R1 `bfa66930`, checkup `d47a0cda`, transport `411f8686`; сборка 2.58.207 `c55d6455` (content `1519ec04`, review tip `8e68e48b`) на дельта-ревью; деплоя не было |
| PENDING (live) | 4 (E1–E4) | нужно реальное Telegram/LLM-событие после деплоя 2.58.207; станут READY_FOR_LIVE после вердикта дельта-ревью, VERIFIED — только по живому evidence |
| VERIFIED | 0 | ни один пункт не подтверждён в production |

`live_required=true` только у E1–E4 (`live_when=postdeploy`); все
инженерные строки имеют `live_required=false`.

## Переиспользование основной карты

- Полнотекстовый скан: `prov_policy`, `report_sent`, `research_verdict`,
  `send_rich`, `llm_timeout`, `llm_total_budget`, `hot apply`, `recent_reply`,
  `180.0`, `360.0` — 0 совпадений; `silent` — 2 совпадения, оба про
  «no silent loss». Ни одна из 224 строк не покрывает эти обязательства.
- Как ограничения (не дублируя): `SC-COR-REJ-02` (не подменять исправление
  переписыванием отчётов), `SC-COR-REJ-05` (не отключать возможность),
  `SC-INP-TAX-07` (ограничения канала доставки — отдельный класс).
- Родственные, но не дубли: `SC-CMP-DONE-01..04` (условия завершённости),
  `SC-CMP-CONT-01..06` (способы продолжения), `SC-PRM-SEM-01..07`
  (prompt-различение состояний), `SC-ART-10` (production-evidence 2.58.203 —
  не может нести evidence 2.58.207).

## Plan-gate

```
python requirements_gate.py check --map plans/features/smart-corrective-01/requirements-map-p0-2026-11-16.json --stage plan
stage=plan inventory=42 manual=0 scoped=0 errors=0
```

Гейт применим и зелёный: подтверждает целостность инвентаря производного
перечня, обязательные поля и флаги. Он **не** доказывает полноту против
несохранённого owner-сообщения, семантическую правильность acceptance или
runtime/live-поведение. Review/release стадии не запускались: кандидат не
задеплоен, живого evidence нет, VERIFIED не заявляется. `strict_evidence`
выключен осознанно: implementation/assembly/tests/rollback/UI-артефакты лежат
на ветке `release/smart-corrective-2.58.207`, а не в planning checkout — это
зафиксировано в `artifact_presence` каждой evidence-записи.

## Честные пробелы

1. Дословный owner-отчёт отсутствует; возможны невыделенные пункты.
2. Живых наблюдений после исправления нет: 2.58.207 не задеплоен; trace
   2.58.205 — дефект ДО исправления, не live-evidence фикса.
3. Playwright-прогоны используют route-stub `/api/*` и mock Telegram SDK —
   это не live TMA; live-рендер Markdown в Telegram не проверялся.
4. Не покрыто намеренно: сохранение неудачных LLM-попыток в
   `llm_usage_events` (в 2.58.207 остаются только журнал и `_LLM_STATS`),
   `web/api/speech.py` `_generate_variants` с module-import — вне дельты,
   backlog. Это не обязательства 16.11.
5. Live-строки E1–E4 нельзя закрыть искусственной провокацией: нужен
   реальный reply/чекап; E3 plain-ветка требует реального сбоя rich или
   лимита >32000.
