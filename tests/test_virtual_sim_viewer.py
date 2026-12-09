"""Focused tests for the local virtual Telegram simulation viewer.

These tests use only the durable run-log format and stdlib HTTP; they do not
import the bot or any LLM.  A separate ``test_virtual_sim_viewer_real_run.py``
proves the same rendering on a run produced by the real simulator.
"""
from __future__ import annotations

import http.client
import json
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest

from tools.virtual_sim_viewer.announce import (
    INFRA_ORIGIN_MARKER,
    announce_finish,
    announce_start,
    run_url,
)
from tools.virtual_sim_viewer.model import (
    load_view,
    scenario_title,
)
from tools.virtual_sim_viewer.server import build_server, is_loopback

REPO_ROOT = Path(__file__).resolve().parents[1]


# -- fixtures ---------------------------------------------------------------
def _ev(seq: int, kind: str, *, at: int = 1_800_000_000,
        source: str = "virtual_telegram", **data) -> dict:
    return {
        "seq": seq,
        "recorded_at": f"2026-12-09T10:00:{seq:02d}.000+00:00",
        "virtual_time": at,
        "source": source,
        "type": kind,
        "data": data,
    }


def _participants() -> list[dict]:
    return [
        {"user_id": 9001, "role": "owner", "first_name": "Владелец",
         "last_name": "", "username": "owner", "nickname": "",
         "permissions": {}, "until_date": 0, "is_bot": False},
        {"user_id": 5005, "role": "member", "first_name": "Цель",
         "last_name": "", "username": None, "nickname": "",
         "permissions": {}, "until_date": 0, "is_bot": False},
        {"user_id": 30000, "role": "administrator", "first_name": "Админ",
         "last_name": "", "username": "admin", "nickname": "",
         "permissions": {}, "until_date": 0, "is_bot": False},
    ]


def _representative_events(question: str = "Замутить Цель?") -> list[dict]:
    return [
        _ev(1, "poll_created", poll_id="poll-1", message_id=1001,
            chat_id=-100500, question=question, options=["За", "Против"],
            open_period=600, closes_at=1_800_000_600),
        _ev(2, "message_sent", message_id=1002, chat_id=-100500,
            text="Голосование создано", reply_to_message_id=None),
        _ev(3, "ballot", poll_id="poll-1", user_id=9001, options=[0],
            retracted=False),
        _ev(4, "restriction_applied", user_id=5005, status="restricted",
            until_date=1_800_000_900, muted=True, is_member=True,
            permissions={"can_send_messages": False}),
        _ev(5, "message_sent", message_id=1003, chat_id=-100500,
            text="Участник ограничен", reply_to_message_id=1001),
        _ev(6, "check", name="tally_yes", expected=1, actual=1, ok=True),
        _ev(7, "check", name="virtual_target_status", expected="restricted",
            actual="member", ok=False),
        _ev(8, "error", message="Telegram недоступен"),
        _ev(9, "shop_order_created", order_id="ord-1", product="moderation",
            buyer=9001, price=0, status="completed", duration_seconds=600),
        _ev(10, "shop_execution", order_id="ord-1", status="completed",
            ref=""),
        _ev(11, "verdict", verdict="FAIL", checks=2,
            failed_checks=["virtual_target_status"],
            errors=[{"message": "Telegram недоступен"}],
            finished_at="2026-12-09T10:00:11.000+00:00", notes=""),
    ]


def _write_run(root: Path, run_id: str, *, scenario: str,
               events: list[dict], question: str = "Замутить Цель?",
               completed: bool = True) -> Path:
    directory = root / run_id
    directory.mkdir(parents=True, exist_ok=True)
    metadata = {
        "run_id": run_id,
        "scenario": scenario,
        "expected": "approved" if completed else "",
        "seed": 7,
        "config": {"participants": _participants(), "chat_size": 3},
        "version": {"commit": "abc123def456", "dirty": False,
                    "repo": "C:/virtual/repo"},
        "started_at": "2026-12-09T10:00:00.000+00:00",
    }
    (directory / "run.json").write_text(
        json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    with (directory / "events.jsonl").open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    final_state = {
        "chat_id": -100500, "chat_type": "supergroup", "owner_id": 9001,
        "member_count": 3, "virtual_time": 1_800_000_900,
        "users": [
            {"user_id": 5005, "role": "member", "first_name": "Цель",
             "last_name": "", "username": None, "nickname": "",
             "is_bot": False, "status": "restricted",
             "is_member": True, "until_date": 1_800_000_900,
             "permissions": {"can_send_messages": False}},
            {"user_id": 9001, "role": "owner", "first_name": "Владелец",
             "last_name": "", "username": "owner", "nickname": "",
             "is_bot": False, "status": "creator", "is_member": True,
             "until_date": 0, "permissions": {}},
        ],
        "messages": [], "polls": [{
            "poll_id": "poll-1", "chat_id": -100500, "message_id": 1001,
            "question": question, "is_closed": True,
            "closes_at": 1_800_000_600, "closed_at": 1_800_000_600,
            "ballots": {"9001": [0]}, "total_voter_count": 1,
            "deleted": False,
        }],
        "pinned": [], "rich_messages": [], "logs": {},
    }
    (directory / "final_state.json").write_text(
        json.dumps(final_state, ensure_ascii=False), encoding="utf-8")
    if completed:
        summary = {
            "run_id": run_id, "scenario": scenario, "verdict": "FAIL",
            "checks": 2, "failed_checks": ["virtual_target_status"],
            "errors": [{"message": "Telegram недоступен"}],
            "finished_at": "2026-12-09T10:00:09.000+00:00", "notes": "",
        }
        (directory / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    return directory


@contextmanager
def _server(root: Path):
    server = build_server(port=0, root=root)
    thread = threading.Thread(target=server.serve_forever,
                              kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield server, server.viewer_base
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _get(base: str, path: str) -> tuple[int, str]:
    connection = http.client.HTTPConnection(
        base.split("//", 1)[1], timeout=10)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8")
    finally:
        connection.close()


def _request(base: str, method: str, path: str) -> int:
    connection = http.client.HTTPConnection(
        base.split("//", 1)[1], timeout=10)
    try:
        connection.request(method, path, body=b"" if method == "POST" else None)
        response = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


# -- tests ------------------------------------------------------------------
def test_index_lists_runs_with_verdict(tmp_path):
    _write_run(tmp_path, "vtsim-1", scenario="virtual-state-members",
               events=_representative_events())
    with _server(tmp_path) as (_server_obj, base):
        status, body = _get(base, "/")
    assert status == 200
    assert "/runs/vtsim-1/" in body
    assert "Ограничения и состояние участников" in body
    assert "Не пройдено" in body


def test_open_specific_run_renders_real_fields(tmp_path):
    _write_run(tmp_path, "vtsim-abc", scenario="virtual-state-members",
               events=_representative_events("Замутить Цель на 10 мин?"))
    with _server(tmp_path) as (_server_obj, base):
        status, body = _get(base, "/runs/vtsim-abc/")
    assert status == 200
    # simulation vs real Telegram is explicit
    assert "СИМУЛЯЦИЯ" in body and "не реальный Telegram" in body
    # participants and roles
    assert "Владелец" in body and "Администратор" in body
    # poll question, ballot and result
    assert "Замутить Цель на 10 мин?" in body
    assert "Голос: Владелец" in body
    # bot reply to the poll message
    assert "ответ на сообщение #1001" in body
    # applied restriction with expiry
    assert "Ограничение: Цель" in body and "мут" in body
    # shop actions
    assert "Магазин: Модерация" in body and "бесплатно" in body
    assert "Заказ исполнен" in body
    # expected-vs-actual checks and verdict
    assert "Ожидалось" in body and "Получено" in body
    assert "Не пройдено" in body
    assert "Ошибка: Telegram недоступен" in body
    # virtual and real clock are distinct
    assert "виртуальное" in body and "реальное" in body


def test_opening_old_run_does_not_show_newer_run(tmp_path):
    _write_run(tmp_path, "vtsim-old", scenario="virtual-state-members",
               events=_representative_events("Старый вопрос"))
    _write_run(tmp_path, "vtsim-new", scenario="virtual-state-members",
               events=_representative_events("Новый вопрос"))
    with _server(tmp_path) as (_server_obj, base):
        status, old_body = _get(base, "/runs/vtsim-old/")
        _status, new_body = _get(base, "/runs/vtsim-new/")
    assert status == 200
    assert "Старый вопрос" in old_body
    assert "Новый вопрос" not in old_body
    assert "Новый вопрос" in new_body
    assert "Старый вопрос" not in new_body


def test_live_events_endpoint_tails_new_events(tmp_path):
    directory = _write_run(
        tmp_path, "vtsim-live", scenario="live-run",
        events=[_ev(1, "poll_created", poll_id="poll-1", message_id=1001,
                    question="Вопрос?", options=["За", "Против"],
                    closes_at=1_800_000_600)],
        completed=False)
    with _server(tmp_path) as (_server_obj, base):
        status, first = _get(
            base, "/runs/vtsim-live/events.json?after=0")
        assert status == 200
        payload = json.loads(first)
        assert payload["running"] is True
        assert [item["seq"] for item in payload["items"]] == [1]
        assert payload["last_seq"] == 1

        # The simulator appends while the viewer is running.
        with (directory / "events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(
                _ev(2, "message_sent", message_id=1002, text="ответ",
                    reply_to_message_id=1001), ensure_ascii=False) + "\n")
            handle.write(json.dumps(
                _ev(3, "check", name="tally_yes", expected=1, actual=1,
                    ok=True), ensure_ascii=False) + "\n")
            handle.write(json.dumps(
                _ev(4, "verdict", verdict="PASS", checks=1,
                    failed_checks=[], errors=[], notes=""),
                ensure_ascii=False) + "\n")
        (directory / "summary.json").write_text(json.dumps({
            "run_id": "vtsim-live", "scenario": "live-run", "verdict": "PASS",
            "checks": 1, "failed_checks": [], "errors": [],
            "finished_at": "2026-12-09T10:00:09.000+00:00", "notes": "",
        }), encoding="utf-8")

        _status, second = _get(
            base, "/runs/vtsim-live/events.json?after=1")
        payload = json.loads(second)
        assert payload["running"] is False
        assert payload["verdict_key"] == "pass"
        assert [item["seq"] for item in payload["items"]] == [2, 3, 4]
        # The check is rendered for the sidebar, the message for the transcript.
        by_seq = {item["seq"]: item for item in payload["items"]}
        assert "check" in by_seq[3]["html"]
        assert "ответ" in by_seq[2]["html"]
        # Asking again with the latest seq returns nothing new.
        _status, tail = _get(
            base, "/runs/vtsim-live/events.json?after=4")
        assert json.loads(tail)["items"] == []


def test_history_survives_viewer_restart_and_new_run(tmp_path):
    _write_run(tmp_path, "vtsim-first", scenario="virtual-state-members",
               events=_representative_events("Первый вопрос"))
    with _server(tmp_path) as (_server_obj, base):
        status, first_body = _get(base, "/runs/vtsim-first/")
    assert status == 200 and "Первый вопрос" in first_body

    # A new run appears after the viewer was closed; history is on disk.
    _write_run(tmp_path, "vtsim-second", scenario="virtual-state-members",
               events=_representative_events("Второй вопрос"))
    with _server(tmp_path) as (_server_obj, base):
        status_first, first_again = _get(base, "/runs/vtsim-first/")
        status_second, second_body = _get(base, "/runs/vtsim-second/")
        status_index, index_body = _get(base, "/")
    assert status_first == 200 and "Первый вопрос" in first_again
    assert status_second == 200 and "Второй вопрос" in second_body
    assert "vtsim-first" in index_body and "vtsim-second" in index_body
    assert "Первый вопрос" in first_again


def test_partial_trailing_line_does_not_break_live_view(tmp_path):
    directory = _write_run(
        tmp_path, "vtsim-partial", scenario="partial",
        events=[_ev(1, "poll_created", poll_id="poll-1", message_id=1001,
                    question="Вопрос?", options=["За", "Против"],
                    closes_at=1_800_000_600)],
        completed=False)
    with (directory / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"seq": 2, "type": "message_sent", "data": ')  # truncated
    model = load_view("vtsim-partial", root=tmp_path)
    assert model["running"] is True
    assert [item["seq"] for item in model["items"]] == [1]


def test_view_is_read_only_and_rejects_writes(tmp_path):
    directory = _write_run(tmp_path, "vtsim-ro", scenario="virtual-state-members",
                           events=_representative_events())
    before = {path.name: path.read_bytes() for path in directory.iterdir()}
    with _server(tmp_path) as (_server_obj, base):
        status_get, _ = _get(base, "/runs/vtsim-ro/")
        status_post = _request(base, "POST", "/runs/vtsim-ro/")
    after = {path.name: path.read_bytes() for path in directory.iterdir()}
    assert status_get == 200
    assert status_post == 405
    assert before == after


def test_unknown_and_traversal_paths_are_rejected(tmp_path):
    _write_run(tmp_path, "vtsim-ok", scenario="virtual-state-members",
               events=_representative_events())
    with _server(tmp_path) as (_server_obj, base):
        status_missing, _ = _get(base, "/runs/does-not-exist/")
        status_traversal, _ = _get(base, "/runs/..%2fsecret/")
        status_root, _ = _get(base, "/")
    assert status_missing == 404
    assert status_traversal == 404
    assert status_root == 200


def test_non_loopback_host_is_refused():
    assert is_loopback("127.0.0.1") and is_loopback("localhost")
    assert not is_loopback("0.0.0.0")
    with pytest.raises(ValueError):
        build_server(host="0.0.0.0", port=0, root=Path("."))


def test_history_path_does_not_import_bot_or_llm():
    code = (
        "import sys\n"
        "import tools.virtual_sim_viewer.model as m\n"
        "import tools.virtual_sim_viewer.render as r\n"
        "from tests.support.virtual_telegram_log import load_run\n"
        "banned = {'aiogram', 'openai', 'anthropic', 'services', "
        "'handlers', 'tests.support.vote_simulation'}\n"
        "loaded = banned & set(sys.modules)\n"
        "assert not loaded, loaded\n"
        "print('NO_BOT_IMPORTS')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code], cwd=str(REPO_ROOT),
        capture_output=True, text=True, timeout=60)
    assert completed.returncode == 0, completed.stderr
    assert "NO_BOT_IMPORTS" in completed.stdout

    # And the source itself carries no runtime import of the bot or an LLM.
    for name in ("model.py", "render.py", "server.py"):
        source = (REPO_ROOT / "tools" / "virtual_sim_viewer" / name).read_text(
            encoding="utf-8")
        for banned in ("import aiogram", "from aiogram", "import openai",
                       "from services", "import services"):
            assert banned not in source, f"{name}: {banned}"


def test_scenario_titles_are_human_readable():
    assert scenario_title(
        "single-rule-size-4-1for-0against") == (
        "Правило одного голоса · 4 участников · «За» 1 / «Против» 0")
    assert scenario_title("restart-mid-vote") == (
        "Перезапуск посреди голосования")
    assert scenario_title("virtual-state-members") == (
        "Ограничения и состояние участников")


def test_elapsed_time_uses_russian_plurals():
    from tools.virtual_sim_viewer.model import _elapsed_label

    assert _elapsed_label(1) == "1 секунда"
    assert _elapsed_label(2) == "2 секунды"
    assert _elapsed_label(5) == "5 секунд"
    assert _elapsed_label(60) == "1 минута"
    assert _elapsed_label(120) == "2 минуты"
    assert _elapsed_label(300) == "5 минут"


# -- announcement hook ------------------------------------------------------
class _FakeCompleted:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_announce_returns_embedded_url_without_gateway(tmp_path):
    result = announce_start(
        "http://127.0.0.1:8760", "vtsim-x", title="Проверка",
        root=tmp_path)
    assert result["url"] == "http://127.0.0.1:8760/runs/vtsim-x/"
    assert result["embedded_browser"] == {
        "action": "browser.tabs.open",
        "url": "http://127.0.0.1:8760/runs/vtsim-x/"}
    assert result["gateway"] is False
    assert result["delivered"] is False
    assert "gateway" in result["note"].lower() or "url" in result["note"]


def test_announce_uses_gateway_and_parses_message_id(tmp_path):
    gateway = tmp_path / "tools" / "telegram_e2e"
    gateway.mkdir(parents=True)
    (gateway / "gateway_cli.py").write_text("# fake gateway\n", encoding="utf-8")
    captured = {}

    def fake_runner(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return _FakeCompleted(0, stdout='{"ok": true, "message_id": 42}\n')

    result = announce_start(
        "http://127.0.0.1:8760", "vtsim-y", title="Проверка",
        version="abc123", participants=5, mode="семантический",
        root=tmp_path, runner=fake_runner)
    assert result["gateway"] is True
    assert result["delivered"] is True
    assert result["message_id"] == 42
    command = captured["command"]
    assert "tools.telegram_e2e.gateway_cli" in command
    assert "send" in command
    text = command[command.index("--text") + 1]
    assert "http://127.0.0.1:8760/runs/vtsim-y/" in text
    assert INFRA_ORIGIN_MARKER in text
    assert "Симуляция чата: Проверка" in text
    # No virtual content is forwarded to the real chat.
    assert "ballot" not in text.lower() and "голос:" not in text.lower()


def test_announce_finish_keeps_link_and_falls_back_to_followup(tmp_path):
    gateway = tmp_path / "tools" / "telegram_e2e"
    gateway.mkdir(parents=True)
    (gateway / "gateway_cli.py").write_text("# fake\n", encoding="utf-8")
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        if "edit" in command:
            return _FakeCompleted(2, stderr="unknown command: edit")
        return _FakeCompleted(0, stdout='{"message_id": 77}\n')

    result = announce_finish(
        "http://127.0.0.1:8760", "vtsim-z", title="Проверка",
        verdict="Пройдено", checks="5/5", start_message_id=42,
        prefer_edit=True, root=tmp_path, runner=fake_runner)
    assert result["delivered"] is True
    assert result["edited"] is False
    assert result["message_id"] == 77
    assert any("edit" in call for call in calls)
    follow_up = [call for call in calls if "send" in call][-1]
    text = follow_up[follow_up.index("--text") + 1]
    assert "http://127.0.0.1:8760/runs/vtsim-z/" in text
    assert "Итог: Пройдено" in text


def test_run_url_handles_trailing_slash():
    assert run_url("http://127.0.0.1:8760/", "abc") == (
        "http://127.0.0.1:8760/runs/abc/")
