#!/usr/bin/env python3
"""Direct app.js label-method probe in rendered Chromium (real candidate JS).

Starts an isolated in-process stand for the gate_disabled fixture on port
47981, loads the real candidate web/index.html + web/app.js, and checks the
four relevant label maps in app.js (DREAM_STATUS_LABELS/oversightDeepReasonLabel,
emptyReasonLabel, lastAttemptLabel).
"""
from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
REPO = HERE.parents[2]
for p in (REPO, HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import stand_fixtures as F  # noqa: E402
import stand_server as S  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

TMA = r"""
try { sessionStorage.setItem('adminbot.initData', 'user=%7B%22id%22%3A5885953495%7D&hash=audit'); } catch(e){}
window.Telegram = { WebApp: { initData: 'user=%7B%22id%22%3A5885953495%7D&hash=audit', initDataUnsafe: { user: { id: 5885953495, first_name: 'Audit' } }, themeParams:{}, colorScheme:'dark', get viewportStableHeight(){return window.innerHeight||800;}, safeAreaInset:{top:0,bottom:0,left:0,right:0}, contentSafeAreaInset:{top:0,bottom:0,left:0,right:0}, ready(){}, expand(){}, setHeaderColor(){}, setBackgroundColor(){}, setBottomBarColor(){}, isExpanded:true, onEvent(){}, offEvent(){}, BackButton:{show(){},hide(){},onClick(){},offClick(){}} } };
"""


def main() -> int:
    scenarios = F.build_scenarios()
    fx = scenarios["gate_disabled"]
    srv = S.start_server("gate_disabled", 47981, fx)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(viewport={"width": 1280, "height": 900})
            ctx.add_init_script(TMA)
            page = ctx.new_page()
            page.goto("http://127.0.0.1:47981/web/index.html#/",
                      wait_until="load")
            page.wait_for_function(
                "() => !!(window.__adminbotVm && window.__adminbotVm.me"
                " && window.__adminbotVm.cognition"
                " && window.__adminbotVm.cognition.generated_at)")
            page.wait_for_timeout(400)
            res = page.evaluate("""() => {
              const vm = window.__adminbotVm;
              const codes = ['ok','unchanged','error','window_skip','budget_skip','budget_override','gate_disabled','gate_override','cluster_deferred','duplicate','no_anchors','cooldown','daily_limit','insufficient_evidence','disabled','some_new_code'];
              const emptyCodes = ['gate_disabled','budget_skip','master_off','persona_disabled','deep_sleep_off','no_self_facts','cooldown'];
              const lastCodes = ['gate_disabled','budget_skip','ok','error','no_context','no_anchors','insufficient_evidence','duplicate','empty','master_off'];
              const overCodes = ['gate_disabled','budget_skip','budget','unchanged','some_new_code'];
              const dream = {}; const empty = {}; const last = {}; const oversight = {};
              for (const c of codes) dream[c] = vm.dreamStatusLabel(c);
              for (const c of emptyCodes) empty[c] = vm.emptyReasonLabel(c, 'skip');
              for (const c of overCodes) oversight[c] = vm.oversightDeepReasonLabel(c);
              for (const c of lastCodes) { vm.cognitionLastAttemptResult = c; last[c] = vm.lastAttemptLabel(); }
              return {dream, empty, last, oversight,
                badge_gate: vm.dreamStatusBadgeClass({kind:'skipped', status:'gate_disabled'}),
                badge_budget: vm.dreamStatusBadgeClass({kind:'skipped', status:'budget_skip'})};
            }""")
            b.close()
    finally:
        srv.shutdown()
    expected_dream = {
        'ok': '', 'unchanged': 'без нового вывода', 'error': 'ошибка',
        'window_skip': 'вне окна — отложено до окна',
        'budget_skip': 'пропущено: дневной лимит',
        'budget_override': 'ручной запуск поверх лимита',
        'gate_disabled': 'сон выключен для этого чата',
        'gate_override': 'ручной запуск поверх рубильника',
        'cluster_deferred': 'отложено на следующий прогон (очередь групп)',
        'duplicate': 'все выводы — дубликаты',
        'no_anchors': 'мало исторических опор',
        'cooldown': 'слишком рано (cooldown)',
        'daily_limit': 'дневной лимит прогонов',
        'insufficient_evidence': 'мало независимых доказательств',
        'disabled': 'выключено', 'some_new_code': 'some_new_code'}
    checks = []
    for k, v in expected_dream.items():
        checks.append((f'dreamStatusLabel({k})', res['dream'].get(k) == v,
                       res['dream'].get(k), v))
    for k, v in {
        'gate_disabled': 'сон выключен для этого чата',
        'budget_skip': 'дневной бюджет фоновых задач исчерпан',
        'master_off': 'мастер-рубильник памяти выключен (нужно решение владельца)',
        'persona_disabled': 'модуль «Личность» выключен для этого чата',
        'deep_sleep_off': 'глубокий сон выключен (flags.deep_sleep_enabled)',
        'no_self_facts': 'за последние 30 дней нет self-фактов — бот ещё не сформировал наблюдений о собственном поведении',
        'cooldown': 'ещё не прошёл интервал между прогонами'}.items():
        checks.append((f'emptyReasonLabel({k})', res['empty'].get(k) == v,
                       res['empty'].get(k), v))
    for k, v in {
        'gate_disabled': 'сон выключен для этого чата',
        'budget_skip': 'пропущено по бюджету',
        'ok': 'успешно', 'error': 'техническая ошибка',
        'no_context': 'нет контекста в окне',
        'no_anchors': 'нет исторических якорей',
        'insufficient_evidence': 'мало подтверждённых данных',
        'duplicate': 'все кандидаты уже записаны',
        'empty': 'пусто (без изменений)',
        'master_off': 'выключено настройками'}.items():
        checks.append((f'lastAttemptLabel({k})', res['last'].get(k) == v,
                       res['last'].get(k), v))
    for k, v in {
        'gate_disabled': 'сон выключен для этого чата',
        'budget_skip': 'пропущено по бюджету',
        'budget': 'пропущено по бюджету',
        'unchanged': 'без изменений', 'some_new_code': 'some_new_code'}.items():
        checks.append((f'oversightDeepReasonLabel({k})',
                       res['oversight'].get(k) == v,
                       res['oversight'].get(k), v))
    checks.append(('dreamStatusBadgeClass(gate_disabled)=badge-warn',
                   res['badge_gate'] == 'badge-warn', res['badge_gate'],
                   'badge-warn'))
    checks.append(('dreamStatusBadgeClass(budget_skip)=badge-warn',
                   res['badge_budget'] == 'badge-warn', res['badge_budget'],
                   'badge-warn'))
    failed = [c for c in checks if not c[1]]
    (OUT / "raw" / "label-methods.json").write_text(json.dumps({
        "captured_at": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "candidate": "9c8c3b0cef549394ef7dd810a56a2fd282f51055",
        "results": res,
        "checks": [{"name": n, "ok": o, "got": g, "expected": e}
                   for n, o, g, e in checks],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Direct app.js label method probe in rendered Chromium (real candidate web/app.js)",
        "# candidate: 9c8c3b0cef549394ef7dd810a56a2fd282f51055",
        f"LABEL_METHODS total={len(checks)} passed={len(checks) - len(failed)} failed={len(failed)}",
    ]
    for n, _, g, e in failed:
        lines.append(f"FAIL {n}: got={g!r} expected={e!r}")
    (OUT / "checks" / "label-methods.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:4]))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
