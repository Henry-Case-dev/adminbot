import asyncio, sys, logging
sys.path.insert(0, '/scratch/worktrees/b09e23f3a1543f6e/SHOP-RELEASE-2-58-379-2aa991357b13-3e4c0bd2')
from tests.support.r06_real_world import RealR06World
from tests.support.r06_personality_scenarios import run_all_scenarios
from services import shop_window_delivery as wd

orig = wd.deliver_owner
log = []
async def wrapper(*a, **kw):
    out = await orig(*a, **kw)
    if kw.get('purpose') == 'notice':
        log.append((kw.get('logical_window'), out.ok, out.reason, str(out.delivery.telegram_message_id if getattr(out,'delivery',None) else None)))
    return out
wd.deliver_owner = wrapper

async def main():
    async with RealR06World() as w:
        res = await run_all_scenarios(w, variants=('O','A','B'), include_cd=False, only={'P08'})
        for r in res:
            print('RES', r.scenario_id, r.variant, r.passed, [(c.name,c.ok,c.actual) for c in r.checks if not c.ok])
        print('NOTICE_LOG', log)
asyncio.run(main())
