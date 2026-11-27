# P0-ROW-MEDIA-MARKER-01 — контракт исправления

Задача агентского происхождения (обнаружена посмертным пост-деплой проверкой, ввод владельца не
требуется). Источник наблюдения: `plans/features/p0-fts-index-integrity-01/evidence/release-2.58.261/postdeploy-2.58.261.md`
(sha256 `F493AFF9AB011CBAA03C8DA97357EBD6AE694B876993CF9F9A9F432FEF7FB744`), строки 44 и 49:
`NameError: row_media_marker` в live-ветке выбора медиа, перехвачен fail-open'ом; дефект
предсуществующий (строка присутствует и не определена в базе `7b68bd25`).

Границы: только исправление причины и защита live-пути; новый алгоритм выбора, правки промптов,
DDL, флагов и версий не входят. Живой Telegram-сценарий не требуется — путь детерминированный.

## Требования

- `row_media_marker` импортируется в `services/direct_chat_service.py` из её единственного дома `services/media_marker.py`.
- Live-ветка `_context_row_line` (`projection is not None` и `speech_projection_enabled()`) исполняется без NameError и формирует маркер `[медиа: photo <label>]` в payload.
- Fail-open сохранён: настоящая ошибка allocator'а по-прежнему уводит ход в legacy-контекст с warning `live selection failed`.
- Изменение минимально: нет новых алгоритмов выбора, правок промптов, DDL, флагов, версий и других файлов продукта.
- Регрессионный тест `tests/test_p0_row_media_marker_live_selection.py` зелёный на кандидате (2 passed) и даёт RED на базе `f0dc7d878` первым тестом.
- Независимое ревью подтверждает причину, дискриминацию теста и целостность evidence (импорт как единственный продуктовый хунк, AST-проба функции без undefined names, SHA256SUMS 9/9).
- После выката 2.58.262 в журнале прода за окно после рестарта 0 `NameError`, 0 `row_media_marker`, 0 `legacy fail-open` (за предыдущие 24 ч было 28 и 14).
- Состав релиза 2.58.262 байтово содержит reviewed-код `583840fb1` (11/11 файлов) и выложен как `deployed_sha c0db22aa9`.
