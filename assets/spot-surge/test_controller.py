import json
import unittest
from unittest.mock import patch

import requests

import controller as c


def state(ok=True):
    return {"conditions": [{"type": "Ready", "status": str(ok)}]}


def node(name):
    capacity = "on-demand" if name == "base" else "spot"
    return {"metadata": {"name": name, "resourceVersion": "1",
                         "labels": {c.CAPACITY: capacity, "karpenter.sh/nodepool": "burst"}},
            "spec": {"providerID": "aws:///ap-northeast-2a/i-" + name}, "status": state()}


def pod(i, host, tier="main", ok=True):
    return {"metadata": {"name": str(i), "uid": str(i), "labels": {"tier": tier}},
            "spec": {"nodeName": host}, "status": state(ok)}


class SpotTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {name: node(name) for name in ("a", "b", "c", "base", "new")}
        self.pods = [pod(i, "abc"[i % 3]) for i in range(10)]
        self.pods += [pod(i, "base") for i in range(10, 20)]
        self.surge = [pod(i, "new", "surge") for i in range(20, 30)]
        with patch.object(c, "api") as api:
            c.cordon(self.nodes, {"i-a", "i-b", "i-c", "i-base"})
            self.assertEqual(api.call_count, 3)

    def test_cordon_conflict_does_not_skip_other_nodes(self):
        nodes = {name: node(name) for name in self.nodes}
        refreshed = node("b")
        refreshed["metadata"]["resourceVersion"] = "2"
        with patch.object(c, "list_nodes", return_value={"b": refreshed}), \
                patch.object(c, "api", side_effect=[{}, requests.HTTPError("409"), {}, {}]) as api:
            failed = c.cordon(nodes, {"i-a", "i-b", "i-c"})
        self.assertFalse(failed)
        self.assertEqual([call.args[1].split("/")[-1] for call in api.call_args_list],
                         ["a", "b", "c", "b"])
        self.assertEqual(api.call_args.args[2]["metadata"]["resourceVersion"], "2")
        self.assertEqual(c.plan(nodes, self.pods, 20, 0), (10, []))

    def test_batch_and_replay(self):
        event = {"time": "2026-01-01T00:00:00Z", "source": "aws.ec2",
                 "detail-type": "EC2 Spot Instance Interruption Warning",
                 "region": "ap-northeast-2",
                 "detail": {"instance-id": "i-a", "instance-action": "terminate"}}
        messages = [{"Body": json.dumps(event)}] * 2
        self.assertEqual(c.interrupted_ids(messages, 1767225600), {"i-a"})
        self.assertFalse(c.interrupted_ids(messages, 1767225800))
        with patch.object(c, "api") as api:
            c.cordon(self.nodes, {"i-a", "i-b"})
            api.assert_not_called()
        self.assertEqual(c.plan(self.nodes, self.pods, 20, 0), (10, []))

    def test_wait_and_recover(self):
        all_pods = self.pods + self.surge
        self.surge[-1]["status"] = state(False)
        self.assertEqual(c.plan(self.nodes, all_pods, 20, 10), (10, []))
        self.surge[-1]["status"] = state()
        self.assertEqual(c.plan(self.nodes, all_pods, 20, 10), (10, self.pods[:10]))
        for p in self.pods[:10]:
            p["metadata"]["deletionTimestamp"] = "now"
        self.assertEqual(c.plan(self.nodes, all_pods, 20, 10), (10, []))
        restored = all_pods + [pod(i, "new") for i in range(30, 40)]
        self.assertEqual(c.plan(self.nodes, restored, 20, 10), (0, []))

    def test_second_warning_and_unready_node(self):
        self.nodes["new"]["status"] = state(False)
        self.assertEqual(c.plan(self.nodes, self.pods + self.surge, 20, 10), (10, []))
        with patch.object(c, "api"):
            c.cordon(self.nodes, {"i-new"})
        self.assertEqual(c.plan(self.nodes, self.pods + self.surge, 20, 10), (20, []))

    def test_costs(self):
        self.assertEqual([value for _, value in c.cost_changes(self.pods, self.nodes)],
                         ["-100"] * 10 + ["100"] * 10)

    def test_hpa_and_surge_are_separate(self):
        budget = {"metadata": {"resourceVersion": "7"}, "spec": {"minAvailable": 18}}
        reserve = {"metadata": {"resourceVersion": "8"}, "spec": {"replicas": 0}}
        with patch.object(c, "api", side_effect=[
                {"spec": {"replicas": 31}}, reserve, budget, {}]) as api:
            c.reconcile(self.nodes)
            self.assertEqual(api.call_args.args[1], c.PDB)
            self.assertEqual(api.call_args.args[2]["spec"], {"minAvailable": 27})
        with patch.object(c, "api", side_effect=[
                {"spec": {"replicas": 20}}, reserve, budget, {"items": self.pods}, {}
        ]) as api, patch.object(c, "set_cost"):
            c.reconcile(self.nodes)
            self.assertEqual(api.call_args.args[1], c.DEPLOYS + "/web-surge/scale")
            self.assertEqual(api.call_args.args[2]["spec"], {"replicas": 10})

    def test_real_reconcile_limits_evictions_and_retries(self):
        allowed = 2
        evictions = []
        def fake(method, path, body=None, **params):
            if path == c.PDB:
                return {"metadata": {"generation": 1}, "spec": {"minAvailable": 18},
                        "status": {"observedGeneration": 1, "disruptionsAllowed": allowed}}
            if path == c.PODS:
                return {"items": self.pods + self.surge}
            if method == "GET":
                return {"spec": {"replicas": 10 if path.endswith("/scale") else 20}}
            if path.endswith("/eviction"):
                evictions.append(body["deleteOptions"]["preconditions"]["uid"])
                response = requests.Response()
                response.status_code = 429
                raise requests.HTTPError(response=response)
            raise AssertionError(path)
        with patch.object(c, "api", fake), patch.object(c, "set_cost"):
            c.reconcile(self.nodes)
            self.assertEqual(len(evictions), 2)
            evictions.clear()
            allowed = 12
            c.reconcile(self.nodes)
            self.assertCountEqual(evictions, map(str, range(10)))


if __name__ == "__main__":
    unittest.main()
