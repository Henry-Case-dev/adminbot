#!/usr/bin/env python3
"""Independent round-5 recheck probe for VMQ I-02 no-change QAN draws.

Runs the real production `NostalgiaWorker._pick_candidate` handler on temporary
SQLite with only the external random-source boundary scripted. Checks actual
consumer output (selected/order/content/year_lines/text/prompt), event truth,
single/deferred/denied, changed draws, and publication emitter behavior over
pool sizes 2/3/4/5.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path('/scratch/worktrees/b09e23f3a1543f6e/VMQ-INTEGRATE-2-58-384-e96fc46de6f1-300c3db9')
sys.path.insert(0, str(ROOT))

from services import mca_events, mca_exploration as mx, mca_random_source as mrs
from services import nostalgia_worker as nw
from services.database import DatabaseService


class ProbeSource:
    def __init__(self, *, u=0.0, source='quantum', provider='lfdr',
                 deferred=False, reason=None):
        self.u = float(u)
        self.source = source
        self.provider = provider
        self.deferred = deferred
        self.reason = reason
        self.calls = []

    async def draw_probability(self, **kwargs):
        self.calls.append(('prob', kwargs))
        if self.deferred:
            return mrs.DrawResult(
                value=None, deferred=True,
                reason=self.reason or 'provider_unavailable',
                source=self.source, selected_source=self.source,
                provider_id=self.provider, provider=self.provider,
                draw_id='p-r5')
        return mrs.DrawResult(
            value=self.u, source=self.source,
            selected_source='quantum' if self.source == 'quantum' else self.source,
            provider_id=self.provider, provider=self.provider,
            draw_id='p-r5', policy_version=kwargs.get('policy_version'))

    async def choose(self, primary, alternatives, **kwargs):
        return await mrs.ExplorationPolicy(self).choose(
            primary, alternatives, **kwargs)


def _episodes(pool_size, tag):
    out = []
    for i in range(pool_size):
        out.append({
            'year': 2017 + i,
            'topical': False,
            'start_ts': 1500000000 + i * 30000000,
            'end_ts': 1500000900 + i * 30000000,
            'year_start_ts': 1500000000 + i * 30000000,
            'year_end_ts': 1500000900 + i * 30000000,
            'rows': [{'message_key': f'{tag}-m{i}',
                      'timestamp': 1500000300 + i * 30000000,
                      'text': f'{tag}-msg-{i}', 'user_id': 1}],
            'weight_score': 1.0 + i * 0.5,
            'memory_ref': f'episode:{tag}-ep-{i}',
            'relevance': 0.45 + i * 0.1,
            'usage_stale': False,
            'messages': 1,
            'message_keys': [f'{tag}-m{i}'],
        })
    return out


async def _db(tmpdir, name):
    return DatabaseService(str(Path(tmpdir) / name))


async def _events(db, chat_id):
    await mca_events.flush_events(db)
    cur = await db.db.execute(
        'SELECT event_name,outcome,reason_code,stage,chat_id,entity_ids '
        'FROM mca_events WHERE chat_id=? ORDER BY id', (int(chat_id),))
    out = []
    for row in await cur.fetchall():
        d = dict(row)
        try:
            ent = json.loads(d.get('entity_ids') or '{}')
        except Exception:
            ent = {}
        if not isinstance(ent, dict):
            ent = {}
        if ent.get('purpose') != mx.PURPOSE_MEMORY_RECALL:
            continue
        out.append({
            'event_name': d.get('event_name'),
            'outcome': d.get('outcome'),
            'reason': d.get('reason_code'),
            'stage': ent.get('influence_stage'),
            'chosen': ent.get('chosen_focus_ref'),
            'baseline': ent.get('baseline_focus_ref'),
            'selection_changed': ent.get('selection_changed'),
            'decision_delivered': ent.get('decision_delivered'),
            'published_or_persisted': ent.get('published_or_persisted'),
            'applied_focus_ref': ent.get('applied_focus_ref'),
            'evidence_count': ent.get('evidence_count'),
            'persisted_refs': ent.get('persisted_refs'),
            'actual_source': ent.get('actual_source'),
            'actual_provider': ent.get('actual_provider'),
            'fallback': ent.get('fallback_reason'),
        })
    return out


def _norm_output(cand):
    if not cand:
        return None
    eps = []
    for ep in cand.get('episodes') or []:
        eps.append({
            k: ep.get(k) for k in
            ('memory_ref', 'year', 'lines', 'start_date', 'end_date',
             'slot', 'weight_score', 'relevance', 'topical', 'messages')
        })
    prompt = ''
    try:
        prompt = nw.build_nostalgia_user(
            cand.get('year_lines') or [], cand.get('golden_lines') or [],
            episodes=cand.get('episodes') or [], context_lines=[])
    except Exception:
        prompt = ''
    return {
        'shown_refs': [e.get('memory_ref') for e in eps],
        'episodes': eps,
        'year_lines': cand.get('year_lines'),
        'text': cand.get('text'),
        'prompt': prompt,
        'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest()
        if prompt else None,
    }


async def run_case(tmpdir, *, label, pool_size, chat_id, u=0.0,
                   source='quantum', provider='lfdr', deferred=False,
                   allowed=True, tag='r5', persist_after=False):
    db = await _db(tmpdir, f'{label}.db')
    await db.initialize()
    mca_events.reset_pending()
    old_get, old_allowed = mx.get_source, mx.exploration_allowed
    src = ProbeSource(u=u, source=source, provider=provider,
                      deferred=deferred,
                      reason='provider_unavailable' if deferred else None)
    mx.get_source = lambda db=None: src

    async def _allowed(*a, **k):
        return (True, None) if allowed else (False, 'disabled_for_probe')
    mx.exploration_allowed = _allowed
    try:
        eps = _episodes(pool_size, tag)
        worker = nw.NostalgiaWorker(db, memory=None, store=None,
                                    llm=None, bot=None, bot_id=1)

        async def _told(*a, **k):
            return []

        async def _recent(*a, **k):
            return [], []

        async def _sem(*a, **k):
            return [dict(e) for e in eps], len(eps), None

        async def _them(*a, **k):
            return [], None

        async def _cal(*a, **k):
            return []

        async def _golden(*a, **k):
            return []

        async def _names(*a, **k):
            return {}
        worker._told_identities = _told
        worker._recent_context = _recent
        worker._semantic_episodes = _sem
        worker._thematic_episodes = _them
        worker._calendar_episodes = _cal
        worker._golden_rows = _golden
        worker._display_names = _names
        worker._episode_lines = lambda ep, names, tz: [
            f"r5line:{ep.get('memory_ref')}:y{ep.get('year')}"]
        cand, info = await worker._pick_candidate(chat_id, int(time.time()))
        evs = await _events(db, chat_id)
        direction = dict(info.get('direction') or {})
        out = {
            'label': label,
            'pool_size': pool_size,
            'u': u,
            'deferred': deferred,
            'allowed': allowed,
            'source': source,
            'shown_refs': _norm_output(cand)['shown_refs'],
            'year_lines': (cand or {}).get('year_lines'),
            'text': (cand or {}).get('text'),
            'prompt_sha256': _norm_output(cand)['prompt_sha256'],
            'output': _norm_output(cand),
            'direction': {
                k: direction.get(k) for k in (
                    'index', 'u', 'baseline_focus_ref', 'chosen_focus_ref',
                    'deterministic_reference_choice', 'selection_changed',
                    'decision_delivered', 'applied', 'applied_focus_ref',
                    'deferred', 'reason', 'operation_id', 'source',
                    'provider', 'fallback_reason')
            },
            'cand_influence': dict((cand or {}).get('_qan_influence') or {}),
            'events': evs,
            'calls': [c[0] for c in src.calls],
            'info_keys_has_direction': 'direction' in info,
        }
        if persist_after:
            before_pending = mca_events.pending_size()
            worker._emit_qan_persisted(chat_id, cand or {})
            out['pending_after_emit'] = mca_events.pending_size()
            out['pending_before_emit'] = before_pending
            evs2 = await _events(db, chat_id)
            out['events_after_emit'] = evs2
        return out
    finally:
        mx.get_source, mx.exploration_allowed = old_get, old_allowed
        await db.close()
        mca_events.reset_pending()


async def main():
    out = {}
    with tempfile.TemporaryDirectory(prefix='vmq-r5-', dir='/tmp/opencode') as td:
        pool_results = {}
        for size in (2, 3, 4, 5):
            tag = f'r5-s{size}'
            ctrl = await run_case(
                td, label=f's{size}-control', pool_size=size,
                chat_id=-700 - size, allowed=False, tag=tag)
            base0 = await run_case(
                td, label=f's{size}-base0', pool_size=size,
                chat_id=-700 - size, u=0.0, tag=tag, persist_after=True)
            base001 = await run_case(
                td, label=f's{size}-base001', pool_size=size,
                chat_id=-700 - size, u=0.001, tag=tag, persist_after=True)
            changed = await run_case(
                td, label=f's{size}-changed99', pool_size=size,
                chat_id=-700 - size, u=0.99, tag=tag,
                persist_after=True)
            baseline_same = all(
                base['output'] == ctrl['output']
                for base in (base0, base001))
            no_decision = all(
                not any(e['stage'] in ('decision_delivered', 'published')
                        or e['decision_delivered'] is True
                        or e['published_or_persisted'] is True
                        for e in base['events'])
                for base in (base0, base001))
            no_direction_persist = all(
                base['pending_after_emit'] == 0
                and not any(e['stage'] == 'published'
                            for e in base['events_after_emit'])
                for base in (base0, base001))
            changed_refs = changed['shown_refs'] != base0['shown_refs']
            changed_cmp = (
                changed_refs
                and changed['year_lines'] != base0['year_lines']
                and changed['text'] != base0['text']
                and changed['prompt_sha256'] != base0['prompt_sha256']
                and changed['direction'].get('selection_changed') is True
                and changed['direction'].get('decision_delivered') is True
                and changed['cand_influence'].get(
                    'decision_delivered') is True
            )
            ev_changed = changed['events']
            stages = [e['stage'] for e in ev_changed
                      if e['stage'] in ('selected', 'decision_delivered')]
            selected_truth = any(
                e['stage'] == 'selected'
                and e['selection_changed'] is True
                and e['decision_delivered'] is False
                for e in ev_changed)
            decision_truth = any(
                e['stage'] == 'decision_delivered'
                and e['selection_changed'] is True
                and e['decision_delivered'] is True
                and e['chosen'] == changed['shown_refs'][0]
                for e in ev_changed)
            no_publish_before_emit = not any(
                e['stage'] == 'published'
                for e in ev_changed)
            published_truth = any(
                e['stage'] == 'published'
                and e['decision_delivered'] is True
                and e['published_or_persisted'] is True
                for e in changed['events_after_emit'])
            pool_results[str(size)] = {
                'control': ctrl['shown_refs'],
                'base0_same_as_control': base0['output'] == ctrl['output'],
                'base001_same_as_control': base001['output'] == ctrl['output'],
                'baseline_same': baseline_same,
                'base0_direction': base0['direction'],
                'base001_direction': base001['direction'],
                'base0_selection_changed': base0['direction'].get(
                    'selection_changed'),
                'base0_decision_delivered': base0['direction'].get(
                    'decision_delivered'),
                'base001_selection_changed': base001['direction'].get(
                    'selection_changed'),
                'base001_decision_delivered': base001['direction'].get(
                    'decision_delivered'),
                'base_events': [base0['events'], base001['events']],
                'no_decision_or_published': no_decision,
                'emit_after_nochange_no_event': no_direction_persist,
                'changed_refs': changed['shown_refs'],
                'changed_selection_changed': changed['direction'].get(
                    'selection_changed'),
                'changed_decision_delivered': changed['direction'].get(
                    'decision_delivered'),
                'changed_output_diff': changed_cmp,
                'changed_stages': stages,
                'changed_selected_truth': selected_truth,
                'changed_decision_truth': decision_truth,
                'changed_no_publish_before_emit': no_publish_before_emit,
                'changed_published_truth': published_truth,
                'changed_events': ev_changed,
                'changed_events_after_emit': changed['events_after_emit'],
            }

        # Single eligible episode, deferred, denied/disabled and PRNG changed.
        single = await run_case(
            td, label='single', pool_size=1, chat_id=-801, u=0.99,
            tag='r5-single', persist_after=True)
        deferred = await run_case(
            td, label='deferred', pool_size=4, chat_id=-802, u=0.99,
            deferred=True, tag='r5-def', persist_after=True)
        denied = await run_case(
            td, label='denied', pool_size=4, chat_id=-803, u=0.99,
            allowed=False, tag='r5-den', persist_after=True)
        prng_change = await run_case(
            td, label='prng-change', pool_size=5, chat_id=-804, u=0.99,
            source='pseudorandom', provider='local_prng', tag='r5-prng',
            persist_after=True)
        prng_nochange = await run_case(
            td, label='prng-nochange', pool_size=4, chat_id=-805, u=0.0,
            source='pseudorandom', provider='local_prng', tag='r5-prng0')

        out = {
            'pools': pool_results,
            'single': {
                'shown_refs': single['shown_refs'],
                'events': single['events'],
                'direction_present': single['info_keys_has_direction'],
                'cand_influence': single['cand_influence'],
                'pending_after_emit': single['pending_after_emit'],
                'events_after_emit': single['events_after_emit'],
            },
            'deferred': {
                'shown_refs': deferred['shown_refs'],
                'direction': deferred['direction'],
                'events': deferred['events'],
                'cand_influence': deferred['cand_influence'],
                'pending_after_emit': deferred['pending_after_emit'],
                'events_after_emit': deferred['events_after_emit'],
            },
            'denied': {
                'shown_refs': denied['shown_refs'],
                'events': denied['events'],
                'direction_present': denied['info_keys_has_direction'],
                'cand_influence': denied['cand_influence'],
                'pending_after_emit': denied['pending_after_emit'],
            },
            'prng_change': {
                'shown_refs': prng_change['shown_refs'],
                'direction': prng_change['direction'],
                'events': prng_change['events'],
                'selection_changed': prng_change['direction'].get(
                    'selection_changed'),
                'decision_delivered': prng_change['direction'].get(
                    'decision_delivered'),
                'actual_source': prng_change['direction'].get('source'),
                'actual_provider': prng_change['direction'].get('provider'),
                'events_after_emit': prng_change['events_after_emit'],
            },
            'prng_nochange': {
                'shown_refs': prng_nochange['shown_refs'],
                'direction': prng_nochange['direction'],
                'events': prng_nochange['events'],
                'selection_changed': prng_nochange['direction'].get(
                    'selection_changed'),
                'decision_delivered': prng_nochange['direction'].get(
                    'decision_delivered'),
                'actual_source': prng_nochange['direction'].get('source'),
            },
        }
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == '__main__':
    asyncio.run(main())
