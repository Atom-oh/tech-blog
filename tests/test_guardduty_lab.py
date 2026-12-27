"""GuardDuty timing lab: what it may delete or archive, and how findings are matched to actions. No AWS call is made."""
import importlib.util, json, os, subprocess, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock

S = Path(__file__).resolve().parents[1] / "assets/data/guardduty-findings-timing/scripts"


class ClientError(Exception):
    def __init__(self, code): self.response = {"Error": {"Code": code}}


def module(name, workdir):
    fake = {"boto3": types.ModuleType("boto3"), "botocore": types.ModuleType("botocore"), "botocore.exceptions": types.ModuleType("botocore.exceptions")}
    fake["botocore.exceptions"].ClientError = ClientError; fake["boto3"].client = mock.Mock()
    with mock.patch.dict(sys.modules, fake), mock.patch.dict(os.environ, {"AWS_REGION": "us-east-2", "EXPECTED_ACCOUNT": "111111111111", "WORKDIR": workdir}), mock.patch.object(sys, "dont_write_bytecode", True):
        spec = importlib.util.spec_from_file_location(name, S / f"{name}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


STATE = {"run": "abc123", "detector": "d1", "buckets": ["re-15-gd-abc123-bpa-1"], "roles": ["re-15-gd-reader-1"], "plans": ["p1"], "queues": {"all": "q"}, "rules": ["re-15-gd-all"], "list": "l1", "fn": "re-15-gd-fn"}
F = lambda i, res, type="Policy:S3/BucketBlockPublicAccessDisabled", title="t": {"Id": i, "Type": type, "Title": title, "Resource": res}


class LabTests(unittest.TestCase):
    def down(self, tag):
        with tempfile.TemporaryDirectory() as d:
            m = module("gdlab", d); Path(d, "state.json").write_text(json.dumps(STATE)); Path(d, "detector-before.json").write_text("{}")
            t = [{"Key": "Project", "Value": tag}]; calls = []; dead = set()
            findings = [F("mine", {"S3BucketDetails": [{"Name": "re-15-gd-abc123-bpa-1"}]}), F("theirs", {"S3BucketDetails": [{"Name": "someone-else"}]}), F("old-sample", {}, "Backdoor:EC2/DenialOfService.Tcp", "[SAMPLE] x")]

            def api(name, kw):
                verb = name.split("_")[0]
                if verb in ("delete", "remove", "archive", "update", "put", "create"): calls.append((name, kw)); dead.add(name)
                if name == "get_detector": return {"ResponseMetadata": 0}
                if name == "get_findings": return {"Findings": [f for f in findings if f["Id"] in kw["FindingIds"]]}
                if name in ("list_tags_for_resource", "list_role_tags"): return {"Tags": t}
                if name == "list_role_policies": return {"PolicyNames": ["lab"]}
                if name == "get_bucket_tagging": return {"TagSet": t}
                if name == "list_threat_entity_sets": return {"ThreatEntitySetIds": []}
                if name == "list_malware_protection_plans": return {}
                code = {"describe_rule": "ResourceNotFoundException", "get_queue_attributes": "QueueDoesNotExist", "get_role": "NoSuchEntity", "head_bucket": "404"}.get(name)
                if name == "get_function" and "delete_function" in dead: code = "ResourceNotFoundException"
                if code: raise ClientError(code)
                return {"Tags": {"Project": tag}}

            class Client:
                def __getattr__(self, n):
                    if n == "get_paginator": return lambda op: types.SimpleNamespace(paginate=lambda **kw: [{"FindingIds": [f["Id"] for f in findings]}] if op == "list_findings" else [{}])
                    return lambda **kw: api(n, kw)
            m.boto3.client = lambda *a, **k: Client(); m.time = types.SimpleNamespace(sleep=lambda s: None)
            with mock.patch("builtins.print"), mock.patch.object(m, "gone", lambda f, codes: True): m.down()
            return calls

    def test_down_removes_our_resources_and_archives_only_our_findings(self):
        calls = self.down("tech-blog-re-15-guardduty"); names = [n for n, _ in calls]
        for n in ("delete_threat_entity_set", "delete_malware_protection_plan", "delete_rule", "delete_queue", "delete_function", "delete_role", "delete_bucket"): self.assertIn(n, names)
        self.assertEqual([k["FindingIds"] for n, k in calls if n == "archive_findings"], [["mine"]])

    def test_down_keeps_anything_without_our_tag(self):
        self.assertEqual([n for n, _ in self.down("someone-else")], ["archive_findings"])

    def test_detector_settings_are_never_changed(self):
        text = (S / "gdlab.py").read_text()
        for call in ("update_detector", "delete_detector", "create_detector", "create_filter", "update_publishing_destination", "delete_publishing_destination", "update_organization", "put_account"): self.assertNotIn(call, text)

    def test_test_file_is_not_stored_in_one_piece(self):
        for p in S.parent.rglob("*"):
            if p.is_file(): self.assertNotIn("EICAR-STANDARD-" + "ANTIVIRUS", p.read_text())

    def test_wrong_account_stops(self):
        with tempfile.TemporaryDirectory() as d:
            m = module("gdlab", d); m.boto3.client = lambda *a, **k: mock.Mock(get_caller_identity=lambda: {"Account": "222222222222"})
            with self.assertRaises(SystemExit): m.guard()


class MatchTests(unittest.TestCase):
    def summary(self, actions, findings, alerts=(), end="2026-12-27T04:00:00+00:00"):
        with tempfile.TemporaryDirectory() as d:
            for n, r in (("actions", actions), ("findings", findings), ("alerts", alerts), ("polls", [{"at": end, "n": 0}])): Path(d, f"{n}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in r))
            return module("summarize", d).summarize(d)

    A = lambda self, i, res, **k: {"at": "2026-12-27T03:00:00.000+00:00", "id": i, "round": 1, "resource": res, **k}

    def f(self, i, name, created="2026-12-27T03:05:00.000Z", **k):
        return {"at": created, "finding": {"Id": i, "Type": "Object:S3/MaliciousFile", "Severity": 8, "Title": "t", "CreatedAt": created, "UpdatedAt": created, "Resource": {"S3BucketDetails": [{"Name": name}]}, **k}}

    def test_time_and_resource_match(self):
        r = self.summary([self.A("A1", "b1"), self.A("B1", "b2")], [self.f("x", "b1")], [{"queue": "all", "sent_ms": 1798340760000, "event": {"detail": {"id": "x", "type": "Object:S3/MaliciousFile", "resource": {"s3BucketDetails": [{"name": "b1"}]}}}}])
        self.assertEqual(r["actions"]["A1"]["caught"], "1/1"); self.assertEqual(r["actions"]["A1"]["created_s"]["median"], 300); self.assertEqual(r["actions"]["A1"]["alert_s"]["median"], 360)
        self.assertEqual(r["actions"]["B1"]["caught"], "0/1"); self.assertEqual(r["actions"]["B1"]["waited_min_at_least"], 60)

    def test_object_name_separates_files_in_one_bucket(self):
        obj = {"Service": {"MalwareScanDetails": {"Threats": [{"ItemPaths": [{"NestedItemPath": ""}]}]}}, "Resource": {"S3BucketDetails": [{"Name": "b1", "S3ObjectDetails": [{"Key": "after/eicar.txt"}]}]}}
        r = self.summary([self.A("A3", "b1", key="after/eicar.txt"), self.A("B3", "b1", key="before/eicar.txt")], [self.f("x", "b1", **obj)])
        self.assertEqual((r["actions"]["A3"]["caught"], r["actions"]["B3"]["caught"]), ("1/1", "0/1"))

    def test_round_merged_into_an_earlier_finding_is_not_a_new_alert(self):
        merged = self.f("x", "b2", "2026-12-27T03:20:00.000Z", CreatedAt="2026-12-27T03:05:00.000Z", Service={"Count": 2}); alert = {"queue": "all", "sent_ms": 1798340760000, "event": {"detail": {"id": "x", "type": "t", "resource": {"s3BucketDetails": [{"name": "b1"}]}}}}
        a = self.summary([self.A("A2", "b1"), self.A("A2", "b2")], [self.f("x", "b1"), merged], [alert])["actions"]["A2"]
        self.assertEqual((a["caught"], a["new_findings"], a["new_alerts"], a["update_alerts"]), ("2/2", 1, 1, 0)); self.assertIsNone(a["rounds"][1]["findings"][0]["alert_s"])
        update = {"queue": "all", "sent_ms": 1798342800000, "event": {"detail": {"id": "x", "type": "t", "resource": {"s3BucketDetails": [{"name": "b2"}]}}}}
        a = self.summary([self.A("A2", "b1"), self.A("A2", "b2")], [self.f("x", "b1"), merged], [alert, update])["actions"]["A2"]
        self.assertEqual((a["new_alerts"], a["update_alerts"], a["alert_s"]["n"]), (1, 1, 1))

    def test_late_samples_and_strangers_do_not_count(self):
        late = self.f("x", "b1", "2026-12-27T06:30:00.000Z"); sample = self.f("s", "b1", "2026-12-27T03:00:05.000Z", Title="[SAMPLE] t"); other = self.f("o", "zzz")
        r = self.summary([self.A("A1", "b1"), self.A("S", "sample")], [late, sample, other], end="2026-12-27T07:00:00+00:00")
        self.assertEqual(r["actions"]["A1"]["caught"], "0/1"); self.assertEqual(len(r["samples"]), 1); self.assertEqual(len(r["other_findings"]), 1)


class PublishTests(unittest.TestCase):
    def publish(self, text="plain", bucket="re-15-gd-abc123-bpa-1", name="teardown.txt"):
        f = lambda b, i: {"Id": i, "UpdatedAt": "2026", "CreatedAt": "2026", "Type": "T", "Title": "t", "Severity": 2, "Service": {"Count": 1, "RemoteIp": "203.0.113.9"}, "Resource": {"AccessKeyDetails": {"PrincipalId": "AROAEXAMPLEEXAMPLE"}, "S3BucketDetails": [{"Name": b}]}}
        with tempfile.TemporaryDirectory() as d:
            w, o = Path(d, "w"), Path(d, "o"); w.mkdir(); (w / "state.json").write_text(json.dumps({**STATE, "buckets": [bucket]})); (w / name).write_text(text); (w / "private.txt").write_text("not listed")
            for n in ("actions", "setup"): (w / f"{n}.jsonl").write_text("{}\n")
            (w / "findings.jsonl").write_text("".join(json.dumps({"at": "x", "finding": f(b, i)}) + "\n" for b, i in ((bucket, "1"), ("payroll-prod", "2"))))
            (w / "alerts.jsonl").write_text("".join(json.dumps({"queue": "all", "sent_ms": 1798341442358, "event": {"time": "x", "detail": f(b, i)}}) + "\n" for b, i in ((bucket, "1"), ("payroll-prod", "2"))))
            r = subprocess.run([sys.executable, str(S / "publish.py"), str(w), str(o)], env={**os.environ, "EXPECTED_ACCOUNT": "111111111111"}, capture_output=True, text=True)
            return r, {p.name: p.read_text() for p in o.iterdir()} if o.exists() else {}

    def test_only_our_rows_listed_fields_and_listed_files(self):
        r, files = self.publish(); self.assertEqual(r.returncode, 0, r.stderr); every = "".join(files.values())
        self.assertIn("re-15-gd-bpa-1", every); self.assertNotIn("private.txt", files)
        for bad in ("payroll-prod", "203.0.113.9", "AROA", "abc123"): self.assertNotIn(bad, every)

    def test_nothing_is_written_when_an_identifier_remains(self):
        for bad in ("222222222222", "AIDAEXAMPLEEXAMPLE", "10.1.2.3", "2001:db8:1:2:3:4:5:6", "from 2001:DB8::1", "fe80::1", "fe80::1:", "[2001:db8::1]:443", "2001:db8:1:2:3:4:5:6:443", "10.1.2.3:443", "10.1.2.3.", "...10.1.2.3", "src.10.1.2.3", "192.0.2.10.1.2.3", "::ffff:10.1.2.3", "999.1.2.3", "::ffff:10.0.0.1", "someone@example.com", "arn:aws:iam::x:role/y"):
            r, files = self.publish(text=bad); self.assertNotEqual(r.returncode, 0, bad); self.assertEqual(files, {})

    def test_times_and_lab_addresses_are_not_mistaken_for_identifiers(self):
        for ok in ("2026-12-27T03:04:50.581+00:00", "received 03:04:50", "192.0.2.77:443", "127.0.0.1", "aws::x", "version 0.231.0"): self.assertEqual(self.publish(text=ok)[0].returncode, 0, ok)

    def test_text_files_may_only_mention_this_run(self):
        good = {"check-gaps.txt": "켜짐     알림 규칙 re-15-gd-all  Low\n켜짐     버킷 re-15-gd-abc123-bpa-1", "cloudtrail-logoff.txt": "2026-12-27T03:17:02Z\tre-15-gd-abc123-logoff-1\tre-15-gd-actor",
                "article-commands.txt": "received 03:04:50\n[us-east-2] Policy:S3/BucketBlockPublicAccessDisabled / severity 2 / count 1 / x GeneratedFindingS3Bucket."}
        bad = {"check-gaps.txt": "켜짐     알림 규칙 payroll-alerts  Low", "cloudtrail-logoff.txt": "2026-12-27T03:17:02Z\tpayroll-prod\tadmin", "article-commands.txt": "[us-east-2] Policy:S3/BucketBlockPublicAccessDisabled / severity 2 / count 1 / payroll-prod"}
        for n in good: self.assertEqual(self.publish(good[n], name=n)[0].returncode, 0, n); r, files = self.publish(bad[n], name=n); self.assertNotEqual(r.returncode, 0, n); self.assertEqual(files, {})


class GapTests(unittest.TestCase):
    def check(self, detectors=("d1",), rules=(), sev=lambda pattern, severity: True, targets=("t",), plans=(), buckets=(), broken=()):
        spec = importlib.util.spec_from_file_location("gaps", S / "check-gaps.py"); m = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "dont_write_bytecode", True): spec.loader.exec_module(m)
        def r(name, value): return mock.Mock(side_effect=RuntimeError("denied")) if name in broken else mock.Mock(side_effect=value) if callable(value) else mock.Mock(return_value=value)
        gd = types.SimpleNamespace(list_detectors=r("list_detectors", {"DetectorIds": list(detectors)}), get_detector=r("get_detector", {"Status": "ENABLED", "FindingPublishingFrequency": "SIX_HOURS", "Features": [{"Name": "S3_DATA_EVENTS", "Status": "ENABLED"}]}),
                                   list_filters=r("list_filters", {}), list_malware_protection_plans=r("plans", {"MalwareProtectionPlans": [{"MalwareProtectionPlanId": p} for p in plans]}),
                                   get_malware_protection_plan=lambda MalwareProtectionPlanId: {"Status": "ACTIVE", "ProtectedResource": {"S3Bucket": {"BucketName": MalwareProtectionPlanId, "ObjectPrefixes": []}}})
        ev = types.SimpleNamespace(list_rules=r("list_rules", {"Rules": list(rules)}), list_targets_by_rule=r("targets", {"Targets": list(targets)}), test_event_pattern=lambda EventPattern, Event: {"Result": sev(EventPattern, json.loads(Event)["detail"]["severity"])})
        out = []; return m.check(gd, ev, "us-east-2", "111111111111", buckets, out.append), "\n".join(out)

    RULE = {"Name": "alerts", "State": "ENABLED", "EventPattern": '{"source":["aws.guardduty"]}'}

    def test_rule_with_other_conditions_is_not_counted(self):
        for detail in ('"type":["Object:S3/MaliciousFile"]', '"service":{"count":[1]},"severity":[8]'):
            code, out = self.check(rules=[{**self.RULE, "EventPattern": '{"source":["aws.guardduty"],"detail":{' + detail + '}}'}]); self.assertEqual(code, 10); self.assertIn("일부 탐지만", out); self.assertIn("Low, Medium, High, Critical 등급의", out)
        self.assertEqual(self.check(rules=[{**self.RULE, "EventPattern": '{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"],"detail":{"severity":[{"numeric":[">=",1]}]}}'}])[0], 0)

    def test_single_severity_values_do_not_cover_a_band(self):      # [5, 8] is the example in the GuardDuty documentation
        code, out = self.check(rules=[self.RULE], sev=lambda p, s: s in (5, 8)); self.assertEqual(code, 10); self.assertIn("Medium 일부만", out); self.assertIn("Low, Medium, High, Critical 등급의", out)

    def test_rule_for_scan_results_is_not_a_finding_rule(self):
        self.assertNotIn("알림 규칙", self.check(rules=[{**self.RULE, "EventPattern": '{"source":["aws.guardduty"],"detail-type":["GuardDuty Malware Protection Object Scan Result"],"detail":{"scanStatus":["COMPLETED"]}}'}])[1])

    def test_everything_covered(self): self.assertEqual(self.check(rules=[self.RULE], plans=["b"], buckets=["b"])[0], 0)

    def test_low_findings_without_an_alert_are_a_gap(self):
        code, out = self.check(rules=[self.RULE], sev=lambda p, s: s >= 4); self.assertEqual(code, 10); self.assertIn("Low 등급의", out)

    def test_disabled_rule_or_rule_without_target_does_not_count(self):
        for kw in ({"rules": [{**self.RULE, "State": "DISABLED"}]}, {"rules": [self.RULE], "targets": ()}): self.assertIn("Low, Medium, High, Critical 등급의", self.check(**kw)[1])

    def test_no_detector_and_unprotected_bucket(self):
        self.assertEqual(self.check(detectors=(), rules=[self.RULE])[0], 10); self.assertEqual(self.check(rules=[self.RULE], buckets=["b"])[0], 10)

    def test_unreadable_is_not_reported_as_fine(self):
        for b in ("list_detectors", "get_detector", "list_rules", "plans", "targets"): self.assertEqual(self.check(rules=[self.RULE], broken=(b,))[0], 30, b)


if __name__ == "__main__": unittest.main()
