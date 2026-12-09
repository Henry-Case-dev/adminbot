"""Focused tests for the local virtual Telegram simulation viewer.

These tests use only the durable run-log format and stdlib HTTP; they do not
import the bot or any LLM.  A separate ``test_virtual_sim_viewer_real_run.py``
proves the same rendering on a run produced by the real simulator.
"""
from __future__ import annotations

import http.client
import json
import re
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
    build_model,
    load_view,
    scenario_title,
)
from tools.virtual_sim_viewer.render import render_item, render_run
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
               completed: bool = True, mode: str | None = None,
               telemetry: list | None = None,
               participants: list | None = None) -> Path:
    directory = root / run_id
    directory.mkdir(parents=True, exist_ok=True)
    metadata = {
        "run_id": run_id,
        "scenario": scenario,
        "expected": "approved" if completed else "",
        "seed": 7,
        "config": {"participants": participants or _participants(),
                   "chat_size": 3},
        "version": {"commit": "abc123def456", "dirty": False,
                    "repo": "C:/virtual/repo"},
        "started_at": "2026-12-09T10:00:00.000+00:00",
    }
    if mode is not None:
        metadata["mode"] = mode
    if telemetry is not None:
        metadata["telemetry"] = telemetry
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


def _element_text(body: str, element_id: str) -> str:
    """Visible text of one element (the embedded JS is not page content)."""
    match = re.search(
        r'<[^>]*\bid="' + re.escape(element_id) + r'"[^>]*>(.*?)</',
        body, re.S)
    return match.group(1).strip() if match else ""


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
    assert "режим:" in body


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
    # bot reply to the poll message (no raw message id in the main feed)
    assert "ответ на сообщение" in body
    assert "ответ на сообщение #1001" not in body
    # applied restriction with expiry
    assert "Ограничение: Цель" in body and "мут" in body
    # shop actions: execution step is not confused with order status
    assert "Магазин: Модерация" in body and "бесплатно" in body
    assert "шаг исполнения заказа" in body
    assert "Заказ исполнен" not in body
    # checks use human labels; raw ids stay out of the main panel
    assert "Голосов «За»" in body
    assert "Состояние участника в чате" in body
    assert "tally_yes" not in body
    assert "virtual_target_status" not in body
    # expected-vs-actual checks and verdict
    assert "Ожидалось" in body and "Получено" in body
    assert "Не пройдено" in body
    assert "Ошибка: Telegram недоступен" in body
    # virtual and real clock are distinct
    assert "виртуальное" in body and "реальное" in body
    # deterministic mode is stated prominently
    assert "Режим прогона" in body
    assert "Детерминированный (без вызовов моделей)" in body
    # incoming participant messages are not fabricated; the section says so
    assert "Входящие сообщения участников" in _element_text(body, "chat-note")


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
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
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


# -- review fixes -----------------------------------------------------------
def test_real_check_vocabulary_uses_human_labels(tmp_path):
    checks = [
        ("applied_status", "restricted", "restricted"),
        ("vote_executed", "executed", "executed"),
        ("closed_source", "self_closed", "self_closed"),
        ("username_change_visible", "changed_name", "changed_name"),
        ("ban_status", "kicked", "kicked"),
        ("unmute_restored", "member", "member"),
        ("mystery_check", "x", "y"),
    ]
    events = []
    seq = 1
    for name, expected, actual in checks:
        events.append(_ev(seq, "check", name=name, expected=expected,
                          actual=actual, ok=(expected == actual)))
        seq += 1
    events.append(_ev(seq, "verdict", verdict="PASS", checks=len(checks),
                      failed_checks=[], errors=[], notes=""))
    _write_run(tmp_path, "vtsim-checks", scenario="virtual-state-members",
               events=events)
    with _server(tmp_path) as (_server_obj, base):
        status, body = _get(base, "/runs/vtsim-checks/")
    assert status == 200
    for label in ("Применённый статус", "Голосование исполнено",
                  "Источник закрытия голосования", "Смена username видна",
                  "Статус бана", "Мут снят"):
        assert label in body, label
    for value in ("ограничен", "закрыто автоматически", "имя изменено",
                  "заблокирован", "в чате"):
        assert value in body, value
    for raw in ("applied_status", "vote_executed", "closed_source",
                "username_change_visible", "ban_status", "unmute_restored"):
        assert raw not in body, raw
    # Unknown checks get a neutral label and only a collapsible raw detail.
    assert "Проверка сценария" in body
    assert "mystery_check" in body
    assert "check-tech" in body


def test_step_state_does_not_leak_future_restriction(tmp_path):
    events = [
        _ev(1, "message_sent", message_id=1001, text="привет"),
        _ev(2, "check", name="target_untouched", expected="member",
            actual="member", ok=True),
        _ev(3, "restriction_applied", user_id=5005, status="restricted",
            until_date=1_800_000_900, muted=True, is_member=True),
        _ev(4, "verdict", verdict="PASS", checks=1, failed_checks=[],
            errors=[], notes=""),
    ]
    _write_run(tmp_path, "vtsim-step", scenario="virtual-state-members",
               events=events)
    model = load_view("vtsim-step", root=tmp_path)
    base = {person["user_id"]: person for person in model["base_participants"]}
    assert base[5005]["status"] == "member"
    stage1 = next(stage for stage in model["stages"] if stage["seq"] == 1)
    stage3 = next(stage for stage in model["stages"] if stage["seq"] == 3)
    assert not any(person["user_id"] == 5005
                   for person in stage1["participants_changed"])
    assert any(person["user_id"] == 5005 and person["status"] == "restricted"
               for person in stage3["participants_changed"])


def test_message_deletion_is_revealed_at_its_step(tmp_path):
    events = [
        _ev(1, "message_sent", message_id=1001, text="удалить меня"),
        _ev(2, "message_deleted", chat_id=-100500, message_id=1001),
        _ev(3, "check", name="message_deleted_from_state", expected=False,
            actual=False, ok=True),
        _ev(4, "verdict", verdict="PASS", checks=1, failed_checks=[],
            errors=[], notes=""),
    ]
    _write_run(tmp_path, "vtsim-del", scenario="virtual-state-members",
               events=events)
    model = load_view("vtsim-del", root=tmp_path)
    message = next(item for item in model["items"]
                   if item["type"] == "message_sent")
    assert message["deleted"] is True
    assert message["deleted_seq"] == 2
    page = render_run(model, "http://127.0.0.1:8760")
    assert 'data-deleted-seq="2"' in page
    assert 'class="check ok" data-seq="3"' in page


def test_completed_run_without_messages_is_not_waiting(tmp_path):
    events = [
        _ev(1, "check", name="tally_yes", expected=1, actual=1, ok=True),
        _ev(2, "verdict", verdict="PASS", checks=1, failed_checks=[],
            errors=[], notes=""),
    ]
    _write_run(tmp_path, "vtsim-empty", scenario="virtual-state-members",
               events=events)
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-empty/")
    transcript_note = _element_text(body, "transcript-placeholder")
    assert "В этом прогоне нет сообщений" in transcript_note
    assert "События ещё не поступили" not in transcript_note


def test_shop_order_has_no_ids_or_false_awaiting_payment():
    metadata = {
        "run_id": "vtsim-shop", "scenario": "virtual-state-members",
        "config": {"participants": _participants()},
        "version": {}, "started_at": "2026-12-09T10:00:00.000+00:00",
    }
    events = [
        _ev(1, "shop_order_created", order_id="fab8a4295f9e4d1c8a0b",
            product="moderation", buyer=7001, price=0,
            status="authorized_unpaid", duration_seconds=600),
        _ev(2, "shop_execution", order_id="fab8a4295f9e4d1c8a0b",
            status="completed", ref=""),
        _ev(3, "order_state", order_id="fab8a4295f9e4d1c8a0b",
            status="authorized_unpaid"),
    ]
    summary = {"verdict": "PASS", "checks": 0, "failed_checks": [],
               "errors": [], "finished_at": "", "notes": ""}
    model = build_model(metadata, events, {}, summary, True)
    order = next(item for item in model["items"]
                 if item["type"] == "shop_order_created")
    html = render_item(order, {})
    assert "fab8a4295f9e4d1c8a0b" not in html
    assert "7001" not in html
    assert "покупатель" in html
    assert "Ожидает оплату" not in html
    assert "бесплатно" in html and "создан" in html
    # A paid order genuinely awaiting payment keeps that state.
    paid = dict(order)
    paid["price"] = 100
    paid_html = render_item(paid, {})
    assert "Ожидает оплату" in paid_html
    execution = next(item for item in model["items"]
                     if item["type"] == "shop_execution")
    execution_html = render_item(execution, {})
    assert "Заказ исполнен" not in execution_html
    assert "fab8a4295f9e4d1c8a0b" not in execution_html
    assert "шаг исполнения заказа" in execution_html
    # A later intermediate order state for the same free order is not shown
    # as awaiting payment either.
    state = next(item for item in model["items"]
                 if item["type"] == "order_state")
    state_html = render_item(state, {})
    assert "Ожидает оплату" not in state_html
    assert "создан" in state_html


def test_stage_snapshots_are_thin_for_a_large_room():
    participants = [{
        "user_id": 1000 + index, "role": "member",
        "first_name": f"Участник{index}", "last_name": "",
        "username": f"user{index}", "nickname": "", "permissions": {},
        "until_date": 0, "is_bot": False,
    } for index in range(100)]
    metadata = {
        "run_id": "vtsim-big", "scenario": "virtual-state-participants",
        "config": {"participants": participants}, "version": {},
        "started_at": "2026-12-09T10:00:00.000+00:00",
    }
    events = [_ev(1, "poll_created", poll_id="poll-1", message_id=1001,
                  question="Вопрос?", options=["За", "Против"],
                  closes_at=1_800_000_600)]
    for offset in range(20):
        events.append(_ev(2 + offset, "ballot", poll_id="poll-1",
                          user_id=1000 + offset, options=[0],
                          retracted=False))
    events.append(_ev(22, "check", name="tally_yes", expected=20,
                      actual=20, ok=True))
    events.append(_ev(23, "verdict", verdict="PASS", checks=1,
                      failed_checks=[], errors=[], notes=""))
    summary = {"verdict": "PASS", "checks": 1, "failed_checks": [],
               "errors": [], "finished_at": "", "notes": ""}
    model = build_model(metadata, events, {"users": participants},
                        summary, True)
    assert len(model["base_participants"]) == 100
    assert all(len(stage.get("participants_changed") or []) <= 1
               for stage in model["stages"])
    page = render_run(model, "http://127.0.0.1:8760")
    assert len(page) < 160_000, len(page)


def test_semantic_mode_shows_actual_telemetry_and_hides_secrets(tmp_path):
    telemetry = [
        {"stage": "l1", "model": "openai/gpt-test",
         "summary": "план: ограничить Цель", "status": "ok",
         "api_key": "sk-secret-value", "prompt": "private prompt"},
        {"stage": "writer", "model": "openai/gpt-test",
         "summary": "Готово: Цель ограничена", "status": "ok"},
        {"stage": "tool", "tool": "restrict_chat_member", "status": "ok",
         "summary": "применено"},
    ]
    _write_run(tmp_path, "vtsim-sem", scenario="virtual-state-members",
               events=_representative_events(), mode="semantic",
               telemetry=telemetry)
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-sem/")
    assert "Семантический (реальные модели)" in body
    assert "Реальные модельные вызовы · 3" in body
    assert "Планировщик L1" in body
    assert "Писатель (Writer)" in body
    assert "Инструмент restrict_chat_member" in body
    assert "Готово: Цель ограничена" in body
    assert "sk-secret-value" not in body
    assert "private prompt" not in body


def test_semantic_mode_without_telemetry_is_honest(tmp_path):
    _write_run(tmp_path, "vtsim-sem-empty", scenario="virtual-state-members",
               events=_representative_events(), mode="semantic",
               telemetry=[])
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-sem-empty/")
    assert "Семантический (реальные модели)" in body
    assert "Телеметрия модельных вызовов в журнале отсутствует" in body
    assert "gpt-test" not in body


def test_telemetry_without_mode_is_not_claimed_deterministic(tmp_path):
    _write_run(tmp_path, "vtsim-sem-nomode",
               scenario="virtual-state-members",
               events=_representative_events(),
               telemetry=[{"stage": "writer", "model": "some-model",
                           "summary": "ответ", "status": "ok"}])
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-sem-nomode/")
    assert "Режим не указан однозначно" in body
    assert "без вызовов моделей" not in body
    assert "Реальные модельные вызовы" in body


def test_deterministic_mode_does_not_claim_semantic(tmp_path):
    _write_run(tmp_path, "vtsim-det", scenario="virtual-state-members",
               events=_representative_events(), mode="deterministic")
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-det/")
    assert "Детерминированный (без вызовов моделей)" in body
    assert "Семантический (реальные модели)" not in body
    assert "Реальные модельные вызовы" not in body


def test_favicon_is_204_and_linked(tmp_path):
    _write_run(tmp_path, "vtsim-icon", scenario="virtual-state-members",
               events=_representative_events())
    with _server(tmp_path) as (_server_obj, base):
        status = _request(base, "GET", "/favicon.ico")
        _page_status, body = _get(base, "/runs/vtsim-icon/")
    assert status == 204
    assert 'rel="icon"' in body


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


# -- rev19 re-review fixes --------------------------------------------------
# A realistic credential-shaped value and a plain secret-named token placed in
# every telemetry field the viewer might echo.  Neither may reach the page.
_LEAK = "sk-live-4f9a2b7c8d9e0SECRET"
_PLAIN_LEAK = "MY_SECRET_TOKEN"


def test_telemetry_secrets_in_every_field_never_render(tmp_path):
    telemetry = [
        {"stage": "l1", "model": _LEAK, "tool": _LEAK, "summary": _LEAK,
         "usage": _LEAK, "status": _LEAK, "text": _LEAK, "result": _LEAK,
         "note": _LEAK},
        {"stage": "tool", "model": _PLAIN_LEAK, "tool": _PLAIN_LEAK,
         "summary": _PLAIN_LEAK, "text": _PLAIN_LEAK, "result": _PLAIN_LEAK,
         "note": _PLAIN_LEAK},
        {"stage": "writer", "model": "deepseek/deepseek-v4.1-flash",
         "summary": "Готово: Цель ограничена", "status": "ok"},
    ]
    _write_run(tmp_path, "vtsim-leak", scenario="semantic-control-moderation",
               events=_representative_events(), mode="semantic",
               telemetry=telemetry)
    with _server(tmp_path) as (_server_obj, base):
        status, body = _get(base, "/runs/vtsim-leak/")
    assert status == 200
    # The secrets appear nowhere, whichever field carried them.
    assert _LEAK not in body
    assert "4f9a2b7c8d9e0SECRET" not in body
    assert _PLAIN_LEAK not in body
    # A genuine model name still renders (sanitising is not a blanket hide).
    assert "deepseek/deepseek-v4.1-flash" in body
    assert "Готово: Цель ограничена" in body
    # Sensitive detail is collapsed by default so nothing is visible at rest.
    assert 'class="telemetry-details" open' not in body


def test_real_user_message_event_is_rendered(tmp_path):
    events = [
        _ev(1, "user_message", source="virtual_participant",
            name="Покупатель", user_id=7001,
            text="Бот, замуть Лёху на час, задолбал уже"),
        _ev(2, "message_sent", message_id=1002, text="Принято",
            reply_to_message_id=1001),
        _ev(3, "check", name="message_created", expected=True, actual=True,
            ok=True),
        _ev(4, "verdict", verdict="PASS", checks=1, failed_checks=[],
            errors=[], notes=""),
    ]
    _write_run(tmp_path, "vtsim-incoming", scenario="semantic-control-moderation",
               events=events, mode="semantic")
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-incoming/")
    assert 'class="item msg incoming"' in body
    assert "👤 Покупатель" in body
    assert "Бот, замуть Лёху на час" in body
    # With real ingress logged, the "not recorded" disclaimer is gone.
    note = _element_text(body, "chat-note")
    assert "Ответы бота и сообщения участников." in note
    assert "пока не записываются в журнал" not in note


def test_no_incoming_keeps_honest_note(tmp_path):
    _write_run(tmp_path, "vtsim-no-in", scenario="virtual-state-members",
               events=_representative_events())
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-no-in/")
    note = _element_text(body, "chat-note")
    assert "пока не записываются в журнал" in note
    assert "Ответы бота и сообщения участников." not in note


def test_semantic_scenario_has_russian_title(tmp_path):
    assert scenario_title("semantic-control-moderation") == (
        "Семантический прогон: модерация")
    _write_run(tmp_path, "vtsim-title",
               scenario="semantic-control-moderation",
               events=_representative_events(), mode="semantic")
    with _server(tmp_path) as (_server_obj, base):
        _status, index_body = _get(base, "/")
        _status2, body = _get(base, "/runs/vtsim-title/")
    assert "Семантический прогон: модерация" in index_body
    assert "Семантический прогон: модерация" in body
    # The raw id is a technical detail, not the heading.
    assert "<h1>semantic-control-moderation</h1>" not in body
    assert "semantic-control-moderation" in body  # still in technical details


def test_completed_run_without_checks_says_none(tmp_path):
    events = [
        _ev(1, "message_sent", message_id=1001, text="ответ"),
        _ev(2, "verdict", verdict="FAIL", checks=0, failed_checks=[],
            errors=[{"message": "нет кнопки подтверждения"}], notes=""),
    ]
    _write_run(tmp_path, "vtsim-nocheck", scenario="semantic-control-moderation",
               events=events, mode="semantic")
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-nocheck/")
    placeholder = _element_text(body, "checks-placeholder")
    assert "Проверок нет" in placeholder
    assert "Проверки появятся по ходу прогона" not in placeholder


def test_running_run_without_checks_shows_pending_text(tmp_path):
    events = [_ev(1, "message_sent", message_id=1001, text="ответ")]
    _write_run(tmp_path, "vtsim-running-nocheck",
               scenario="semantic-control-moderation", events=events,
               completed=False, mode="semantic")
    with _server(tmp_path) as (_server_obj, base):
        _status, body = _get(base, "/runs/vtsim-running-nocheck/")
    placeholder = _element_text(body, "checks-placeholder")
    assert "Проверки появятся по ходу прогона" in placeholder
    assert "Проверок нет" not in placeholder


def test_bot_text_user_ids_are_redacted_from_main_feed():
    metadata = {
        "run_id": "vtsim-ids", "scenario": "single-rule-size-3-1for-0against",
        "config": {"participants": [
            {"user_id": 7001, "role": "member", "first_name": "Покупатель",
             "last_name": "", "username": "buyer", "nickname": "",
             "permissions": {}, "until_date": 0, "is_bot": False},
            {"user_id": 5005, "role": "member", "first_name": "Лёха",
             "last_name": "Петров", "username": "leha_petrov",
             "nickname": "", "permissions": {}, "until_date": 0,
             "is_bot": False},
        ]},
        "version": {}, "started_at": "2026-12-09T10:00:00.000+00:00",
    }
    text = ("Голосование прошло: 1 за, 0 против. <b>Инициатор:</b> участник "
            "#7001. <b>Покупатель:</b> участник #7001. <b>Цель:</b> У5005 "
            "(#5005). <b>Срок:</b> 10 мин.")
    events = [_ev(1, "message_sent", message_id=1003, text=text)]
    summary = {"verdict": "PASS", "checks": 0, "failed_checks": [],
               "errors": [], "finished_at": "", "notes": ""}
    model = build_model(metadata, events, {}, summary, True)
    message = next(item for item in model["items"]
                   if item["type"] == "message_sent")
    # Main-feed text carries names, not raw ids.
    assert "#7001" not in message["text"]
    assert "5005" not in message["text"]
    assert "Покупатель" in message["text"]
    assert "Лёха Петров" in message["text"]
    assert message["ids_redacted"] is True
    # The untouched raw text is preserved for the technical details.
    assert "#7001" in message["text_raw"]
    assert "У5005 (#5005)" in message["text_raw"]
    html = render_item(message, {})
    body_only = html.split('class="msg-body">', 1)[1].split("</div>", 1)[0]
    assert "#7001" not in body_only and "5005" not in body_only
    assert 'msg-raw' in html
    assert "#7001" in html  # only inside the collapsible raw-text block


def test_poll_question_user_ids_are_redacted():
    metadata = {
        "run_id": "vtsim-poll-ids", "scenario": "single-rule-size-3-1for-0against",
        "config": {"participants": [
            {"user_id": 5005, "role": "member", "first_name": "Лёха",
             "last_name": "Петров", "username": "leha_petrov",
             "nickname": "", "permissions": {}, "until_date": 0,
             "is_bot": False},
        ]},
        "version": {}, "started_at": "2026-12-09T10:00:00.000+00:00",
    }
    events = [_ev(1, "poll_created", poll_id="poll-1", message_id=1001,
                  question="Замутить У5005 на 10 мин?", options=["За", "Против"],
                  closes_at=1_800_000_600)]
    summary = {"verdict": "PASS", "checks": 0, "failed_checks": [],
               "errors": [], "finished_at": "", "notes": ""}
    model = build_model(metadata, events, {}, summary, True)
    poll = next(item for item in model["items"]
                if item["type"] == "poll_created")
    assert "У5005" not in poll["question"]
    assert "5005" not in poll["question"]
    assert "Лёха Петров" in poll["question"]
    assert "У5005" in poll["question_raw"]
    html = render_item(poll, {})
    assert "У5005" not in html.split('class="poll-q">', 1)[1].split("</div>", 1)[0]
    assert "msg-raw" in html and "У5005" in html


def test_non_participant_references_are_not_redacted():
    """A bare #1234 / У1234 is not necessarily a person: leave it alone.

    Only ids that belong to this run's roster (or the explicit participant
    forms) are rewritten, so message/poll references are never corrupted.
    """
    metadata = {
        "run_id": "vtsim-refs", "scenario": "single-rule-size-3-1for-0against",
        "config": {"participants": [
            {"user_id": 7001, "role": "member", "first_name": "Покупатель",
             "last_name": "", "username": "buyer", "nickname": "",
             "permissions": {}, "until_date": 0, "is_bot": False},
        ]},
        "version": {}, "started_at": "2026-12-09T10:00:00.000+00:00",
    }
    text = ("Смотри сообщение #1234. Голосование #1001. У1234 сделал. "
            "Но участник #7001 и У7001 здесь.")
    events = [_ev(1, "message_sent", message_id=1003, text=text)]
    summary = {"verdict": "PASS", "checks": 0, "failed_checks": [],
               "errors": [], "finished_at": "", "notes": ""}
    model = build_model(metadata, events, {}, summary, True)
    item = next(entry for entry in model["items"]
                if entry["type"] == "message_sent")
    # Unrelated message/poll/user references stay exactly as written.
    assert "#1234" in item["text"]
    assert "#1001" in item["text"]
    assert "У1234" in item["text"]
    assert "участник" not in item["text"]
    # The real participant id is still replaced with the human name.
    assert "#7001" not in item["text"]
    assert "У7001" not in item["text"]
    assert "Покупатель" in item["text"]
    assert item["ids_redacted"] is True
    # The untouched source survives for the technical details block.
    assert "#1234" in item["text_raw"]
    assert "участник #7001" in item["text_raw"]


# -- live DOM (no reload) ---------------------------------------------------
def _playwright_installed() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _append_event(directory: Path, event: dict) -> None:
    with (directory / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def _finish_run(directory: Path, run_id: str, scenario: str,
                verdict: str = "FAIL") -> None:
    (directory / "summary.json").write_text(json.dumps({
        "run_id": run_id, "scenario": scenario, "verdict": verdict,
        "checks": 0, "failed_checks": [], "errors": [],
        "finished_at": "2026-12-09T10:00:09.000+00:00", "notes": "",
    }, ensure_ascii=False), encoding="utf-8")


@pytest.mark.skipif(not _playwright_installed(), reason="playwright недоступен")
def test_live_dom_updates_placeholders_and_notes_without_reload(tmp_path):
    """A running page must leave its start state when real events arrive.

    Chromium stays on the same document: a page-scoped marker survives every
    update, so the assertions cover the live JS path, not a fresh request.
    """
    from playwright.sync_api import sync_playwright

    directory = _write_run(
        tmp_path, "vtsim-live-dom", scenario="semantic-control-moderation",
        events=[], completed=False, mode="semantic")
    with _server(tmp_path) as (_server_obj, base):
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            try:
                page.goto(f"{base}/runs/vtsim-live-dom/")
                assert "События ещё не поступили." in page.locator(
                    "#transcript-placeholder").inner_text()
                assert "пока не записываются" in page.locator(
                    "#chat-note").inner_text()
                page.evaluate("window.__vtsim_no_reload = 'kept'")

                _append_event(directory, _ev(
                    1, "user_message", source="virtual_participant",
                    name="Покупатель", user_id=7001,
                    text="Бот, замуть Лёху на час, задолбал уже"))
                page.wait_for_selector("#transcript .item.msg.incoming",
                                       timeout=15000)
                assert page.locator("#transcript-placeholder").count() == 0
                note = page.locator("#chat-note").inner_text()
                assert "Ответы бота и сообщения участников." in note
                assert "пока не записываются" not in note
                assert page.evaluate("window.__vtsim_no_reload") == "kept"

                _append_event(directory, _ev(
                    2, "verdict", verdict="FAIL", checks=0,
                    failed_checks=[], errors=[], notes=""))
                _finish_run(directory, "vtsim-live-dom",
                            "semantic-control-moderation", "FAIL")
                page.wait_for_selector("#verdict-badge.fail", timeout=15000)
                assert "Не пройдено" in page.locator(
                    "#verdict-badge").inner_text()
                placeholder = page.locator("#checks-placeholder")
                assert placeholder.is_visible()
                assert "Проверок нет" in placeholder.inner_text()
                assert "Проверки появятся по ходу прогона" not in \
                    placeholder.inner_text()
                assert page.evaluate("window.__vtsim_no_reload") == "kept"
            finally:
                browser.close()


@pytest.mark.skipif(not _playwright_installed(), reason="playwright недоступен")
def test_live_dom_completed_empty_transcript_updates_placeholder(tmp_path):
    from playwright.sync_api import sync_playwright

    directory = _write_run(
        tmp_path, "vtsim-live-empty", scenario="live-run",
        events=[], completed=False)
    with _server(tmp_path) as (_server_obj, base):
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            try:
                page.goto(f"{base}/runs/vtsim-live-empty/")
                assert "События ещё не поступили." in page.locator(
                    "#transcript-placeholder").inner_text()
                page.evaluate("window.__vtsim_no_reload = 'kept'")

                _append_event(directory, _ev(
                    1, "verdict", verdict="FAIL", checks=0,
                    failed_checks=[], errors=[], notes=""))
                _finish_run(directory, "vtsim-live-empty", "live-run", "FAIL")
                page.wait_for_selector("#verdict-badge.fail", timeout=15000)
                text = page.locator("#transcript-placeholder").inner_text()
                assert "В этом прогоне нет сообщений." in text
                assert "События ещё не поступили." not in text
                assert page.evaluate("window.__vtsim_no_reload") == "kept"
            finally:
                browser.close()


# -- real semantic log probe -----------------------------------------------
def _find_real_semantic_run():
    """A real semantic run that actually recorded virtual-participant ingress.

    Prefer a completed run (stable on disk); fall back to a running one.  The
    probe is skipped only when no such evidence exists on this machine.
    """
    from tests.support.virtual_telegram_log import evidence_root, list_runs

    try:
        root = evidence_root()
    except Exception:  # noqa: BLE001 - probe must never fail the suite
        return None
    if not root.exists():
        return None
    found = []
    for run_id in list_runs(root):
        if "semantic-control-moderation" not in run_id:
            continue
        directory = root / run_id
        try:
            events = [
                json.loads(line) for line in
                (directory / "events.jsonl").read_text(
                    encoding="utf-8").splitlines() if line.strip()]
        except (OSError, json.JSONDecodeError):
            continue
        ingress = next(
            (event for event in events
             if event.get("type") == "user_message"
             and str((event.get("data") or {}).get("text") or "").strip()),
            None)
        if ingress is None:
            continue
        completed = (directory / "summary.json").exists()
        found.append((completed, root, run_id, ingress))
    if not found:
        return None
    found.sort(key=lambda row: row[0], reverse=True)
    return found[0][1], found[0][2], found[0][3]


def test_real_semantic_log_renders_ingress_and_title():
    found = _find_real_semantic_run()
    if not found:
        pytest.skip("real semantic run evidence is not available")
    root, run_id, ingress = found
    data = ingress.get("data") or {}
    name = str(data.get("name") or "")
    text = str(data.get("text") or "")
    model = load_view(run_id, root=root)
    page = render_run(model, "http://127.0.0.1:8760")
    # Russian human title; raw id only in the technical details.
    assert model["title"] == "Семантический прогон: модерация"
    assert "<h1>Семантический прогон: модерация</h1>" in page
    # Real ingress is rendered with the participant's own name and words.
    assert 'class="item msg incoming"' in page
    if name:
        assert name in page
    first_word = text.strip().split()[0] if text.strip() else ""
    if first_word:
        assert first_word in page
    # Ingress exists, so the "not recorded" disclaimer must not be shown.
    assert "пока не записываются в журнал" not in page


