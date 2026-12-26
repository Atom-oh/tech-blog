#!/usr/bin/env python3
"""Who calls a Bedrock model, and is it in AWS Agent Registry? Read-only.
Reads CloudTrail Event History (management events, up to 90 days), groups model calls by role and session name, ties each
caller to a Lambda function or an AgentCore Runtime, and compares it with the records of a registry.

  find-agents.py --region ap-northeast-1 --hours 24 --registry-id <ID>
  find-agents.py --region ap-northeast-1 --hours 24            # no registry yet: every caller is listed as "확인 못 함"

Does not see: calls through bedrock-mantle (data events), models outside AWS, agents that made no call in the window,
other Regions and accounts. A caller is not proof of an agent, and no row is not proof that there is none.
Needs boto3 1.45 or newer for --registry-id."""
import argparse, collections, datetime, json, re, sys, time

CALLS = ("Converse", "ConverseStream", "InvokeModel", "InvokeModelWithResponseStream")
UTC = datetime.timezone.utc


def lookup(ct, key, value, start=None, end=None):
    kw = {"LookupAttributes": [{"AttributeKey": key, "AttributeValue": value}], **({"StartTime": start} if start else {}), **({"EndTime": end} if end else {})}
    while True:
        r = ct.lookup_events(**kw)
        for e in r["Events"]: yield json.loads(e["CloudTrailEvent"])
        if not r.get("NextToken"): return
        kw["NextToken"] = r["NextToken"]; time.sleep(.55)          # LookupEvents allows 2 requests a second


def caller(e):
    """(role, session name) of an assumed-role call; other identities keep their ARN as the role and have no session."""
    u = e.get("userIdentity", {}); issuer = u.get("sessionContext", {}).get("sessionIssuer", {}).get("userName")
    if u.get("type") == "AssumedRole" and issuer: return issuer, u["arn"].rsplit("/", 1)[1]
    return u.get("arn") or u.get("type") or "?", ""


def person(e):
    """A readable name for whoever made something: the session name, or the user name of an IAM user."""
    role, session = caller(e); return session or role.rsplit("/", 1)[-1]


# Only the call that made the resource itself. CreateFunctionUrlConfig, CreateAgentRuntimeEndpoint and CreateGatewayTarget add to one that is already there.
MADE = {":function:": r"CreateFunction(\d{8}(v\d+)?)?", ":runtime/": "CreateAgentRuntime", ":gateway/": "CreateGateway"}
def creator(events, arn):
    """Whoever made this resource last (a name can be used again after a delete), or "" when the record is gone."""
    name = next((v for k, v in MADE.items() if k in arn), None)
    made = [e for e in events if name and re.fullmatch(name, e["eventName"]) and not e.get("errorCode")]
    return person(max(made, key=lambda e: e["eventTime"])) if made else ""


def owner(arns, registry, tags):
    """The owner written in the registry comes first, then the Owner tag of the resource. Both are {ARN: owner}."""
    return next((d[a] for d in (registry, tags) for a in arns if d.get(a)), "")


def left(made, arns, leavers):
    """None (unknown) unless the creator of every resource in the row was found."""
    if leavers & set(made.values()): return True
    return False if arns and len(made) == len(arns) else None


def group(events, prefix=""):
    """One entry per role, session and Lambda function. The function ARN is written by AWS in inScopeOf, so a session name cannot fake it."""
    out = {}
    for e in events:
        role, session = caller(e)
        if not role.startswith(prefix): continue          # dropped here, never stored or counted
        scope = e["userIdentity"].get("inScopeOf") or {}; function = scope.get("credentialsIssuedTo", "") if scope.get("issuerType") == "AWS::Lambda::Function" else ""
        issued = e["userIdentity"].get("sessionContext", {}).get("attributes", {}).get("creationDate", "")
        g = out.setdefault((role, session, function, issued), {"role": role, "role_arn": e["userIdentity"].get("sessionContext", {}).get("sessionIssuer", {}).get("arn", ""), "session": session, "function": function, "issued": issued, "calls": 0, "models": set(), "first": e["eventTime"], "last": e["eventTime"]})
        g["calls"] += 1; g["models"].add((e.get("requestParameters") or {}).get("modelId", "?").rsplit("/", 1)[-1])
        g["first"], g["last"] = min(g["first"], e["eventTime"]), max(g["last"], e["eventTime"])
    return out


def to_trace(callers, runtimes):
    """{role: ARN} whose AssumeRole events are worth reading: roles of today's runtimes, and roles used by sessions named the way AgentCore
    names them, whose runtime may be deleted. The name only picks what to read; the AssumeRole event decides."""
    now = {r["role"] for r in runtimes}
    return {g["role"]: g["role_arn"] for g in callers.values() if g["role_arn"] and not g["function"] and (g["role"] in now or g["session"].startswith("AgentCore-"))}


def attach(callers, runtimes, runtime_sessions):
    """Tie callers to resources by evidence, never by a shared role name alone.
    runtimes: [{name, arn, role}]. runtime_sessions: (role, session name, time issued) of the AssumeRole events made by AgentCore itself.
    The time is compared too, because anyone who may assume the role can copy a session name."""
    by_role = collections.defaultdict(list); rows = {}
    for r in runtimes: by_role[r["role"]].append(r)
    for g in callers.values():
        role = g["role"]
        if g["function"]: kind, name, arns = "Lambda", g["function"].rsplit(":", 1)[1], [g["function"]]
        elif (role, g["session"], g["issued"]) in runtime_sessions:
            kind, name, arns = "AgentCore Runtime", ", ".join(sorted(r["name"] for r in by_role[role])) or f"지워진 Runtime ({role})", [r["arn"] for r in by_role[role]]
        else: kind, name, arns = "모름", g["session"] or role, []
        k = (role, kind, name); r = rows.setdefault(k, {"kind": kind, "name": name, "role": role, "arns": arns, "calls": 0, "models": set(), "last": g["last"]})
        r["calls"] += g["calls"]; r["models"] |= g["models"]; r["last"] = max(r["last"], g["last"])
    return list(rows.values())


def compare(rows, records, by_hand=frozenset()):
    """records: {source ARN: record name} or None when no registry was given. Adds quiet records that made no call.
    by_hand: sources named only by a person. They get their own label, because anyone who may write a record can type any ARN."""
    seen = set()
    for r in rows:
        hit = [a for a in r["arns"] if records and a in records]; seen.update(hit)
        r["registry"] = "확인 못 함" if records is None else "미등록" if not hit else "일부만 등록됨" if len(hit) < len(r["arns"]) else "직접 등록됨" if set(hit) & set(by_hand) else "등록됨"
    for arn, name in (records or {}).items():
        if arn not in seen: rows.append({"kind": "Registry 레코드", "name": name, "role": "", "arns": [arn], "calls": 0, "models": set(), "last": "", "registry": "등록됨, 호출 기록 없음"})
    order = ["미등록", "일부만 등록됨", "확인 못 함", "직접 등록됨", "등록됨", "등록됨, 호출 기록 없음"]
    return sorted(rows, key=lambda r: (order.index(r["registry"]), r["kind"], r["name"]))


def sources(details):
    """({source ARN: record name}, {source ARN: owner}, {sources named by hand}). Auto-detected records name their source in provenance,
    which only AWS can write. A record made by hand carries it in custom metadata (source_arn, owner): it counts only once approved,
    never replaces what AWS recorded, and stays marked."""
    names, owners, typed, typed_owners = {}, {}, {}, {}
    for g in details:
        meta = g.get("customMetadata") or {}; name = g.get("displayName") or g["name"]; real = [p["sourceId"] for p in g.get("provenance", [])]
        for arn in real: names[arn] = arn.rsplit("/", 1)[-1] if name.startswith("aws-autodetected-") else name; owners[arn] = meta.get("owner", "")
        if not real and meta.get("source_arn") and g.get("status") == "APPROVED": typed[meta["source_arn"]] = name; typed_owners[meta["source_arn"]] = meta.get("owner", "")
    return {**typed, **names}, {**typed_owners, **owners}, typed.keys() - names.keys()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--region", required=True); p.add_argument("--hours", type=float, default=24); p.add_argument("--start"); p.add_argument("--end")
    p.add_argument("--registry-id"); p.add_argument("--role-prefix", default="", help="keep only callers whose role starts with this")
    p.add_argument("--leavers", help="file with one name per line; a creator on the list is marked"); p.add_argument("--json", action="store_true")
    a = p.parse_args()
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError
    s = boto3.Session(region_name=a.region); C = lambda n: s.client(n, config=Config(retries={"mode": "adaptive", "max_attempts": 10}))
    ct, ac, fn, iam = C("cloudtrail"), C("bedrock-agentcore-control"), C("lambda"), C("iam")
    when = lambda t: datetime.datetime.fromisoformat(t.replace("Z", "+00:00")) if t else None
    end = when(a.end) or datetime.datetime.now(UTC); start = when(a.start) or end - datetime.timedelta(hours=a.hours)
    callers = group((e for n in CALLS for e in lookup(ct, "EventName", n, start, end)), a.role_prefix)
    roles = {r for r, *_ in callers}; runtimes = []
    for page in ac.get_paginator("list_agent_runtimes").paginate():
        for r in page["agentRuntimes"]:
            role = ac.get_agent_runtime(agentRuntimeId=r["agentRuntimeId"])["roleArn"].rsplit("/", 1)[1]
            if role in roles: runtimes.append({"name": r["agentRuntimeName"], "arn": r["agentRuntimeArn"], "role": role})
    issued = set()
    for role, role_arn in to_trace(callers, runtimes).items():          # credentials last an hour, so look a little before the window too
        for e in lookup(ct, "ResourceName", role_arn, start - datetime.timedelta(minutes=65), end):
            if e["eventName"] == "AssumeRole" and e["userIdentity"].get("invokedBy") == "bedrock-agentcore.amazonaws.com": issued.add((role, e["requestParameters"]["roleSessionName"], e["eventTime"]))
        time.sleep(.55)
    records, owners, by_hand = None, {}, set()
    if a.registry_id:
        reg = s.client("agent-registry-control")
        records, owners, by_hand = sources(reg.get_registry_record(registryId=a.registry_id, recordId=r["recordId"]) for p in reg.get_paginator("list_registry_records").paginate(registryId=a.registry_id) for r in p["registryRecords"])
    rows = compare(attach(callers, runtimes, issued), records, by_hand); leavers = set(open(a.leavers).read().split()) if a.leavers else set()
    for r in rows:
        tagged, made_by = {}, {}
        for arn in r["arns"]:
            try: tags = fn.list_tags(Resource=arn)["Tags"] if ":function:" in arn else ac.list_tags_for_resource(resourceArn=arn)["tags"] if ":bedrock-agentcore:" in arn else {}
            except ClientError as e: tags = {}; print(f"태그를 읽지 못함: {r['name']} ({e.response['Error']['Code']})", file=sys.stderr)
            tagged[arn] = tags.get("Owner", "")
            key = arn.rsplit(":", 1)[1] if ":function:" in arn else arn
            who = creator(lookup(ct, "ResourceName", key), arn)
            if who: made_by[arn] = who
            time.sleep(.55)
        r["owner"] = owner(r["arns"], owners, tagged)
        if not r["arns"] and r["role"]:
            try: r["owner"] = {t["Key"]: t["Value"] for t in iam.list_role_tags(RoleName=r["role"])["Tags"]}.get("Owner", "")
            except ClientError: pass
        r["models"] = sorted(r["models"]); r["creator"] = ", ".join(sorted(set(made_by.values()))); r["left"] = left(made_by, r["arns"], leavers) if a.leavers else None
    if a.json: return print(json.dumps({"start": start.isoformat(), "end": end.isoformat(), "rows": rows}, ensure_ascii=False, indent=1))
    print(f"{start:%Y-%m-%d %H:%M} ~ {end:%Y-%m-%d %H:%M} UTC, {a.region}, 모델을 부른 곳 {sum(bool(r['calls']) for r in rows)}개\n")
    for r in rows:
        note = "" if not a.leavers else " (퇴사)" if r["left"] else " (퇴사 여부 확인 못 함)" if r["left"] is None else ""
        print(f"[{r['registry']}] {r['name']}  ({r['kind']})\n    책임자: {r['owner'] or '태그 없음'}, 만든 사람: {r['creator'] or '기록 없음'}{note}\n    역할: {r['role'] or '-'}  호출 {r['calls']}회  마지막 {r['last'] or '-'}")


if __name__ == "__main__": main()
