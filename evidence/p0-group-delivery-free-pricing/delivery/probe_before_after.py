"""Local controlled Telegram-fake before/after probe (P0 delivery 2026-12-24).

Runs the base (pre-hotfix) and current shop_window_delivery modules in one
process with an in-memory store and a recording fake bot.  No Telegram
network, no secrets, no production writes.
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

BASE_SHA = "4ca7ea6f07f97ca1148653d16625b1392bcc2627"
CHAT = -1001234567890
BUYER = 7001
NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def _load_base():
    root = Path(__file__).resolve().parents[3]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    src = subprocess.check_output(
        ["git", "show", f"{BASE_SHA}:services/shop_window_delivery.py"],
        cwd=root, text=True)
    mod = types.ModuleType("_base_shop_window_delivery")
    sys.modules[mod.__name__] = mod
    exec(compile(src, "base_shop_window_delivery.py", "exec"), mod.__dict__)
    return mod


class ProbeBot:
    id = 42

    def __init__(self, *, admin=True, fail_private=False):
        self.admin = admin
        self.fail_private = fail_private
        self.sent = []
        self.edited = []
        self.deleted = []
        self._next_e = 500
        self._next_m = 1000

    async def me(self):
        return SimpleNamespace(id=self.id, username="probe_bot",
                               first_name="Probe")

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(status="administrator" if self.admin else "member")

    async def get_chat_administrators(self, chat_id):
        return []

    async def send_message(self, **kwargs):
        eph = kwargs.get("ephemeral_message_parameters")
        if eph is not None:
            self.sent.append(dict(kwargs))
            self._next_e += 1
            receiver = getattr(eph, "receiver_user_id", None)
            if receiver is None and isinstance(eph, dict):
                receiver = eph.get("receiver_user_id")
            return SimpleNamespace(
                message_id=0, ephemeral_message_id=self._next_e,
                receiver_user=SimpleNamespace(id=int(receiver or 0)),
                chat=SimpleNamespace(id=int(kwargs["chat_id"]),
                                     type="supergroup"),
                message_thread_id=kwargs.get("message_thread_id"))
        if int(kwargs.get("chat_id", 0) or 0) > 0 and self.fail_private:
            raise RuntimeError("Forbidden: bot can't initiate conversation")
        self.sent.append(dict(kwargs))
        self._next_m += 1
        return SimpleNamespace(message_id=self._next_m)

    async def edit_message_text(self, **kwargs):
        self.edited.append(dict(kwargs))
        return True

    async def edit_ephemeral_message_text(self, **kwargs):
        self.edited.append(dict(kwargs))
        return True

    async def edit_ephemeral_message_reply_markup(self, **kwargs):
        return True

    async def edit_message_reply_markup(self, **kwargs):
        return True

    async def delete_ephemeral_message(self, **kwargs):
        self.deleted.append(dict(kwargs))
        return True

    async def delete_message(self, *, chat_id, message_id):
        self.deleted.append({"chat_id": chat_id, "message_id": message_id})
        return True


def _message(message_id=601):
    return SimpleNamespace(
        message_id=message_id,
        message_thread_id=None, is_topic_message=None,
        reply_to_message=None,
        chat=SimpleNamespace(id=CHAT, type="supergroup", is_forum=None),
        from_user=SimpleNamespace(id=BUYER, is_bot=False, first_name="U"))


def _store(*, with_private=True):
    from services.shop_panel_store import SessionStore, WindowDelivery
    store = SessionStore()
    if not with_private:
        return store
    store.register_delivery(WindowDelivery(
        logical_window="panel:probe", generation=1, state_version=1,
        purpose="owner_interactive", source_chat_id=CHAT,
        source_thread_id=None, owner_user_id=BUYER,
        recipient_user_id=BUYER, recipient_role="buyer",
        transport="private", delivery_chat_id=BUYER,
        telegram_message_id=555, expires_at=NOW + timedelta(minutes=30),
        delete_due_at=NOW + timedelta(minutes=30), cleanup_state="active"))
    return store


async def _probe_capability(base, current):
    import aiogram
    from aiogram import Bot
    from aiogram.methods import SendMessage
    from aiogram.types import EphemeralMessageParameters
    real_version = aiogram.__version__
    bot = Bot(token="42:PROBE-ONLY", session=None) if False else Bot(
        token="42:PROBE-ONLY")
    try:
        aiogram.__version__ = "3.31.0"
        print("probe_capability fields="
              f"send_ephemeral={'ephemeral_message_parameters' in SendMessage.model_fields} "
              f"params_receiver={'receiver_user_id' in EphemeralMessageParameters.model_fields}")
        print("  base(aiogram.__version__='3.31.0')="
              f"{base._ephemeral_supported(bot)}")
        print("  current(aiogram.__version__='3.31.0')="
              f"{current._ephemeral_supported(bot)}")
    finally:
        aiogram.__version__ = real_version
        try:
            await bot.session.close()
        except Exception:
            pass


async def _probe_group_old_private(mod, label):
    bot = ProbeBot(admin=True)
    store = _store()
    outcome = await mod.deliver_owner(
        store, bot, logical_window="panel:probe", generation=1,
        state_version=1, source_chat_id=CHAT, source_thread_id=None,
        owner_user_id=BUYER, text="Меню", reply_markup=None,
        parse_mode=None, event=_message(), deadline=NOW + timedelta(minutes=5),
        purpose="owner_interactive")
    private_sends = [s for s in bot.sent
                     if s.get("ephemeral_message_parameters") is None
                     and int(s.get("chat_id", 0) or 0) > 0]
    eph_sends = [s for s in bot.sent
                 if s.get("ephemeral_message_parameters") is not None]
    private_edits = [e for e in bot.edited
                     if int(e.get("message_id", 0) or 0) == 555]
    print(f"probe_group_old_private[{label}]: ok={outcome.ok} "
          f"ephemeral={len(eph_sends)} private_sends={len(private_sends)} "
          f"old_private_edits={len(private_edits)} "
          f"edited_ids={[e.get('message_id') for e in bot.edited]}")


async def _probe_neutral_failure(mod, label):
    bot = ProbeBot(admin=False, fail_private=True)
    store = _store(with_private=False)
    outcome = await mod.deliver_owner(
        store, bot, logical_window="panel:probe", generation=1,
        state_version=1, source_chat_id=CHAT, source_thread_id=None,
        owner_user_id=BUYER, text="Меню", reply_markup=None,
        parse_mode=None, event=_message(602),
        deadline=NOW + timedelta(minutes=5),
        purpose="owner_interactive")
    public = [s for s in bot.sent
              if s.get("ephemeral_message_parameters") is None
              and int(s.get("chat_id", 0) or 0) < 0]
    private = [s for s in bot.sent
               if s.get("ephemeral_message_parameters") is None
               and int(s.get("chat_id", 0) or 0) > 0]
    print(f"probe_neutral_failure[{label}]: ok={outcome.ok} "
          f"reason={outcome.reason} public={len(public)} "
          f"private={len(private)} "
          f"text={public[-1].get('text') if public else None}")


async def main():
    base = _load_base()
    from services import shop_window_delivery as current
    await _probe_capability(base, current)
    await _probe_group_old_private(base, "base")
    await _probe_group_old_private(current, "current")
    await _probe_neutral_failure(base, "base")
    await _probe_neutral_failure(current, "current")


if __name__ == "__main__":
    asyncio.run(main())
