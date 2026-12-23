"""Epic 31 (R31-2/D95) — регистрация меню команд через Bot API setMyCommands.

BotFather НЕ нужен: setMyCommands полностью заменяет список команд бота для
заданного scope (40.1). Меню «/» — подсказка/UX; на ВОЗМОЖНОСТЬ вызова команды
не влияет — доступ решает allow-check в cmd_summary (D94), а не scope.
"""
import logging

from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeDefault

logger = logging.getLogger(__name__)

# D95: только /summary (v1). setMyCommands ЗАМЕНЯЕТ весь список — админ-команды
# /deadpage, /alangreet в меню сознательно НЕ выносим (скрытые тестовые).
_COMMANDS: tuple[BotCommand, ...] = (
    BotCommand(
        command="summary",
        description="Пересказ последнего дня в личных сообщениях, если включены",
    ),
    BotCommand(
        command="info",
        description="Справка о боте",      # Epic 43 (R43-1)
    ),
    BotCommand(
        command="menu",
        description="Меню бота — открыть мини-апп",   # Задание B (2026-09-03)
    ),
    BotCommand(
        command="shop",
        description="Магазин — покупки и поручения в этом чате",
        # Available clients keep the personal command invocation private;
        # older clients simply receive the normal command list.
        is_ephemeral=True,
    ),
)


#: Canonical execution contract for every menu command: real handler and
#: real gate (module-level callables resolved lazily by the read-only
#: capability projection).  Keeping this next to the Bot API command list
#: avoids hardcoded command->capability/status tables elsewhere.
_COMMAND_CONTRACTS: dict[str, dict[str, str]] = {
    "summary": {
        "handler": "handlers.summary:cmd_summary",
        "gate": "handlers.summary:command_available",
        "source": "handlers.summary",
    },
    "info": {
        "handler": "handlers.info:cmd_info",
        "gate": "handlers.info:command_available",
        "source": "handlers.info",
    },
    "menu": {
        "handler": "handlers.menu:menu_command",
        "gate": "handlers.menu:command_available",
        "source": "handlers.menu",
    },
    "shop": {
        "handler": "handlers.shop_panel:shop_panel_command",
        "gate": "handlers.shop_panel:command_available",
        "source": "handlers.shop_panel",
    },
}


def declared_menu_commands() -> tuple[dict[str, str], ...]:
    """Read-only canonical menu-command metadata (name + user description).

    The runtime self-capability projection derives command entrypoints from
    this single tuple; there is no second command list.
    """
    out: list[dict[str, str]] = []
    for c in _COMMANDS:
        item = {"command": str(c.command),
                "description": str(c.description)}
        if getattr(c, "is_ephemeral", None):
            item["is_ephemeral"] = True
        contract = _COMMAND_CONTRACTS.get(str(c.command))
        if contract:
            item.update({
                "handler": contract.get("handler", ""),
                "gate": contract.get("gate", ""),
                "source": contract.get("source", ""),
            })
        out.append(item)
    for cmd, contract in _COMMAND_CONTRACTS.items():
        if not any(str(c.command) == cmd for c in _COMMANDS):
            out.append({
                "command": cmd, "description": "",
                "handler": contract.get("handler", ""),
                "gate": contract.get("gate", ""),
                "source": contract.get("source", ""),
            })
    return tuple(out)


def command_contract(command: str) -> dict[str, str]:
    """Canonical handler/gate metadata for one declared menu command."""
    return dict(_COMMAND_CONTRACTS.get(str(command or "").strip(), {}))


async def setup_bot_commands(bot: Bot) -> bool:
    """Register bot command menu. Best-effort: сбой API не роняет старт.

    Идемпотентно: setMyCommands перезаписывает список — повторный вызов на
    каждом старте безвреден. Returns True при успехе (маркер для T-241-D).
    """
    try:
        # language_code НЕ задаём (D95): иначе меню скрыто от юзеров с не-русской
        # локалью Telegram, а ТЗ — «доступна любому юзеру».
        await bot.set_my_commands(
            commands=list(_COMMANDS),
            scope=BotCommandScopeDefault(),   # default: все чаты, все юзеры
        )
        logger.info(
            "Bot commands registered (set_my_commands ok): %s",
            [c.command for c in _COMMANDS],
        )
        return True
    except Exception as exc:
        # If the Bot API server predates is_ephemeral, retry the same list
        # without that optional flag; never drop the commands themselves.
        if "ephemeral" in str(exc).casefold() or "unknown field" in str(
                exc).casefold():
            try:
                fallback = [
                    BotCommand(command=c.command, description=c.description)
                    for c in _COMMANDS
                ]
                await bot.set_my_commands(
                    commands=fallback, scope=BotCommandScopeDefault())
                logger.info(
                    "Bot commands registered without is_ephemeral: %s",
                    [c.command for c in fallback],
                )
                return True
            except Exception:
                logger.exception(
                    "Failed to register bot commands (fallback)")
                return False
        logger.exception("Failed to register bot commands (set_my_commands)")
        return False
