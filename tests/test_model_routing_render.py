"""MODEL-ROUTING-UX-01: реальный рендер страницы «Модели и подключения».

Регрессия review-r2 R2-UI-01: computed/method-несоответствие оставляло
`#app` пустым при полностью зелёных source-grep тестах. Поэтому здесь
запускается настоящий Chromium через Playwright: страница должна
смонтироваться, отрисовать секции/карточки/реестр, открыть редактор и
закрыть drawer после сохранения и сброса.

Тест пропускается, только если Playwright/Chromium недоступны в окружении
(остальные проверки проекта не должны зависеть от браузера).
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

pytest.importorskip("playwright", reason="Playwright не установлен")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "ui_model_center_matrix.py"


@pytest.fixture(scope="module")
def chromium_available():
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            browser.close()
    except Exception as exc:          # noqa: BLE001 - окружение без браузера
        pytest.skip(f"Chromium недоступен: {type(exc).__name__}")
    return True


def test_models_page_renders_and_editor_behaves(chromium_available, tmp_path):
    shot_dir = tmp_path / "shots"
    result = subprocess.run(
        [sys.executable, str(TOOL), "--json-out", str(tmp_path / "out.json"),
         "--shot-dir", str(shot_dir)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=240)
    assert result.returncode == 0, (result.stdout or "") + (result.stderr or "")
    payload = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    checks = payload["checks"]

    assert payload["status"] == "PASS", payload.get("failures")
    assert checks["model_center_count"] == 1
    assert checks["body_text_len"] > 200
    assert checks["role_cards"] == 2
    assert checks["task_rows"] >= 5
    assert checks["section_tabs"] == 4
    assert checks["answers_editor_visible"] is True
    for section in ("media", "embed", "reliability"):
        assert checks[f"section_{section}_blocks"] >= 1
    # R2-UI-02: drawer закрывается после сохранения и сброса.
    assert checks["drawer_closed_after_save"] is True
    assert checks["source_after_save"] == "Своя модель"
    assert checks["drawer_closed_after_reset"] is True
    assert checks["source_after_reset"] == "Наследует служебную"
    # MR-COMPLETE-03: произвольные подключения — создание, показ только last4,
    # назначение основной/резервной, удаление с очисткой к наследованию.
    assert checks["connections_card"] == 1
    assert checks["connections_empty_initial"] is True
    assert checks["connection_validation_error"] is True
    assert checks["connection_created"] is True
    assert checks["connection_name_visible"] is True
    assert checks["connection_model_visible"] is True
    assert checks["connection_endpoint_visible"] is True
    assert checks["connection_key_last4"] is True
    assert checks["connection_secret_hidden"] is True
    assert checks["connection_usage_initially_empty"] is True
    assert checks["connection_edit_prefilled"] is True
    assert checks["connection_edit_updated"] is True
    assert checks["connection_edit_key_kept"] is True
    assert checks["connections_second_created"] is True
    assert checks["primary_has_connection"] is True
    assert checks["reserve_has_connection"] is True
    assert checks["conn_primary_source"] == "Своя модель"
    assert "conn-a-model" in checks["conn_chain"]
    assert "conn-b-model" in checks["conn_chain"]
    assert checks["conn_usage_primary"] is True
    assert checks["conn_usage_reserve"] is True
    assert checks["connection_deleted_to_inherit"] is True
    assert checks["connection_delete_confirmed"] is True
    assert checks["source_after_connection_delete"] == "Наследует служебную"
    assert checks["editor_inherit_after_delete"] is True
    assert checks["connections_empty_after_delete"] is True
    # FR-1/FR-2: real response shapes (POST/PUT view → GET fallback, DELETE
    # snapshot), real `c`+hex ids and a keyless connection rendered safely.
    assert checks["connection_id_shape"] is True
    assert checks["connection_create_uses_get_fallback"] is True
    assert checks["connection_update_uses_get_fallback"] is True
    assert checks["connection_delete_applies_snapshot"] is True
    assert checks["keyless_connection_rendered"] is True
    assert checks["keyless_connection_no_secret"] is True
    assert checks["key_last4_null_safe"] is True
    assert checks["key_last4_empty_safe"] is True
    assert checks["keyless_connection_deleted"] is True
    # F-1: keyless is listed but never selectable; configured stays assignable.
    assert checks["configured_connection_assignable"] is True
    assert checks["keyless_not_in_primary"] is True
    assert checks["keyless_not_in_reserve"] is True
    # F-2: deleting the reserve clears the whole assignment to inherit.
    assert checks["reserve_delete_clears_assignment"] is True
    # Мобильный viewport: страница реально отрисована без горизонтального
    # переполнения и без TypeError в консоли.
    assert checks["model_center_count_mobile"] == 1
    assert checks["mobile_body_text_len"] > 200
    assert checks["mobile_role_cards"] == 2
    assert checks["mobile_connections_card"] == 1
    assert checks["mobile_horizontal_overflow_px"] <= 8
    assert (shot_dir / "models_desktop_1440x900.png").is_file()
    assert (shot_dir / "models_desktop_connections.png").is_file()
    assert (shot_dir / "models_mobile_390x844.png").is_file()
    assert not [e for e in checks.get("console_errors_desktop", [])
                if "TypeError" in e]
    assert not [e for e in checks.get("console_errors_mobile", [])
                if "TypeError" in e]
