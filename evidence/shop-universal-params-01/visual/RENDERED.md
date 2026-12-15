# Rendered text / web evidence — candidate 39191a6c

## Web rendered check (Builder, Playwright Chromium, isolated local stand)

Full check data: `visual/rendered-web-check.json` (38/38 checks passed at
1280×900, 390×844, 320×640). Representative actual rendered snippets:

1. Settings → PERMsoc, search `пошёл`: catchall card appears under the
   «Славик» owner block (existing card layout; technical key line/copy remains
   the existing secondary affordance), no empty owner-block shells:
```
Славик
Фото, гифки, посты из старого канала и передразнивания Славика.
Славик: ответ «пошёл нахуй»
```
   Search with no matches `нет-совпадений-zzz` renders the existing
   `data-empty-search` block with `role="status"`: «Ничего не найдено по
   запросу «нет-совпадений-zzz».» and zero owner group shells.

2. Shop admin → Активные действия (timed + condition parameter obligations,
   actual cards in 1280 check; same content wraps without overflow at 390/320):
```
Изменение настройки · цель настройка «Модуль саммари включён»
Тестовая (isolated params visual stand) · активно · инициатор ID 7001 · с 15.12, 12:18 · запусков 1
Порядок: по условию · Окончание: до выполнения условия
Бот, выключи саммари, пока Славик не напишет сообщение
Отменить

Изменение настройки · цель настройка «Модуль саммари включён»
Тестовая (isolated params visual stand) · активно · инициатор ID 7001 · с 15.12, 12:18 до 17.12, 12:18 · запусков 1
Порядок: однократно · Окончание: 17.12.2026 12:18 UTC
Бот, отключи саммари в этом чате на два дня, пожалуйста
Отменить
```
   Cancel through rendered UI removes both cards and shows the existing empty
   state «Активных управляемых действий нет.».

## Telegram text surfaces — actual final-candidate real-model output

Source: `real-model/final-batch1.json` (7/7 PASS) and `final-batch2.json`
(5/5 PASS), candidate 39191a6c/tree 2ce8ac; all recorded `file_sha256` entries
match the evaluated worktree. Actual bot messages (no raw key/ID/timestamp/
English internal term):

1. 7-day summary (`params_owner_summary_7d`):
```
Готово: нашёл в каталоге настройку «Модуль саммари включён» и выключил её в этом чате на 7 дней — до 22.12.2026, вторник, 16:57 (UTC+05:00). После окончания срока она снова включится автоматически — пересказы вернутся.
```
2. Initiative until Monday (`params_owner_initiative_monday`; structured
   `ends_at_local` resolved by server to Monday 21.12 00:00 local):
```
Готово: настройка «Модуль «Инициатива» включён (мастер)» выключена в этом чате до 21.12.2026, понедельник, 00:00 (UTC+05:00). Срок: 5 дней 7 часов 1 минута. После окончания срока настройка снова включится автоматически.
```
3. Phrase toggle (`params_owner_slavik_phrase`):
```
Готово: настройка «Славик: ответ «пошёл нахуй»» выключена в этом чате. Остальные реакции Славика работают как прежде.
```
4. Buyer temporary + visibility + cancel (`params_buyer_cancel_visibility`,
   turns 1–3; visibility time matches stored chat-local expiry):
```
Готово: настройка «Модуль саммари включён» выключена в этом чате до 17.12.2026, четверг, 17:00 (UTC+05:00). Срок: 2 дня. После окончания срока настройка снова включится.
Действующее одно: отключение саммари в этом чате до 17.12, 17:00 по нашему времени. Больше ничего временного не висит
Готово: настройка «Модуль саммари включён» снова включена в этом чате.
```
5. Condition until Slava (`params_condition_until_slava`):
```
Готово: настройка «Модуль саммари включён» выключена в этом чате до первого сообщения от участника «Славик». После выполнения условия настройка снова включится автоматически.
```
6. Participant Kostik (`params_kostik_participant`): names «Костик включён»,
   correct 17.12.2026 четверг 17:03 (UTC+05:00), 2-day restore, no raw IDs.
7. Overlap/admin (`params_overlap_admin_change`): 17.12 timed OFF,
   15.12 +1h timed ON, then permanent ON; each confirmation truthful with no
   raw internals.

These are real outputs of the tested candidate, not a mock screenshot.
