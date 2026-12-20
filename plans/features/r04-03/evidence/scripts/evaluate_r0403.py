#!/usr/bin/env python3
"""Summarize before/after R04-03 probe JSON and candidate checks."""
from __future__ import annotations
import argparse, json, pathlib

def get(d, *keys, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur

def row_align(st):
    return get(st, 'rows', 'maxAbsDiff')

def panel_diff(st):
    return get(st, 'panelEffectDiff', 'maxAbs')

def selected_rows(st):
    return [r for r in (get(st, 'rows', 'rows') or []) if r.get('realSelected')]
def dec_selected(st):
    return [r for r in (get(st, 'rows', 'rows') or []) if r.get('decSelected')]

def check_after(report):
    checks = []
    def add(name, ok, detail=''):
        checks.append({'name': name, 'pass': bool(ok), 'detail': str(detail)})
    for w, run in sorted(report.get('widths', {}).items(), key=lambda kv: int(kv[0])):
        base = f'w{w}'
        add(base + '.no_page_errors', not run.get('page_errors'), run.get('page_errors'))
        add(base + '.effect_visible', bool(run.get('effect_visible')), run.get('effect_visible'))
        mid = get(run, 'open_mid', default={}) or {}
        settled = get(run, 'open_settled', default={}) or {}
        add(base + '.effect_mounted', get(mid, 'effect', 'present') is True)
        add(base + '.effect_pixels_visible', (get(mid, 'effect', 'pixels', 'any', default=0) or 0) > 0,
            get(mid, 'effect', 'pixels'))
        add(base + '.open_frame_visible', (get(run, 'open_frame', 'visibleFrames', default=0) or 0) > 0 and
            (get(run, 'open_frame', 'maxAny', default=0) or 0) > 0,
            {k: get(run, 'open_frame', k) for k in ('visibleFrames', 'maxAny', 'firstAnyAt', 'got_frame', 'canvas_frame')})
        add(base + '.open_frame_saved', bool(get(run, 'open_frame', 'canvas_frame')),
            get(run, 'open_frame', 'canvas_frame'))
        add(base + '.effect_in_panel_region', (get(mid, 'effect', 'pixels', 'inPanel', 'any', default=0) or 0) > 0,
            get(mid, 'effect', 'pixels', 'inPanel'))
        add(base + '.panel_effect_rect_le2', panel_diff(mid) is not None and panel_diff(mid) <= 2,
            panel_diff(mid))
        add(base + '.settled_panel_effect_rect_le2', panel_diff(settled) is not None and panel_diff(settled) <= 2,
            panel_diff(settled))
        add(base + '.row_alignment_le2', row_align(mid) is not None and row_align(mid) <= 2, row_align(mid))
        add(base + '.settled_row_alignment_le2', row_align(settled) is not None and row_align(settled) <= 2,
            row_align(settled))
        add(base + '.one_interactive_list', get(mid, 'oneInteractiveList') == 1,
            get(mid, 'oneInteractiveList'))
        add(base + '.decorative_no_roles', get(mid, 'effect', 'decRoleCount') == 0,
            get(mid, 'effect', 'decRoleCount'))
        add(base + '.decorative_no_inputs', get(mid, 'effect', 'decInputs') == 0,
            get(mid, 'effect', 'decInputs'))
        add(base + '.decorative_inert_aria', get(mid, 'effect', 'rootAriaHidden') == 'true' and
            get(mid, 'effect', 'rootInert') is True and
            get(mid, 'effect', 'popupRole') is None and
            get(mid, 'effect', 'triggerRole') is None and
            get(mid, 'effect', 'triggerTabindex') == -1,
            {k: get(mid, 'effect', k) for k in ('rootAriaHidden', 'rootInert', 'popupRole', 'triggerRole', 'triggerTabindex')})
        if int(w) < 768:
            add(base + '.mobile_no_header_flash', (get(mid, 'effect', 'pixels', 'inTrigger', 'any', default=0) or 0) == 0,
                get(mid, 'effect', 'pixels', 'inTrigger'))
        sc = run.get('scenario') or {}
        add(base + '.pick_second_chat', get(sc, 'after_pick', 'triggerName') == 'Мастерская',
            get(sc, 'after_pick', 'triggerName'))
        add(base + '.pick_updates_active_key', get(sc, 'reopened', 'activeKey') == '-1001987654322',
            get(sc, 'reopened', 'activeKey'))
        add(base + '.reopen_selected_reflected', bool(selected_rows(get(sc, 'reopened', default={}) or {})) and
            bool(dec_selected(get(sc, 'reopened', default={}) or {})), {
              'real': [(r.get('key'), r.get('title')) for r in selected_rows(get(sc, 'reopened', default={}) or {})],
              'dec': [(r.get('decText'), r.get('decSelected')) for r in dec_selected(get(sc, 'reopened', default={}) or {})]})
        add(base + '.reopen_geometry_le2', panel_diff(get(sc, 'reopened', default={}) or {}) is not None and
            panel_diff(get(sc, 'reopened', default={}) or {}) <= 2, panel_diff(get(sc, 'reopened', default={}) or {}))
        add(base + '.reopen_rows_le2', row_align(get(sc, 'reopened', default={}) or {}) is not None and
            row_align(get(sc, 'reopened', default={}) or {}) <= 2, row_align(get(sc, 'reopened', default={}) or {}))
        add(base + '.filter_updates_rows', get(sc, 'filtered', 'rows', 'count') == 2 and
            get(sc, 'filtered', 'rows', 'decCount') == 2, {
              'real': get(sc, 'filtered', 'rows', 'count'), 'dec': get(sc, 'filtered', 'rows', 'decCount')})
        add(base + '.filter_no_reopen_restart', sc.get('filtered_same_root') is True, sc.get('filtered_same_root'))
        add(base + '.filter_geometry_le2', panel_diff(get(sc, 'filtered', default={}) or {}) is not None and
            panel_diff(get(sc, 'filtered', default={}) or {}) <= 2, panel_diff(get(sc, 'filtered', default={}) or {}))
        add(base + '.filter_rows_le2', row_align(get(sc, 'filtered', default={}) or {}) is not None and
            row_align(get(sc, 'filtered', default={}) or {}) <= 2, row_align(get(sc, 'filtered', default={}) or {}))
        add(base + '.filter_hidden_selection_not_wrong', not selected_rows(get(sc, 'filtered', default={}) or {}) and
            not dec_selected(get(sc, 'filtered', default={}) or {}))
        add(base + '.clear_restores_selection', bool(selected_rows(get(sc, 'cleared', default={}) or {})) and
            bool(dec_selected(get(sc, 'cleared', default={}) or {})), {
              'real': [(r.get('key'), r.get('title')) for r in selected_rows(get(sc, 'cleared', default={}) or {})],
              'dec': [(r.get('decText'), r.get('decSelected')) for r in dec_selected(get(sc, 'cleared', default={}) or {})]})
        add(base + '.clear_no_reopen_restart', sc.get('cleared_same_root') is True, sc.get('cleared_same_root'))
        add(base + '.clear_geometry_le2', panel_diff(get(sc, 'cleared', default={}) or {}) is not None and
            panel_diff(get(sc, 'cleared', default={}) or {}) <= 2, panel_diff(get(sc, 'cleared', default={}) or {}))
        add(base + '.clear_rows_le2', row_align(get(sc, 'cleared', default={}) or {}) is not None and
            row_align(get(sc, 'cleared', default={}) or {}) <= 2, row_align(get(sc, 'cleared', default={}) or {}))
        if int(w) < 768:
            add(base + '.keyboard_height_geometry_le2', panel_diff(get(sc, 'keyboard_height', default={}) or {}) is not None and
                panel_diff(get(sc, 'keyboard_height', default={}) or {}) <= 2, panel_diff(get(sc, 'keyboard_height', default={}) or {}))
            add(base + '.keyboard_height_rows_le2', row_align(get(sc, 'keyboard_height', default={}) or {}) is not None and
                row_align(get(sc, 'keyboard_height', default={}) or {}) <= 2, row_align(get(sc, 'keyboard_height', default={}) or {}))
            add(base + '.orientation_geometry_le2', panel_diff(get(sc, 'orientation', default={}) or {}) is not None and
                panel_diff(get(sc, 'orientation', default={}) or {}) <= 2, panel_diff(get(sc, 'orientation', default={}) or {}))
            add(base + '.orientation_rows_le2', row_align(get(sc, 'orientation', default={}) or {}) is not None and
                row_align(get(sc, 'orientation', default={}) or {}) <= 2, row_align(get(sc, 'orientation', default={}) or {}))
            add(base + '.keyboard_focus_preserved', 'field' in str(get(sc, 'keyboard_height', 'focus', default='')),
                get(sc, 'keyboard_height', 'focus'))
        else:
            add(base + '.short_viewport_geometry_le2', panel_diff(get(sc, 'short_viewport', default={}) or {}) is not None and
                panel_diff(get(sc, 'short_viewport', default={}) or {}) <= 2, panel_diff(get(sc, 'short_viewport', default={}) or {}))
            add(base + '.short_viewport_rows_le2', row_align(get(sc, 'short_viewport', default={}) or {}) is not None and
                row_align(get(sc, 'short_viewport', default={}) or {}) <= 2, row_align(get(sc, 'short_viewport', default={}) or {}))
        add(base + '.escape_closes', get(sc, 'escape', 'panel', 'present') is False,
            get(sc, 'escape', 'panel', 'present'))
        add(base + '.escape_focus_returns', get(sc, 'escape', 'focusIsTrigger') is True,
            get(sc, 'escape', 'focus'))
        add(base + '.escape_effect_cleanup', get(sc, 'escape_after_animation', 'effect', 'rootCount') == 0,
            get(sc, 'escape_after_animation', 'effect', 'rootCount'))
        add(base + '.back_closes', get(sc, 'back', 'panel', 'present') is False,
            get(sc, 'back', 'panel', 'present'))
        add(base + '.back_focus_returns', get(sc, 'back', 'focusIsTrigger') is True,
            get(sc, 'back', 'focus'))
        add(base + '.back_effect_cleanup', get(sc, 'back_after_animation', 'effect', 'rootCount') == 0,
            get(sc, 'back_after_animation', 'effect', 'rootCount'))
        if int(w) < 768:
            add(base + '.enter_picks_chat', get(sc, 'enter_pick', 'panel', 'present') is False and
                get(sc, 'enter_pick', 'triggerName') == 'Тестовая',
                get(sc, 'enter_pick', 'triggerName'))
        add(base + '.rapid_one_effect_root', get(sc, 'rapid', 'max_roots_during') == 1,
            get(sc, 'rapid', 'max_roots_during'))
        add(base + '.rapid_cleanup', get(sc, 'rapid', 'state', 'effect', 'rootCount') == 0 and
            get(sc, 'rapid', 'state', 'panel', 'present') is False,
            (get(sc, 'rapid', 'state', 'effect', 'rootCount'), get(sc, 'rapid', 'state', 'panel', 'present')))
        add(base + '.route_change_closes', get(sc, 'route_change', 'panel', 'present') is False,
            get(sc, 'route_change', 'panel', 'present'))
        add(base + '.route_change_cleanup', get(sc, 'route_change', 'effect', 'rootCount') == 0,
            get(sc, 'route_change', 'effect', 'rootCount'))
    red = get(report, 'reduced_motion', '390', default={}) or {}
    add('reduced.no_effect', get(red, 'state', 'effect', 'rootCount') == 0, get(red, 'state', 'effect'))
    add('reduced.real_list_works', (red.get('option_count') or 0) > 0, red.get('option_count'))
    return checks

def check_android(report):
    checks = []
    def add(name, ok, detail=''):
        checks.append({'name': name, 'pass': bool(ok), 'detail': str(detail)})
    out = report or {}
    mid = out.get('open_mid') or {}
    add('android.non_native_host', out.get('host_tag') == 'DIV',
        (out.get('host_tag'), out.get('html_in_canvas_available')))
    add('android.effect_visible', bool(out.get('effect_visible')) and
        (get(mid, 'effect', 'pixels', 'any', default=0) or 0) > 0,
        get(mid, 'effect', 'pixels'))
    add('android.panel_effect_le2', panel_diff(mid) is not None and panel_diff(mid) <= 2, panel_diff(mid))
    add('android.rows_le2', row_align(mid) is not None and row_align(mid) <= 2, row_align(mid))
    add('android.in_panel_no_header_pixels',
        (get(mid, 'effect', 'pixels', 'inPanel', 'any', default=0) or 0) > 0 and
        (get(mid, 'effect', 'pixels', 'inTrigger', 'any', default=0) or 0) == 0,
        get(mid, 'effect', 'pixels'))
    add('android.tap_second_chat', get(out, 'after_tap', 'triggerName') == 'Мастерская',
        get(out, 'after_tap', 'triggerName'))
    add('android.reopen_selected', bool(selected_rows(get(out, 'reopened', default={}) or {})) and
        bool(dec_selected(get(out, 'reopened', default={}) or {})))
    add('android.filter_clear', get(out, 'filtered', 'rows', 'count') == 2 and
        get(out, 'filtered', 'rows', 'decCount') == 2 and
        bool(selected_rows(get(out, 'cleared', default={}) or {})))
    add('android.escape_cleanup', get(out, 'escape', 'panel', 'present') is False and
        get(out, 'escape', 'focusIsTrigger') is True and
        get(out, 'escape_after_animation', 'effect', 'rootCount') == 0,
        (get(out, 'escape', 'focusIsTrigger'), get(out, 'escape_after_animation', 'effect', 'rootCount')))
    add('android.no_page_errors', not out.get('page_errors'), out.get('page_errors'))
    return checks

def before_metrics(report):
    out = {}
    for w, run in sorted(report.get('widths', {}).items(), key=lambda kv: int(kv[0])):
        mid = get(run, 'open_mid', default={}) or {}
        sc = run.get('scenario') or {}
        out[w] = {
            'effect_visible': run.get('effect_visible'),
            'open_frame': {k: get(run, 'open_frame', k) for k in ('visibleFrames', 'maxAny', 'firstAnyAt', 'got_frame')},
            'panel_rect': get(mid, 'panel', 'rect'),
            'effect_rect': get(mid, 'effect', 'rect'),
            'panel_effect_diff': panel_diff(mid),
            'row_alignment_max': row_align(mid),
            'header_trigger_pixels': get(mid, 'effect', 'pixels', 'inTrigger'),
            'panel_region_pixels': get(mid, 'effect', 'pixels', 'inPanel'),
            'one_interactive_list': get(mid, 'oneInteractiveList'),
            'dec_roles': get(mid, 'effect', 'decRoleCount'),
            'after_pick_trigger_name': get(sc, 'after_pick', 'triggerName'),
            'reopened_selected_real': [(r.get('key'), r.get('title')) for r in selected_rows(get(sc, 'reopened', default={}) or {})],
            'reopened_selected_dec': [(r.get('decText'), r.get('decSelected')) for r in dec_selected(get(sc, 'reopened', default={}) or {})],
            'filtered_real_count': get(sc, 'filtered', 'rows', 'count'),
            'filtered_dec_count': get(sc, 'filtered', 'rows', 'decCount'),
            'route_panel_present': get(sc, 'route_change', 'panel', 'present'),
            'route_effect_roots': get(sc, 'route_change', 'effect', 'rootCount'),
            'reduced_effect_roots': get(report, 'reduced_motion', '390', 'state', 'effect', 'rootCount'),
        }
    return out

def check_closing(report):
    checks = []
    def add(name, ok, detail=''):
        checks.append({'name': name, 'pass': bool(ok), 'detail': str(detail)})
    if not report:
        return checks
    entries = list((report.get('widths') or {}).items())
    if report.get('android'):
        entries.append(('android', report['android']))
    for key, r in sorted(entries, key=lambda kv: str(kv[0])):
        base = f'closing_{key}'
        add(base + '.no_errors', not r.get('page_errors') and not r.get('error'),
            {'errors': r.get('page_errors'), 'error': r.get('error')})
        add(base + '.fixed_portal', r.get('effect_parent') == 'BODY', r.get('effect_parent'))
        if key == 'android':
            add(base + '.non_native_host', r.get('host_tag') == 'DIV', r.get('host_tag'))
        add(base + '.geometry_le2', r.get('closing_geometry_max_abs') is not None and
            r.get('closing_geometry_max_abs') <= 2, r.get('closing_geometry_max_abs'))
        add(base + '.panel_rows_le2', r.get('closing_row_max_abs') is not None and
            r.get('closing_row_max_abs') <= 2, r.get('closing_row_max_abs'))
        add(base + '.canvas_visible', (r.get('closing_visible_frames') or 0) > 0 and
            (r.get('closing_max_any') or 0) > 0, {'frames': r.get('closing_visible_frames'), 'maxAny': r.get('closing_max_any')})
        add(base + '.pixels_in_panel', (r.get('closing_max_region_any') or 0) > 0,
            {'regionAny': r.get('closing_max_region_any'), 'any': r.get('closing_max_any')})
        add(base + '.frame_saved', bool(r.get('canvas_frame')), r.get('canvas_frame'))
        add(base + '.cleanup_after_close', r.get('afterRoots') == 0 and r.get('afterPanel') is False,
            {'roots': r.get('afterRoots'), 'panel': r.get('afterPanel')})
        add(base + '.picked_second_chat', r.get('triggerName') == 'Мастерская' and
            r.get('activeKey') == '-1001987654322', {'name': r.get('triggerName'), 'key': r.get('activeKey')})
    return checks

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=str(pathlib.Path(__file__).resolve().parents[1]))
    args = ap.parse_args()
    ev = pathlib.Path(args.dir)
    after = json.loads((ev / 'raw/probe_after.json').read_text())
    before = json.loads((ev / 'raw/probe_before.json').read_text()) if (ev / 'raw/probe_before.json').exists() else None
    checks = check_after(after)
    android_after_path = ev / 'raw/probe_android_after.json'
    android = json.loads(android_after_path.read_text()) if android_after_path.exists() else None
    if android:
        checks.extend(check_android(android))
    closing_after_path = ev / 'raw/closing_after.json'
    closing_after = json.loads(closing_after_path.read_text()) if closing_after_path.exists() else None
    if closing_after:
        checks.extend(check_closing(closing_after))
    failed = [c for c in checks if not c['pass']]
    summary = {
        'after_checks': {'total': len(checks), 'passed': len(checks) - len(failed), 'failed': len(failed),
                         'failures': failed},
        'after': {'widths': {w: {
            'effect_visible': run.get('effect_visible'),
            'panel_effect_diff': panel_diff(get(run, 'open_mid', default={}) or {}),
            'row_alignment_max': row_align(get(run, 'open_mid', default={}) or {}),
            'header_trigger_pixels': get(run, 'open_mid', 'effect', 'pixels', 'inTrigger'),
            'panel_region_pixels': get(run, 'open_mid', 'effect', 'pixels', 'inPanel'),
            'one_interactive_list': get(run, 'open_mid', 'oneInteractiveList'),
            'dec_roles': get(run, 'open_mid', 'effect', 'decRoleCount'),
            'rapid_max_roots': get(run, 'scenario', 'rapid', 'max_roots_during'),
            'route_closes': get(run, 'scenario', 'route_change', 'panel', 'present') is False,
        } for w, run in after.get('widths', {}).items()},
        'reduced_motion': after.get('reduced_motion'),
        'android_after': {k: android.get(k) for k in ('host_tag', 'html_in_canvas_available',
            'effect_visible', 'dpr', 'ua')} if android else None,
        'android_checks': check_android(android) if android else None,
        'closing_after': {k: {
            'geometry_max_abs': (closing_after.get('android') if k == 'android' else closing_after.get('widths', {}).get(k, {})).get('closing_geometry_max_abs'),
            'row_max_abs': (closing_after.get('android') if k == 'android' else closing_after.get('widths', {}).get(k, {})).get('closing_row_max_abs'),
            'visible_frames': (closing_after.get('android') if k == 'android' else closing_after.get('widths', {}).get(k, {})).get('closing_visible_frames'),
            'max_region_any': (closing_after.get('android') if k == 'android' else closing_after.get('widths', {}).get(k, {})).get('closing_max_region_any'),
            'trigger_reflow': (closing_after.get('android') if k == 'android' else closing_after.get('widths', {}).get(k, {})).get('trigger_reflow'),
        } for k in (list((closing_after.get('widths') or {}).keys()) + (['android'] if closing_after.get('android') else []))} if closing_after else None,
        'closing_checks': check_closing(closing_after) if closing_after else None},
        'before': before_metrics(before) if before else None,
        'checks': checks,
    }
    (ev / 'raw/summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print(f"after checks: {len(checks)-len(failed)}/{len(checks)} passed")
    for c in failed:
        print('FAIL', c['name'], c['detail'])
    if before:
        print('before metrics written; sample:', json.dumps(summary['before'].get('390', {}), ensure_ascii=False)[:500])

if __name__ == '__main__':
    main()
