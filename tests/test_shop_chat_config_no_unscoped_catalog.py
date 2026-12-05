"""F5: production code has no unscoped ShopCatalog construction path."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_DIRS = (ROOT / "services", ROOT / "handlers", ROOT / "web")

#: Only the resolver/migration layer may name the constructor; the migration
#: builds a legacy snapshot catalog explicitly from a tested ShopScope.
ALLOWED = {
    ROOT / "services" / "shop_config.py",
    ROOT / "services" / "shop_config_migrations.py",
}


def _iter_py_files():
    for base in PRODUCTION_DIRS:
        yield from base.rglob("*.py")
    yield ROOT / "bot.py"


def _calls_shop_catalog(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.id if isinstance(func, ast.Name) else (
        func.attr if isinstance(func, ast.Attribute) else "")
    return name in {"ShopCatalog", "_ShopCatalog"}


def test_production_modules_do_not_construct_shop_catalog_directly():
    offenders = []
    for path in _iter_py_files():
        if path in ALLOWED:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if _calls_shop_catalog(node):
                offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert offenders == [], (
        "ShopCatalog must be created only by ShopConfigResolver: "
        + ", ".join(offenders))


def test_known_bypasses_are_removed():
    web_src = (ROOT / "web" / "api" / "shop.py").read_text(encoding="utf-8")
    assert "_free_price_catalog" not in web_src
    assert "_FreePriceSettings" not in web_src
    avatar_src = (ROOT / "services" / "shop_avatar_effect.py").read_text(
        encoding="utf-8")
    assert "_orders_for_avatar" not in avatar_src
    bot_src = (ROOT / "bot.py").read_text(encoding="utf-8")
    assert "_ShopCatalog()" not in bot_src
