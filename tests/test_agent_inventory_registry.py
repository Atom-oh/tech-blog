"""registry.py must refuse to start next to someone else's setup, never write down foreign records, and remove only its own registry. No AWS call is made."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "assets/data/ai-agent-inventory/scripts"


class Missing(Exception): pass


def load():
    """Import registry.py with stand-ins for boto3 and lab, so the test needs neither the SDK nor an account."""
    errors = types.ModuleType("botocore.exceptions"); errors.ClientError = Missing
    lab = types.ModuleType("lab"); lab.PROJECT = "tech-blog-agent-inventory"; lab.TARGETS = {}
    with mock.patch.dict(sys.modules, {"boto3": types.ModuleType("boto3"), "botocore": types.ModuleType("botocore"), "botocore.exceptions": errors, "lab": lab}):
        spec = importlib.util.spec_from_file_location("inventory_registry", SCRIPTS / "registry.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


R = load()
record = lambda source: {"recordId": "r", "provenanceSummaryList": [{"sourceId": source}]}


class RegistryTests(unittest.TestCase):
    def registry(self, registries=(), recorders=(), slr=False, tag="tech-blog-agent-inventory"):
        r = R.Registry.__new__(R.Registry); r.c, r.cfg, r.iam, r.put = mock.MagicMock(), mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
        r.c.get_paginator.return_value.paginate.return_value = [{"registries": list(registries), "registryRecords": []}]
        r.cfg.describe_configuration_recorders.return_value = {"ConfigurationRecorders": list(recorders)}
        r.iam.exceptions.NoSuchEntityException = Missing
        if not slr: r.iam.get_role.side_effect = Missing()
        r.c.list_tags_for_resource.return_value = {"tags": {"Project": tag}}
        return r

    def test_on_stops_when_anything_already_exists(self):
        for kw in ({"registries": [{"name": "other", "registryId": "x"}]}, {"recorders": [{"name": "default"}]}, {"slr": True}):
            r = self.registry(**kw)
            with self.assertRaises(SystemExit): r.on()
            r.c.create_registry.assert_not_called()

    def test_off_does_not_touch_a_registry_with_another_tag(self):
        r = self.registry(registries=[{"name": R.NAME, "registryId": "x"}], tag="someone-else")
        with self.assertRaises(SystemExit): r.off()
        r.c.update_registry.assert_not_called(); r.c.delete_registry.assert_not_called(); r.iam.delete_service_linked_role.assert_not_called()

    def test_off_stops_while_a_workload_is_quarantined(self):
        r = self.registry(registries=[{"name": R.NAME, "registryId": "x"}]); r.id_ = "x"
        r.records = lambda: [{**record("arn:aws:bedrock-agentcore:r:1:runtime/re_09_order-abc"), "quarantineStatus": "QUARANTINED"}]
        with self.assertRaises(SystemExit): r.off()
        r.c.delete_registry.assert_not_called()

    def test_foreign_records_are_not_ours(self):
        for source in ("arn:aws:bedrock-agentcore:r:1:runtime/billing-abc", "arn:aws:bedrock-agentcore:r:1:runtime/x_re_09_order-abc", "arn:aws:eks:r:1:cluster/re-09-x"):
            self.assertIsNone(R.mine(record(source)))
        self.assertTrue(R.mine(record("arn:aws:bedrock-agentcore:r:1:runtime/re_09_order-abc"))); self.assertTrue(R.mine(record("arn:aws:bedrock-agentcore:r:1:gateway/re-09-tools-abc")))


if __name__ == "__main__": unittest.main()
