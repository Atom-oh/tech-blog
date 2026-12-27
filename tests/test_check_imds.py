import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "assets/data/pod-node-credentials/scripts/check-imds.py"
spec = importlib.util.spec_from_file_location("check_imds", PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def options(tokens, hop, **kw):
    return {"HttpEndpoint": "enabled", "HttpTokens": tokens, "HttpPutResponseHopLimit": hop, **kw}


class Judge(unittest.TestCase):
    def test_only_v2_with_one_hop_is_closed(self):
        self.assertEqual(m.judge(options("required", 1))[0], "막힘")
        for tokens, hop in (("required", 2), ("optional", 1), ("optional", 2)):
            self.assertEqual(m.judge(options(tokens, hop))[0], "열림", (tokens, hop))

    def test_disabled_endpoint_and_missing_values(self):
        self.assertEqual(m.judge(options("optional", 2, HttpEndpoint="disabled"))[0], "막힘")
        self.assertEqual(m.judge({})[0], "모름")
        self.assertEqual(m.judge({"HttpTokens": "required"})[0], "모름")

    def test_partial_values(self):
        self.assertEqual(m.judge({"HttpPutResponseHopLimit": 2})[0], "열림")
        self.assertEqual(m.judge({"HttpTokens": "optional"})[0], "열림")
        self.assertEqual(m.judge({"HttpPutResponseHopLimit": 1})[0], "모름")


class Main(unittest.TestCase):
    def go(self, node, template=None, argv=("c",), fail=None, group="g"):
        def aws(service, action, *a):
            if action == fail:
                raise RuntimeError("AccessDenied")
            return {"describe-cluster": {}, "list-nodegroups": {"nodegroups": ["g"]},
                    "describe-instances": {"Reservations": [{"Instances": [{"InstanceId": "i-1", "MetadataOptions": node, "Tags": [{"Key": "eks:nodegroup-name", "Value": group}]}] if node else []}]},
                    "describe-nodegroup": {"nodegroup": {"launchTemplate": {"id": "lt", "version": "1"}} if template is not None else {"nodegroup": {}}},
                    "describe-launch-template-versions": {"LaunchTemplateVersions": [{"LaunchTemplateData": {"MetadataOptions": template} if template else {}}]}}[action]
        m.aws = aws
        out = io.StringIO()
        with redirect_stdout(out):
            code = m.main(list(argv))
        return code, out.getvalue()

    def test_exit_codes(self):
        self.assertEqual(self.go(options("required", 1))[0], 0)
        self.assertEqual(self.go(options("required", 2))[0], 10)
        self.assertEqual(self.go(None)[0], 30)
        self.assertEqual(self.go(options("required", 1), fail="describe-instances")[0], 30)
        self.assertEqual(self.go(options("required", 1), {}, fail="describe-nodegroup")[0], 30)

    def test_next_nodes_from_the_template_count(self):
        code, out = self.go(options("required", 1), options("required", 2))
        self.assertEqual(code, 10)
        self.assertIn("앞으로 켤 노드", out)

    def test_group_without_values_needs_a_running_node(self):
        for template in (None, {}):   # 템플릿이 없거나, 있어도 값이 없는 그룹
            self.assertEqual(self.go(options("required", 1), template)[0], 0)
            self.assertEqual(self.go(options("required", 1), template, group="other")[0], 30)   # 켜진 노드가 없는 그룹

    def test_partial_template_is_not_skipped(self):
        for template, code in (({"HttpTokens": "required"}, 30), ({"HttpPutResponseHopLimit": 1}, 30), ({"HttpPutResponseHopLimit": 2}, 10), ({"HttpTokens": "optional"}, 10)):
            self.assertEqual(self.go(options("required", 1), template)[0], code, template)


if __name__ == "__main__":
    unittest.main()
