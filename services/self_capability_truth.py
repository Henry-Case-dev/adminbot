"""SELF-CAPABILITY-TRUTH-NATURAL-01 — read-only self-capability projection.

This module is **not** a store, a second registry or a capability reference
system. It composes one compact, per-chat model-facing truth block from the
existing canonical owners:

* ``services.shop_catalog.PRODUCT_SPECS`` / ``ShopCatalog.effective`` —
  product natural usage, actual scoped prices and availability;
* ``services.shop_moderation_intent.MODERATION_CAPABILITIES`` and
  ``services.shop_commercial_display.moderation_action_views`` — moderation
  action semantics (duration, reply requirement, one-shot kick) and live
  per-action commercial conditions;
* ``services.shop_vote_integrity.VOTE_OPTIONS`` — the native poll vote options;
* ``services.addressee_resolution.NATURAL_TARGET_HELP`` — the identity inputs
  the canonical resolver actually accepts;
* ``services.direct_capabilities.CAPABILITY_TOOLS/CAPABILITY_LABELS`` — the
  currently announced chat capabilities and their human labels;
* the active vote summary already read by ``services.current_state``.

The universal rule (natural ordinary message is the primary way; optional
``/shop`` is not a required menu) belongs to this projection, not to a
capability list. No authorial prompt, Personality Core, tone or Law 14 data is
changed here. The block is compact and fails open: an unavailable source is
reported as unknown, never as "none" or a fabricated price.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

logger = logging.getLogger(__name__)

TAG_OPEN = "<Self_Capability_Truth>"
TAG_CLOSE = "</Self_Capability_Truth>"

INVOCATION_RULE = (
    "Обычное сообщение прямо в этот чат (например, «бот, ...») — основной "
    "способ пользоваться любой возможностью бота; отдельные меню, команды и "
    "обращение к администратору не нужны. /shop — лишь необязательная "
    "дополнительная витрина магазина. Говори только то, что есть в этих "
    "фактах; не выдумывай меню, команды, права, цены, сроки или способы."
)

def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _status_message(effective, spec) -> str:
    """Actual configured availability/price from canonical effective catalog."""
    if effective is None:
        return "цены и доступность сейчас недоступны для проверки"
    if not bool(getattr(effective, "enabled", False)):
        return "сейчас недоступно"
    price_state = getattr(effective, "price_state", None)
    state_val = str(getattr(price_state, "value", price_state) or "")
    pricing_mode = getattr(effective, "pricing_mode", None)
    mode_val = str(getattr(pricing_mode, "value", pricing_mode) or "")
    issue = _clean(getattr(effective, "pricing_issue", ""))
    if state_val == "invalid":
        return "сейчас недоступно"
    if mode_val == "free":
        return "доступно бесплатно"
    if state_val == "missing":
        # Missing tiers/price in an unfinished config is not free; an
        # intentionally unset legacy product remains free (catalog semantics).
        if issue:
            return "сейчас недоступно"
        return "доступно бесплатно"
    tiers = tuple(getattr(effective, "tiers", ()) or ())
    if tiers:
        purchasable = tuple(
            getattr(effective, "purchasable_tiers", ()) or ())
        if not purchasable:
            return "сейчас недоступно"
        from services.shop_commercial_display import duration_text_short
        parts = []
        for tier in purchasable:
            label = (_clean(getattr(tier, "display_name", ""))
                     or _clean(getattr(tier, "label", "")))
            if not label:
                if bool(getattr(tier, "indefinite", False)):
                    label = "бессрочно"
                else:
                    label = duration_text_short(
                        getattr(tier, "duration_seconds", None))
            price = getattr(tier, "price_xtr", None)
            if price is None:
                price_label = "цена не указана"
            elif int(price) == 0:
                price_label = "Бесплатно"
            else:
                price_label = f"{int(price)} ★"
            parts.append(f"{label} — {price_label}")
        pack = ""
        if str(getattr(getattr(spec, "key", None), "value", "")) \
                == "image_generation":
            size = getattr(effective, "pack_size", None)
            if size:
                pack = f"пакет {int(size)} генераций, "
        return "доступно, " + pack + "тарифы: " + "; ".join(parts)
    price = getattr(effective, "price_xtr", None)
    if price is None:
        return "сейчас недоступно"
    value = int(price)
    if value == 0:
        return "доступно бесплатно"
    pack = ""
    if str(getattr(getattr(spec, "key", None), "value", "")) \
            == "image_generation":
        size = getattr(effective, "pack_size", None)
        if size:
            pack = f"пакет {int(size)} генераций — "
    return f"доступно: {pack}{value} ★"


def _moderation_price_text(row: Mapping[str, Any]) -> str:
    condition = _clean(row.get("condition_label")
                       or row.get("price_label") or "")
    tiers = row.get("tiers") or ()
    parts: list[str] = []
    for item in tiers:
        if not isinstance(item, Mapping):
            continue
        label = (_clean(item.get("name")) or _clean(item.get("label")))
        if not label:
            if bool(item.get("indefinite")):
                label = "бессрочно"
            else:
                try:
                    from services.shop_commercial_display import (
                        duration_text_short,
                    )
                    label = duration_text_short(item.get("duration_seconds"))
                except Exception:      # pragma: no cover - defensive
                    label = ""
        price_label = _clean(item.get("price_label"))
        if not price_label:
            value = item.get("effective_price_xtr", item.get("price_xtr"))
            if value is None:
                price_label = "цена не указана"
            elif int(value) == 0:
                price_label = "Бесплатно"
            else:
                price_label = f"{int(value)} ★"
        if label:
            parts.append(f"{label} — {price_label}")
        else:
            parts.append(price_label)
    if parts:
        return (condition + ": " + "; ".join(parts)) if condition \
            else "; ".join(parts)
    return condition or "цена не указана"


async def _resolve_catalog(chat_id, catalog=None):
    if catalog is not None:
        return catalog
    try:
        from handlers import shop_panel as _shop_panel
        service = _shop_panel.get_shop_panel_service()
        if service is not None:
            reader = getattr(service, "catalog_for", None)
            if callable(reader):
                value = reader(chat_id)
                if hasattr(value, "__await__"):
                    value = await value
                if value is not None:
                    return value
            value = getattr(service, "catalog", None)
            if value is not None and getattr(value, "products", None):
                return value
    except Exception:      # noqa: BLE001 — projection never breaks the turn
        logger.info("[self-capability] panel catalog unavailable", exc_info=True)
    try:
        from services import shop_config as _shop_config
        resolver = _shop_config.get_shop_config_resolver()
        if resolver is not None:
            return await resolver.catalog(chat_id)
    except Exception:      # noqa: BLE001
        logger.info("[self-capability] resolver catalog unavailable",
                    exc_info=True)
    return None


def _render_moderation(spec, catalog) -> list[str]:
    from services import shop_moderation_intent as moderation
    from services.shop_catalog import MODERATION_CAPABILITY_ACTION
    from services.shop_commercial_display import moderation_action_views

    lines: list[str] = []
    core = (_clean(getattr(spec, "explainer", ""))
            or _clean(getattr(spec, "how_to", "")))
    if core:
        lines.append("Модерация: " + core)
    rows: dict[str, Mapping[str, Any]] = {}
    if catalog is not None:
        try:
            for row in moderation_action_views(catalog,
                                               owner_privilege=False):
                key = _clean(row.get("key"))
                if key:
                    rows[key] = row
        except Exception:      # noqa: BLE001
            rows = {}
    available_parts: list[str] = []
    unavailable_titles: list[str] = []
    for cap_key, cap in moderation.MODERATION_CAPABILITIES.items():
        commercial = MODERATION_CAPABILITY_ACTION.get(cap_key, cap_key)
        row = rows.get(commercial)
        title = _clean(cap.title) or commercial
        if catalog is not None and row is None:
            unavailable_titles.append(title)
            continue
        facts: list[str] = [title, "без срока" if not cap.needs_duration
                            else ("нужен срок"
                                  + ("/бессрочно" if cap.allows_indefinite
                                     else ""))]
        if not cap.needs_duration:
            facts[1] = "разово, без срока"
        if cap.needs_reply_message:
            facts.append("нужен ответ на сообщение или ссылка t.me")
        if cap.allows_cadence:
            facts.append("можно каждое N-е")
        if cap.allows_media_filter:
            facts.append("можно по видам медиа")
        price = (_moderation_price_text(row) if row is not None
                 else "цены и доступность сейчас недоступны")
        facts.append(price)
        available_parts.append(" — ".join(facts) + ".")
    if available_parts:
        lines.append("Действия модерации: " + " ".join(available_parts))
    if unavailable_titles:
        lines.append("Недоступно сейчас: "
                     + ", ".join(unavailable_titles) + ".")
    return lines


def _render_products(catalog, *, module_gates=None) -> list[str]:
    from services.shop_catalog import PRODUCT_SPECS, ProductKey

    lines: list[str] = []
    for key, spec in PRODUCT_SPECS.items():
        if key is ProductKey.MODERATION:
            continue
        title = _clean(getattr(spec, "title", "")) or str(key)
        how_to = _clean(getattr(spec, "how_to", ""))
        explainer = _clean(getattr(spec, "explainer", ""))
        summary = _clean(getattr(spec, "summary", ""))
        usage = how_to or explainer or summary
        if not usage:
            continue
        parts = [f"{title}: {usage}"]
        effective = None
        if catalog is not None:
            try:
                effective = catalog.effective(key)
            except Exception:      # noqa: BLE001
                effective = None
        status = _status_message(effective, spec)
        gates = module_gates or {}
        if str(getattr(key, "value", key)) == "image_generation" \
                and gates.get("image_generation") is False:
            status = "сейчас недоступно"
        scope = str(getattr(getattr(spec, "scope", None), "value",
                            getattr(spec, "scope", "")) or "")
        if scope == "global":
            parts.append(f"Область: во всех чатах. Сейчас: {status}.")
        else:
            parts.append(f"Сейчас: {status}.")
        lines.append(" ".join(parts))
    return lines


def _render_capabilities(active_tool_names) -> list[str]:
    if active_tool_names is None:
        return []
    try:
        from services import direct_capabilities as dc
    except Exception:      # pragma: no cover - defensive
        return []
    active = {str(name or "").strip() for name in active_tool_names
              if str(name or "").strip()}
    try:
        available = set(dc.available_capabilities(active))
    except Exception:      # pragma: no cover
        available = set()
    labels: list[str] = []
    for cap in dc.CAPABILITY_TOOLS:
        if cap not in available:
            continue
        label = _clean(dc.CAPABILITY_LABELS.get(cap)) or str(cap)
        if label not in labels:
            labels.append(label)
    if not labels:
        return ["Другие возможности сейчас недоступны."]
    return ["Обычным сообщением доступно: " + ", ".join(labels)
            + "; остальные возможности сейчас недоступны."]


def render_block(*, active_tool_names=None, active_votes=None,
                 votes_source: str = "", catalog=None,
                 module_gates: Mapping[str, bool] | None = None) -> str:
    """Deterministic compact text block from canonical sources. Never throws."""
    try:
        from services.addressee_resolution import NATURAL_TARGET_HELP
        from services.shop_vote_integrity import VOTE_OPTIONS
        from services.shop_catalog import PRODUCT_SPECS, ProductKey
    except Exception:      # pragma: no cover - defensive fallback
        return ""
    lines: list[str] = [INVOCATION_RULE]
    lines.append("Как назвать участника: " + NATURAL_TARGET_HELP)

    # Active-vote state is factual input from current_state: distinguish an
    # existing vote (participate in its native poll) from starting a new one.
    options = " / ".join(f"«{str(item)}»" for item in VOTE_OPTIONS)
    if active_votes:
        titles = []
        for vote in active_votes:
            question = _clean(getattr(vote, "question", "")) or \
                _clean(getattr(vote, "kind", "")) or "голосование"
            titles.append(f"«{question}»")
        lines.append(
            "Сейчас в чате уже идут голосования: " + "; ".join(titles)
            + ". Участвовать в уже идущем голосовании можно прямо в его "
            "опросе (варианты " + options + "); отдельного меню или команды "
            "для голосования нет. Новое голосование (например, по модерации "
            "или предложению личности) запускается обычным сообщением.")
    elif active_votes is not None:
        lines.append(
            "Активных голосований сейчас нет. Новое голосование (например, по "
            "модерации или предложению личности) запускается обычным "
            "сообщением с действием и участником/предложением.")
    else:
        lines.append(
            "Фактическое наличие активных голосований сейчас недоступно: не "
            "утверждай, что голосований нет.")

    mod_spec = PRODUCT_SPECS.get(ProductKey.MODERATION)
    if mod_spec is not None:
        lines.extend(_render_moderation(mod_spec, catalog))
    lines.extend(_render_products(catalog, module_gates=module_gates))
    lines.extend(_render_capabilities(active_tool_names))
    return TAG_OPEN + "\n" + "\n".join(lines) + "\n" + TAG_CLOSE


async def context_block(*, chat_id=None, viewer_user_id=None,
                        active_tool_names=None, active_votes=None,
                        votes_source: str = "", now=None, tz_name: str = "",
                        catalog=None) -> str:
    """Async entry: resolve the same scoped catalog used by the shop, then
    render. Missing sources degrade honestly; never raises."""
    del viewer_user_id, now, tz_name
    try:
        resolved = await _resolve_catalog(chat_id, catalog)
    except Exception:      # noqa: BLE001
        logger.warning("[self-capability] catalog resolution failed",
                       exc_info=True)
        resolved = None
    module_gates: dict[str, bool] = {}
    try:
        from services import image_generation as _ig
        module_gates["image_generation"] = bool(
            await _ig.resolve_module_enabled(chat_id))
    except Exception:      # noqa: BLE001
        pass
    try:
        return render_block(
            active_tool_names=active_tool_names,
            active_votes=active_votes,
            votes_source=votes_source,
            catalog=resolved, module_gates=module_gates)
    except Exception:      # noqa: BLE001
        logger.warning("[self-capability] render failed", exc_info=True)
        return ""


__all__ = [
    "TAG_OPEN", "TAG_CLOSE", "INVOCATION_RULE",
    "render_block", "context_block",
]
