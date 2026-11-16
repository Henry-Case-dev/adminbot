#!/usr/bin/env python3
"""Read-only production probe #4: delivered bot text for the two turns.

No writes, no DB copies (mode=ro).
"""
import json
import sqlite3

DB = "/var/www/admin_bot/local_database.db"


def main():
    conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT output_id, bot_user_id, chat_id, tg_message_id, revision_no, "
        "sent_at, output_kind, content_text, content_hash, correlation_id, "
        "source_feature, delivery_status FROM mca_bot_outputs "
        "WHERE tg_message_id IN (1219929, 1219965) ORDER BY tg_message_id"
    ).fetchall()]
    for r in rows:
        if isinstance(r.get("content_text"), str):
            r["len"] = len(r["content_text"])
    print(json.dumps({"sec": "bot_outputs", "rows": rows},
                     ensure_ascii=True, default=str))
    conn.close()


if __name__ == "__main__":
    main()
