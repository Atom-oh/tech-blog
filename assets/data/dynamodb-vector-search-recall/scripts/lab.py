"""실험 스크립트가 함께 쓰는 설정. 환경 변수 WORKDIR, EXPECTED_ACCOUNT가 필요하다."""
import json, os, sys, time
from pathlib import Path
import boto3, numpy as np
from botocore.config import Config

REGION = os.environ.get("LAB_REGION", "ap-northeast-2")
TABLE, IDX_ALL, IDX_GRP = "re-20-articles", "all", "by-grp"
BUCKET, S3IDX, TAG = "re-20-vectors", "articles", {"Project": "tech-blog-re-20"}
WORK = Path(os.environ.get("WORKDIR", "."))
OUT = WORK / "out"


def clients(retries=0):
    """측정용은 재시도를 끈다. 실패를 숨기지 않고 세기 위해서다."""
    c = Config(region_name=REGION, retries={"total_max_attempts": retries + 1, "mode": "standard"}, max_pool_connections=32, tcp_keepalive=True)
    return boto3.client("dynamodb", config=c), boto3.client("s3vectors", config=c)


def check_account():
    want = os.environ.get("EXPECTED_ACCOUNT")
    got = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
    if not want or got != want: sys.exit("EXPECTED_ACCOUNT와 지금 계정이 다릅니다. 멈춥니다.")


def dec(x):
    """float32를 다시 읽었을 때 같은 값이 되는 가장 짧은 십진수로 쓴다."""
    return [str(v) for v in np.asarray(x, dtype=np.float32)]


def ddb_vec(x): return [{"N": s} for s in dec(x)]
def s3_vec(x): return {"float32": [float(s) for s in dec(x)]}
def load5(): return os.getloadavg()[0]


def append(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "a") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")


def now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def item(key, title, grp, topic, vec):
    return {"id": {"S": key}, "title": {"S": title}, "grp": {"S": grp}, "topic": {"S": topic}, "emb": {"L": ddb_vec(vec)}}
