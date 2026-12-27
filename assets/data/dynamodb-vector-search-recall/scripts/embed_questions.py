"""사람이 쓴 질문(MIRACL)을 문단과 같은 모델(BAAI/bge-m3, MIT)로 임베딩한다. GPU 없이 돈다.

문단 20개도 다시 임베딩해 공개 데이터의 값과 비교한다. 코사인 유사도가 0.99에 못 미치면 멈춘다.
사용법: python -I embed_questions.py "$WORKDIR"
"""
import json, sys
from pathlib import Path
import numpy as np, torch
from transformers import AutoModel, AutoTokenizer

REV = "5617a9f61b028005a4858fdac845db406aefb181"
work = Path(sys.argv[1]); torch.set_num_threads(8)
tok = AutoTokenizer.from_pretrained("BAAI/bge-m3", revision=REV)
model = AutoModel.from_pretrained("BAAI/bge-m3", revision=REV).eval()


def embed(texts):
    out = []
    with torch.inference_mode():
        for i in range(0, len(texts), 32):
            b = tok(texts[i:i + 32], padding=True, truncation=True, max_length=8192, return_tensors="pt")
            v = model(**b).last_hidden_state[:, 0]
            out.append(torch.nn.functional.normalize(v, dim=1).float().numpy())
    return np.concatenate(out)


check = json.loads((work / "embed-check.json").read_text())
got = embed([c["title"] + "\n" + c["text"] for c in check])
ref = np.array([c["embedding"] for c in check], dtype=np.float32)
cos = (got * ref).sum(1) / np.linalg.norm(ref, axis=1)
print("공개 임베딩과의 코사인 유사도: 최소 %.5f, 중앙값 %.5f" % (cos.min(), np.median(cos)))
if np.median(cos) < 0.99: sys.exit("같은 방법으로 임베딩했다고 볼 수 없습니다")
rows = [l.split("\t") for l in (work / "data/miracl-en-dev.tsv").read_text().splitlines()]
np.save(work / "questions.npy", embed([r[1] for r in rows]))
(work / "questions.json").write_text(json.dumps([r[0] for r in rows]))
print(len(rows), "개 질문")
