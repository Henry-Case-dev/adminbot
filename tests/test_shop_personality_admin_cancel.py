"""F1 regression: admin cancel of a paid temporary personality must be real.

The admin web control used to transition only the durable directive.  The
purchased ``shop.personality`` overlay was left in place, so the next Writer
answer kept the paid Core until ``expires_at`` while the panel said
«отменено».  These tests drive the real HTTP route on the real FastAPI app,
the real SQLite control DB, the real directive engine and the real
``PersonalityEffect``/``ChatParamsPersonalityStore`` seam (only the PG pool
boundary is a double), and read the outcome back through the real
``prompt_composer.resolve_core_ref`` used by the Writer.
"""
from __future__ import annotations

import asyncio
import json
import types

import httpx
import pytest
import pytest_asyncio

from handlers import shop as handlers_shop
from services import action_grants as grants
from services import chat_params
from services import managed_directives
from services import prompt_composer
from services.shop_catalog import ProductKey
from services.shop_personality_effect import (
    build_personality_effect,
    set_default_effect,
)
from services.shop_task_effect import TaskEffect
from tests.support.grant_clock import grant_clock
from tests.test_chat_params import _FakeConn, _FakePg
from tests.test_shop_personality_task_effects import CHAT, NOW, Stack
from tests.test_shop_web import (
    ADMIN_ID,
    TEST_TOKEN,
    USER_ID,
    _Cache,
    headers,
)
from web.api import deps as deps_mod
from web.api.shop import _directive_actions
from web.app import create_app

BASE_CORE = "БАЗОВЫЙ CORE: обычная личность бота без покупки"
PERSONA = "Говори как чопорный библиотекарь и спорь о каталогах."
OTHER_PERSONA = "Отвечай как пират и ругай шторм."


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Same pinned grant clock the shared stack helper expects."""
    with grant_clock(NOW):
        yield


class _ChatParamsCache:
    """Minimal chat_params cache: the overlay store's read side, per chat."""

    def __init__(self, root: dict) -> None:
        self.default_root = dict(root)
        self.docs: dict[int, dict] = {}
        self.updated_at = "2026-12-13T00:00:00+00:00"

    def root_for(self, chat_id) -> dict:
        return dict(self.docs.get(int(chat_id), self.default_root))

    async def get_chat_params(self, chat_id):
        return self.root_for(chat_id)

    async def get_chat_params_fresh(self, chat_id):
        return self.root_for(chat_id), self.updated_at, True


class _Pg:
    """The single-writer PG boundary (availability can be forced down)."""

    def __init__(self) -> None:
        self.pool = object()


@pytest.fixture
def overlay(monkeypatch):
    """Real overlay store over the existing chat_params single-writer seam."""
    cache = _ChatParamsCache({"overrides": {
        "character.core": {"enabled": True, "detail_level": "full",
                           "full_text": BASE_CORE, "compact_text": BASE_CORE},
    }})
    previous = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)
    pg = _Pg()

    async def fake_set_chat_params(chat_id, patch, *, changed_by=None,
                                   pg=None, expected_updated_at=None,
                                   **_kwargs):
        root = cache.root_for(chat_id)
        for key, value in (patch or {}).items():
            if key == "overrides" and isinstance(value, dict):
                root["overrides"] = dict(value)
            else:
                root[key] = value
        cache.docs[int(chat_id)] = root
        return {"ok": True}

    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    try:
        yield types.SimpleNamespace(cache=cache, pg=pg, base_core=BASE_CORE)
    finally:
        chat_params.set_chat_params_cache(previous)


@pytest_asyncio.fixture
async def stack(tmp_path):
    instance = await Stack(tmp_path).init()
    try:
        yield instance
    finally:
        await instance.aclose()


@pytest_asyncio.fixture
async def http_client(monkeypatch, stack):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(handlers_shop, "_shop_service", stack.service)
    grants.set_control_db(stack.db)
    app = create_app(_Cache())
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://test") as client:
            yield client
    finally:
        grants.reset_control_db()


def _effect(stack, overlay):
    return build_personality_effect(
        db=stack.db, pg=overlay.pg, now_fn=lambda: NOW,
        order_reader=stack.store.get, order_lookup=stack.store.get)


async def _install_personality(stack, effect, text=PERSONA, chat=CHAT):
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600,
        chat=chat)
    ref = await effect.handler(order, grant_id=grant, job_id="job",
                              action_key="act")
    return order, ref.split(":", 1)[1]


async def _install_task(stack):
    plan = {
        "steps": [{"action": "deliver", "text": "готово"}],
        "trigger": {"kind": "at", "at": int(NOW.timestamp()) + 60},
        "limits": {"max_runs": 1},
        "preview": {"what": "Проверить отмену поручения"},
    }
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "тест", "plan": plan}, duration=0)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)
    ref = await effect.handler(order, grant_id=grant, job_id="job",
                              action_key="act")
    # A deferred task plan returns ``pending:directive:<id>``.
    return order, ref.split("directive:", 1)[-1]


def _cancel_url(directive_id):
    return f"/api/shop/admin/directives/{directive_id}/cancel"


@pytest.mark.asyncio
async def test_admin_cancel_during_personality_apply(
        stack, overlay, http_client, monkeypatch):
    """An acknowledged stop must survive completion of a pending profile write."""
    effect = _effect(stack, overlay)
    apply = effect._overrides.apply
    requests = []
    cancel_entered = asyncio.Event()
    cancel_directive = effect.cancel_directive

    async def observed_cancel(directive_id, **kwargs):
        cancel_entered.set()
        return await cancel_directive(directive_id, **kwargs)

    monkeypatch.setattr(effect, "cancel_directive", observed_cancel)

    async def pending_write(chat_id, document):
        request = asyncio.create_task(http_client.post(
            _cancel_url(document['directive_id']),
            headers=headers(ADMIN_ID, CHAT)))
        requests.append(request)
        # Wait until the HTTP path reaches cancellation before finishing write.
        await cancel_entered.wait()
        # Give an unserialized cancellation time to complete while the profile
        # write is pending. A correct per-order lock keeps it waiting here.
        try:
            await asyncio.wait_for(asyncio.shield(request), timeout=1)
        except asyncio.TimeoutError:
            pass
        return await apply(chat_id, document)

    monkeypatch.setattr(effect._overrides, 'apply', pending_write)
    set_default_effect(effect)
    try:
        _, directive_id = await _install_personality(stack, effect)
        response, = await asyncio.gather(*requests)
        assert response.status_code == 200, response.text
        directive = await managed_directives.get_directive(stack.db, directive_id)
        assert directive.state == managed_directives.STATE_CANCELLED
        assert await effect.current_document(CHAT) is None
        assert (await prompt_composer.resolve_core_ref(CHAT)).text == BASE_CORE
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_admin_cancel_restores_base_core_and_is_truthful(
        stack, overlay, http_client):
    """The admin cancel must clear the paid Core, not only the row."""
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    try:
        order, directive_id = await _install_personality(stack, effect)
        paid = await prompt_composer.resolve_core_ref(CHAT)
        assert paid.source == "temporary"
        assert paid.text == PERSONA
        assert BASE_CORE not in paid.text

        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 200, response.text

        restored = await prompt_composer.resolve_core_ref(CHAT)
        assert restored.source != "temporary"
        assert restored.text == BASE_CORE
        assert PERSONA not in restored.text

        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_CANCELLED
        document = await effect.current_document(CHAT)
        assert document is None or str(document.get("order_id") or "") != \
            str(order.order_id)

        body = response.json()
        assert body["ok"] is True
        assert body["state"] == "cancelled"
        assert body["personality_cleared"] is True
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_admin_action_row_names_the_paid_personality(
        stack, overlay):
    """The row the admin sees says what it cancels: a temporary personality.

    The paid product kind is ``shop_personality``; without its own label the
    row fell back to «Поручение», so the cancel affordance described the wrong
    action (Law 11, human-facing copy).
    """
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    try:
        _order, directive_id = await _install_personality(stack, effect)
        rows, note = await _directive_actions(CHAT, stack.db)
        assert note == ""
        row = next(item for item in rows if item["id"] == directive_id)
        assert row["title"] == "Временная личность"
        assert row["product"] == "shop_personality"
        assert row["cancel_kind"] == "directive"
        assert row["can_cancel"] is True
    finally:
        set_default_effect(None)


SECOND_CHAT = -1005778012843


@pytest.mark.asyncio
async def test_cancel_clears_only_the_directive_chat(
        stack, overlay, http_client):
    """The route cancels the directive's own chat, never another purchase.

    A paid overlay is chat-scoped; a cancel that resolved the wrong chat (or
    cleared all chats) would silently remove someone else's purchased Core.
    """
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    try:
        _order, directive_id = await _install_personality(stack, effect)
        _other, other_id = await _install_personality(
            stack, effect, text=OTHER_PERSONA, chat=SECOND_CHAT)
        assert (await prompt_composer.resolve_core_ref(CHAT)).text == PERSONA
        assert (await prompt_composer.resolve_core_ref(
            SECOND_CHAT)).text == OTHER_PERSONA

        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 200, response.text
        assert (await prompt_composer.resolve_core_ref(CHAT)).text == \
            BASE_CORE
        kept = await prompt_composer.resolve_core_ref(SECOND_CHAT)
        assert kept.source == "temporary"
        assert kept.text == OTHER_PERSONA
        other_row = await managed_directives.get_directive(
            stack.db, other_id)
        assert other_row is not None
        assert other_row.state == managed_directives.STATE_ACTIVE
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_task_directive_cancel_leaves_personality_overlay_live(
        stack, overlay, http_client):
    """Negative control: a generic task cancel never touches the paid Core."""
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    try:
        _order, personality_id = await _install_personality(stack, effect)
        _task_order, task_id = await _install_task(stack)
        assert (await prompt_composer.resolve_core_ref(CHAT)).source == \
            "temporary"

        response = await http_client.post(
            _cancel_url(task_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 200, response.text
        assert response.json()["state"] == "cancelled"

        task_row = await managed_directives.get_directive(stack.db, task_id)
        assert task_row is not None
        assert task_row.state == managed_directives.STATE_CANCELLED
        personality_row = await managed_directives.get_directive(
            stack.db, personality_id)
        assert personality_row is not None
        assert personality_row.state == managed_directives.STATE_ACTIVE
        paid = await prompt_composer.resolve_core_ref(CHAT)
        assert paid.source == "temporary"
        assert paid.text == PERSONA
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_cancel_that_cannot_clear_overlay_reports_no_success(
        stack, overlay, http_client):
    """Negative control: a refused overlay write must not look cancelled."""
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    try:
        _order, directive_id = await _install_personality(stack, effect)

        # The single writer is unavailable: the paid Core cannot be removed.
        overlay.pg.pool = None
        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 409, response.text
        assert "ok" not in response.json() or \
            response.json().get("ok") is not True
        assert "обычную личность" in response.json()["detail"]
        assert "личность продолжает действовать" in response.json()["detail"]
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        still_paid = await prompt_composer.resolve_core_ref(CHAT)
        assert still_paid.source == "temporary"
        assert still_paid.text == PERSONA

        # Once the writer accepts the removal the very same cancel converges.
        overlay.pg.pool = object()
        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 200, response.text
        assert response.json()["personality_cleared"] is True
        restored = await prompt_composer.resolve_core_ref(CHAT)
        assert restored.text == BASE_CORE
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_CANCELLED
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_cancel_whose_transition_fails_after_clear_tells_restored(
        stack, overlay, http_client, monkeypatch):
    """N3: the overlay clear can succeed while the durable transition fails.

    The paid Core is removed FIRST, so after a control-DB write failure the
    base personality is already back.  The 409 must say exactly that instead
    of the «личность продолжает действовать» text, the row must not be
    reported cancelled, and the retry must converge to a terminal row.
    """
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    real_cancel = managed_directives.cancel_directive

    async def failing_transition(*_args, **_kwargs):
        raise RuntimeError("control DB write failed")

    try:
        _order, directive_id = await _install_personality(stack, effect)
        paid = await prompt_composer.resolve_core_ref(CHAT)
        assert paid.source == "temporary"
        assert paid.text == PERSONA

        # Only the durable transition fails; the overlay clear is untouched.
        monkeypatch.setattr(
            managed_directives, "cancel_directive", failing_transition)
        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 409, response.text
        detail = response.json()["detail"]
        assert "Обычная личность восстановлена" in detail
        assert "не удалось подтвердить" in detail
        assert "продолжает действовать" not in detail
        assert response.json().get("ok") is not True

        # The paid persona is really gone for the Writer's real resolver.
        restored = await prompt_composer.resolve_core_ref(CHAT)
        assert restored.source != "temporary"
        assert restored.text == BASE_CORE
        assert PERSONA not in restored.text
        row = await managed_directives.get_directive(stack.db, directive_id)
        assert row is not None
        assert row.state == managed_directives.STATE_ACTIVE

        assert not await effect.session_live(_order)
        overview = await http_client.get(
            "/api/shop/admin/overview", headers=headers(ADMIN_ID, CHAT))
        assert overview.status_code == 200, overview.text
        body = overview.json()
        action = next(a for a in body["actions"] if a["id"] == directive_id)
        assert action["state"] == "inactive" and action["can_cancel"]
        assert "не действует" in action["title"]
        assert body["kpi"]["active_actions"] == 0

        # The fault is transient: the same cancel converges on retry.
        monkeypatch.setattr(
            managed_directives, "cancel_directive", real_cancel)
        retry = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert retry.status_code == 200, retry.text
        assert retry.json()["ok"] is True
        assert retry.json()["personality_cleared"] is True
        row = await managed_directives.get_directive(stack.db, directive_id)
        assert row is not None
        assert row.state == managed_directives.STATE_CANCELLED
        assert (await prompt_composer.resolve_core_ref(CHAT)).text == \
            BASE_CORE
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_unwired_effect_does_not_report_cancelled(
        stack, overlay, http_client):
    """Negative control: without the owning effect the Core cannot be cleared.

    The web process always wires the effect in production; if that seam is
    missing, cancelling only the row would repeat F1, so the route must refuse
    instead of answering «cancelled».
    """
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    try:
        _order, directive_id = await _install_personality(stack, effect)
        set_default_effect(None)
        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 503, response.text
        assert "обычную личность" in response.json()["detail"]
        assert "Повторите отмену позже." in response.json()["detail"]
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert (await prompt_composer.resolve_core_ref(CHAT)).text == PERSONA

        set_default_effect(effect)
        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 200, response.text
        assert (await prompt_composer.resolve_core_ref(CHAT)).text == \
            BASE_CORE
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_unknown_directive_cancel_is_404(stack, overlay, http_client):
    """The read-before-cancel keeps the honest not-found mapping."""
    set_default_effect(_effect(stack, overlay))
    try:
        response = await http_client.post(
            _cancel_url("md1_does_not_exist"), headers=headers(ADMIN_ID, CHAT))
        assert response.status_code == 404, response.text
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
async def test_admin_only(stack, overlay, http_client):
    """Authorization is unchanged: a normal participant cannot cancel."""
    effect = _effect(stack, overlay)
    set_default_effect(effect)
    try:
        _order, directive_id = await _install_personality(stack, effect)
        response = await http_client.post(
            _cancel_url(directive_id), headers=headers(USER_ID, CHAT))
        assert response.status_code == 403
        assert (await prompt_composer.resolve_core_ref(CHAT)).source == \
            "temporary"
    finally:
        set_default_effect(None)


class _ProfileConn(_FakeConn):
    """Inject PG faults while retaining the canonical cache, CAS and writer."""
    fail_reads = False
    fail_after_update = False
    concurrent = None

    async def fetchrow(self, sql, *args):
        if sql == chat_params.SELECT_PROFILE_SQL and self.fail_reads:
            raise OSError("profile offline")
        if sql != chat_params.UPDATE_PARAMS_LOCKED_SQL:
            return await super().fetchrow(sql, *args)
        chat_id, payload, token = args
        row = self.profiles[chat_id]
        if self.concurrent:
            row["chat_params"]["overrides"].update(self.concurrent)
            row["updated_at"] = self._ts()
            self.concurrent = None
        if token.isoformat() != row["updated_at"]:
            return None
        row.update(chat_params=json.loads(payload), updated_at=self._ts())
        self.fail_reads = self.fail_after_update
        return dict(row)


@pytest.fixture
def profile(stack, monkeypatch):
    conn = _ProfileConn()
    conn.add_profile(CHAT, {"overrides": {"other.setting": 17}})
    pg = _FakePg(conn)
    cache = chat_params.ChatParamsCache(pg)
    monkeypatch.setattr(chat_params, "_chat_params_cache", cache)
    effect = build_personality_effect(db=stack.db, pg=pg, now_fn=lambda: NOW)
    set_default_effect(effect)
    try:
        yield conn, effect
    finally:
        set_default_effect(None)


@pytest.mark.asyncio
@pytest.mark.parametrize("after_update", [False, True])
async def test_connected_pool_read_failure_keeps_retryable_directive(
        stack, profile, http_client, after_update):
    conn, effect = profile
    order, did = await _install_personality(stack, effect)
    assert await effect.session_live(order)  # warm TTL cache
    conn.fail_reads = not after_update
    conn.fail_after_update = after_update
    response = await http_client.post(_cancel_url(did), headers=headers(ADMIN_ID, CHAT))
    assert response.status_code == 503 and not response.json().get("ok")
    assert "продолжает действовать" not in response.json()["detail"]
    assert (await managed_directives.get_directive(stack.db, did)).state == "active"
    rows, _ = await _directive_actions(CHAT, stack.db)
    assert next(a for a in rows if a["id"] == did)["state"] == "unknown"
    stored = conn.profiles[CHAT]["chat_params"]["overrides"]
    assert ("shop.personality" in stored) is not after_update
    conn.fail_reads = conn.fail_after_update = False
    assert await effect.cancel(order)
    assert (await managed_directives.get_directive(stack.db, did)).state == "cancelled"
    assert conn.profiles[CHAT]["chat_params"]["overrides"] == {"other.setting": 17}


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", [False, True])
async def test_real_cas_conflict_with_unchanged_sibling(
        stack, profile, http_client, replacement):
    conn, effect = profile
    order, did = await _install_personality(stack, effect)
    expected = {"other.setting": 17, "new.setting": 18}
    if replacement:
        expected["shop.personality"] = dict(
            await effect.current_document(CHAT), order_id="next", directive_id="new",
            core_text=OTHER_PERSONA)
    conn.concurrent = dict(expected)
    result = await http_client.post(_cancel_url(did), headers=headers(ADMIN_ID, CHAT))
    assert result.status_code == 200, result.text
    assert conn.profiles[CHAT]["chat_params"]["overrides"] == expected
    assert not await effect.session_live(order)
    assert (await managed_directives.get_directive(stack.db, did)).state == "cancelled"


@pytest.mark.asyncio
async def test_partial_cancel_retry_preserves_new_purchase(
        stack, profile, http_client, monkeypatch):
    conn, effect = profile
    order, did = await _install_personality(stack, effect)
    replacement = dict(await effect.current_document(CHAT), order_id="new",
                       directive_id="next", core_text=OTHER_PERSONA)

    async def interrupted(*args, **kwargs):
        raise OSError("transition unavailable")

    with monkeypatch.context() as faults:
        faults.setattr(managed_directives, "cancel_directive", interrupted)
        first = await http_client.post(_cancel_url(did), headers=headers(ADMIN_ID, CHAT))
        assert first.status_code == 409
        assert not await effect.session_live(order)
        await chat_params.set_chat_params(
            CHAT, {"overrides": {"other.setting": 17, "shop.personality": replacement}},
            pg=_FakePg(conn))
        again = await http_client.post(_cancel_url(did), headers=headers(ADMIN_ID, CHAT))
        assert again.status_code == 409 and "другая" in again.json()["detail"]
    for _ in range(2):
        retry = await http_client.post(_cancel_url(did), headers=headers(ADMIN_ID, CHAT))
        assert retry.status_code == 200 and retry.json()["state"] == "cancelled"
        assert await effect.current_document(CHAT) == replacement
        assert (await prompt_composer.resolve_core_ref(CHAT)).text == OTHER_PERSONA


@pytest.mark.asyncio
async def test_failed_final_read_never_returns_original_active_snapshot(
        stack, profile, http_client, monkeypatch):
    conn, effect = profile
    _, did = await _install_personality(stack, effect)
    real_read = managed_directives.get_directive

    async def unreadable_terminal(*args, **kwargs):
        row = await real_read(*args, **kwargs)
        if row.state == "cancelled":
            raise OSError("final read failed")
        return row

    with monkeypatch.context() as faults:
        faults.setattr(managed_directives, "get_directive", unreadable_terminal)
        result = await http_client.post(_cancel_url(did), headers=headers(ADMIN_ID, CHAT))
    assert result.status_code == 503
    assert not result.json().get("ok") and "state" not in result.json()
    before = await real_read(stack.db, did)
    assert before.state == "cancelled"
    assert conn.profiles[CHAT]["chat_params"]["overrides"] == {"other.setting": 17}
    retry = await http_client.post(_cancel_url(did), headers=headers(ADMIN_ID, CHAT))
    assert retry.status_code == 200 and retry.json()["state"] == "cancelled"
    assert (await real_read(stack.db, did)).generation == before.generation
