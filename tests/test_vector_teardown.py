"""The vector-search lab's teardown must only delete what carries its Project tag. No AWS call is made."""
import importlib, os, sys, types, unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "assets/data/dynamodb-vector-search-recall/scripts"


class ClientError(Exception):
    def __init__(self, code): super().__init__(code); self.response = {"Error": {"Code": code}}


class Fake:
    """Answers like AWS until something is deleted; records every change."""
    def __init__(self, tag, account="111111111111", deny=False): self.tag, self.account, self.deny, self.gone, self.changes = tag, account, deny, set(), []

    def __getattr__(self, name):
        def call(**kw):
            if name == "get_caller_identity": return {"Account": self.account}
            if name.startswith("delete_"): self.changes.append(name); self.gone.add(name[7:]); return {}
            if name == "list_tags_of_resource": return {"Tags": [{"Key": "Project", "Value": self.tag}] if self.tag else []}
            if name == "list_tags_for_resource": return {"tags": {"Project": self.tag} if self.tag else {}}
            if self.deny: raise ClientError("AccessDeniedException")
            kind = name.split("_", 1)[1]
            if kind in self.gone: raise ClientError("ResourceNotFoundException" if kind == "table" else "NotFoundException")
            return {"Table": {"TableArn": "t"}, "vectorBucket": {"vectorBucketArn": "b"}, "index": {}}
        return call


class VectorTeardownTests(unittest.TestCase):
    def run_teardown(self, fake, expected="111111111111"):
        mods = {"boto3": types.SimpleNamespace(client=lambda *a, **k: fake), "numpy": types.ModuleType("numpy"), "botocore": types.ModuleType("botocore"),
                "botocore.config": types.SimpleNamespace(Config=lambda **k: None), "botocore.exceptions": types.SimpleNamespace(ClientError=ClientError)}
        with mock.patch.dict(sys.modules, mods), mock.patch.dict(os.environ, {"EXPECTED_ACCOUNT": expected}), mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]), mock.patch("time.sleep"), mock.patch("builtins.print"):
            for m in ("lab", "teardown"): sys.modules.pop(m, None)
            try: importlib.import_module("teardown").main(); return 0
            except SystemExit as e: return e.code
            finally:
                for m in ("lab", "teardown"): sys.modules.pop(m, None)

    def test_tagged_resources_are_deleted(self):
        f = Fake("tech-blog-re-20"); self.assertEqual(self.run_teardown(f), 0); self.assertEqual(f.changes, ["delete_table", "delete_index", "delete_vector_bucket"])

    def test_same_named_resources_without_the_tag_survive(self):
        for tag in (None, "someone-else"): f = Fake(tag); self.assertTrue(self.run_teardown(f)); self.assertEqual(f.changes, [])

    def test_wrong_account_changes_nothing(self):
        f = Fake("tech-blog-re-20"); self.assertTrue(self.run_teardown(f, "222222222222")); self.assertEqual(f.changes, [])

    def test_access_denied_is_not_taken_as_gone(self):
        f = Fake("tech-blog-re-20", deny=True)
        with self.assertRaises(ClientError): self.run_teardown(f)
        self.assertEqual(f.changes, [])


if __name__ == "__main__":
    unittest.main()
