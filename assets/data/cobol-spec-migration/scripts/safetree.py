"""Files written by the agent are untrusted: accept only plain files and folders, never links."""
import os
import stat
from pathlib import Path


def check(root):
    """Raise if root, or anything below it, is a link or a special file. Returns root."""
    root = Path(root)
    todo = [root]
    while todo:
        p = todo.pop()
        mode = os.lstat(p).st_mode
        if stat.S_ISDIR(mode):
            todo += [Path(e.path) for e in os.scandir(p)]
        elif not stat.S_ISREG(mode):
            raise ValueError(f"not a plain file: {p}")
    return root


def read(path, limit=5_000_000):
    """Bytes of a plain file, None if it does not exist, b'?' for anything else (never equals a real output)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        return b"?"
    with os.fdopen(fd, "rb") as f:
        return f.read(limit) if stat.S_ISREG(os.fstat(fd).st_mode) else b"?"
