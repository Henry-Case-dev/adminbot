"""Command line for the local virtual Telegram simulation viewer.

    python -m tools.virtual_sim_viewer serve            # stable local URL
    python -m tools.virtual_sim_viewer list             # прогоны
    python -m tools.virtual_sim_viewer url --run <id>   # ссылка на прогон
    python -m tools.virtual_sim_viewer announce --run <id> --title "..."

`serve` prints ``VTSIM_VIEWER_READY <url>`` so an orchestrating agent can open
that URL in the embedded browser and construct per-run links with `url`.
"""
from __future__ import annotations

import argparse
import json
import sys

from .announce import announce_finish, announce_start, gateway_available
from .model import available_run_ids, load_run_summary
from .server import _DEFAULT_HOST, _DEFAULT_PORT, serve


def _cmd_serve(args: argparse.Namespace) -> int:
    try:
        serve(host=args.host, port=args.port, root=args.root)
    except OSError as exc:
        print(f"Не удалось занять локальный адрес: {exc}. "
              "Возможно, просмотрщик уже запущен на этом порту.",
              file=sys.stderr)
        return 2
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    run_ids = available_run_ids(args.root)
    if not run_ids:
        print("Прогонов пока нет.")
        return 0
    for run_id in run_ids:
        try:
            row = load_run_summary(run_id, root=args.root)
        except Exception as exc:  # noqa: BLE001
            print(f"{run_id}\tошибка чтения: {exc}")
            continue
        state = "идёт" if row["running"] else row["verdict_label"]
        print(f"{run_id}\t{state}\t{row['title']}\t"
              f"проверки {row['checks_ok']}/{row['checks_total']}\t"
              f"{row['started_at']}")
    return 0


def _cmd_url(args: argparse.Namespace) -> int:
    from .announce import run_url

    print(run_url(args.base, args.run))
    return 0


def _cmd_announce(args: argparse.Namespace) -> int:
    if args.phase == "finish":
        result = announce_finish(
            args.base, args.run, title=args.title or args.run,
            verdict=args.verdict or "PARTIAL", checks=args.checks or "",
            version=args.version or "", participants=args.participants,
            mode=args.mode or "", state=args.state or "завершён",
            start_message_id=args.message_id, prefer_edit=args.prefer_edit)
    else:
        result = announce_start(
            args.base, args.run, title=args.title or args.run,
            version=args.version or "", participants=args.participants,
            mode=args.mode or "", state=args.state or "идёт")
    result = dict(result)
    result["gateway_available"] = gateway_available()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools.virtual_sim_viewer",
        description="Локальный просмотр прогонов виртуального Telegram-чата.")
    sub = parser.add_subparsers(dest="command")

    p_serve = sub.add_parser("serve", help="запустить локальный просмотрщик")
    p_serve.add_argument("--host", default=_DEFAULT_HOST)
    p_serve.add_argument("--port", type=int, default=_DEFAULT_PORT)
    p_serve.add_argument("--root", default=None)
    p_serve.set_defaults(func=_cmd_serve)

    p_list = sub.add_parser("list", help="перечислить прогоны")
    p_list.add_argument("--root", default=None)
    p_list.set_defaults(func=_cmd_list)

    p_url = sub.add_parser("url", help="напечатать ссылку на конкретный прогон")
    p_url.add_argument("--run", required=True)
    p_url.add_argument("--base", default=f"http://{_DEFAULT_HOST}:{_DEFAULT_PORT}")
    p_url.set_defaults(func=_cmd_url)

    p_ann = sub.add_parser("announce", help="ссылка + необязательное сообщение")
    p_ann.add_argument("--run", required=True)
    p_ann.add_argument("--base", default=f"http://{_DEFAULT_HOST}:{_DEFAULT_PORT}")
    p_ann.add_argument("--phase", choices=["start", "finish"], default="start")
    p_ann.add_argument("--title", default="")
    p_ann.add_argument("--version", default="")
    p_ann.add_argument("--participants", default=None)
    p_ann.add_argument("--mode", default="")
    p_ann.add_argument("--state", default="")
    p_ann.add_argument("--verdict", default="")
    p_ann.add_argument("--checks", default="")
    p_ann.add_argument("--message-id", type=int, default=None)
    p_ann.add_argument("--prefer-edit", action="store_true")
    p_ann.set_defaults(func=_cmd_announce)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        # Bare ``python -m tools.virtual_sim_viewer`` opens the local viewer.
        args = parser.parse_args((["serve"] + list(argv))
                                 if argv is not None else ["serve"])
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
