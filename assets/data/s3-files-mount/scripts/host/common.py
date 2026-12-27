import json, os, re, subprocess, time

import boto3
from botocore.config import Config

M, BUCKET, FS = "/mnt/s3files", os.environ["BUCKET"], os.environ["FS"]
REGION = "ap-northeast-2"
s3 = boto3.client("s3", region_name=REGION, config=Config(max_pool_connections=32, tcp_keepalive=True))


def sh(c):
    return subprocess.run(c, shell=True, check=True, capture_output=True, text=True).stdout


def out(**r):
    print(json.dumps(r, ensure_ascii=False), flush=True)


def drop():
    """운영체제가 메모리에 들고 있는 파일 내용(페이지 캐시)과 이름표(dentry, inode)를 모두 버린다."""
    os.sync()
    with open("/proc/sys/vm/drop_caches", "w") as f:
        f.write("3")


def counters_up():
    """받은 바이트를 보낸 곳별로 센다: 마운트 대상(NFS 2049)과 S3(관리형 프리픽스 목록의 주소, 443)."""
    ec2 = boto3.client("ec2", region_name=REGION)
    pl = ec2.describe_managed_prefix_lists(Filters=[{"Name": "prefix-list-name", "Values": [f"com.amazonaws.{REGION}.s3"]}])["PrefixLists"][0]["PrefixListId"]
    cidr = ", ".join(x["Cidr"] for x in ec2.get_managed_prefix_list_entries(PrefixListId=pl)["Entries"])
    subprocess.run("nft delete table inet lab", shell=True, capture_output=True)
    rules = f"""table inet lab {{
  chain in {{
    type filter hook input priority 0; policy accept;
    iifname != "lo" tcp sport 2049 counter
    ip saddr {{ {cidr} }} tcp sport 443 counter
  }}
}}
"""
    subprocess.run(["nft", "-f", "-"], input=rules, text=True, check=True)


def counters():
    b = [int(x) for x in re.findall(r"bytes (\d+)", sh("nft list table inet lab"))]
    return {"nfs": b[0], "s3": b[1]}


def measured(fn):
    """fn을 실행한 시간과, 그동안 어디서 몇 바이트가 왔는지. 백그라운드로 끌어오는 양은 서버끼리 옮겨서 여기 잡히지 않는다."""
    a, t = counters(), time.perf_counter()
    n = fn()
    sec = time.perf_counter() - t
    b = counters()
    return {"sec": sec, "bytes": n, "from_nfs": b["nfs"] - a["nfs"], "from_s3": b["s3"] - a["s3"]}


def read_all(path, buf=1 << 20):
    n = 0
    with open(path, "rb", buffering=0) as f:
        while b := f.read(buf):
            n += len(b)
    return n


def get_all(key):
    n = 0
    for b in s3.get_object(Bucket=BUCKET, Key=key)["Body"].iter_chunks(1 << 20):
        n += len(b)
    return n


def head(key):
    try:
        return s3.head_object(Bucket=BUCKET, Key=key)
    except s3.exceptions.ClientError as e:
        if e.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
            return None
        raise


def versions(key):
    r = s3.list_object_versions(Bucket=BUCKET, Prefix=key)
    return [v for v in r.get("Versions", []) if v["Key"] == key], [v for v in r.get("DeleteMarkers", []) if v["Key"] == key]
