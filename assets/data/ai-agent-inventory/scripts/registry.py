#!/usr/bin/env python3
"""Turn on account-scoped auto-detection, time what appears and disappears, then remove all of it.
WARNING: `on` changes the account: it takes the one account-scoped slot of the Region, creates AWSServiceRoleForAgentRegistry and an
AWS Config service-linked recorder, and records every supported resource of the account in this registry.
Usage: EXPECTED_ACCOUNT=... WORKDIR=... registry.py on | watch <minutes> | churn | extra <name> | details | owners | off     Records that are not from this lab are never written down."""
import datetime, json, re, sys, threading, time
import boto3
from botocore.exceptions import ClientError
import lab

NAME, OURS = "re-09-inventory", re.compile(r":(runtime/re_09_|gateway/re-09-)[A-Za-z0-9_-]+$")


def mine(record):
    """The source ARN if the record came from this lab's own resources, else None."""
    return next((s["sourceId"] for s in record.get("provenanceSummaryList", []) if OURS.search(s["sourceId"])), None)


class Registry:
    def __init__(self):
        self.L = lab.Lab(); self.c = self.L.s.client("agent-registry-control"); self.cfg = self.L.s.client("config"); self.iam = self.L.iam; self.lock = threading.Lock()
    def put(self, **k):
        k = {"at": lab.now(), **k}; line = json.dumps(k, ensure_ascii=False, default=str)
        with self.lock, open(self.L.work / "registry.jsonl", "a") as f: f.write(line + "\n"); print(line, flush=True)
    def id(self): return next((r["registryId"] for p in self.c.get_paginator("list_registries").paginate() for r in p["registries"] if r["name"] == NAME), None)
    def records(self): return [r for p in self.c.get_paginator("list_registry_records").paginate(registryId=self.id_) for r in p["registryRecords"]]
    def ready(self, want=None):
        for i in range(120):
            g = self.c.get_registry(registryId=self.id_); st = (g["status"], (g.get("autoDetection") or {}).get("status"))
            if st[0] == "READY" and (want is None or st[1] == want): return st
            if "FAILED" in st[0]: sys.exit(f"{st} {g.get('statusReason')}")
            time.sleep(5)
        sys.exit(f"registry stayed in {st}")

    def on(self):
        regs = sum(len(p["registries"]) for p in self.c.get_paginator("list_registries").paginate()); recs = len(self.cfg.describe_configuration_recorders()["ConfigurationRecorders"])
        try: self.iam.get_role(RoleName="AWSServiceRoleForAgentRegistry"); slr = True
        except self.iam.exceptions.NoSuchEntityException: slr = False
        if regs or recs or slr: sys.exit("something is already there, so `off` could remove what is not ours")
        t = time.time(); self.id_ = self.c.create_registry(name=NAME, description="inventory lab", autoDetectionConfiguration={"scope": "ACCOUNT", "enabled": True}, tags={"Project": lab.PROJECT}).get("registryId") or self.id()
        self.put(event="on requested"); st = self.ready("ACTIVE"); self.put(event="active", status=st, seconds=round(time.time() - t, 1))
        for i in range(60):          # the recorder follows about a minute after ACTIVE
            try: found = self.cfg.describe_configuration_recorders(ServicePrincipal="agent-registry.amazonaws.com")["ConfigurationRecorders"]
            except self.cfg.exceptions.NoSuchConfigurationRecorderException: found = []
            if found: break
            time.sleep(5)
        for r in found: self.put(event="recorder", name=r["name"], scope=r.get("recordingScope"), types=r.get("recordingGroup", {}).get("resourceTypes"))

    def watch(self, minutes):
        """Every 10 seconds, note when a record of ours first shows up or goes away."""
        self.id_ = self.id(); have, end = {}, time.time() + float(minutes) * 60
        while time.time() < end:
            cur = {mine(r): r for r in self.records() if mine(r)}
            for a in cur.keys() - have.keys(): self.put(event="appeared", source=a.rsplit("/", 1)[1], type=cur[a]["recordType"], record_created=cur[a]["createdAt"].isoformat(), status=cur[a]["status"])
            for a in have.keys() - cur.keys(): self.put(event="disappeared", source=a.rsplit("/", 1)[1])
            have = cur; time.sleep(10)

    def churn(self):
        """Five runtimes, created and later deleted 20 seconds apart, plus the two targets that must be made after detection is on.
        Run `watch` in another terminal first; this waits for what it writes."""
        L = self.L; names = [f"re_09_t{i}" for i in range(1, 6)]
        role = f"arn:aws:iam::{L.acct}:role/re-09-rt-order"; p = L.as_person("dev-kim")
        for n in names: arn = L.runtime(p, n, role, {}); self.put(event="created", source=arn.rsplit("/", 1)[1]); time.sleep(20)
        L.up(["A3", "M1"])
        for n in ("A3", "M1"): self.put(event="created", source=L.runtimes()[lab.TARGETS[n]["name"]]["agentRuntimeId"], note="see lab.jsonl for the time")
        seen = lambda ev: {json.loads(l)["source"].rsplit("-", 1)[0] for l in open(L.work / "registry.jsonl") if json.loads(l)["event"] == ev}
        want = set(names) | {"re_09_idle", "re_09_mcp"}; t = time.time()
        while not want <= seen("appeared") and time.time() - t < 3600: time.sleep(10)
        self.put(event="appear phase over", missing=sorted(want - seen("appeared"))); time.sleep(60)
        for n in names: r = L.runtimes()[n]["agentRuntimeId"]; L.ac.delete_agent_runtime(agentRuntimeId=r); self.put(event="deleted", source=r); time.sleep(20)
        t = time.time()
        while not set(names) <= seen("disappeared") and time.time() - t < 3600: time.sleep(10)
        self.put(event="disappear phase over", left=sorted(set(names) - seen("disappeared")))

    def extra(self, name):
        """One more runtime with A1's code and role, to quarantine while the older ones have no record yet."""
        if not name.startswith("re_09_"): sys.exit("lab names only")
        arn = self.L.runtime(self.L.as_person("dev-kim"), name, f"arn:aws:iam::{self.L.acct}:role/re-09-rt-order", {}); self.put(event="created", source=arn.rsplit("/", 1)[1], note="for the quarantine test")

    def details(self):
        self.id_ = self.id()
        for r in self.records():
            if not mine(r): continue
            g = self.c.get_registry_record(registryId=self.id_, recordId=r["recordId"]); g.pop("ResponseMetadata"); name = mine(r).rsplit("/", 1)[1]
            t = next(t for t in list(lab.TARGETS.values()) + [{"name": name, "owner_planted": "none"}] if name.startswith(t["name"])); v = t["owner_planted"].partition(":")[2]
            self.put(event="record", source=name, owner_planted=t["owner_planted"], owner_in_record=bool(v) and v in json.dumps(g, ensure_ascii=False, default=str), record=g)

    def owners(self):
        """Require an owner, fill it in on one detected record (A3), and register one function by hand (L1)."""
        self.id_ = self.id(); schema = {"type": "object", "properties": {"owner": {"type": "string"}, "source_arn": {"type": "string"}}, "required": ["owner"]}
        self.c.update_registry(registryId=self.id_, customMetadataSchemaConfiguration={"optionalValue": {"defaultSchema": json.dumps(schema)}}); self.ready(); time.sleep(5)
        idle = next(r["recordId"] for r in self.records() if (mine(r) or "").rsplit("/", 1)[-1].startswith("re_09_idle-")); fn = lab.TARGETS["L1"]["name"]
        def show(step, i):
            for _ in range(24):
                g = self.c.get_registry_record(registryId=self.id_, recordId=i)
                if g["status"] not in ("CREATING", "UPDATING"): break          # wait for the change to settle
                time.sleep(5)
            g.pop("ResponseMetadata"); self.put(event="owner step", step=step, record=g)
        show("A3 before", idle)
        self.c.update_registry_record(registryId=self.id_, recordId=idle, customMetadata={"optionalValue": {"owner": "audit-team"}}); show("A3 after", idle)
        arn = f"arn:aws:lambda:{lab.REGION}:{self.L.acct}:function:{fn}"
        new = self.c.create_registry_record(registryId=self.id_, name=fn, recordType="CUSTOM", descriptors={"custom": {"data": json.dumps({"kind": "agent", "runs_on": "Lambda"})}}, customMetadata={"owner": "support-team", "source_arn": arn})
        i = new.get("recordId") or new["recordArn"].rsplit("/", 1)[1]; show("L1 by hand", i)
        self.c.submit_registry_record_for_approval(registryId=self.id_, recordId=i); show("L1 submitted", i)
        self.c.update_registry_record_status(registryId=self.id_, recordId=i, status="APPROVED", statusReason="lab check"); show("L1 approved", i)

    def off(self):
        self.id_ = self.id()
        if self.id_:
            if self.c.list_tags_for_resource(resourceArn=self.c.get_registry(registryId=self.id_)["registryArn"])["tags"].get("Project") != lab.PROJECT: sys.exit("not ours")
            for r in self.records():
                if r.get("quarantineStatus"): sys.exit(f"still quarantined: {mine(r)}")
            for conf in ({"optionalValue": {"scope": "ACCOUNT", "enabled": False}}, {}):          # turn off, then let go of the account's slot
                self.c.update_registry(registryId=self.id_, autoDetectionConfiguration=conf); self.ready()
            for r in self.records(): self.c.delete_registry_record(registryId=self.id_, recordId=r["recordId"])          # copies inside our registry; the sources stay as they are
            for i in range(60):
                if not self.records(): break
                time.sleep(2)
            self.c.delete_registry(registryId=self.id_)
        for i in range(60):
            if not self.id(): break
            time.sleep(5)
        self.put(event="registry gone", gone=self.id() is None)
        q = lambda: self.cfg.describe_configuration_recorders(ServicePrincipal="agent-registry.amazonaws.com")["ConfigurationRecorders"]
        for i in range(60):
            try: left = q()
            except self.cfg.exceptions.NoSuchConfigurationRecorderException: left = []
            if not left: break
            time.sleep(5)
        self.put(event="recorder gone", gone=not left)
        try:
            task = self.iam.delete_service_linked_role(RoleName="AWSServiceRoleForAgentRegistry")["DeletionTaskId"]
            for i in range(60):
                st = self.iam.get_service_linked_role_deletion_status(DeletionTaskId=task)
                if st["Status"] in ("SUCCEEDED", "FAILED"): break
                time.sleep(5)
            self.put(event="service-linked role", status=st["Status"], reason=str(st.get("Reason", {}).get("Reason", "")))
        except ClientError as e: self.put(event="service-linked role", status=e.response["Error"]["Code"])


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd not in ("on", "watch", "churn", "extra", "details", "owners", "off"): sys.exit(__doc__)
    getattr(Registry(), cmd)(*rest)
