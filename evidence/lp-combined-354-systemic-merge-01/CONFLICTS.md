# CONFLICTS — merge systemic tip 42a35bae0 into release/2.58.354-lp

Base merge parent: `7ae4f3dcea52a1f6a7975ade21719289396d436f` (combined product
`39b94cda0` = `05ddaf5ea` + fc7 off-loop/rollback + M-01).
Second merge parent: `42a35bae0c9e62e883675f2032008b59fe72ed91` (systemic tip;
product `a3f783bec`; evidence REVIEW). Merge-base: `b7af15f4d` (combined
product `05ddaf5ea` before fc7/M-01).

## Конфликты

1. `services/moderation_deferred.py` — сигнатуры
   `reconcile_deferred_obligations` и `trigger_deferred_for_target`:
   - combined: `limit: int = 20, lifecycle=None`;
   - systemic: `limit: int | None = None` (без искусственного потолка
     количества активных директив).
   - Разрешено объединением:
     `limit: int | None = None, lifecycle=None`, без отсечения при `None`
     (`selected = rows/matching if limit is None ...`), с сохранением
     `_resolve_lifecycle` / `_reconcile_vote_public_result` (M-01) и системных
     membership/guard/evidence функций.
2. `services/shop_vote_lifecycle.py` — вызов в `recover_stale`:
   - combined: `limit=limit, lifecycle=self`;
   - systemic: `limit=None`.
   - Разрешено `limit=None, lifecycle=self`; системные изменения lifecycle
     (legacy/periodic/renewal/joined_after_start/record_member_join) и
     combined M-01/off-loop сохранены.
   - Проверено: `_finish_moderation_deferred` сохраняет
     `await asyncio.to_thread(self._complete_delivery, vote, f"deferred:{directive_id}")`
     (systemic базировалась на b7af с direct sync-вызовом), `_announce_terminal`,
     `_edit_public_result_if_sent` (`presented_effect_state`) и
     `reconcile_deferred_obligations` public-result вызовы; `record_member_join`
     и системный joined_after_start tally на месте.

## Auto-merged / сохранено без потерь

- `services/shop_votes.py`: combined `presented_effect_state` /
  `mark_public_result_presented` + systemic `record_member_join` /
  `member_join` спул/replay; обе ветки сохранены.
- `tests/test_p0_moderation_durable_hotfix_01.py`: combined 34 теста (review
  off-loop regression + 2 M-01) + systemic изменение `_record(..., now=None)`.
- `tests/test_moderation_production_fix.py`, `tests/support/vote_simulation.py`,
  `tests/test_systemic_moderation_membership_01.py` (26) и остальные systemic
  продуктовые файлы применены.
- `README.md`: systemic-ветка обновила описание модерации/членства (версия
  2.58.354 не изменена).
- `CHANGELOG.md`: в запись 2.58.354 добавлен systemic-пункт; история 2.58.353
  hotfix и rollback-база `2.58.353 hotfix 3962dfa1b / ref 61a764dac` сохранены.
- `config/settings.py`: комментарий `APP_VERSION` дополнен systemic-сводкой;
  версия `2.58.354`, schema v65/shop56 и rollback-формулировка сохранены;
  BOM/CRLF одиночный BOM.

## Прочее

- `evidence/systemic-moderation-membership-20261216/` импортирован из
  systemic tip без изменений; `SHA256SUMS` проверены (`sha256sum -c`).
- Входящие systemic evidence-логи `pre_existing_live220*.txt` содержат
  исторические trailing whitespace; они сохранены как есть. Продуктовый
  `git diff --check` чистый.
