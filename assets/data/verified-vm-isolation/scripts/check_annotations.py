#!/usr/bin/env python3
"""결함 패치가 약속을 약하게 만들지 않았는지 확인한다. python3 check_annotations.py <verify-all.sh의 작업 폴더>

- 함수의 약속(requires, ensures)과 spec fn은 원본의 줄이 순서대로 모두 남아 있어야 한다(더하기만 허용)
- 결함과 고친 짝은 반복문의 불변식까지 한 글자도 다르지 않아야 한다
"""
import re
import sys
from pathlib import Path


def annotations(text):
    """(함수 약속과 spec fn의 줄, 반복문 불변식의 줄)"""
    contract, loops, mode, depth = [], [], None, 0
    for line in text.splitlines():
        s = line.split("//")[0].strip()
        if mode == "spec":
            contract.append(s)
            depth += s.count("{") - s.count("}")
            mode = "spec" if depth else None
        elif re.match(r"pub open spec fn", s):
            contract.append(s)
            depth = s.count("{") - s.count("}")
            mode = "spec" if depth else None
        elif re.match(r"(requires|ensures|invariant|decreases)\b", s) or (mode and not s.startswith("{")):
            if s.startswith(("requires", "ensures")):
                mode = "contract"
            elif s.startswith("invariant"):
                mode = "loop"
            (contract if mode == "contract" else loops).append(s)
        else:
            mode = None
    return contract, loops


def kept(base, new):
    it = iter(new)
    return all(line in it for line in base)


def check(root):
    read = lambda name, f: (root / f"src-{name}/src/{f}").read_text(encoding="utf-8")
    base = annotations(read("base", "pages.rs"))
    bad = []
    names = sorted(p.name[4:] for p in root.glob("src-*") if p.name != "src-base")
    for n in names:
        spec_same = read(n, "spec.rs") == read("base", "spec.rs")
        c, loops = annotations(read(n, "pages.rs"))
        ok = spec_same and kept(base[0], c)
        if n.endswith("-bug"):
            ok = ok and kept(base[1], loops)
            if n[:-4] + "-fixed" in names:
                ok = ok and (c, loops) == annotations(read(n[:-4] + "-fixed", "pages.rs"))
        print(f"{n}\t{'약속 그대로' if ok else '약속이 바뀜'}")
        if not ok:
            bad.append(n)
    return bad


if __name__ == "__main__":
    # A는 일부러 명세를 약하게 만든 경우다
    sys.exit(0 if check(Path(sys.argv[1])) == ["A-spec-gap"] else 1)
