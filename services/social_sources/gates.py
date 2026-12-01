"""LP-12-B (EPIC-LIVING-PERSONALITY §12.2/§12.6) — social-source gates.

Один effective-резолв для анонса инструмента, capability-реестра и
исполнения (`ToolRouter`). Новых мастер-переключателей нет:

    effective = flags.search_enabled            (существующий мастер)
                AND flags.social_sources_enabled (секция «Социальные источники»)
                AND flags.social_source_<platform>_enabled (реальный адаптер)

Значения читаются штатным резолвером `feature_gates` (GLOBAL default →
явный CHAT override), поэтому сохранённый выбор владельца и ACL-наследование
работают как у остальных флагов. Сетевых проб и проверок ключей здесь нет:
X/Reddit/HN/YouTube/LinkedIn/Instagram/App Store не имеют адаптера в этом
слайсе, их состояние в реестре — честный ``unsupported``.
"""
from __future__ import annotations

#: Существующий мастер модуля «Поиск» (module_registry id="search").
SEARCH_MASTER_MODULE = "search"
SEARCH_MASTER_KEY = "flags.search_enabled"
#: Секция «Социальные источники» внутри вкладки «Поиск».
SOCIAL_SECTION_KEY = "flags.social_sources_enabled"
#: Реальные platform-оси. Расширяется аддитивно только вместе с адаптером.
SOCIAL_PLATFORM_KEYS: dict[str, str] = {
    "dvach": "flags.social_source_dvach_enabled",
}
#: Платформы §12.2 без адаптера в этом слайсе (честный ``unsupported``).
SOCIAL_PLATFORMS: tuple[str, ...] = (
    "x", "reddit", "hn", "youtube", "linkedin", "instagram", "appstore",
    "dvach",
)


def _hot_get(key: str, default=True):
    try:
        from services import hot_config as hot
        return hot.get(key, default)
    except Exception:      # pragma: no cover - кэш не поднят
        return default


def search_master_enabled_global() -> bool:
    """Глобальный слой существующего мастера поиска (без per-chat)."""
    return bool(_hot_get(SEARCH_MASTER_KEY, True))


def section_enabled_global() -> bool:
    """Глобальный слой секции социальных источников (factory ON)."""
    return bool(_hot_get(SOCIAL_SECTION_KEY, True))


def platform_enabled_global(platform: str) -> bool:
    """Глобальный слой platform-оси (нет оси → платформа не включена)."""
    key = SOCIAL_PLATFORM_KEYS.get(str(platform or "").strip().lower())
    if not key:
        return False
    return bool(_hot_get(key, True))


def social_sources_enabled_global(platform: str = "dvach") -> bool:
    """Sync-резолв для канонических контекстов без chat_id (тесты/диагностика)."""
    return bool(search_master_enabled_global()
                and section_enabled_global()
                and platform_enabled_global(platform))


async def search_master_enabled(chat_id) -> bool:
    """Мастер «Поиск» каноническим резолвером (GLOBAL → CHAT override)."""
    try:
        from services import feature_gates
        return bool(await feature_gates.module_enabled(
            chat_id, module_id=SEARCH_MASTER_MODULE))
    except Exception:      # pragma: no cover - резолвер сам fail-closed
        return search_master_enabled_global()


async def section_enabled(chat_id) -> bool:
    """Секция социальных источников: GLOBAL default → CHAT override."""
    try:
        from services import feature_gates
        return bool(await feature_gates.module_enabled(
            chat_id, key=SOCIAL_SECTION_KEY, default=True))
    except Exception:      # pragma: no cover - защитная ветка
        return section_enabled_global()


async def platform_enabled(chat_id, platform: str) -> bool:
    """Platform-ось конкретного источника (только реально существующие)."""
    key = SOCIAL_PLATFORM_KEYS.get(str(platform or "").strip().lower())
    if not key:
        return False
    try:
        from services import feature_gates
        return bool(await feature_gates.module_enabled(
            chat_id, key=key, default=True))
    except Exception:      # pragma: no cover - защитная ветка
        return platform_enabled_global(platform)


async def social_sources_enabled_for_chat(chat_id,
                                          platform: str = "dvach") -> bool:
    """Единый effective-гейт исполнения: мастер AND секция AND платформа."""
    return bool(await search_master_enabled(chat_id)
                and await section_enabled(chat_id)
                and await platform_enabled(chat_id, platform))


__all__ = [
    "SEARCH_MASTER_MODULE", "SEARCH_MASTER_KEY", "SOCIAL_SECTION_KEY",
    "SOCIAL_PLATFORM_KEYS", "SOCIAL_PLATFORMS",
    "search_master_enabled_global", "section_enabled_global",
    "platform_enabled_global", "social_sources_enabled_global",
    "search_master_enabled", "section_enabled", "platform_enabled",
    "social_sources_enabled_for_chat",
]
