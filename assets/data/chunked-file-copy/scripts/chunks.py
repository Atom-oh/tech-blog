"""파일을 조각으로 나누는 두 가지 방법. AWS를 쓰지 않는다.

  fixed    앞에서부터 같은 크기로 자른다
  content  최근 32바이트의 해시가 아주 작은 자리에서 자른다(FastCDC의 생각을 numpy로 옮긴 것)
"""
import hashlib, os
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor

import numpy as np

# 바이트 값마다 정해 둔 난수. 이 표가 바뀌면 자르는 자리도 바뀌므로 고정한다.
GEAR = np.frombuffer(b"".join(hashlib.sha256(b"re-33 gear %d" % i).digest()[:4] for i in range(256)), "<u4")
BLOCK = 4 << 20


def rolling(block):
    """자리마다 최근 32바이트의 해시. h = (h << 1) + GEAR[b]를 한 바이트씩 도는 것과 값이 같다."""
    h = GEAR[block]
    for s in (1, 2, 4, 8, 16):
        h[s:] += h[:-s] << np.uint32(s)
    return h


def candidates(data, limit):
    """해시가 limit보다 작은 자리(그 바이트 바로 뒤)와 해시 값."""
    a = np.frombuffer(data, np.uint8)

    def scan(at):
        lead = min(at, 31)                      # 앞 블록의 31바이트를 겹쳐 읽어 경계에서도 값이 같게
        h = rolling(a[at - lead:at + BLOCK])[lead:]
        hit = np.flatnonzero(h < limit)
        return hit + at + 1, h[hit]

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        parts = list(pool.map(scan, range(0, len(a), BLOCK)))
    if not parts:
        return np.empty(0, np.int64), np.empty(0, np.uint32)
    return np.concatenate([p for p, _ in parts]), np.concatenate([h for _, h in parts])


def content(data, avg, found=None):
    """자를 자리의 목록. 최소 avg/4, 최대 avg*4. avg는 2의 거듭제곱."""
    n, low, high = len(data), avg // 4, avg * 4
    loose = (1 << 32) // avg * 4                # 기대 크기를 지나면 쉽게 자르고
    strict = (1 << 32) // avg // 4              # 지나기 전에는 어렵게 자른다
    where, h = candidates(data, loose) if found is None else found
    easy, hard = where[h < loose].tolist(), where[h < strict].tolist()
    cuts, start = [0], 0
    while n - start > low:
        i = bisect_left(hard, start + low)
        if i < len(hard) and hard[i] < start + avg:
            start = hard[i]
        else:
            i = bisect_left(easy, start + avg)
            start = min(easy[i] if i < len(easy) else n, start + high, n)
        cuts.append(start)
    if start < n or n == 0:
        cuts.append(n)
    return cuts


def fixed(data, avg):
    return list(range(0, max(len(data), 1), avg)) + [len(data)]


def split(data, method, avg):
    """[(해시, 시작, 길이)]. 해시가 조각의 이름이다."""
    cuts = content(data, avg) if method == "content" else fixed(data, avg)
    return name(data, cuts)


def name(data, cuts):
    view, pairs = memoryview(data), list(zip(cuts, cuts[1:]))

    def some(part):
        return [(hashlib.sha256(view[a:b]).digest(), a, b - a) for a, b in part]

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        groups = pool.map(some, [pairs[i:i + 256] for i in range(0, len(pairs), 256)])
        return [c for g in groups for c in g]
