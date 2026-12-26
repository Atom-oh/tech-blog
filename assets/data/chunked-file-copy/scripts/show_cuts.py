"""40KB짜리 파일의 맨 앞에 한 글자를 끼우면 조각의 이름이 어떻게 바뀌는지 보여 준다. AWS를 쓰지 않는다."""
import numpy as np

import chunks

before = np.random.default_rng(7).bytes(40_000)
after = b"!" + before
for method, head in (("fixed", "고정 크기(4KiB)"), ("content", "내용 기준(평균 4KiB 안팎)")):
    old, new = (chunks.split(d, method, 4096) for d in (before, after))
    known = {h for h, _, _ in old}
    print(head)
    print("  전:", *[h.hex()[:4] for h, _, _ in old])
    print("  후:", *[h.hex()[:4] + ("*" if h not in known else "") for h, _, _ in new])
