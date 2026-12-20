"""Lambda MicroVMs start / suspend / resume / state probe. Client runs in Seoul, MicroVMs in Tokyo.

Timing definitions (all wall clock on the client, time.time()):
  start_to_first_200 : RunMicrovm call sent -> first HTTP 200 from the endpoint
  run_api            : RunMicrovm call sent -> API response received
  token_api          : CreateMicrovmAuthToken round trip
  resume_to_first_200: ResumeMicrovm call sent (state already SUSPENDED) -> first HTTP 200
  auto_resume_request: one GET sent to a SUSPENDED MicroVM (autoResumeEnabled) -> its response
  fresh_get          : a GET over a new TLS connection to a RUNNING MicroVM (network baseline)
Auth tokens are never written to disk.
"""
import json, os, statistics, sys, time
import boto3, requests

REGION = "ap-northeast-1"
IMAGE = "arn:aws:lambda:ap-northeast-1:<ACCOUNT_ID>:microvm-image:tbri-probe"
EXEC_ROLE = "arn:aws:iam::<ACCOUNT_ID>:role/tbri-microvm-exec-role"
c = boto3.client("lambda-microvms", region_name=REGION)


def now():
    return time.time()


def get(url, tok, timeout=10):
    return requests.get(url, headers={"X-aws-proxy-auth": tok}, timeout=timeout)


def poll_200(url, tok, deadline=120):
    t_end = now() + deadline
    errors = []
    while now() < t_end:
        try:
            r = get(url, tok, timeout=5)
            if r.status_code == 200:
                return now(), r.json(), errors
            errors.append(f"http {r.status_code}")
        except requests.RequestException as e:
            errors.append(type(e).__name__)
        time.sleep(0.05)
    raise TimeoutError(errors[-5:])


def wait_state(mid, want, deadline=180):
    t_end = now() + deadline
    seen = []
    while now() < t_end:
        s = c.get_microvm(microvmIdentifier=mid)["state"]
        if not seen or seen[-1][0] != s:
            seen.append((s, now()))
        if s == want:
            return now(), seen
        time.sleep(0.5)
    raise TimeoutError(seen)


def token(mid):
    t = now()
    tok = c.create_microvm_auth_token(microvmIdentifier=mid, expirationInMinutes=30,
                                      allowedPorts=[{"port": 8080}])["authToken"]["X-aws-proxy-auth"]
    return tok, now() - t


def trial(i):
    rec = {"trial": i}
    t0 = now()
    r = c.run_microvm(imageIdentifier=IMAGE, imageVersion="1.0", executionRoleArn=EXEC_ROLE,
                      idlePolicy={"maxIdleDurationSeconds": 600, "suspendedDurationSeconds": 600,
                                  "autoResumeEnabled": True},
                      maximumDurationInSeconds=1800)
    t1 = now()
    mid, url = r["microvmId"], "https://" + r["endpoint"] + "/"
    rec.update(microvmId=mid, run_api=t1 - t0)
    tok, rec["token_api"] = token(mid)
    t3, info1, errs = poll_200(url, tok)
    rec.update(start_to_first_200=t3 - t0, start_poll_errors=errs, info_start=info1)
    run_hook = [h["at"] for h in info1["hooks"] if h["hook"] == "run"]
    rec["run_hook_minus_t0"] = (run_hook[0] - t0) if run_hook else None
    # network baseline: fresh TLS connection each time
    base = []
    for _ in range(5):
        s = now(); get(url, tok); base.append(now() - s)
    rec["fresh_get"] = base
    # write state: memory counter + file
    for _ in range(3):
        requests.post(url + "incr", headers={"X-aws-proxy-auth": tok}, timeout=10)
    before = get(url, tok).json()
    rec["before_suspend"] = before
    # explicit suspend -> explicit resume
    ts = now(); c.suspend_microvm(microvmIdentifier=mid)
    t_susp, seen = wait_state(mid, "SUSPENDED")
    rec.update(suspend_to_suspended=t_susp - ts, suspend_states=seen)
    time.sleep(float(os.environ.get("SUSP_WAIT", "5")))
    t6 = now(); c.resume_microvm(microvmIdentifier=mid); t7 = now()
    t8, after, errs = poll_200(url, tok)
    rec.update(resume_api=t7 - t6, resume_to_first_200=t8 - t6, resume_poll_errors=errs,
               after_resume=after)
    # explicit suspend -> auto resume on ingress
    c.suspend_microvm(microvmIdentifier=mid)
    wait_state(mid, "SUSPENDED")
    time.sleep(float(os.environ.get("SUSP_WAIT", "5")))
    t9 = now()
    try:
        r2 = get(url, tok, timeout=60)
        rec["auto_resume_status"] = r2.status_code
        rec["after_auto_resume"] = r2.json() if r2.status_code == 200 else r2.text[:200]
    except requests.RequestException as e:
        rec["auto_resume_status"] = type(e).__name__
    rec["auto_resume_request"] = now() - t9
    if rec["auto_resume_status"] != 200:
        t10, after2, errs = poll_200(url, tok)
        rec.update(auto_resume_to_first_200=t10 - t9, after_auto_resume=after2)
    c.terminate_microvm(microvmIdentifier=mid)
    return rec


if __name__ == "__main__":
    n = int(sys.argv[1]); out = sys.argv[2]
    with open(out, "a") as f:
        for i in range(n):
            try:
                rec = trial(i)
            except Exception as e:  # keep going; failures are recorded, not hidden
                rec = {"trial": i, "error": repr(e)}
            f.write(json.dumps(rec) + "\n"); f.flush()
            print(i, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in rec.items()
                      if k in ("start_to_first_200", "resume_to_first_200", "auto_resume_request",
                               "suspend_to_suspended", "error")}, flush=True)
