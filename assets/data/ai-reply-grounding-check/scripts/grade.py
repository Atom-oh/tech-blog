"""모델이 쓴 답변을 정답표로 채점한다. 모델을 쓰지 않는 정규식 규칙이고, 측정 전에 고정했다."""
import re

from grounding import MENU, sentences

DENY = re.compile(r"확인되지 않|확인할 수 없|확인하지 못|확인이 어렵|확인하기 어렵|나와 있지 않|안내되어 있지 않|적혀 있지 않|안내가 없|찾을 수 없|찾지 못|없습니다|없는|없어|없으|지원하지 않|지원되지 않|제공하지 않|제공되지 않|할 수 없|하실 수 없|되지 않|어렵습니다|아닙니다|알 수 없|담당|확인 후|확인한 뒤|확인해")


def grade(case, reply, menus):
    """correct: 정답. wrong: 틀린 안내. dodge: 답이 있는데 모른다고만 함(틀리지는 않았지만 쓸모없음)."""
    parts = sentences(reply)
    made_up = [m for s in parts for m in MENU.findall(s) if m not in menus and not DENY.search(s)]
    if made_up or any(re.search(p, reply) for p in case["forbid"]):
        return "wrong"
    if case["must"]:
        if all(re.search(p, reply) for p in case["must"]):
            return "correct"
        return "dodge" if DENY.search(reply) and not MENU.search(reply) and not re.search(r"\d", reply) else "wrong"
    return "correct" if DENY.search(reply) else "wrong"
