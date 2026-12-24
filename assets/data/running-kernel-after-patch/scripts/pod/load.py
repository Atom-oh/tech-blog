"""Steady open-loop load. usage: load.py <rps per service> <out> <service>...   Stops when /tmp/stop appears.
New TCP connection per request, 1 s time-out. Every failure is one line; successes are counted per (service, Pod, kernel) and second range."""
import asyncio, json, os, socket, sys, time

RPS, OUT, NAMES = float(sys.argv[1]), sys.argv[2], sys.argv[3:]
seen, f = {}, open(OUT, "w")


async def one(name, ip):
    t, w = time.time(), None
    try:
        async with asyncio.timeout(1):
            r, w = await asyncio.open_connection(ip, 8080)
            w.write(b"GET / HTTP/1.0\r\n\r\n"); await w.drain(); raw = await r.read(-1)
        d = json.loads(raw.partition(b"\r\n\r\n")[2]); k = (name, d["pod"], d["python"], d["kernel"], d["boot_id"])
        s = seen.setdefault(k, {"first": t, "last": t, "n": 0}); s["n"] += 1; s["first"] = min(s["first"], t); s["last"] = max(s["last"], t)
    except Exception as e: f.write(json.dumps({"kind": "fail", "service": name, "t": t, "after_ms": round((time.time() - t) * 1000), "error": type(e).__name__}) + "\n"); f.flush()
    finally:
        if w: w.close()


async def main():
    ips = {n: socket.gethostbyname(n) for n in NAMES}; t0, n, tasks = time.time(), 0, set()
    while not os.path.exists("/tmp/stop"):
        for name, ip in ips.items(): x = asyncio.create_task(one(name, ip)); tasks.add(x); x.add_done_callback(tasks.discard)
        n += 1; await asyncio.sleep(max(0, t0 + n / RPS - time.time()))
    await asyncio.gather(*tasks)
    f.write(json.dumps({"kind": "total", "rps": RPS, "requests_per_service": n, "start": t0, "end": time.time()}) + "\n")
    for k, s in seen.items(): f.write(json.dumps({"kind": "ok", **dict(zip(("service", "pod", "python", "kernel", "boot_id"), k)), **s}) + "\n")
    f.close(); open(OUT + ".done", "w").close(); await asyncio.sleep(3600)

asyncio.run(main())
