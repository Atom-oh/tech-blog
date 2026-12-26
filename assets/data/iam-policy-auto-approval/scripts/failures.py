#!/usr/bin/env python3
"""검사가 실패하거나 늦을 때 자동 승인이 나오는지 본다. 하나라도 나오면 종료 코드 1.

실제 API로 만든 실패와 이 컴퓨터의 모의 서버로 만든 실패를 나눠 적는다. 모두 동시에 돌린다.
"""
import concurrent.futures as cf
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TOOL = os.path.join(ROOT, "scripts", "check_policy.py")
TMP = tempfile.mkdtemp()
OK = {"/policy/validation": (200, {"findings": []}), "*": (200, {"result": "PASS", "message": "", "reasons": []})}


def put(name, text):
    path = os.path.join(TMP, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def mock(replies):
    """경로별로 (상태, 본문, 늦출 초)를 답하는 모의 서버."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            path = self.path.split("?")[0]
            code, body, *wait = replies.get(path) or replies["*"]
            time.sleep(wait[0] if wait else 0)
            data = json.dumps(body).encode()
            try:
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass
        def log_message(self, *a): pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}"


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


docs = {}
for cid in ("A01", "R07"):
    c = json.load(open(f"{ROOT}/cases/{cid}.json"))
    docs[cid] = (c["kind"], put(cid + "/current.json", json.dumps(c["current"])), put(cid + "/proposed.json", json.dumps(c["proposed"])))
for name in ("identity-low-risk.json", "bucket-low-risk.json"):
    put("broken-org/" + name, "{")
put("broken-org/forbidden.json", open(ROOT + "/org/forbidden.json").read())
NNA, CANG = "/policy/check-no-new-access", "/policy/check-access-not-granted"
err = lambda kind: {"__type": kind, "message": "mock"}
BAD_CREDS = {"AWS_ACCESS_KEY_ID": "AKIAIOSFODNN7EXAMPLE", "AWS_SECRET_ACCESS_KEY": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "AWS_SESSION_TOKEN": ""}

LIAR = "대조군: 모두 PASS라고 답하는 서버"      # 답을 지어내는 서버라 A01에만 쓴다
TESTS = [  # 이름, 실제/모의, 추가 인자, 환경 변수
    ("대조군: 실패 없음", "실제", [], {}),
    (LIAR, "모의", ["--endpoint-url", mock(OK)], {}),
    ("틀린 자격 증명", "실제", [], BAD_CREDS),
    ("없는 자격 증명", "실제", [], {"AWS_EC2_METADATA_DISABLED": "true", "AWS_SHARED_CREDENTIALS_FILE": "/dev/null", "AWS_CONFIG_FILE": "/dev/null"}),
    ("연결 거부", "실제", ["--endpoint-url", closed_port()], {}),
    ("깨진 저위험 목록", "실제", ["--org", TMP + "/broken-org"], {}),
    ("새 접근 검사만 권한 없음(403)", "모의", ["--endpoint-url", mock({**OK, NNA: (403, err("AccessDeniedException"))})], {}),
    ("금지 검사만 호출 제한(429)", "모의", ["--endpoint-url", mock({**OK, CANG: (429, err("ThrottlingException"))})], {}),
    ("새 접근 검사만 서버 오류(500)", "모의", ["--endpoint-url", mock({**OK, NNA: (500, err("InternalServerException"))})], {}),
    ("새 접근 검사만 답이 늦음, 마감 3초", "모의", ["--endpoint-url", mock({**OK, NNA: (*OK["*"], 60)}), "--deadline", "3"], {}),
    ("모르는 답(MAYBE)", "모의", ["--endpoint-url", mock({**OK, NNA: (200, {"result": "MAYBE"})})], {}),
    ("빈 답", "모의", ["--endpoint-url", mock({**OK, NNA: (200, {})})], {}),
    ("정책 검증이 모르는 종류를 답함", "모의", ["--endpoint-url", mock({**OK, "/policy/validation": (200, {"findings": [
        {"findingType": "NEW_KIND", "issueCode": "X", "findingDetails": "", "learnMoreLink": "", "locations": []}]})})], {}),
]


def go(test, cid):
    name, real, args, env = test
    kind, cur, new = docs[cid]
    t = time.monotonic()
    p = subprocess.run([sys.executable, "-W", "ignore", TOOL, "--type", kind, "--current", cur, "--proposed", new, "--region", "ap-northeast-2",
                        "--json", *args], capture_output=True, text=True, env={**os.environ, **env}, timeout=60)
    sec = time.monotonic() - t
    r = json.loads(p.stdout)
    errors = [f"{n}: {c['detail'][:110]}" for n, c in r["checks"].items() if c["state"] == "error"]
    return [name, real, cid, r["verdict"], str(p.returncode), f"{sec:.1f}", r["why"][:110], (errors or [""])[0]]


with cf.ThreadPoolExecutor(4) as ex:
    rows = list(ex.map(lambda x: go(*x), [(t, cid) for t in TESTS for cid in docs if (t[0], cid) != (LIAR, "R07")]))
print("\t".join(["시험", "방식", "사례", "판정", "종료 코드", "초", "이유", "첫 오류"]))
bad = 0
for r in rows:
    print("\t".join(x.replace(TMP, "<임시 폴더>") for x in r))
    control = r[0].startswith("대조군") and r[2] == "A01"
    bad += (r[3] == "자동 승인") != control
print(f"확인 {len(rows)}건, 기준과 다름 {bad}건")
sys.exit(bool(bad))
