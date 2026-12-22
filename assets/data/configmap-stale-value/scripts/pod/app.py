"""One reading method per container. usage: app.py <env|reopen|keepfd|subpath|startup> <port>
Each method answers "what is my log level now?" every 10 ms and logs the moment the answer changes."""
import os, signal, sys, time
from common import log, read, serve

mode, port = sys.argv[1], int(sys.argv[2])
PATH = "/config/log_level"

if mode == "env":
    level = lambda: os.environ["LOG_LEVEL"]
elif mode in ("reopen", "subpath"):                 # open -> read -> close, every time
    level = lambda: read(PATH)
elif mode == "keepfd":                              # open once, then lseek(0) + read forever
    fd = os.open(PATH, os.O_RDONLY)

    def level():
        os.lseek(fd, 0, os.SEEK_SET)
        return os.read(fd, 4096).decode().strip()
elif mode == "startup":                             # keep in memory, reload on SIGHUP
    memory = {"v": read(PATH)}
    signal.signal(signal.SIGHUP, lambda *_: memory.update(v=read(PATH)))
    level = lambda: memory["v"]

serve(port, lambda: {"mode": mode, "pid": os.getpid(), "level": level()})
last = None
while True:
    now = level()
    if now != last:
        log("/shared/app.jsonl", mode=mode, pid=os.getpid(), level=now)
        last = now
    time.sleep(0.01)
