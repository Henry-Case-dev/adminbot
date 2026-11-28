import asyncio, math, time
from services import summary_memory as sm

def vec(seed, dim):
    return [math.sin((seed+1)*0.37 + i*0.11) for i in range(dim)]

N, LIMIT, DIM = 1200, 60, 48
sims = [(i, 1.0 - i/N, vec(i, DIM)) for i in range(N)]

def sync_ids():
    return list(sm._mmr_select(list(sims), LIMIT, 0.7))

async def measure(coro):
    loop = asyncio.get_running_loop(); ticks = 0
    task = asyncio.create_task(coro)
    while not task.done():
        await asyncio.sleep(0.005); ticks += 1
    return ticks, await task

async def main():
    t0 = time.perf_counter(); sync = sync_ids(); dur = time.perf_counter()-t0
    print(f"SYNC    | dur={dur:.2f}s | n={len(sync)} | first={sync[:5]}")
    t0 = time.perf_counter()
    ticks, off = await measure(sm._mmr_select_offloop(list(sims), LIMIT, 0.7, timeout=60.0))
    dur = time.perf_counter()-t0
    print(f"OFFLOOP | dur={dur:.2f}s | ticks={ticks} | identical={off==sync}")
    stats = {}
    rel_order = [it for it, _r, _v in sorted(sims, key=lambda s: s[1], reverse=True)[:LIMIT]]
    t0 = time.perf_counter()
    ticks2, part = await measure(sm._mmr_select_offloop(list(sims), LIMIT, 0.7, stats=stats, timeout=0.01))
    dur = time.perf_counter()-t0
    print(f"BUDGET  | dur={dur:.3f}s | ticks={ticks2} | n={len(part)} | partial_by_rel={part==rel_order} | stats={stats}")
    ticks3, _ = await measure(asyncio.to_thread(lambda: None) if False else _inline())
    print(f"INLINE  | ticks={ticks3} (loop blocked by sync MMR)")

async def _inline():
    return sync_ids()

asyncio.run(main())