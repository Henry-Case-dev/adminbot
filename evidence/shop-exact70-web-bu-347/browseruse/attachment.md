# Browser Use — available and attached

Browser Use was available in this session and was used as the independent
second driver (not Playwright-only).

- Browser: `bub7560d33`, kind `local CDP` (no cloud browser, no Browser Use
  Cloud login).
- Runs: member 390 main, 390 compact, 320 main, 320 compact; owner 1280.
- The BU scenario created its own `new_tab` tabs and closed them; it did not
  touch the pre-existing tab of another session.
- Raw results: `json/bu-member-run.json`, `json/bu-owner-run.json`.
- Logs: `logs/bu-member-run.log`, `logs/bu-owner-run.log`.
- Screenshots: `png/bu-*`.
- Escape was sent as a real CDP key event
  (`Input.dispatchKeyEvent` keyDown/keyUp, `Escape`), not a synthetic JS
  `KeyboardEvent`.

Observed BU result: boot toasts `[]`, `/api/shop*` non-200 `[]`, Escape does
not close checkout (`after_esc_open=true`) in every run, while X/backdrop/
Отмена do close it.
