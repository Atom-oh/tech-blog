"""The agent finder's grouping and comparison. No AWS call is made."""
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "assets/data/ai-agent-inventory/scripts/find-agents.py"
spec = importlib.util.spec_from_file_location("find_agents", PATH); F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)


def event(role, session, at="2026-12-26T00:00:00Z", function="", issued="T0"):
    u = {"type": "AssumedRole", "arn": f"arn:aws:sts::1:assumed-role/{role}/{session}", "sessionContext": {"sessionIssuer": {"userName": role, "arn": f"arn:aws:iam::1:role/{role}"}, "attributes": {"creationDate": issued}}}
    if function: u["inScopeOf"] = {"issuerType": "AWS::Lambda::Function", "credentialsIssuedTo": f"arn:aws:lambda:r:1:function:{function}"}
    return {"eventTime": at, "requestParameters": {"modelId": "m"}, "userIdentity": u}


class FindAgentsTests(unittest.TestCase):
    RT = [{"name": "r1", "arn": "arn:r1", "role": "rt"}]

    def rows(self, events, runtimes=(), records=None, prefix="", issued=(("rt", "s1", "T1"), ("rt", "s2", "T1"), ("rt", "s", "T1"))):
        return F.compare(F.attach(F.group(events, prefix), list(runtimes), set(issued)), records)

    def test_other_roles_are_dropped_before_anything_is_kept(self):
        self.assertEqual(self.rows([event("someone-else", "x"), event("re-09-a", "y")], prefix="re-09-")[0]["role"], "re-09-a")
        self.assertEqual(self.rows([event("someone-else", "x")], prefix="re-09-"), [])

    def test_functions_sharing_a_role_stay_apart(self):
        self.assertEqual([r["name"] for r in self.rows([event("shared", "x", function="fn-a"), event("shared", "y", function="fn-b")])], ["fn-a", "fn-b"])

    HAND = {"name": "hand", "status": "APPROVED", "customMetadata": {"owner": "team", "source_arn": "arn:r1"}}

    def test_a_record_made_by_hand_counts_only_when_approved_and_keeps_its_own_label(self):
        names, owners, by_hand = F.sources([self.HAND]); self.assertEqual((names, owners, by_hand), ({"arn:r1": "hand"}, {"arn:r1": "team"}, {"arn:r1"}))
        rows = F.attach(F.group([event("rt", "s1", issued="T1")]), self.RT, {("rt", "s1", "T1")}); self.assertEqual(F.compare(rows, names, by_hand)[0]["registry"], "직접 등록됨")
        self.assertEqual(F.sources([{**self.HAND, "status": "DRAFT"}])[0], {})

    def test_a_record_made_by_hand_cannot_replace_the_detected_one(self):
        auto = {"name": "auto", "provenance": [{"sourceId": "arn:r1"}], "customMetadata": {"source_arn": "arn:other"}}
        for order in ([auto, self.HAND], [self.HAND, auto]): self.assertEqual(F.sources(order), ({"arn:r1": "auto"}, {"arn:r1": ""}, set()))

    def test_a_session_named_like_a_function_is_not_that_function(self):
        row = self.rows([event("shared", "fn-a")], records={"arn:aws:lambda:r:1:function:fn-a": "fn-a"})[0]
        self.assertEqual((row["kind"], row["registry"]), ("모름", "미등록"))

    def test_runtime_sessions_merge_into_the_runtime(self):
        rows = self.rows([event("rt", "s1", issued="T1"), event("rt", "s2", "2026-12-26T01:00:00Z", issued="T1")], self.RT, {"arn:r1": "r1"})
        self.assertEqual([(r["name"], r["calls"], r["registry"], r["last"]) for r in rows], [("r1", 2, "등록됨", "2026-12-26T01:00:00Z")])

    def test_someone_else_using_a_registered_runtimes_role_is_not_hidden(self):
        rows = self.rows([event("rt", "s1", issued="T1"), event("rt", "s1", issued="T2")], self.RT, {"arn:r1": "r1"})
        self.assertEqual([(r["kind"], r["registry"]) for r in rows], [("모름", "미등록"), ("AgentCore Runtime", "등록됨")])

    def test_runtimes_sharing_a_role_are_not_called_registered_when_only_one_is(self):
        self.assertEqual(self.rows([event("rt", "s", issued="T1")], self.RT + [{"name": "r2", "arn": "arn:r2", "role": "rt"}], {"arn:r1": "r1"})[0]["registry"], "일부만 등록됨")

    def test_unregistered_comes_first_and_quiet_records_are_listed(self):
        rows = self.rows([event("shared", "x", function="fn-a"), event("rt", "s", issued="T1")], self.RT, {"arn:r1": "r1", "arn:quiet": "quiet"})
        self.assertEqual([(r["name"], r["registry"]) for r in rows], [("fn-a", "미등록"), ("r1", "등록됨"), ("quiet", "등록됨, 호출 기록 없음")])

    def test_no_registry_is_not_reported_as_unregistered(self):
        self.assertEqual(self.rows([event("shared", "x", function="fn-a")])[0]["registry"], "확인 못 함")

    FN, RUN, GW = "arn:aws:lambda:r:1:function:fn-a", "arn:aws:bedrock-agentcore:r:1:runtime/r1-x", "arn:aws:bedrock-agentcore:r:1:gateway/g1-x"

    def made(self, arn, *events):
        return F.creator([{**event("deploy", who, at=f"2026-12-26T0{i}:00:00Z"), "eventName": name, **({"errorCode": "Denied"} if who == "failed" else {})} for i, (name, who) in enumerate(events)], arn)

    def test_adding_a_url_or_an_endpoint_later_does_not_make_someone_the_creator(self):
        self.assertEqual(self.made(self.FN, ("CreateFunction20150331", "kim"), ("CreateFunctionUrlConfig", "lee")), "kim")
        self.assertEqual(self.made(self.RUN, ("CreateAgentRuntime", "kim"), ("CreateAgentRuntimeEndpoint", "lee")), "kim")
        self.assertEqual(self.made(self.GW, ("CreateGateway", "kim"), ("CreateGatewayTarget", "lee")), "kim")
        self.assertEqual(self.made(self.FN, ("CreateFunctionUrlConfig", "lee")), "")

    def test_the_creator_is_the_last_one_who_really_made_this_kind_of_resource(self):
        for name in ("CreateFunction", "CreateFunction20150331", "CreateFunction20150331v2"): self.assertEqual(self.made(self.FN, (name, "kim")), "kim", name)
        self.assertEqual(self.made(self.FN, ("CreateFunction20150331", "kim"), ("CreateFunction20150331", "choi"), ("CreateFunction20150331", "failed")), "choi")
        self.assertEqual(self.made(self.FN, ("CreateFunction20150331", "kim"), ("CreateGateway", "lee")), "kim")

    def test_the_owner_in_the_registry_comes_before_the_tag(self):
        self.assertEqual(F.owner(["a"], {"a": "registry-team"}, {"a": "tag-team"}), "registry-team")
        self.assertEqual(F.owner(["a", "b"], {"b": "registry-team"}, {"a": "tag-team"}), "registry-team")
        self.assertEqual(F.owner(["a"], {"a": ""}, {"a": "tag-team"}), "tag-team")
        self.assertEqual(F.owner(["a"], {}, {}), "")

    def test_an_approved_record_made_by_hand_also_comes_before_the_tag(self):
        self.assertEqual(F.owner(["arn:r1"], F.sources([self.HAND])[1], {"arn:r1": "tag-team"}), "team")

    def test_sessions_of_a_deleted_runtime_become_one_row(self):
        events = [event("rt", f"AgentCore-MicroVM-{i}-DEFAULT", issued=f"T{i}") for i in range(4)]; callers = F.group(events)
        self.assertEqual(F.to_trace(callers, []), {"rt": "arn:aws:iam::1:role/rt"})          # its role is looked up although no runtime is left
        rows = F.attach(callers, [], {("rt", f"AgentCore-MicroVM-{i}-DEFAULT", f"T{i}") for i in range(4)})
        self.assertEqual([(r["kind"], r["name"], r["calls"]) for r in rows], [("AgentCore Runtime", "지워진 Runtime (rt)", 4)])

    def test_a_session_named_like_agentcore_without_its_record_stays_unknown(self):
        self.assertEqual(self.rows([event("rt", "AgentCore-MicroVM-1-DEFAULT", issued="T1")], issued=())[0]["kind"], "모름")

    def test_only_roles_that_may_belong_to_a_runtime_are_looked_up(self):
        callers = F.group([event("person", "kim"), event("shared", "x", function="fn-a"), event("rt", "s1")])
        self.assertEqual(set(F.to_trace(callers, self.RT)), {"rt"})

    def test_an_iam_user_creator_has_a_name(self):
        self.assertEqual(F.person({"userIdentity": {"type": "IAMUser", "arn": "arn:aws:iam::1:user/choi"}}), "choi")

    def test_leaver_check_looks_at_every_creator_and_admits_what_it_cannot_tell(self):
        self.assertIs(F.left({"a": "kim", "b": "choi"}, ["a", "b"], {"choi"}), True)
        self.assertIs(F.left({"a": "kim"}, ["a"], {"choi"}), False)
        self.assertIsNone(F.left({"a": "kim"}, ["a", "b"], {"choi"}))
        self.assertIsNone(F.left({}, [], {"choi"}))


class RegistryFilterTests(unittest.TestCase):
    """Records from other projects must never reach a file. registry.py imports boto3, so the filter is read from the source."""
    def test_only_the_labs_own_sources_pass(self):
        import re
        source = PATH.with_name("registry.py").read_text(encoding="utf-8")
        ours = re.compile(re.search(r'OURS = "re-09-inventory", re\.compile\(r"(.+?)"\)', source)[1])
        base = "arn:aws:bedrock-agentcore:ap-northeast-1:1:"
        for arn, ok in ((base + "runtime/re_09_order-abc", True), (base + "gateway/re-09-tools-abc", True), (base + "runtime/shop-abc", False),
                        (base + "gateway/my-re-09-tools", False), ("arn:aws:eks:ap-northeast-1:1:deployment/re-09-x/ns/re_09_order/u", False)):
            self.assertEqual(bool(ours.search(arn)), ok, arn)


if __name__ == "__main__": unittest.main()
