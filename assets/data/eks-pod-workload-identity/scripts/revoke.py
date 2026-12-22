#!/usr/bin/env python3
"""Measurement E: revoke a workload identity three (+1) ways and time the effect.
Target: Pod Identity association ep06/worker with the per-pod template ep06-eks-pod.
  E1 bucket-deny   : bucket policy stops allowing worker-a's identity
  E2 attestation   : template attestation policy no longer admits the cluster/namespace
  E3 template-del  : delete the template (then recreate it with the same name)
  E4 assoc-disable : workloadIdentityConfig.enabled=false on the association
For each rep: two pollers run inside the already-running pod worker-a (fresh: new CLI process per call,
cached: credentials fetched once), then a new pod is created after the action, then the action is undone
and a new pod is checked again. All timestamps are epoch seconds; pods and workstation use Amazon Time Sync."""
import json, subprocess, time, sys, os
AWS=os.environ["AWS"]; ACCT=os.environ["ACCT"]; B=os.environ["BUCKET"]; CL=os.environ["CLUSTER"]
SA=os.environ.get("SA","worker"); RUNPOD=os.environ.get("RUNPOD","worker-a"); TPLNAME=os.environ.get("TPLNAME","ep06-eks-pod")
TPL=f"arn:aws:iam::{ACCT}:workload-identity-template/{TPLNAME}"; PRV=f"arn:aws:iam::{ACCT}:workload-identity-provider/ep06-wid"
ASSOC=[l.split()[2] for l in open("out/associations.txt") if l.split()[1]==SA][0]
METHOD=sys.argv[1]; REPS=int(sys.argv[2]); WIN=int(sys.argv[3]); OUT=sys.argv[4]
def sh(c, inp=None, check=False):
    r=subprocess.run(c, shell=True, capture_output=True, text=True, input=inp)
    if check and r.returncode: raise SystemExit(f"FAILED: {c}\n{r.stderr}")
    return r
def ex(pod, cmd, inp=None): return sh(f"kubectl exec -i -n ep06 {pod} -- {cmd}", inp)
def mkpod(name):
    y=open("manifests/pod.tmpl.yaml").read().replace("__NAME__",name).replace("__NS__","ep06").replace("__SA__",SA).replace("__BUCKET__",B)
    sh("kubectl apply -f -", y, check=True)
def wait_ready(name, timeout=40):
    t0=time.time()
    r=sh(f"kubectl wait --for=condition=Ready pod/{name} -n ep06 --timeout={timeout}s")
    ready=r.returncode==0
    ev="" if ready else sh(f"kubectl get events -n ep06 --field-selector involvedObject.name={name} -o jsonpath='{{range .items[*]}}{{.reason}}: {{.message}}|{{end}}'").stdout[-400:]
    return ready, round(time.time()-t0,1), ev
def newpod_check(tag):
    name=f"{SA[0]}n-{tag}-{int(time.time())%100000}"
    t_create=time.time(); mkpod(name); ready, t_ready, ev = wait_ready(name)
    res={"pod":name,"t_create":t_create,"ready":ready,"ready_after_s":t_ready,"events":ev}
    if ready:
        r=ex(name,"sh",open("newpod.sh").read()); 
        try: res.update(json.loads(r.stdout.strip().splitlines()[-1]))
        except Exception: res["raw"]=r.stdout[-300:]+r.stderr[-300:]
    sh(f"kubectl delete pod -n ep06 {name} --wait=false")
    return res
WA="spiffe://ep06.lab.internal/ap-northeast-2/eks/ep06-wid/ns/ep06/sa/worker/pod/worker-a"
def act(undo=False):
    if METHOD=="bucket-deny":
        sh(f"{AWS} s3api put-bucket-policy --bucket {B} --policy file://{'bp-allow3.json' if undo else 'bp-research-only.json'}", check=True)
    elif METHOD=="attestation":
        sh(f"{AWS} iam put-workload-identity-template-attestation-policy --workload-identity-template-arn {TPL} --attestation-policy file://{'attest-pod.json' if undo else 'attest-deny.json'}", check=True)
    elif METHOD=="template-del":
        if undo:
            sh(f"{AWS} iam create-workload-identity-template --name ep06-eks-pod --description 'per-pod identity' --workload-identity-provider-arn {PRV} "
               "--path-pattern '{aws:RequestedRegion}/eks/{aws:WorkloadAttestation/aws/eks/ClusterName}/ns/{aws:WorkloadAttestation/aws/eks/Namespace}/sa/{aws:WorkloadAttestation/aws/eks/ServiceAccount}/pod/{aws:WorkloadAttestation/aws/eks/PodName}' "
               "--attestation-policy file://attest-pod.json --tags Key=Project,Value=tech-blog-reinvent-ep06", check=True)
        else:
            sh(f"{AWS} iam delete-workload-identity-template --workload-identity-template-arn {TPL}", check=True)
    elif METHOD=="assoc-disable":
        cfg=json.dumps({"enabled": bool(undo), "templateArn":TPL, "providerArn":PRV})
        sh(f"{AWS} eks update-pod-identity-association --cluster-name {CL} --association-id {ASSOC} --workload-identity-config '{cfg}'", check=True)
with open(OUT,"a") as f:
    for rep in range(1,REPS+1):
        base=newpod_check(f"b{rep}")   # baseline: new pod gets identity before the action
        ex(RUNPOD, f"sh -c 'rm -f /tmp/pf /tmp/pc; nohup sh /tmp/poll.sh E-{METHOD}-{rep} {WIN} fresh > /tmp/pf 2>&1 & nohup sh /tmp/poll.sh E-{METHOD}-{rep} {WIN} cached > /tmp/pc 2>&1 &'")
        time.sleep(8)
        t_act0=time.time(); act(); t_act=time.time()
        after=[]
        for k in range(4):            # new pods after the action
            after.append(newpod_check(f"a{rep}{k}"))
            if METHOD=="bucket-deny": break
        time.sleep(max(0, t_act+WIN-time.time()-5))
        fresh=[json.loads(l) for l in ex(RUNPOD,"cat /tmp/pf").stdout.splitlines() if l.startswith("{")]
        cached=[json.loads(l) for l in ex(RUNPOD,"cat /tmp/pc").stdout.splitlines() if l.startswith("{")]
        t_undo0=time.time(); act(undo=True); t_undo=time.time()
        restore=[]
        for k in range(8):
            r=newpod_check(f"r{rep}{k}"); restore.append(r)
            if r.get("jwt_sub","").startswith("spiffe://"): break
        if METHOD=="bucket-deny":     # restore time for the running pod
            ex(RUNPOD, f"sh -c 'nohup sh /tmp/poll.sh E-{METHOD}-{rep}-restore 30 fresh > /tmp/pr 2>&1 &'"); time.sleep(33)
            rest=[json.loads(l) for l in ex(RUNPOD,"cat /tmp/pr").stdout.splitlines() if l.startswith("{")]
        else: rest=[]
        def summ(pl, t0):
            pa=sorted([p for p in pl if p["t_start"]>=t0-0.001], key=lambda p:p["t_start"])
            bad=[p for p in pa if p["result"]!="ok"]; ok=[p for p in pa if p["result"]=="ok"]
            first_bad=bad[0]["t_end"] if bad else None
            last_ok=ok[-1]["t_start"] if ok else None
            # stable: first not-ok after which no ok appears
            stable=None
            if bad:
                after_last_ok=[p for p in bad if last_ok is None or p["t_start"]>last_ok]
                stable=after_last_ok[0]["t_end"] if after_last_ok else None
            first_ok=ok[0]["t_end"] if ok else None
            r=lambda x: None if x is None else round(x-t0,2)
            return {"n":len(pl),"n_after":len(pa),"results_after":sorted({p["result"] for p in pa}),
                    "n_ok_after":len(ok),"n_not_ok_after":len(bad),
                    "first_not_ok_after_s":r(first_bad),"last_ok_after_s":r(last_ok),"stable_not_ok_after_s":r(stable),"first_ok_after_s":r(first_ok),
                    "mean_interval_s": round((pl[-1]["t_start"]-pl[0]["t_start"])/max(1,len(pl)-1),2) if len(pl)>1 else None}
        rec={"method":METHOD,"rep":rep,"window_s":WIN,"t_action_call":t_act0,"t_action_return":t_act,"action_api_s":round(t_act-t_act0,2),
             "baseline_new_pod":base,"running_fresh":summ(fresh,t_act),"running_cached":summ(cached,t_act),
             "new_pods_after_action":[dict(p, created_after_action_s=round(p["t_create"]-t_act,1)) for p in after],
             "t_undo_return":t_undo,"new_pods_after_undo":[dict(p, created_after_undo_s=round(p["t_create"]-t_undo,1)) for p in restore],
             "running_after_undo":summ(rest,t_undo) if rest else None}
        f.write(json.dumps(rec)+"\n"); f.flush()
        # keep raw poller output too
        with open(OUT.replace(".jsonl","-raw.jsonl"),"a") as g:
            for p in fresh+cached+rest: g.write(json.dumps(dict(p,method=METHOD,rep=rep,t_action=t_act))+"\n")
        print(METHOD, rep, rec["running_fresh"]["first_not_ok_after_s"], rec["running_cached"]["first_not_ok_after_s"], [ (p.get("ready"),p.get("jwt_sub","")[:60]) for p in after], flush=True)
