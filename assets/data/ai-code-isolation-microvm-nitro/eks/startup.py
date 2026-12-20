"""Pod start latency on one node: plain (runc) vs isolated-sandbox, alternating, image cached.
client_ready = create request sent -> watch event with Ready=True (client clock, via SSM tunnel).
API timestamps (1 s resolution) are stored too."""
import json, sys, time
from kubernetes import client, config, watch

config.load_kube_config()
v1 = client.CoreV1Api()
NODE, N, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]

def pod(name, rc):
    spec = {"nodeSelector": {"kubernetes.io/hostname": NODE},
            "terminationGracePeriodSeconds": 0,
            "containers": [{"name": "main", "image": "public.ecr.aws/amazonlinux/amazonlinux:2023",
                            "command": ["sleep", "infinity"],
                            "resources": {"requests": {"cpu": "250m", "memory": "256Mi"},
                                          "limits": {"cpu": "250m", "memory": "256Mi"}}}]}
    if rc:
        spec["runtimeClassName"] = rc
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "labels": {"app": "startup"}}, "spec": spec}

def run(name, rc):
    w = watch.Watch()
    t0 = time.time()
    v1.create_namespaced_pod("default", pod(name, rc))
    t_ready = None
    for ev in w.stream(v1.list_namespaced_pod, "default", field_selector=f"metadata.name={name}", timeout_seconds=300):
        p = ev["object"]
        conds = {c.type: c for c in (p.status.conditions or [])}
        if "Ready" in conds and conds["Ready"].status == "True":
            t_ready = time.time(); w.stop(); break
    p = v1.read_namespaced_pod(name, "default")
    conds = {c.type: c for c in p.status.conditions}
    cs = p.status.container_statuses[0]
    rec = {"name": name, "runtimeClass": rc or "default(runc)", "client_ready": t_ready - t0,
           "created": p.metadata.creation_timestamp.isoformat(),
           "scheduled": conds["PodScheduled"].last_transition_time.isoformat(),
           "sandbox_ready": conds.get("PodReadyToStartContainers").last_transition_time.isoformat() if conds.get("PodReadyToStartContainers") else None,
           "container_started": cs.state.running.started_at.isoformat(),
           "ready": conds["Ready"].last_transition_time.isoformat(), "node": p.spec.node_name}
    v1.delete_namespaced_pod(name, "default", grace_period_seconds=0)
    while True:
        try:
            v1.read_namespaced_pod(name, "default"); time.sleep(0.5)
        except client.exceptions.ApiException as e:
            if e.status == 404: break
            raise
    return rec

with open(OUT, "a") as f:
    for i in range(N):
        for rc in (None, "isolated-sandbox"):
            r = run(f"st-{'sbx' if rc else 'plain'}-{i}", rc)
            f.write(json.dumps(r) + "\n"); f.flush()
            print(r["runtimeClass"], round(r["client_ready"], 3), r["created"], r["ready"], flush=True)
