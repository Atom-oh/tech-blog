"""AWS 없이 센다: 고친 뒤 새로 생기는 조각의 수와 바이트.  measure_diff.py edits|spread|opaque|tar <a> <b>"""
import gzip, hashlib, json, os, subprocess, sys

import numpy as np

import chunks, store

GIB, KIB = 1 << 30, 1 << 10
SIZES = [16 * KIB, 64 * KIB, 256 * KIB, 1024 * KIB, 4096 * KIB]


def edit(data, kind, where, rng):
    """1KiB를 덮어쓰거나 끼워 넣는다. 가운데는 40~60% 사이의 아무 자리."""
    n = len(data)
    at = {"front": 0, "middle": int(rng.integers(int(n * .4), int(n * .6))), "end": n if kind == "insert" else n - KIB}[where]
    return data[:at] + rng.bytes(KIB) + data[at + (KIB if kind == "overwrite" else 0):], at


def levels(data, method, avg, found=None):
    cuts = chunks.content(data, avg, found) if method == "content" else chunks.fixed(data, avg)
    out = [chunks.name(data, cuts)]
    while len(out[-1]) > 1:
        listing = store.pack(out[-1])
        out.append(chunks.name(listing, [0, len(listing)]) if len(listing) <= avg else chunks.split(listing, method, avg))
    return out


def fresh(new, old):
    known = {h for level in old for h, _, _ in level}
    got = [{h: s for h, _, s in level if h not in known} for level in new]
    return {"chunks": len(got[0]), "chunk_bytes": sum(got[0].values()), "lists": sum(map(len, got[1:])),
            "list_bytes": sum(sum(g.values()) for g in got[1:]), "total_chunks": len(new[0]), "flat_list_bytes": len(new[0]) * store.ENTRY.size}


def find(data):
    return chunks.candidates(data, (1 << 32) // SIZES[0] * 4)


def say(**row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


def edits(trials=20):
    rng = np.random.default_rng(33)
    base = rng.bytes(GIB)
    seen = find(base)
    old = {(m, a): levels(base, m, a, seen) for m in ("fixed", "content") for a in SIZES}
    for (m, a), v in old.items():
        size = [s for _, _, s in v[0]]
        say(test="base", method=m, avg=a, chunks=len(size), lists=sum(map(len, v[1:])), mean=float(np.mean(size)), at_max=size.count(4 * a))
    for t in range(trials):
        for kind in ("overwrite", "insert"):
            for where in ("front", "middle", "end"):
                data, at = edit(base, kind, where, rng)
                seen = find(data)
                for m, a in old:
                    say(test="edit", trial=t, kind=kind, where=where, at=at, method=m, avg=a, **fresh(levels(data, m, a, seen), old[m, a]))


def spread(trials=5):
    rng = np.random.default_rng(34)
    base = rng.bytes(GIB)
    old = {a: levels(base, "content", a) for a in SIZES}
    for t in range(trials):
        for n in (1, 10, 100, 1000, 10000):
            data = np.frombuffer(base, np.uint8).copy()
            for at in rng.integers(0, GIB - KIB, n):
                data[at:at + KIB] = np.frombuffer(rng.bytes(KIB), np.uint8)
            data = data.tobytes()
            for a in SIZES:
                say(test="spread", trial=t, edits=n, avg=a, **fresh(levels(data, "content", a), old[a]))


def opaque(trials=5):
    """압축되는 가짜 로그 256MiB의 10% 자리에 1KiB를 끼워 넣는다."""
    rng = np.random.default_rng(35)
    n = 256 << 20
    words = [w.encode() for w in "asset texture mesh audio level script build cook check publish region player ok retry warn".split()]
    picks, ids = rng.integers(0, len(words), (4000000, 8)), rng.integers(0, 1 << 40, 4000000)
    base = b"".join(b"%012d %s id=%010x\n" % (i, b" ".join([words[j] for j in p]), k) for i, (p, k) in enumerate(zip(picks.tolist(), ids.tolist())))
    base = (base * (n // len(base) + 1))[:n]

    def squeeze(d):
        return gzip.compress(d, 6, mtime=0)

    def lock(d):                                # 암호는 같고 소금(salt)은 매번 새로 뽑힌다
        return subprocess.run(["openssl", "enc", "-aes-256-ctr", "-pbkdf2", "-pass", "pass:re-33"], input=d, stdout=subprocess.PIPE, check=True).stdout

    ways = {"plain": lambda d: d, "gzip-then-chunk": squeeze, "encrypt-then-chunk": lock}
    old = {w: levels(f(base), "content", 65536) for w, f in ways.items()}
    for t in range(trials):
        at = n // 10 + int(rng.integers(0, 1 << 20))
        data = base[:at] + rng.bytes(KIB) + base[at:]
        for w, f in ways.items():
            body = f(data)
            say(test="opaque", trial=t, way=w, size=len(body), **fresh(levels(body, "content", 65536), old[w]))
        known = {h for h, _, _ in old["plain"][0]}
        parts = {h: (a, s) for h, a, s in levels(data, "content", 65536)[0]}
        packed = {h: len(squeeze(data[a:a + s])) for h, (a, s) in parts.items()}
        say(test="opaque", trial=t, way="chunk-then-gzip", size=sum(packed.values()), chunks=sum(h not in known for h in parts),
            chunk_bytes=sum(v for h, v in packed.items() if h not in known), total_chunks=len(parts))


def tar(a, b):
    """공개 파일의 두 판을 비교한다."""
    a_data, b_data = open(a, "rb").read(), open(b, "rb").read()
    for avg in SIZES[:3]:
        say(test="tar", old=os.path.basename(a), new=os.path.basename(b), size=len(b_data), avg=avg, sha256=hashlib.sha256(b_data).hexdigest(),
            **fresh(levels(b_data, "content", avg), levels(a_data, "content", avg)))


if __name__ == "__main__":
    {"edits": edits, "spread": spread, "opaque": opaque, "tar": tar}[sys.argv[1]](*sys.argv[2:])
