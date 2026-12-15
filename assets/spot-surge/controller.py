"""One opt-in stateless service, two Deployments, one shared PDB."""
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import boto3
import requests
from botocore.config import Config

SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")
NS = "spot-demo"
PODS = f"/api/v1/namespaces/{NS}/pods"
DEPLOYS = f"/apis/apps/v1/namespaces/{NS}/deployments"
PDB = f"/apis/policy/v1/namespaces/{NS}/poddisruptionbudgets/web"
COST = "controller.kubernetes.io/pod-deletion-cost"
WARNING = "spot.demo/interruption"
CAPACITY = "karpenter.sh/capacity-type"
SELECTOR = "app=web,tier in (main,surge)"


def api(method, path, body=None, **params):
    headers = {"Authorization": "Bearer " + (SA / "token").read_text().strip()}
    if method == "PATCH":
        headers["Content-Type"] = "application/merge-patch+json"
    response = requests.request(method, "https://kubernetes.default.svc" + path,
                                params=params, json=body, headers=headers,
                                verify=str(SA / "ca.crt"), timeout=(2, 4))
    response.raise_for_status()
    return response.json()


def patch(path, obj, **changes):
    metadata = changes.setdefault("metadata", {})
    metadata["resourceVersion"] = obj["metadata"]["resourceVersion"]
    api("PATCH", path, changes)


def interrupted_ids(messages, now):
    ids = set()
    for message in messages:
        event = json.loads(message["Body"])
        detail = event.get("detail", {})
        if (event.get("source") == "aws.ec2"
                and event.get("region") == "ap-northeast-2"
                and event.get("detail-type") == "EC2 Spot Instance Interruption Warning"
                and detail.get("instance-action") == "terminate"):
            sent = datetime.fromisoformat(event["time"].replace("Z", "+00:00"))
            if now - sent.timestamp() <= 180:
                ids.add(detail["instance-id"])
    return ids


def list_nodes():
    return {n["metadata"]["name"]: n for n in api("GET", "/api/v1/nodes")["items"]}


def cordon(nodes, ids, retry=True):
    failed = set()
    for name, node in nodes.items():
        meta = node["metadata"]
        instance = node["spec"].get("providerID", "").split("/")[-1]
        if (instance not in ids or meta["labels"].get(CAPACITY) != "spot"
                or meta["labels"].get("karpenter.sh/nodepool") != "burst"):
            continue
        if node["spec"].get("unschedulable") and meta.get("annotations", {}).get(WARNING) == instance:
            continue
        try:
            patch("/api/v1/nodes/" + name, node, spec={"unschedulable": True},
                  metadata={"annotations": {WARNING: instance}})
        except requests.RequestException:
            logging.exception("cordon failed for %s", name)
            failed.add(instance)
            continue
        meta.setdefault("annotations", {})[WARNING] = instance
        node["spec"]["unschedulable"] = True
        logging.info("cordoned %s %s", name, instance)
    if failed and retry:
        nodes.update(list_nodes())
        return cordon(nodes, failed, retry=False)
    return failed


def marked(node):
    return WARNING in node["metadata"].get("annotations", {})


def ready(obj):
    return any(c["type"] == "Ready" and c["status"] == "True"
               for c in obj.get("status", {}).get("conditions", []))


def active(pod):
    return (not pod["metadata"].get("deletionTimestamp")
            and pod.get("status", {}).get("phase") not in ("Succeeded", "Failed"))


def plan(nodes, pods, desired, current):
    victims = []
    healthy = {"main": 0, "surge": 0}
    for pod in pods:
        node = nodes.get(pod["spec"].get("nodeName"))
        if not node or not active(pod):
            continue
        if marked(node):
            victims.append(pod)
        elif ready(node) and ready(pod) and not node["metadata"].get("deletionTimestamp"):
            healthy[pod["metadata"]["labels"]["tier"]] += 1

    # Keep the reserve through partial eviction, restarts and overlapping warnings.
    if not victims:
        return (0 if healthy["main"] >= desired else current), []
    missing = max(0, desired - healthy["main"])
    at_risk_reserve = sum(p["metadata"]["labels"]["tier"] == "surge" for p in victims)
    target = max(current, missing + at_risk_reserve)
    return target, victims if healthy["surge"] >= missing else []


def evict(pod):
    meta = pod["metadata"]
    body = {"apiVersion": "policy/v1", "kind": "Eviction",
            "metadata": {"name": meta["name"], "namespace": NS},
            "deleteOptions": {"preconditions": {"uid": meta["uid"]}}}
    try:
        api("POST", f'{PODS}/{meta["name"]}/eviction', body)
        logging.info("eviction accepted %s", meta["name"])
    except requests.HTTPError as exc:
        if exc.response.status_code not in (404, 409, 429):
            raise
        logging.info("recheck %s HTTP %s", meta["name"], exc.response.status_code)


def cost_changes(pods, nodes):
    for pod in pods:
        node = nodes.get(pod["spec"].get("nodeName"))
        if not node or not active(pod):
            continue
        capacity = node["metadata"]["labels"].get(CAPACITY)
        cost = {"spot": "-100", "on-demand": "100"}.get(capacity)
        if cost and pod["metadata"].get("annotations", {}).get(COST) != cost:
            yield pod, cost


def set_cost(change):
    pod, cost = change
    patch(PODS + "/" + pod["metadata"]["name"], pod, metadata={"annotations": {COST: cost}})


def reconcile(nodes):
    desired = api("GET", DEPLOYS + "/web")["spec"]["replicas"]
    reserve = api("GET", DEPLOYS + "/web-surge/scale")
    current = reserve["spec"]["replicas"]
    budget = api("GET", PDB)
    # Match maxUnavailable: 10% of main only, with integer rounding up.
    floor = desired - (desired + 9) // 10
    if budget["spec"].get("minAvailable") != floor:
        patch(PDB, budget, spec={"minAvailable": floor})
        logging.info("PDB minAvailable=%d", floor)
        return
    pods = api("GET", PODS, labelSelector=SELECTOR)["items"]
    target, victims = plan(nodes, pods, desired, current)
    if target != current:
        patch(DEPLOYS + "/web-surge/scale", reserve, spec={"replicas": target})
        logging.info("surge %d -> %d", current, target)
    status = budget.get("status", {})
    if (victims and status.get("observedGeneration") == budget["metadata"]["generation"]
            and status.get("disruptionsAllowed", 0) > 0):
        with ThreadPoolExecutor(max_workers=10) as workers:
            list(workers.map(evict, victims[:status["disruptionsAllowed"]]))
    # Bound background annotation work so bursts cannot starve the warning loop.
    changes = list(cost_changes(pods, nodes))
    if changes:
        with ThreadPoolExecutor(max_workers=6) as workers:
            list(workers.map(set_cost, changes[:12]))


def run():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    queue = os.environ["QUEUE_URL"]
    sqs = boto3.client("sqs", region_name="ap-northeast-2",
                       config=Config(connect_timeout=2, read_timeout=4, retries={"max_attempts": 1}))
    while True:
        try:
            nodes = list_nodes()
            try:
                messages = sqs.receive_message(QueueUrl=queue, MaxNumberOfMessages=10,
                                               WaitTimeSeconds=1, VisibilityTimeout=8).get("Messages", [])
                now = time.time()
                failed = cordon(nodes, interrupted_ids(messages, now))
                for message in messages:
                    if interrupted_ids([message], now) & failed:
                        continue
                    sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])
            except Exception:
                logging.exception("warning intake failed")
            reconcile(nodes)
        except Exception:
            logging.exception("reconcile failed")
            time.sleep(1)


if __name__ == "__main__":
    run()
