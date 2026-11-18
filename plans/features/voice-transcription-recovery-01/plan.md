# VOICE-TRANSCRIPTION-RECOVERY-01 — план привязки (2026-11-18)

Узкий P0-корректив к production 2.58.215. Деплой ещё не выполнен: `deployed_commit`/`deployed_version`
пусты, `VERIFIED` нигде не заявлен.

| Поле | Значение |
|---|---|
| Кандидат | `6a3e7ba2f` (`fix/voice-transcription-recovery`) |
| База кандидата | `642fa3cd` — release tip 2.58.215; `git diff f20645f13..642fa3cd` вне `plans/` пуст, т.е. product-дерево базы равно задеплоенному 2.58.215 |
| Задеплоено сейчас | `2.58.215` @ `f20645f13bbd742aae380596dd9ead52b5888a84` (`release/p0-2.58.215`) |
| Источники | `plans/owner_inputs/2026-11-18-voice-transcription-recovery.md` + replay amendment (оба дословно сохранены) |
| Карта | `requirements-map.json` (22 обязательные строки), `slice-graph.json` |
| Доказательства | `evidence/diagnosis-2026-11-18.md`, `evidence/replay-2026-11-18.md`, `evidence/replay-run3.json`, `evidence/replay_runner.py` |
| Гейты | `evidence/gates-2026-11-18.txt` |

## Слайсы и зависимости

| Slice | Назначение | Write scope | Зависит от |
|---|---|---|---|
| `VT-TRANSPORT` | единый транспорт загрузки, классификация/ретраи/fallback, единый `bot_api_mode` | `services/media_download.py`, `services/local_bot_api.py`, `bot.py`, `services/status_service.py`, `handlers/youtube.py` | — |
| `VT-LIFECYCLE` | жизненный цикл расшифровки: `pending` только перед STT, терминальный `failed`, stale pending/lease, наблюдаемость | `handlers/voice_transcription.py`, `services/voice_transcripts.py`, `services/runtime_probes.py` | — |
| `VT-ACCEPT` | регрессионные тесты, реальные вызовы обработчиков, последовательный прогон, RED→GREEN + независимое ревью, честные live-классы, рамки выпуска | `tests/**` (изменённые файлы) | `VT-TRANSPORT`, `VT-LIFECYCLE` |
| `VT-LIVE` | postdeploy-приёмка, replay сохранённых объектов, живой входящий Update | `plans/features/voice-transcription-recovery-01/evidence/**` | `VT-ACCEPT` |

Слайсы — это владение требованиями и порядок проверки уже реализованного кандидата, а не очередь
новых писателей: код, тесты и replay выполнил Builder, независимо проверял Reviewer.

## Привязка

- 22 обязательные строки: VT-A 6 / VT-B 4 / VT-ACC 9 / VT-LIVE 3.
- Статусы: **19 REVIEW**, **3 READY_FOR_LIVE**, 0 VERIFIED, 0 PENDING.
- `READY_FOR_LIVE` (единственный класс, которому нужен deployed SHA или живой Update):
  `VT-ACC-POSTDEPLOY`, `VT-AMEND-REPLAY-IDEMPOTENT`, `VT-AMEND-INCOMING-UPDATE` — с одинаковым
  `postrelease_wait` (`nonblocking: true`, trigger = deploy 2.58.216 + replay трёх сохранённых
  объектов + живой входящий voice/video_note, owner = DevOps/Reviewer).
- Все остальные строки доказаны кодом, тестами и независимым ревью и остаются `REVIEW` до деплоя.

## Ревью и находки

Вердикт Reviewer'а: **Approved for voice release preparation** на `6a3e7ba2f`. Durable-запись вердикта —
`plans/workflow_state.md` (раздел «Voice approved; 2.58.216 assembly started»); отдельного
подписанного Reviewer-файла в репозитории на момент привязки нет, это ограничение provenance
зафиксировано в `requirements-map.json.review_provenance`.

Пять non-blocking находок F1–F5 (0-byte локальный файл как success; пустой cloud diag без
`outcome=failed`; командная фраза при download-отказе; немашиночитаемая атрибуция фактов в replay MD;
формулировка «local file → cloud fallback») записаны в `nonblocking_findings` карты как BACKLOG_ONLY
и не являются строками приёмки.
