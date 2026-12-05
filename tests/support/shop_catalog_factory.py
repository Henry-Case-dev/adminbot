"""Explicit test scope for ShopCatalog (no production unscoped path)."""
from __future__ import annotations

from typing import Any, Mapping

from services.shop_catalog import MappingSettings, ShopCatalog
from services.shop_config import ShopScope


def test_scope(*, chat_id: int | None = None,
               overrides: Mapping[str, Any] | None = None,
               migration_state: str | None = None,
               migration_blocked: tuple[str, ...] = (),
               require_migration_for_legacy: bool = False) -> ShopScope:
    return ShopScope(
        chat_id=chat_id,
        root={"overrides": dict(overrides or {})},
        updated_at=None,
        available=True,
        source="chat" if chat_id is not None else "global",
        migration_state=migration_state,
        migration_blocked=tuple(migration_blocked),
        require_migration_for_legacy=require_migration_for_legacy,
    )


def test_catalog(settings: Any = None, *, chat_id: int | None = None,
                 overrides: Mapping[str, Any] | None = None,
                 migration_state: str | None = None,
                 migration_blocked: tuple[str, ...] = (),
                 specs: Any = None) -> ShopCatalog:
    values = settings if isinstance(settings, Mapping) else None
    source = MappingSettings(dict(values or {})) if values is not None else (
        settings or MappingSettings({}))
    return ShopCatalog(
        scope=test_scope(chat_id=chat_id, overrides=overrides,
                         migration_state=migration_state,
                         migration_blocked=migration_blocked),
        settings=source,
        specs=specs,
    )
