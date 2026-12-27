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
    def go(self, node, template=None, argv=("c",), fail=None, tags=None, ami="AL2023_ARM_64_STANDARD", image=None, groups=("g",)):
        tags = {"eks:nodegroup-name": "g"} if tags is None else tags
        data = {**({"MetadataOptions": template} if template else {}), **({"ImageId": image} if image else {})}
        group = {"amiType": ami, **({"launchTemplate": {"id": "lt", "version": "1"}} if template is not None else {})}

        def aws(service, action, *a):
            if action == fail:
                raise RuntimeError("AccessDenied")
            return {"describe-cluster": {}, "list-nodegroups": {"nodegroups": list(groups)},
                    "describe-instances": {"Reservations": [{"Instances": [{"InstanceId": "i-1", "MetadataOptions": node, "Tags": [{"Key": k, "Value": v} for k, v in tags.items()]}] if node else []}]},
                    "describe-nodegroup": {"nodegroup": group},
                    "describe-launch-template-versions": {"LaunchTemplateVersions": [{"LaunchTemplateData": data}]}}[action]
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

    def test_template_without_values_is_unknown_after_fixing_only_running_nodes(self):
        for ami, image in (("AL2023_ARM_64_STANDARD", None), ("CUSTOM", "ami-1")):
            code, out = self.go(options("required", 1), {}, ami=ami, image=image)
            self.assertEqual(code, 30, ami)
            self.assertIn("막힘 1 · 열림 0 · 모름 1", out)
        self.assertEqual(self.go(options("required", 2), {})[0], 10)   # 켜진 노드가 열렸으면 10이 먼저

    def test_group_without_template_is_closed_only_where_documented(self):
        code, out = self.go(options("required", 1))   # AL2023은 문서가 기본값 1을 밝힌다
        self.assertEqual(code, 0)
        self.assertIn("막힘 2 · 열림 0 · 모름 0", out)
        for ami in ("BOTTLEROCKET_ARM_64", "AL2_x86_64", "WINDOWS_CORE_2022_x86_64", None):
            self.assertEqual(self.go(options("required", 1), ami=ami)[0], 30, ami)

    def test_nodes_outside_managed_groups_are_unknown(self):
        for tags, word in (({"karpenter.sh/nodepool": "g"}, "EC2NodeClass"), ({}, "시작 템플릿")):
            for groups in (("g",), ()):   # 관리형 그룹과 함께 쓸 때와 그것만 쓸 때
                code, out = self.go(options("required", 1), options("required", 1), tags=tags, groups=groups)
                self.assertEqual(code, 30, (tags, groups))
                self.assertIn(word, next(l for l in out.splitlines() if l.startswith("  모름")))

    def test_karpenter_hint_is_always_printed(self):
        self.assertIn("EC2NodeClass", self.go(options("required", 1), options("required", 1))[1])

    def test_partial_template_is_not_skipped(self):
        for template, code in (({"HttpTokens": "required"}, 30), ({"HttpPutResponseHopLimit": 1}, 30), ({"HttpPutResponseHopLimit": 2}, 10), ({"HttpTokens": "optional"}, 10)):
            got, out = self.go(options("required", 1), template)
            self.assertEqual(got, code, template)
            if code == 30:   # 안내대로 적으면 모름이 풀려야 한다
                self.assertIn("HttpTokens=required와 HttpPutResponseHopLimit=1을 모두", out)
        self.assertEqual(self.go(options("required", 1), {"HttpTokens": "required", "HttpPutResponseHopLimit": 1})[0], 0)


if __name__ == "__main__":
    unittest.main()
