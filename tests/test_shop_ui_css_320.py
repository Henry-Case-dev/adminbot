"""SHOP-UI-CSS-320: the admin status value must not be clipped at 320.

The rendered regression lives in ``tools/ui_voting_timers_admin_e2e.py``
(``_check_inherited_status``): at 320/390 it opens the admin settings tab
where the chat inherits the global timers table and measures the
«Наследуют глобальную таблицу» pill against the rendered viewport and the
``.shop-kv`` clip box. ``document.scrollWidth`` alone stays clean there,
because ``.shop-kv`` visually clips the overflow.

These checks pin the shared layout contract that makes the rendered result
stable, so a later edit cannot silently bring the clip back.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")


def _rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match is not None, f"missing CSS rule: {selector}"
    return match.group(1)


def test_shop_kv_rows_wrap_instead_of_clipping_their_value():
    # .shop-kv hides horizontal overflow, so a row that cannot fit must wrap
    # its value onto the next line; otherwise the clip box cuts characters.
    kv = _rule(CSS, ".shop-kv")
    row = _rule(CSS, ".shop-kv__row")
    assert "overflow:hidden" in kv
    assert "flex-wrap:wrap" in row


def test_shop_kv_value_keeps_right_alignment_when_it_wraps():
    # The nowrap status pill cannot shrink below its text width. Once the
    # row wraps, the pill must take a right-aligned line of its own.
    strong = _rule(CSS, ".shop-kv__row strong")
    assert "text-align:right" in strong
    assert "margin-left:auto" in strong
    # Badges keep their one-line shape; the wrap belongs to the row.
    assert "white-space:nowrap" in _rule(CSS, ".shop-state")
