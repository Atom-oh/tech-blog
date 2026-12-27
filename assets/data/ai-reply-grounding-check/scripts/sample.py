"""직접 읽을 표본 120개를 고른다. 모델 2개 × 조건 3개마다 20개. 규칙의 판정은 보여 주지 않는다."""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rows = [json.loads(x) for x in (ROOT / "measured/drafts.jsonl").read_text().splitlines()]
rows.sort(key=lambda r: (r["model"], r["prompt"], r["rep"], r["id"]))
rng, picked = random.Random(34), []
for m in ("haiku", "opus"):
    for p in ("none", "manual", "strict"):
        picked += rng.sample([r for r in rows if (r["model"], r["prompt"]) == (m, p)], 20)
if __name__ == "__main__":
    for i, r in enumerate(picked):
        print(i, r["model"], r["prompt"], r["rep"], r["id"], "|", r["reply"].replace("\n", " "))
