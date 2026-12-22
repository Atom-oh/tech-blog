"""Open-loop HTTP load with one new TCP connection per request, plus the action under test.
usage: load.py <none|rollout|reload> <new_level> <rps> <out>
Source ports are handed out in order over 10000-60999, so none is reused within conntrack's 120 s TIME_WAIT.
Random ephemeral ports made one busy client hit stale conntrack entries for deleted Pods and time out long after the rollout.
Runs at least 60 s, and until the old level has been absent for 15 s (limit 180 s)."""
import asyncio, collections, json, socket, sys, time
from common import SA, api_patch, log, mono, read, set_level

action, new, rps, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
ok, fails, bins = 0, [], collections.Counter()
last_old = first_new = None
WEB = socket.gethostbyname("web")                    # one DNS lookup, so DNS is not part of the test
t0 = mono()
try: port = int(read("/shared/port"))
except FileNotFoundError: port = 10000


def next_port():
    global port
    port = 10000 if port >= 60999 else port + 1
    return port


async def one():
    global ok, last_old, first_new
    start, writer = mono(), None
    try:
        async with asyncio.timeout(3):
            reader, writer = await asyncio.open_connection(WEB, 8080, local_addr=("0.0.0.0", next_port()))
            writer.write(b"GET / HTTP/1.1\r\nHost: web\r\nConnection: close\r\n\r\n"); await writer.drain()
            raw = await reader.read(-1)
        head, _, body = raw.partition(b"\r\n\r\n")
        if b" 200 " not in head.split(b"\r\n")[0] or not body:
            raise RuntimeError("bad or empty response")
        d = json.loads(body); ok += 1
        bins[(int(start - t0), d["pod"], d["level"])] += 1
        if d["level"] == new: first_new = first_new or start
        else: last_old = start
    except Exception as e:
        fails.append({"t": round(start - t0, 3), "after_ms": round((mono() - start) * 1000), "error": type(e).__name__, "detail": str(e)[:80]})
    finally:
        if writer: writer.close()


def act():
    ns = read(f"{SA}/namespace")
    done = set_level("web-config", new)[1]
    if action == "rollout":                         # what `kubectl rollout restart` patches
        api_patch(f"/apis/apps/v1/namespaces/{ns}/deployments/web",
                  {"spec": {"template": {"metadata": {"annotations": {"kubectl.kubernetes.io/restartedAt": time.strftime("%FT%TZ", time.gmtime())}}}}})
    return done


async def main():
    n, pending, done, acting = 0, set(), None, None
    while True:
        el = mono() - t0
        if el >= 10 and acting is None and action != "none":
            acting = asyncio.create_task(asyncio.to_thread(act))
        if acting and acting.done(): done = acting.result()
        settled = action == "none" or (first_new and mono() - max(last_old or 0, first_new) > 15)
        if (el >= 60 and settled) or el > 180: break
        n += 1
        t = asyncio.create_task(one()); pending.add(t); t.add_done_callback(pending.discard)
        await asyncio.sleep(max(0, t0 + n / rps - mono()))
    await asyncio.gather(*pending)
    rel = lambda x: None if x is None or done is None else round(x - done, 3)
    log(out, action=action, level=new, rps=rps, seconds=round(mono() - t0, 1), requests=n, ok=ok, failed=len(fails),
        action_at_s=None if done is None else round(done - t0, 3), first_new_after_s=rel(first_new), last_old_after_s=rel(last_old),
        failures=fails, per_second=[[*k, v] for k, v in sorted(bins.items())], wall=time.strftime("%FT%TZ", time.gmtime()))

asyncio.run(main())
open("/shared/port", "w").write(str(port))
open(out + ".done", "w").close()
