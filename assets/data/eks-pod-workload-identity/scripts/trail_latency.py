#!/usr/bin/env python3
"""Measurement B: how long until CloudTrail shows (1) the AssumeRole that issued the pod's identity
(Event history, management event) and (2) the S3 ListObjects data events (trail -> S3 delivery).
Creates a fresh pod per rep, runs one allowed or denied S3 call, then polls."""
import json, subprocess, time, sys, os, gzip, datetime
AWS=os.environ["AWS"]; B=os.environ["TRAIL_BUCKET"]; ACCT=os.environ["ACCT"]; REG=os.environ["AWS_REGION"]
OUT=sys.argv[1]; REPS=int(sys.argv[2])
def sh(cmd, inp=None): return subprocess.run(cmd, shell=True, capture_output=True, text=True, input=inp)
def aws_json(args):
    r=sh(f"{AWS} {args} --output json"); return json.loads(r.stdout) if r.returncode==0 and r.stdout.strip() else {}
def mkpod(name, ns, sa):
    y=open("manifests/pod.tmpl.yaml").read().replace("__NAME__",name).replace("__NS__",ns).replace("__SA__",sa).replace("__BUCKET__",os.environ["BUCKET"])
    sh("kubectl apply -f -", y); sh(f"kubectl wait --for=condition=Ready pod/{name} -n {ns} --timeout=120s")
    sh(f"kubectl exec -i -n {ns} {name} -- sh -c 'cat > /tmp/probe.sh'", open("probe.sh").read())
seen_keys=set()
def s3_events():
    evs=[]
    lst=aws_json(f"s3api list-objects-v2 --bucket {B} --prefix AWSLogs/{ACCT}/CloudTrail/{REG}/")
    for o in lst.get("Contents",[]):
        k=o["Key"]
        if k in seen_keys: continue
        seen_keys.add(k)
        sh(f"{AWS} s3 cp s3://{B}/{k} <WORKDIR> --quiet")
        for e in json.load(gzip.open("<WORKDIR>"))["Records"]:
            e["_delivered_key_lastmod"]=o["LastModified"]; evs.append(e)
    return evs
allev=[]
with open(OUT,"a") as f:
    for rep in range(int(os.environ.get("REP_FROM","1")),REPS+1):
        for ns,sa in (("ep06","research"),("ep06","analytics")):
            name=f"t{rep}{sa[0]}{int(time.time())%100000:05d}"
            mkpod(name,ns,sa)
            r=sh(f"kubectl exec -n {ns} {name} -- sh /tmp/probe.sh B-trail")
            call=json.loads(r.stdout.strip().splitlines()[-1]); t_call=call["t_end"]
            t_mgmt=None; t_data=None; mgmt_ev=None; data_ev=None
            deadline=time.time()+1200
            while time.time()<deadline and (t_mgmt is None or t_data is None):
                if t_mgmt is None:
                    j=aws_json(f"cloudtrail lookup-events --start-time {datetime.datetime.utcfromtimestamp(t_call-180).isoformat()}Z --end-time {datetime.datetime.utcfromtimestamp(t_call+60).isoformat()}Z --lookup-attributes AttributeKey=EventName,AttributeValue=AssumeRole")
                    for e in j.get("Events",[]):
                        ce=json.loads(e["CloudTrailEvent"])
                        if name in json.dumps(ce.get("requestParameters",{})):
                            t_mgmt=time.time(); mgmt_ev=ce; break
                if t_data is None:
                    allev.extend(s3_events())
                    for ce in allev:
                        if name in json.dumps(ce.get("userIdentity",{})) and ce.get("eventSource")=="s3.amazonaws.com":
                            t_data=time.time(); data_ev=ce; break
                time.sleep(10)
            rec={"rep":rep,"pod":name,"sa":sa,"s3_result":call["result"],"t_call":t_call,
                 "assumerole_visible_after_s": None if t_mgmt is None else round(t_mgmt-t_call,1),
                 "s3_data_event_visible_after_s": None if t_data is None else round(t_data-t_call,1),
                 "assumerole_onBehalfOf": (mgmt_ev or {}).get("userIdentity",{}).get("onBehalfOf"),
                 "assumerole_eventTime": (mgmt_ev or {}).get("eventTime"),
                 "s3_event": None if not data_ev else {k:data_ev.get(k) for k in ("eventTime","eventName","errorCode","errorMessage","userIdentity","_delivered_key_lastmod")}}
            f.write(json.dumps(rec)+"\n"); f.flush()
            sh(f"kubectl delete pod -n {ns} {name} --wait=false")
