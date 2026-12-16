#!/usr/bin/env python3
"""Playwright checks over rendered Shop UX simulator viewer HTML."""
from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

EVIDENCE = Path(__file__).resolve().parents[1]
JSON_DIR = EVIDENCE / "json"
CHECKS_DIR = EVIDENCE / "checks"
PNG_DIR = EVIDENCE / "png"
for _d in (JSON_DIR, CHECKS_DIR, PNG_DIR):
    _d.mkdir(parents=True, exist_ok=True)
VIEWPORTS = (("desktop1440", 1440, 900), ("mobile390", 390, 844))
FORBIDDEN = (
    "Это лишь примеры", "Предложи действие в отношении", "Как оформить",
    "Результат и статус появятся", "Запустить поручение",
    "неизменяемый", "победившая ревизия",
    "price_xtr", "payable_price", "owner_privilege", "undefined", "NaN",
    "[object", "data-shop-", "sp:",
)
RUN_PROBES = {
    "shop-visual-shopux-paid-member": [
        "Магазин", "Личность", "Поручения", "Модерация", "Аватар",
        "Генерации", "Меняем мою личность на:", "Все верно?",
        "Стоимость: 10 ★", "Ожидаю оплату", "Оформление отменено",
    ],
    "shop-visual-shopux-owner-free": [
        "Стоимость: Бесплатно", "Бесплатно", "Генерации",
    ],
    "shop-visual-shopux-disabled-unavailable": [
        "Модерация доступна только там, где я могу провести голосование.",
        "Недоступно: цена настроена некорректно.",
    ],
    "shop-visual-shopux-active-history": [
        "Активные услуги чата", "Мои активные услуги", "Мои покупки",
        "История услуг", "Пират", "бессрочно",
        "Заменена новой услугой", "Выполнено",
    ],
    "shop-visual-shopux-clarification": [
        "Кого замутить?", "Оформление отменено",
    ],
    "shop-visual-shopux-vote-publication": [
        "Бесплатно. Одобрено, если «За» больше «Против».",
        "Предложение новой личности для этого чата.",
        "Отвечать исключительно стихами", "Голосование открытое",
    ],
    "shop-visual-shopux-avatar-owner-free": [
        "Сменить аватар", "Стоимость: Бесплатно",
        "Срок: 1 ч.", "Изображение: выбрано",
    ],
}


def main() -> int:
    manifest = json.loads((JSON_DIR / "rendered_runs.json").read_text(
        encoding="utf-8"))
    checks: list[dict] = []
    shots: list[str] = []
    page_errors_all: list[str] = []
    console_errors_all: list[str] = []

    def check(name, ok, detail=None):
        ok = bool(ok)
        checks.append({"check": name, "ok": ok,
                       "detail": None if ok else detail})
        if not ok:
            print(f"FAIL {name}: {str(detail)[:500]}")
        return ok

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium",
                                     headless=True, args=["--no-sandbox"])
        try:
            for item in manifest["runs"]:
                html_path = (EVIDENCE / item["html"]).resolve()
                scenario = item["scenario"]
                for label, width, height in VIEWPORTS:
                    ctx = browser.new_context(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1, is_mobile=width < 500,
                        has_touch=width < 500)
                    page = ctx.new_page()
                    page_errors: list[str] = []
                    console_errors: list[str] = []
                    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
                    page.on("console", lambda m: console_errors.append(m.text)
                            if m.type == "error" else None)
                    page.goto(html_path.as_uri(), wait_until="networkidle")
                    page.wait_for_timeout(250)
                    info = page.evaluate(r"""(() => {
                      const transcript = document.querySelector('#transcript');
                      const clone = transcript ? transcript.cloneNode(true) : null;
                      if (clone) clone.querySelectorAll(
                        'details.tech, details.msg-raw').forEach(e => e.remove());
                      const kbd = [...document.querySelectorAll('#transcript .kbd-btn')].map(el => {
                        const r = el.getBoundingClientRect();
                        return {text: (el.innerText || '').trim(),
                                left: r.left, right: r.right,
                                clipped: el.scrollWidth > el.clientWidth + 1
                                  || el.scrollHeight > el.clientHeight + 1};
                      });
                      return {
                        docOverflow: document.documentElement.scrollWidth - window.innerWidth,
                        transcriptText: clone ? clone.innerText : '',
                        kbd,
                        badge: (document.querySelector('.badge.sim') || {}).innerText || '',
                        banner: (document.querySelector('.sim-banner') || {}).innerText || '',
                        verdict: (document.querySelector('#verdict-badge') || {}).innerText || '',
                        errors: (document.querySelector('#errors-body') || {}).innerText || '',
                        messageCount: document.querySelectorAll('#transcript .item').length,
                      };
                    })()""")
                    prefix = f"viewer.{scenario}.{label}"
                    text = info["transcriptText"]
                    check(f"{prefix}.no_doc_overflow", info["docOverflow"] <= 1,
                          info["docOverflow"])
                    check(f"{prefix}.simulation_badge",
                          "не реальный Telegram" in info["badge"]
                          and "виртуальный чат" in info["banner"],
                          {"badge": info["badge"], "banner": info["banner"][:160]})
                    check(f"{prefix}.verdict_pass", "PASS" in info["verdict"]
                          or "Пройдено" in info["verdict"], info["verdict"])
                    check(f"{prefix}.messages_rendered",
                          info["messageCount"] >= 3, info["messageCount"])
                    check(f"{prefix}.no_legacy_star", "⭐" not in text,
                          "legacy star rendered")
                    check(f"{prefix}.buttons_not_clipped",
                          all(not b["clipped"] for b in info["kbd"]),
                          [b for b in info["kbd"] if b["clipped"]])
                    check(f"{prefix}.no_forbidden_tokens",
                          not any(tok in text for tok in FORBIDDEN),
                          [tok for tok in FORBIDDEN if tok in text])
                    check(f"{prefix}.no_page_errors", not page_errors,
                          page_errors[:4])
                    check(f"{prefix}.no_console_errors", not console_errors,
                          console_errors[:4])
                    probes = RUN_PROBES.get(scenario, ())
                    missing = [p for p in probes if p not in text]
                    check(f"{prefix}.visible_probes", not missing, missing)
                    if scenario.endswith("disabled-unavailable"):
                        check(f"{prefix}.disabled_task_hidden",
                              "Поручения" not in text, text[:500])
                    if scenario.endswith("owner-free"):
                        check(f"{prefix}.owner_no_stale_public_price",
                              "10 ★" not in text and "50 ★" not in text,
                              text[:800])
                        check(f"{prefix}.owner_no_privilege_duplicate",
                              "Для вас бесплатно" not in text, text[:800])
                    page_errors_all += page_errors
                    console_errors_all += console_errors
                    shot_path = PNG_DIR / f"pw-viewer-{scenario}-{label}.png"
                    page.screenshot(path=str(shot_path), full_page=True)
                    shots.append(str(shot_path.relative_to(EVIDENCE)))
                    ctx.close()
        finally:
            browser.close()

    result = {
        "driver": "playwright-chromium (fresh local headless Chromium)",
        "checks": checks,
        "passed": sum(1 for c in checks if c["ok"]),
        "failed": sum(1 for c in checks if not c["ok"]),
        "screenshots": shots,
        "page_errors": page_errors_all,
        "console_errors": console_errors_all,
        "note": "Local read-only simulator viewer; NOT official Telegram client.",
    }
    (JSON_DIR / "playwright_viewer_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    lines = [f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}"
             + ("" if c["ok"] else f" :: {json.dumps(c['detail'], ensure_ascii=False)[:300]}")
             for c in checks]
    lines.append(f"TOTAL={len(checks)} PASS={result['passed']} FAIL={result['failed']}")
    (CHECKS_DIR / "playwright-viewer.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(f"PW_VIEWER_TOTAL={len(checks)} PASS={result['passed']} FAIL={result['failed']}")
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
