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

    def test_cost_conflict_does_not_delay_warning_loop(self):
        response = requests.Response()
        response.status_code = 409
        with patch.object(c, "patch", side_effect=requests.HTTPError(response=response)):
            c.set_cost((self.pods[0], "-100"))
        self.assertEqual(next(c.cost_changes(self.pods, self.nodes)), (self.pods[0], "-100"))

    def budget(self, temporary=False):
        spec = {"selector": {"matchLabels": {"app": "web"}}}
        meta = {"resourceVersion": "7", "generation": 2}
        if temporary:
            spec["minAvailable"] = 18
            meta["annotations"] = {c.SAVED_LIMIT: "10%"}
        else:
            spec["maxUnavailable"] = "10%"
            spec["selector"]["matchLabels"]["tier"] = "main"
        return {"metadata": meta, "spec": spec}

    def test_hpa_and_surge_are_separate(self):
        reserve = {"metadata": {"resourceVersion": "8"}, "spec": {}}
        with patch.object(c, "api") as api:
            c.sync_budget(self.budget(True), 31, True)
            self.assertEqual(api.call_args.args[2]["spec"],
                             {"minAvailable": 27, "maxUnavailable": None,
                              "selector": {"matchLabels": {"tier": None}}})
        with patch.object(c, "api", side_effect=[
                {"spec": {"replicas": 20}}, reserve, self.budget(), {"items": self.pods}, {}
        ]) as api, patch.object(c, "set_cost"):
            c.reconcile(self.nodes)
            self.assertEqual(api.call_args.args[1], c.DEPLOYS + "/web-surge/scale")
            self.assertEqual(api.call_args.args[2]["spec"], {"replicas": 10})

    def test_switch_only_after_ready_and_restore_after_restart(self):
        def reconcile(budget):
            with patch.object(c, "api", side_effect=[
                    {"spec": {"replicas": 20}}, {"spec": {"replicas": 10}}, budget,
                    {"items": self.pods + self.surge}, {}
            ]) as api, patch.object(c, "set_cost"), patch.object(c, "evict") as evict:
                c.reconcile(self.nodes)
                evict.assert_not_called()
                return api.call_args_list[4:]

        self.surge[-1]["status"] = state(False)
        self.assertEqual(reconcile(self.budget()), [])
        self.surge[-1]["status"] = state()
        change, = reconcile(self.budget())
        self.assertEqual(change.args, ("PATCH", c.PDB, {
            "spec": {"maxUnavailable": None, "minAvailable": 18,
                     "selector": {"matchLabels": {"tier": None}}},
            "metadata": {"resourceVersion": "7", "annotations": {c.SAVED_LIMIT: "10%"}}
        }))
        stale = self.budget(True)
        stale["status"] = {"observedGeneration": 1, "disruptionsAllowed": 12}
        self.assertEqual(reconcile(stale), [])
        for pod in self.pods[:10]:
            pod["metadata"]["deletionTimestamp"] = "now"
        restore, = reconcile(self.budget(True))
        self.assertEqual(restore.args[2]["spec"], {"minAvailable": None, "maxUnavailable": "10%",
                                                  "selector": {"matchLabels": {"tier": "main"}}})
        self.assertIsNone(restore.args[2]["metadata"]["annotations"][c.SAVED_LIMIT])

    def test_restore_if_ready_capacity_drops(self):
        with patch.object(c, "api") as api:
            self.assertFalse(c.sync_budget(self.budget(True), 20, False))
            self.assertEqual(api.call_args.args[2]["spec"]["maxUnavailable"], "10%")

    def test_leave_unknown_budget_untouched(self):
        budget = self.budget()
        budget["spec"]["maxUnavailable"] = "5%"
        with patch.object(c, "api") as api, self.assertRaises(ValueError):
            c.sync_budget(budget, 20, True)
        api.assert_not_called()

    def test_real_reconcile_limits_evictions_and_retries(self):
        allowed = 2
        evictions = []
        def fake(method, path, body=None, **params):
            if path == c.PDB:
                budget = self.budget(True)
                budget["status"] = {"observedGeneration": 2, "disruptionsAllowed": allowed}
                return budget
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
