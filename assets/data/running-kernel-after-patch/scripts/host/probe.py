"""Runs ON the prober. usage: probe.py <seconds> <out> <name>=<ip>...
One new HTTP connection per target every 0.1 s, 0.5 s time-out. Consecutive identical results are stored as one segment."""
import asyncio, json, sys, time

END, OUT = time.time() + float(sys.argv[1]), sys.argv[2]


async def get(ip):
    w = None
    try:
        async def go():
            nonlocal w
            r, w = await asyncio.open_connection(ip, 8080)
            w.write(b"GET / HTTP/1.0\r\n\r\n"); await w.drain(); return await r.read(-1)
        raw = await asyncio.wait_for(go(), .5)
        d = json.loads(raw.partition(b"\r\n\r\n")[2]); return ["ok", d["kernel"], d["boot_id"]]
    except Exception as e: return ["fail", type(e).__name__, ""]
    finally:
        if w: w.close()


async def target(name, ip, f):
    seg = None; nxt = time.time()
    while time.time() < END:
        t = time.time(); r = await get(ip)
        if seg and seg["r"] == r: seg["last"], seg["n"] = t, seg["n"] + 1
        else:
            if seg: f.write(json.dumps({"target": name, **seg}) + "\n"); f.flush()
            seg = {"r": r, "first": t, "last": t, "n": 1}
        nxt = max(nxt + .1, time.time() - .1); await asyncio.sleep(max(0, nxt - time.time()))
    f.write(json.dumps({"target": name, **seg}) + "\n"); f.flush()


async def main():
    with open(OUT, "w") as f: await asyncio.gather(*(target(*a.split("="), f) for a in sys.argv[3:]))
    open(OUT + ".done", "w").close()

asyncio.run(main())
