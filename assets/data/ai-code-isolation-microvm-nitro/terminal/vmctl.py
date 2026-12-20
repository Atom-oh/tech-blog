"""Same timing as microvm/bench.py, for the recording. Prints shell assignments on stdout
(captured by eval, never shown) and the measured time on stderr."""
import sys, time
import boto3, requests
c = boto3.client("lambda-microvms", region_name="ap-northeast-1")
IMAGE = "arn:aws:lambda:ap-northeast-1:<ACCOUNT_ID>:microvm-image:tbri-probe"
ROLE = "arn:aws:iam::<ACCOUNT_ID>:role/tbri-microvm-exec-role"
def wait200(ep, tok):
    while True:
        try:
            if requests.get(f"https://{ep}/", headers={"X-aws-proxy-auth": tok}, timeout=5).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.05)
cmd = sys.argv[1]
if cmd == "run":
    t0 = time.time()
    r = c.run_microvm(imageIdentifier=IMAGE, imageVersion="1.0", executionRoleArn=ROLE,
                      idlePolicy={"maxIdleDurationSeconds": 600, "suspendedDurationSeconds": 600, "autoResumeEnabled": True})
    tok = c.create_microvm_auth_token(microvmIdentifier=r["microvmId"], expirationInMinutes=15,
                                      allowedPorts=[{"port": 8080}])["authToken"]["X-aws-proxy-auth"]
    wait200(r["endpoint"], tok)
    print(f"RunMicrovm 호출 → 첫 HTTP 200: {time.time() - t0:.2f}s  ({r['microvmId']})", file=sys.stderr)
    print(f"MID={r['microvmId']}; EP={r['endpoint']}; TOKEN='{tok}'")
elif cmd == "resume":
    mid, ep, tok = sys.argv[2:5]
    t0 = time.time(); c.resume_microvm(microvmIdentifier=mid); wait200(ep, tok)
    print(f"ResumeMicrovm 호출 → 첫 HTTP 200: {time.time() - t0:.2f}s", file=sys.stderr)
