"""Render a run produced by the real simulator through the viewer.

The viewer must be able to show a genuine run-log (real ``aiogram.Bot`` against
the virtual Telegram session) and must render its history in a fresh process
without importing the bot or an LLM.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from aiogram import Bot
from aiogram.types import ChatPermissions

from tests.support.virtual_telegram_log import load_run, start_run
from tests.support.virtual_telegram_sim import (
    BOT_TOKEN,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    FakeTelegramSession,
    VirtualParticipant,
)
from tools.virtual_sim_viewer.model import load_view
from tools.virtual_sim_viewer.render import render_run

REPO_ROOT = Path(__file__).resolve().parents[1]
NOW = 1_800_000_000


def _participants() -> list[VirtualParticipant]:
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(11, "member", first_name="Цель", username="target"),
        VirtualParticipant(12, "member", first_name="Второй",
                           username="second"),
        VirtualParticipant(30000, "administrator", first_name="Админ",
                           username="admin"),
    ]


def _status(member) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "")


@pytest.mark.asyncio
async def test_viewer_renders_a_real_sim_run(tmp_path):
    root = tmp_path / "evidence"
    run = start_run(
        scenario="virtual-state-members", seed=3,
        config={"now": NOW,
                "participants": [p.__dict__ for p in _participants()]},
        expected="real run is visible in the viewer", root=root)
    session = FakeTelegramSession(
        chat_id=DEFAULT_CHAT, owner_id=DEFAULT_OWNER, member_count=5,
        members={11: "member", 12: "member"},
        participants=_participants(), clock={"now": NOW}, strict=True)
    bot = Bot(BOT_TOKEN, session=session)
    run.attach_session(session)
    try:
        poll = await bot.send_poll(
            chat_id=DEFAULT_CHAT, question="Замутить участника 11?",
            options=["За", "Против"], is_anonymous=False, type="regular",
            allows_multiple_answers=False, open_period=600)
        poll_id = session.poll_by_message[poll.message_id]
        session.apply_answer(poll_id, DEFAULT_OWNER, (0,))
        session.apply_answer(poll_id, 12, (1,))
        session.advance_to(NOW + 600)  # closes the poll by timer
        await bot.send_message(chat_id=DEFAULT_CHAT,
                               text="Голосование закрыто",
                               reply_to_message_id=poll.message_id)
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=NOW + 1200, use_independent_chat_permissions=True)
        await bot.ban_chat_member(chat_id=DEFAULT_CHAT, user_id=12)
        run.check("restricted_status", expected="restricted",
                  actual=_status(await bot.get_chat_member(
                      chat_id=DEFAULT_CHAT, user_id=11)))
        run.finish("PASS", virtual_state=session.export_state())
    finally:
        await bot.session.close()

    loaded = load_run(run.run_id, root=root)
    types = {event["type"] for event in loaded.replay()}
    assert {"poll_created", "ballot", "message_sent", "restriction_applied",
            "ban_applied"} <= types

    model = load_view(run.run_id, root=root)
    assert model["completed"] is True and model["verdict_key"] == "pass"
    page = render_run(model, "http://127.0.0.1:8760")
    assert "СИМУЛЯЦИЯ" in page
    assert "Замутить участника 11?" in page
    assert "Голос: Владелец" in page
    assert "Ограничение: Цель" in page
    assert "Заблокирован: Второй" in page
    assert "Голосование закрыто по таймеру" in page
    assert "Пройдено" in page

    # Rendering the recorded history in a fresh process must not import the bot.
    code = (
        "import sys\n"
        "from tools.virtual_sim_viewer.model import load_view\n"
        "from tools.virtual_sim_viewer.render import render_run\n"
        "model = load_view(sys.argv[1])\n"
        "page = render_run(model, 'http://127.0.0.1:8760')\n"
        "assert 'СИМУЛЯЦИЯ' in page and 'Голосование' in page\n"
        "assert 'aiogram' not in sys.modules\n"
        "assert 'services' not in sys.modules\n"
        "print('REAL_RUN_NO_BOT_IMPORTS')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code, str(run.directory)],
        cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=60)
    assert completed.returncode == 0, completed.stderr
    assert "REAL_RUN_NO_BOT_IMPORTS" in completed.stdout
