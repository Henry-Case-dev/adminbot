"""Задание B (2026-09-03): /menu — кнопка WebApp мини-аппа, доступна всем.

Проверяем: ответ содержит InlineKeyboardMarkup с InlineKeyboardButton
(web_app=WebAppInfo), URL из settings.WEBAPP_URL; без URL — понятный reply;
роутер зарегистрирован в bot.py.
"""
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from handlers.menu import menu_command, menu_router


def _make_msg(from_id=777, text="/menu", chat_id=-1001234567890,
              chat_type="private"):
    msg = MagicMock()
    msg.text = text
    msg.message_id = 1
    msg.chat = MagicMock()
    msg.chat.id = chat_id
    msg.chat.type = chat_type
    msg.from_user = MagicMock()
    msg.from_user.id = from_id
    msg.reply = AsyncMock()
    msg.answer = AsyncMock()
    return msg


class TestMenuCommand:
    @pytest.mark.asyncio
    async def test_menu_any_user_receives_webapp_button(self):
        """Любой user_id (не админ) получает клавиатуру с WebApp-кнопкой."""
        msg = _make_msg(from_id=999999)          # обычный юзер
        await menu_command(msg)
        msg.reply.assert_awaited_once()
        call = msg.reply.call_args
        assert call.kwargs["reply_markup"] is not None
        markup = call.kwargs["reply_markup"]
        button = markup.inline_keyboard[0][0]
        assert button.text == "🛠 Меню бота"
        assert button.web_app is not None
        assert button.web_app.url == "https://admin-bot.duckdns.org/web/"

    @pytest.mark.asyncio
    async def test_menu_group_gets_hint_instead_of_webapp_button(self):
        """ФИКС: в группах web_app-кнопки НЕ поддерживаются (BUTTON_TYPE_INVALID)
        → текст-подсказка БЕЗ web_app-кнопки."""
        from aiogram.types import User
        for chat_type in ("supergroup", "group"):
            msg = _make_msg(from_id=555, chat_id=-100999888,
                            chat_type=chat_type)
            msg.bot = MagicMock()
            msg.bot.me = AsyncMock(return_value=User(
                id=42, is_bot=True, first_name="PERM", username="PERMsoc_bot"))
            await menu_command(msg)
            msg.reply.assert_awaited_once()
            kwargs = msg.reply.call_args.kwargs
            assert "reply_markup" not in kwargs      # клавиатуры НЕТ
            text = msg.reply.call_args.args[0]
            assert "личк" in text
            assert "@PERMsoc_bot" in text            # из bot.me(), не хардкод

    @pytest.mark.asyncio
    async def test_menu_group_with_mention_falls_back(self):
        """/menu@PERMsoc_bot в группе — тот же fallback (без web_app-кнопки)."""
        from aiogram.types import User
        msg = _make_msg(text="/menu@PERMsoc_bot", from_id=555,
                        chat_id=-100999888, chat_type="supergroup")
        msg.bot = MagicMock()
        msg.bot.me = AsyncMock(return_value=User(
            id=42, is_bot=True, first_name="PERM", username="PERMsoc_bot"))
        await menu_command(msg)
        assert "reply_markup" not in msg.reply.call_args.kwargs
        assert "личк" in msg.reply.call_args.args[0]

    @pytest.mark.asyncio
    async def test_menu_group_hint_without_bot_username(self):
        """Без юзернейма бота (bot.me бросил/None) — подсказка без @, без
        ошибок."""
        msg = _make_msg(from_id=555, chat_id=-100999888, chat_type="group")
        msg.bot = None                      # в тестах bot может отсутствовать
        await menu_command(msg)
        assert "reply_markup" not in msg.reply.call_args.kwargs
        assert "личк" in msg.reply.call_args.args[0]

    @pytest.mark.asyncio
    async def test_menu_group_confirmed_main_deep_link(self):
        import handlers.menu as menu_mod
        from aiogram.types import User
        msg = _make_msg(chat_type="group")
        msg.bot = MagicMock()
        msg.bot.me = AsyncMock(return_value=User(
            id=42, is_bot=True, first_name="Bot", username="Example_bot"))
        configured = replace(menu_mod.settings,
                             MINI_APP_REGISTRATION_CONFIRMED=True,
                             MINI_APP_DEEP_LINK_MODE="main")
        with patch.object(menu_mod, "settings", configured):
            await menu_command(msg)
        button = msg.reply.call_args.kwargs["reply_markup"].inline_keyboard[0][0]
        assert button.text == "Открыть мини-приложение"
        assert button.url == "https://t.me/Example_bot?startapp"
        assert button.web_app is None

    @pytest.mark.asyncio
    async def test_menu_supergroup_confirmed_named_deep_link(self):
        import handlers.menu as menu_mod
        from aiogram.types import User
        msg = _make_msg(chat_type="supergroup")
        msg.bot = MagicMock()
        msg.bot.me = AsyncMock(return_value=User(
            id=42, is_bot=True, first_name="Bot", username="Example_bot"))
        configured = replace(menu_mod.settings,
                             MINI_APP_REGISTRATION_CONFIRMED=True,
                             MINI_APP_DEEP_LINK_MODE="named",
                             MINI_APP_SHORT_NAME="memory_map")
        with patch.object(menu_mod, "settings", configured):
            await menu_command(msg)
        button = msg.reply.call_args.kwargs["reply_markup"].inline_keyboard[0][0]
        assert button.url == "https://t.me/Example_bot/memory_map"
        assert "admin-bot.duckdns.org" not in button.url

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mode,short_name", [("", "memory_map"), ("named", "bad name"), ("named", "")])
    async def test_menu_group_invalid_registration_falls_back(self, mode, short_name):
        import handlers.menu as menu_mod
        from aiogram.types import User
        msg = _make_msg(chat_type="group")
        msg.bot = MagicMock()
        msg.bot.me = AsyncMock(return_value=User(
            id=42, is_bot=True, first_name="Bot", username="Example_bot"))
        configured = replace(menu_mod.settings,
                             MINI_APP_REGISTRATION_CONFIRMED=True,
                             MINI_APP_DEEP_LINK_MODE=mode,
                             MINI_APP_SHORT_NAME=short_name)
        with patch.object(menu_mod, "settings", configured):
            await menu_command(msg)
        assert "reply_markup" not in msg.reply.call_args.kwargs
        assert "личк" in msg.reply.call_args.args[0]

    @pytest.mark.asyncio
    async def test_menu_group_malformed_username_falls_back(self):
        import handlers.menu as menu_mod
        from aiogram.types import User
        msg = _make_msg(chat_type="supergroup")
        msg.bot = MagicMock()
        msg.bot.me = AsyncMock(return_value=User(
            id=42, is_bot=True, first_name="Bot", username="bad username"))
        configured = replace(menu_mod.settings,
                             MINI_APP_REGISTRATION_CONFIRMED=True,
                             MINI_APP_DEEP_LINK_MODE="main")
        with patch.object(menu_mod, "settings", configured):
            await menu_command(msg)
        assert "reply_markup" not in msg.reply.call_args.kwargs

    @pytest.mark.asyncio
    async def test_menu_url_from_settings(self):
        """URL берётся из settings.WEBAPP_URL (кастомное значение)."""
        import handlers.menu as menu_mod
        msg = _make_msg(from_id=42)
        custom = replace(menu_mod.settings, WEBAPP_URL="https://example.com/custom/")
        with patch.object(menu_mod, "settings", custom):
            await menu_command(msg)
        button = msg.reply.call_args.kwargs["reply_markup"].inline_keyboard[0][0]
        assert button.web_app.url == "https://example.com/custom/"

    @pytest.mark.asyncio
    async def test_menu_empty_url_fallback_reply(self):
        """WEBAPP_URL пуст → понятное сообщение без клавиатуры."""
        import handlers.menu as menu_mod
        msg = _make_msg()
        empty = replace(menu_mod.settings, WEBAPP_URL="   ")
        with patch.object(menu_mod, "settings", empty):
            await menu_command(msg)
        msg.reply.assert_awaited_once()
        text = msg.reply.call_args.args[0]
        assert "WEBAPP_URL" in text
        assert "reply_markup" not in msg.reply.call_args.kwargs

    def test_router_registered_in_bot(self):
        """bot.py подключает menu_router (include_router)."""
        src = open("bot.py", encoding="utf-8").read()
        assert "menu_router" in src
        assert "dp.include_router(menu_router)" in src

    def test_command_in_bot_commands(self):
        """/menu в списке команд setMyCommands."""
        src = open("services/bot_commands.py", encoding="utf-8").read()
        assert 'command="menu"' in src
        assert "Меню бота" in src

    def test_router_object_sane(self):
        assert menu_router.name == "menu"

    def test_no_chat_type_filter(self):
        """A: в обработчике /menu НЕТ фильтра F.chat.type — работает в группах."""
        src = open("handlers/menu.py", encoding="utf-8").read()
        assert "F.chat.type" not in src

    @pytest.mark.asyncio
    async def test_command_filter_matches_mention(self):
        """Ревью: Command("menu") матчит и /menu, и /menu@username (группы с
        privacy mode); чужой @username — НЕ матчит."""
        from datetime import datetime, timezone
        from aiogram.filters import Command
        from aiogram.types import Chat, Message, User

        def _real_msg(text):
            return Message(
                message_id=1,
                date=datetime.now(timezone.utc),
                chat=Chat(id=-100, type="supergroup"),
                from_user=User(id=1, is_bot=False, first_name="x"),
                text=text,
            )

        filt = Command("menu")
        bot = MagicMock()
        bot.username = "PERMsoc_bot"
        bot.me = AsyncMock(return_value=User(
            id=42, is_bot=True, first_name="PERM", username="PERMsoc_bot"))
        assert await filt(_real_msg("/menu"), bot)
        assert await filt(_real_msg("/menu@PERMsoc_bot"), bot)
        assert not await filt(_real_msg("/menu@other_bot"), bot)
        assert not await filt(_real_msg("/menu2"), bot)
        assert not await filt(_real_msg("просто текст"), bot)

    def test_theme_colors_in_miniapp(self):
        """B: миниапп применяет Telegram.WebApp-тему (themeParams + фолбэки)."""
        # F4 10.16: init вынесен из inline index.html в /static/telegram-init.js.
        src = open("web/static/telegram-init.js", encoding="utf-8").read()
        # F1 (T-2399): WebApp берётся в локальную `wa` (плюс safe-area var).
        assert "var wa = Telegram.WebApp;" in src
        assert "wa.setHeaderColor(" in src
        assert "themeParams" in src
        assert "wa.setBackgroundColor(" in src
        assert "wa.setBottomBarColor" in src
        assert "'#121417'" in src and "'#08090b'" in src  # R05 Neural Mini App theme
        assert "wa.ready()" in src
