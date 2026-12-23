"""SHOP-WINDOW-DONE-RETRY-05 — durable keyboard removal under FloodWait.

R-312-03: the first 2.58.312 sweep detached ``session_message_id`` *before*
calling Telegram, so a ``TelegramRetryAfter`` (35-40s) lost the id and 28 of 30
done cards kept their inline keyboard forever.  These tests exercise the real
sweep entrypoint and the real SQLite draft store; only Telegram transport is a
fake that raises the same typed aiogram errors as Bot API.

Contract:
  * a retryable failure keeps the message id and is retried on a later sweep;
  * ``retry_after`` is respected (no attempt before it elapses);
  * a permanent failure detaches the id without a retry storm;
  * a crash between a successful deactivate and the id cleanup is repeatable
    (``message is not modified`` counts as success);
  * cancelled/superseded keep the "keyboard first, then delete" order and a
    retryable delete keeps the id; a permanent delete with the keyboard already
    gone detaches it;
  * a rate-limited pass attempts at most one card, defers the rest and never
    loses them;
  * the deferred state survives a process restart.
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.methods import DeleteMessage, EditMessageReplyMarkup

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeBot,
    add_effect,
    make_stack,
)


class RetryBot(FakeBot):
    """Fake transport with queued per-message deactivate/delete outcomes."""

    def __init__(self):
        super().__init__()
        self.deactivate_behaviour: dict[int, list[BaseException]] = {}
        self.delete_behaviour: dict[int, list[BaseException]] = {}
        self.deactivate_calls: list[int] = []
        self.delete_calls: list[int] = []
        self.events: list[tuple[str, int]] = []

    def _next_error(self, table, message_id: int):
        queue = table.get(int(message_id))
        return queue.pop(0) if queue else None

    async def edit_message_reply_markup(self, **kwargs):
        message_id = int(kwargs.get("message_id", 0) or 0)
        self.deactivate_calls.append(message_id)
        self.events.append(("deactivate", message_id))
        error = self._next_error(self.deactivate_behaviour, message_id)
        if error is not None:
            raise error
        return True

    async def delete_message(self, *, chat_id, message_id):
        message_id = int(message_id)
        self.delete_calls.append(message_id)
        self.events.append(("delete", message_id))
        error = self._next_error(self.delete_behaviour, message_id)
        if error is not None:
            raise error
        return await super().delete_message(
            chat_id=chat_id, message_id=message_id)


def _retry_after(seconds: int, kind: type, chat_id: int,
                 message_id: int) -> TelegramRetryAfter:
    method = (EditMessageReplyMarkup(chat_id=chat_id, message_id=message_id)
              if kind is EditMessageReplyMarkup
              else DeleteMessage(chat_id=chat_id, message_id=message_id))
    return TelegramRetryAfter(
        method, f"Too Many Requests: retry after {seconds}", seconds)


def _bad_request(text: str, kind: type, chat_id: int,
                 message_id: int) -> TelegramBadRequest:
    method = (EditMessageReplyMarkup(chat_id=chat_id, message_id=message_id)
              if kind is EditMessageReplyMarkup
              else DeleteMessage(chat_id=chat_id, message_id=message_id))
    return TelegramBadRequest(method, text)


def _network_error(kind, chat_id: int, message_id: int) -> BaseException:
    if kind is TelegramNetworkError:
        return TelegramNetworkError(
            EditMessageReplyMarkup(chat_id=chat_id, message_id=message_id),
            "Connection reset by peer")
    return asyncio.TimeoutError("Telegram request timed out")


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()


def _stack():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    bot = RetryBot()
    stack.bot = bot
    stack.service.bot = bot
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _durable(stack, path, clock):
    store = SQLitePanelDraftStore(str(path), now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    return store


def _draft(store, *, stage="preview", message_id=None, panel_message_id=500):
    session = store.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
        duration_seconds=3600, stage=stage, panel_message_id=panel_message_id)
    if message_id is not None:
        session.session_message_id = int(message_id)
        assert store.save(session) is not None
    return session


@pytest.mark.asyncio
async def test_done_flood_then_success_keeps_id_and_retries(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        done = _draft(store, stage="done", message_id=4242)
        stack.bot.deactivate_behaviour[4242] = [
            _retry_after(40, EditMessageReplyMarkup, CHAT, 4242)]
        clock[0] = NOW + timedelta(hours=2)

        first = await panel_handler.sweep_shop_windows(now=clock[0])

        # The id is NOT lost; the card is deferred, not deleted.
        assert stack.bot.deactivate_calls == [4242]
        assert stack.bot.delete_calls == []
        assert first["deferred"] == 1 and first["done"] == 0
        row = store.by_token_any(done.token)
        assert row is not None and row.session_message_id == 4242

        # Before retry_after elapses no further attempt is made.
        clock[0] = NOW + timedelta(hours=2, seconds=30)
        early = await panel_handler.sweep_shop_windows(now=clock[0])
        assert stack.bot.deactivate_calls == [4242]
        assert early["done"] == 0

        # After retry_after the next sweep removes the keyboard and detaches id.
        clock[0] = NOW + timedelta(hours=2, seconds=41)
        late = await panel_handler.sweep_shop_windows(now=clock[0])
        assert stack.bot.deactivate_calls == [4242, 4242]
        assert late["done"] == 1 and late["retried"] == 1
        assert (CHAT, 4242) not in stack.bot.deleted
        row = store.by_token_any(done.token)
        assert row is not None and row.stage == "done"
        assert row.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_done_permanent_error_detaches_without_storm(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        done = _draft(store, stage="done", message_id=4243)
        stack.bot.deactivate_behaviour[4243] = [_bad_request(
            "Bad Request: message to edit not found",
            EditMessageReplyMarkup, CHAT, 4243)]
        clock[0] = NOW + timedelta(hours=2)

        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["done"] == 1 and result["deferred"] == 0
        assert stack.bot.deactivate_calls == [4243]
        row = store.by_token_any(done.token)
        assert row is not None and row.session_message_id is None

        # A second pass does not touch the permanent failure again.
        await panel_handler.sweep_shop_windows(now=clock[0])
        assert stack.bot.deactivate_calls == [4243]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_crash_between_deactivate_and_clear_is_repeatable(
        tmp_path, monkeypatch):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        done = _draft(store, stage="done", message_id=4244)
        clock[0] = NOW + timedelta(hours=2)

        original = store.finish_session_window_retirement
        state = {"calls": 0}

        def crash_once(token, message_id):
            state["calls"] += 1
            if state["calls"] == 1:
                raise RuntimeError("crash between Telegram and id cleanup")
            return original(token, message_id)

        monkeypatch.setattr(store, "finish_session_window_retirement",
                            crash_once)
        with pytest.raises(RuntimeError):
            await panel_handler.sweep_shop_windows(now=clock[0])

        # Telegram already removed the keyboard; the id is still registered.
        assert stack.bot.deactivate_calls == [4244]
        row = store.by_token_any(done.token)
        assert row is not None and row.session_message_id == 4244

        # The repeated edit reports "message is not modified" and is a success.
        stack.bot.deactivate_behaviour[4244] = [_bad_request(
            "Bad Request: message is not modified",
            EditMessageReplyMarkup, CHAT, 4244)]
        clock[0] = NOW + timedelta(hours=2, seconds=121)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["done"] == 1
        assert stack.bot.deactivate_calls == [4244, 4244]
        row = store.by_token_any(done.token)
        assert row is not None and row.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_cancelled_retryable_delete_keeps_id_and_retries(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        cancelled = _draft(store, message_id=442)
        store.cancel(cancelled.token)
        stack.bot.delete_behaviour[442] = [
            _retry_after(40, DeleteMessage, CHAT, 442)]
        clock[0] = NOW + timedelta(hours=2)

        first = await panel_handler.sweep_shop_windows(now=clock[0])
        # Buttons first, then delete attempts; retryable delete keeps the id.
        assert stack.bot.events[:2] == [("deactivate", 442), ("delete", 442)]
        assert first["deferred"] >= 1
        row = store.by_token_any(cancelled.token)
        assert row is not None and row.session_message_id == 442
        assert (CHAT, 442) not in stack.bot.deleted

        clock[0] = NOW + timedelta(hours=2, seconds=41)
        second = await panel_handler.sweep_shop_windows(now=clock[0])
        assert second["stale"] >= 1 and second["retired"] >= 1
        assert (CHAT, 442) in stack.bot.deleted
        row = store.by_token_any(cancelled.token)
        assert row is not None and row.stage == "cancelled"
        assert row.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_cancelled_permanent_delete_after_keyboard_gone_detaches(
        tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        cancelled = _draft(store, message_id=443)
        store.cancel(cancelled.token)
        stack.bot.delete_behaviour[443] = [_bad_request(
            "Bad Request: message can't be deleted", DeleteMessage, CHAT, 443)]
        clock[0] = NOW + timedelta(hours=2)

        result = await panel_handler.sweep_shop_windows(now=clock[0])
        # Deactivate succeeded, delete is permanently impossible: buttons are
        # gone and a neutral text replaces the card; this is not a deletion.
        assert result["stale"] >= 1 and result["keyboard_removed"] >= 1
        assert result["retired"] == 0
        assert (CHAT, 443) not in stack.bot.deleted
        row = store.by_token_any(cancelled.token)
        assert row is not None and row.session_message_id is None

        await panel_handler.sweep_shop_windows(now=clock[0])
        assert stack.bot.deactivate_calls.count(443) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_mass_flood_defers_without_losing_other_cards(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        cards = [_draft(store, stage="done", message_id=mid)
                 for mid in (4250, 4251, 4252)]
        stack.bot.deactivate_behaviour[4250] = [
            _retry_after(40, EditMessageReplyMarkup, CHAT, 4250)]
        clock[0] = NOW + timedelta(hours=2)

        first = await panel_handler.sweep_shop_windows(now=clock[0])
        # One attempt only; the rest are deferred (ids kept), not lost.
        assert stack.bot.deactivate_calls == [4250]
        assert first["deferred"] == 3 and first["done"] == 0
        for card in cards:
            row = store.by_token_any(card.token)
            assert row is not None and row.session_message_id is not None

        clock[0] = NOW + timedelta(hours=2, seconds=41)
        second = await panel_handler.sweep_shop_windows(now=clock[0])
        assert second["done"] == 3
        assert sorted(stack.bot.deactivate_calls) == [4250, 4250, 4251, 4252]
        for card in cards:
            assert store.by_token_any(card.token).session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_deferred_state_survives_restart(tmp_path):
    clock = [NOW]
    stack = _stack()
    path = tmp_path / "panel.db"
    store = _durable(stack, path, clock)
    try:
        done = _draft(store, stage="done", message_id=4260)
        stack.bot.deactivate_behaviour[4260] = [
            _retry_after(40, EditMessageReplyMarkup, CHAT, 4260)]
        clock[0] = NOW + timedelta(hours=2)
        await panel_handler.sweep_shop_windows(now=clock[0])
        store.close()

        restarted = _durable(stack, path, clock)
        try:
            clock[0] = NOW + timedelta(hours=2, seconds=41)
            result = await panel_handler.sweep_shop_windows(now=clock[0])
            assert result["done"] == 1
            assert (CHAT, 4260) not in stack.bot.deleted
            row = restarted.by_token_any(done.token)
            assert row is not None and row.session_message_id is None
        finally:
            restarted.close()
    finally:
        try:
            store.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_claim_is_message_scoped_and_leased(tmp_path):
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    try:
        done = _draft(store, stage="done", message_id=4270)
        clock[0] = NOW + timedelta(hours=2)

        # A different message id never clears the registered one.
        assert store.claim_done_session_window(done.token, 9999, clock[0]) is False
        assert store.by_token_any(done.token).session_message_id == 4270
        # The first claim leases; an immediate second claim is refused.
        assert store.claim_done_session_window(done.token, 4270, clock[0]) is True
        assert store.by_token_any(done.token).session_message_id == 4270
        assert store.claim_done_session_window(done.token, 4270, clock[0]) is False
    finally:
        store.close()


@pytest.mark.parametrize(
    "error_kind", [TelegramNetworkError, asyncio.TimeoutError],
    ids=["network", "timeout"])
@pytest.mark.asyncio
async def test_done_network_or_timeout_stops_pass_and_retries(
        tmp_path, error_kind):
    """B-01: a retryable error without retry_after stops the pass."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        cards = [_draft(store, stage="done", message_id=mid)
                 for mid in (4310, 4311, 4312)]
        stack.bot.deactivate_behaviour[4310] = [
            _network_error(error_kind, CHAT, 4310)]
        clock[0] = NOW + timedelta(hours=2)

        first = await panel_handler.sweep_shop_windows(now=clock[0])
        # Exactly one Telegram attempt; the other cards are not called.
        assert stack.bot.deactivate_calls == [4310]
        assert first["done"] == 0 and first["deferred"] == 3
        for card in cards:
            row = store.by_token_any(card.token)
            assert row is not None and row.session_message_id is not None

        # A real fallback delay is written, not ``now``.
        fallback = panel_handler.SWEEP_RETRY_FALLBACK_SECONDS
        clock[0] = NOW + timedelta(hours=2, seconds=fallback - 1)
        early = await panel_handler.sweep_shop_windows(now=clock[0])
        assert stack.bot.deactivate_calls == [4310]
        assert early["done"] == 0

        clock[0] = NOW + timedelta(hours=2, seconds=fallback + 1)
        late = await panel_handler.sweep_shop_windows(now=clock[0])
        assert late["done"] == 3
        assert stack.bot.deactivate_calls == [4310, 4310, 4311, 4312]
        for card in cards:
            row = store.by_token_any(card.token)
            assert row is not None and row.session_message_id is None
            assert (CHAT, row.session_message_id) not in stack.bot.deleted
    finally:
        store.close()


@pytest.mark.asyncio
async def test_stale_network_error_stops_pass_and_preserves_done_cards(tmp_path):
    """B-01: a network failure in the stale pass does not fan out or starve."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        first = _draft(store, message_id=4340)
        store.cancel(first.token)
        second = _draft(store, message_id=4341)
        store.cancel(second.token)
        done = _draft(store, stage="done", message_id=4342)
        stack.bot.deactivate_behaviour[4340] = [TelegramNetworkError(
            EditMessageReplyMarkup(chat_id=CHAT, message_id=4340),
            "Connection reset by peer")]
        clock[0] = NOW + timedelta(hours=2)

        result = await panel_handler.sweep_shop_windows(now=clock[0])
        # Only the first stale card was attempted; the pass stopped before
        # the second stale card and before the done card.
        assert stack.bot.deactivate_calls == [4340]
        assert result["stale"] == 0 and result["done"] == 0
        assert result["deferred"] >= 2
        for card in (first, second, done):
            row = store.by_token_any(card.token)
            assert row is not None and row.session_message_id is not None

        fallback = panel_handler.SWEEP_RETRY_FALLBACK_SECONDS
        clock[0] = NOW + timedelta(hours=2, seconds=fallback + 1)
        later = await panel_handler.sweep_shop_windows(now=clock[0])
        # Progress continues on the next cycle: both stale and the done card.
        assert later["stale"] >= 2 and later["done"] == 1
        assert (CHAT, 4340) in stack.bot.deleted
        assert (CHAT, 4341) in stack.bot.deleted
        assert (CHAT, 4342) not in stack.bot.deleted
        for card in (first, second, done):
            assert store.by_token_any(card.token).session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_new_window_resets_retry_state(tmp_path):
    """N-03: attaching a new window clears an inherited sweep backoff."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        session = _draft(store, stage="preview", message_id=4350)
        loaded = store.by_token_any(session.token)
        loaded.sweep_not_before = clock[0] + timedelta(seconds=600)
        loaded.sweep_lease_until = clock[0] + timedelta(seconds=60)
        assert store.save(loaded) is not None

        outcome = await panel_handler._send_session_message(
            SimpleNamespace(bot=stack.bot), loaded,
            panel.PanelView("Новое окно"), mention=False)
        assert outcome.ok
        row = store.by_token_any(session.token)
        assert row is not None and row.session_message_id != 4350
        assert row.session_message_id is not None
        assert row.sweep_not_before is None
        assert row.sweep_lease_until is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_defer_refuses_live_or_fresh_row(tmp_path):
    """N-04: defer only applies to an unchanged terminal, due window."""
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    try:
        done = _draft(store, stage="done", message_id=4361)
        preview = _draft(store, stage="preview", message_id=4360)
        clock[0] = NOW + timedelta(hours=2)

        # A live non-terminal row is never given a sweep backoff.
        assert store.defer_session_window(
            preview.token, 4360, clock[0], clock[0]) is False
        # The due done row is eligible.
        assert store.defer_session_window(
            done.token, 4361, clock[0], clock[0]) is True
        # A freshly updated row is not "due" yet, so it is refused too.
        fresh = _draft(store, stage="done", message_id=4362)
        assert store.defer_session_window(
            fresh.token, 4362, clock[0], clock[0]) is False
    finally:
        store.close()
