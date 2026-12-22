"""Five inotify strategies on the same ConfigMap volume. Raw events go to /shared/events.jsonl,
the level each strategy believes in goes to /shared/watch.jsonl. Runs as its own UID because
fs.inotify.max_user_instances is counted per user and root shares it with the kubelet."""
import ctypes, os, struct, threading, time
from common import log, read, serve

D, F = "/config-watch", "/config-watch/log_level"
BITS = {0x2: "MODIFY", 0x4: "ATTRIB", 0x8: "CLOSE_WRITE", 0x40: "MOVED_FROM", 0x80: "MOVED_TO", 0x100: "CREATE",
        0x200: "DELETE", 0x400: "DELETE_SELF", 0x800: "MOVE_SELF", 0x8000: "IGNORED", 0x40000000: "ISDIR"}
WRITES, ALL_BUT_READS = 0x2 | 0x8, 0x2 | 0x4 | 0x8 | 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800
libc = ctypes.CDLL("libc.so.6", use_errno=True)
state = {}


def events(fd):
    buf, off = os.read(fd, 65536), 0
    while off < len(buf):
        wd, mask, _, n = struct.unpack_from("iIII", buf, off)
        yield mask, buf[off + 16:off + 16 + n].rstrip(b"\0").decode()
        off += 16 + n


def check(ret):
    """Fail loudly: a watcher that silently never started would look like missed events."""
    if ret < 0:
        print("inotify:", os.strerror(ctypes.get_errno()), flush=True); os._exit(1)
    return ret


def watch(name, target, mask, wanted, rearm=False):
    """wanted(mask, filename) decides whether an event triggers a reload."""
    fd = check(libc.inotify_init1(0))
    arm = lambda: check(libc.inotify_add_watch(fd, target.encode(), mask))
    arm()
    state[name] = read(F)
    log("/shared/watch.jsonl", mode=name, level=state[name])
    while True:
        for m, fname in events(fd):
            names = [v for k, v in BITS.items() if m & k]
            log("/shared/events.jsonl", watcher=name, events=names, name=fname)
            if m & 0x8000 and rearm:                # IN_IGNORED: the kernel dropped the watch with the inode
                arm()
            if wanted(m, fname):
                new = read(F)
                if new != state[name]:
                    state[name] = new
                    log("/shared/watch.jsonl", mode=name, level=new)


STRATEGIES = {
    "file-write": (F, WRITES, lambda m, n: bool(m & WRITES)),             # reacts only to MODIFY and CLOSE_WRITE
    "file-once": (F, ALL_BUT_READS, lambda m, n: True),                # every event, never re-armed
    "file-rearm": (F, ALL_BUT_READS, lambda m, n: True, True),         # every event, re-armed after IGNORED
    "dir-filename": (D, ALL_BUT_READS, lambda m, n: n == "log_level"), # directory, filtered by file name
    "dir-data": (D, ALL_BUT_READS, lambda m, n: n == "..data" and bool(m & 0x80)),
}
for k, v in STRATEGIES.items():
    threading.Thread(target=watch, args=(k, *v), daemon=True).start()
serve(8006, lambda: {"mode": "watch", "pid": os.getpid(), "level": state})
while True:
    time.sleep(3600)
