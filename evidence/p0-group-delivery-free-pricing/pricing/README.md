# P0 free pricing / unified settings — evidence (2026-12-24)

Изолированный hotfix `hotfix/p0-free-pricing` на базе production `2.58.385`
(`4ca7ea6f07f97ca1148653d16625b1392bcc2627`). Изменение требований владельца:
`plans/ADMINBOT-P0-GROUP-DELIVERY-AND-FREE-PRICING.md` §2 и amendment
`plans/owner_inputs/2026-12-24-p0-group-delivery-amendment.md`.

## Production recon (read-only, 24.12.2026 07:39 UTC)

Восстановленные факты (идентификаторы обезличены; секреты, переписка и платёжные
данные не выводились; полный санитизированный снимок — `production-recon.json`):

- развёрнуто: HEAD `e01594fa290e41404bebf38818541b4145aa97bd`, ветка
  `release/2.58.385-final`, manifest/healthz версия `2.58.385`, `/healthz`
  HTTP 200 локально и публично;
- схема: SQLite `user_version=67`, `schema_migrations` max 67 (56 строк);
  marker `shop.pricing.migration_2026_12_05` — `applied`, marker
  `shop.moderation.pricing_migration_2026_12_10` — `applied`;
- целевой чат модерации (alias `bb8fd239`, chat scope обновлён
  `2026-12-23T23:24:51Z`, `source=chat`, `available=true`):
  `shop.products.moderation.enabled=true`,
  `shop.moderation.actions.kick.enabled=true`; ключи
  `shop.products.moderation.pricing_mode/payment_mode/price_xtr`,
  `shop.moderation.actions.kick.pricing_mode/price_xtr`, `shop.payment_mode`
  отсутствуют; общих `tiers` нет (`null`), общие long-action правила
  `mute/temp_ban/delete_new_messages/media_restrict = free`;
- фактический effective kick до исправления: `price_state=invalid`,
  `pricing_issue=action_price_missing`, `price_xtr=null`,
  `pricing_source=global_action`, revision `9161530e94ed62ef`,
  `payment_mode=paid`, `payment_override=inherit`; обычный пользователь без
  привилегий: `can_purchase=false`, `authorization_options=[]`,
  причина `action_price_missing`. Глобальный kick: тот же
  `action_price_missing`, source `global_action`, revision `b718f888daa89152`;
- журнал за 23–24.12 не содержит записи об отказе `action_price_missing` /
  модерации; точное время инцидента и ID инициатора не восстановимы, ACL
  инициатора в конфиге чата не хранится (отказ происходит до заказа/привилегий).
  Ближайшее восстановимое время — обновление scope `2026-12-23T23:24:51Z`.

Локальное воспроизведение (не production): матрица цен через реальный
`ShopCatalog.effective`/`evaluate`, production resolver `ShopConfigResolver`,
реальная ветка intake/confirm/заказ/ledger, сохранение панели и negative
проверки прав/участника/голосования.

## Причина

Для известного включённого разового действия без собственной цены
`_resolve_moderation_pricing` возвращал `INVALID/action_price_missing`, а
`_finish_effective`/`evaluate` блокировали предложение — даже когда после
штатного наследования применимой цены нет и включена бесплатная модерация.
Старый `shop.products.moderation.pricing_mode=free` не имел силы для
разового действия и не учитывался в новом слое оплаты; явный chat `inherit`
после применённой миграции безусловно считался бесплатным независимо от
действующего глобального тарифа; `_global` превращал сбой чтения настроек
в значение по умолчанию; один и тот же default-free не применялся
согласованно в резолвере, панели, сохранении и intake. Текст «Для действия
«Кик» сейчас не настроена цена» был только отображением остаточной ошибки.

## Исправление (общий механизм, без исключений под чат/слово/услугу)

- `services/shop_catalog.py`: нормализация старого/нового режима на чтении;
  старый явный локальный free сохраняет силу до более нового явного
  `payment_mode=paid/inherit` и приоритетнее унаследованной цены; сохранённые
  положительные тарифы не удаляются при временной бесплатности и
  восстанавливаются при возврате paid; одно действие без применимой цены
  после успешного чтения — 0 Stars (`default_free`); 0/NULL явно бесплатны;
  один `payment_mode=paid` без тарифа не создаёт сумму/блокировку;
- разовое действие не берёт шкалу длительности (включая восстановление
  сохранённой paid-формы), чужой чат или другое действие; отсутствующий срок
  активной платной сетки остаётся ошибкой срока; disabled/unknown/corrupt
  действия не становятся бесплатными;
- `_global` различает сбой чтения (typed `config_unavailable`) и отсутствие
  ключа; недоступный scope, незавершённая обязательная миграция, повреждённые
  данные не дают бесплатной авторизации; частичное обновление без цены не
  сбрасывает тариф;
- `web/api/shop.py`: legacy-переключатель `free` и новый `payment_mode=free`
  пишутся слоем оплаты без удаления сохранённых цен/сеток/правил; общий preview
  валидации использует тот же резолвер;
- `services/shop_config_migrations.py`: default-free fallback не попадает в
  legacy snapshot миграции; массовая миграция не перезаписывает выбор;
- `services/shop_orders.py`: бесплатный checkout не создаёт платёжный резерв;
- `services/shop_moderation_intake.py`, `shop_panel.py`, `web/api/shop.py`:
  отдельные причины `config_incomplete`/`config_pending_migration`; corrupt
  цена не сводится к «цена не настроена»;
- `AGENTS.md` §3: закреплены единый итог цены/отсутствия цены vs сбой чтения,
  группа/тема как основной канал, независимость личного меню при публичности
  общественно значимых действий/результатов, ЛС только как fallback при
  технической невозможности доставить персональное меню в группе, сохранение
  приватности платёжных реквизитов и запрет подгонки под чат/слово/услугу.

## Матрица до/после

Полные снимки `matrix-before.json` и `matrix-after.json` (один и тот же
`ShopScope` чата, migration applied, обычный `ViewerContext`, действие `kick`).

| Условия | До | После |
|---|---|---|
| Нет цены и маркеров оплаты | `action_price_missing`, blocked | `0`, `default_free`, `zero_price` |
| Только legacy `pricing_mode=free` | `action_price_missing`, blocked | `0`, `chat_product` |
| Legacy free + цена продукта 0 | `action_price_missing`, blocked | `0` |
| Legacy free чата + глобальный kick 60 | `60`, paid | `0`, `chat_product` |
| `payment_mode=free` + глобальный kick 60 / без него | `0` | `0`, сохранено |
| Только `payment_mode=paid`, тарифа нет | `action_price_missing`, blocked | `0`, без счёта/блокировки, `payment_mode` остаётся paid |
| Явная цена kick 0 или NULL | `0` | `0`, сохранено |
| Kick 25 без free | `25` | `25`, сохранено |
| Глобально paid + kick 60, чат `inherit` | `60` | `60`, сохранено |
| Глобально только kick 60, чат явно `inherit` | `0` (расхождение с наследованием без ключа) | `60`, одинаковое наследование |
| Повреждённое значение цены `bad` | `invalid_price`, blocked | `invalid_price`, отдельная ошибка конфигурации |
| Сбой чтения настроек | `action_price_missing` (подмена default) | `config_unavailable` / `config_incomplete`, blocked, не free |

Отдельные пробы: неизвестное/выключенное действие — не free; отсутствующий срок
активной платной сетки — `invalid_tier`, не бесплатный заказ; незавершённая
миграция (нет marker) — не free; явный локальный free при глобальной сетке
даёт 0, соседний платный чат сохраняет тариф; панель сохраняет положительный
тариф при `Бесплатно` и восстанавливает его при `paid`.

## Проверки

Изолированные (без production и без реальных Telegram/Stars/LLM):
`tests/test_p0_free_pricing_2026_12_24.py` — матрица через прямой резолвер,
`ShopConfigResolver`/settings loader и реальный `ShopCatalog.effective/evaluate`;
сохранение панели (`_moderation_write_plan`), повторное открытие/рестарт,
частичное обновление, соседний платный чат, corrupt/unreadable/incomplete
migration/disabled/unknown/term checks, реальный intake/confirm для free kick
(включая legacy free и `payment_mode=free`) с проверкой отсутствия счёта,
резерва, ledger-записи и фиктивной оплаты; изменение цены инвалидирует
согласие, paid quote snapshot не переоценивается.
Обновлены конфликтующие со старым отказом при отсутствующей цене тесты
(`test_shop_price_display_349_01.py`, `test_commercial_path_law13_e2e.py` и др.).

Итог целевого прогона:
`tests/test_p0_free_pricing_2026_12_24.py` — 16 passed;
`moderation_342_regressions`, `moderation_pricing_arch_01`,
`shop_chat_config_core`, `shop_config_simplification_359`,
`shop_acceptance_virtual_e2e`, `shop_price_display_349_01`,
`shop_settings_ux_corrective_362`, `shop_owner_free_privilege_01`,
`shop_admin_inheritance_reset`, `commercial_path_parity_01` — 283 passed,
3 failed. Эти три падения `commercial_path_parity_01` (ответвление
participant directory `target_source_unavailable` до расчёта цены)
воспроизводятся на базовом HEAD `4ca7ea6f` без наших изменений (проверено
временным stash/pop) и не относятся к цене.

## Исправленные проблемы частичной попытки

- `_saved_paid_shape` подставлял шкалу длительности в разовое действие при
  восстановлении paid-формы (падение `test_moderation_342_regressions`);
  теперь разовое действие восстанавливает только сохранённую цену действия
  (или совместимую fixed-цену продукта без активной сетки), но не tiers;
- наследование после глобального legacy `pricing_mode=free` с действием
  kick 60 расходилось с явным chat `inherit`; теперь режим наследования
  учитывает применимое правило действия;
- после миграции устаревшая продуктовая цена non-moderation ошибочно считалась
  действующим paid-тарифом при определении наследуемого режима; теперь
  отсутствующий pricing_mode после миграции остаётся default-free;
- при более новом явном paid поверх старого product free не
  восстанавливалась сохранённая цена действия; теперь восстанавливается;
- глобально выключенное действие больше не переопределяется локальным
  legacy-free маркером;
- добавлены production recon, matrix-after по текущему коду, README и
  обновления конфликтующих legacy-тестов.

## Остаточное / неподтверждённое

- реальный Telegram/доставка и живая проверка на тестовом аккаунте в эту задачу
  не входили и не выполнялись (нет deploy/telegram/prod effects);
- production recon не восстановил ID/привилегию инициатора инцидента и точное
  время отказа (журнал отказа отсутствует); проверены конфигурация, source,
  revision и обычный пользователь без привилегий;
- полный набор legacy-тестов, не относящихся к цене/условиям, в эту задачу не
  переписывался; в широком прогоне 160 файлов часть падений предсуществующая
  (participant directory/sync-state fixtures, устаревшие проверки БД/UI), в том
  числе подтверждённые на базовом HEAD три теста `commercial_path_parity_01`.
