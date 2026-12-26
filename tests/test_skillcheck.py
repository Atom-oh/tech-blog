import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "assets/data/agent-skill-count"
sys.path.insert(0, str(DATA / "scripts"))
import bedrock as b  # noqa: E402
import catalog as k  # noqa: E402
import skillcheck as s  # noqa: E402


class FakeClient:
    """질문에 적힌 이름이 목록에 있으면 그 이름을, 없으면 NONE을 답한다."""

    def __init__(self, fail=""):
        self.calls, self.fail = [], fail

    def converse_stream(self, **a):
        text, menu = a["messages"][0]["content"][0]["text"], a["system"][0]["text"]
        if self.fail and self.fail in text:
            raise RuntimeError("fail")
        want = text.split()[0]
        cached = len(a["system"]) > 1
        self.calls.append(cached)
        return {"stream": [
            {"contentBlockDelta": {"delta": {"text": want if f"- {want}:" in menu else "NONE"}}},
            {"messageStop": {"stopReason": "end_turn"}},
            {"metadata": {"usage": {"inputTokens": 100, "outputTokens": 5, "totalTokens": 105}}}]}

    def invoke_model(self, modelId, body):
        # 글에 'pay'가 들면 한쪽, 아니면 다른 쪽을 향하는 벡터
        vectors = [[1.0, 0.1] if "pay" in t else [0.1, 1.0] for t in json.loads(body)["texts"]]
        return {"ResponseMetadata": {"HTTPHeaders": {}},
                "body": io.BytesIO(json.dumps({"embeddings": {"float": vectors}}).encode())}


class SkillCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for role, name in [("fin", "pay-a"), ("fin", "pay-b"), ("hr", "leave-a"), ("hr", "leave-b")]:
            d = self.dir / "skills" / role / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: >\n  {name} 설명\n  둘째 줄\n---\n# 본문\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, questions, client=None, *extra):
        path = self.dir / "q.tsv"
        with path.open("w", newline="") as f:
            csv.writer(f, delimiter="\t").writerows([("text", "answer", "role"), *questions])
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = s.main(["--skills", str(self.dir / "skills"), "--questions", str(path), "--top", "1", *extra], client or FakeClient())
        return code, out.getvalue()

    def test_front_matter_and_role(self):
        got = s.read_skills(self.dir / "skills")
        self.assertEqual(got[0], {"name": "pay-a", "description": "pay-a 설명 둘째 줄", "role": "fin"})
        self.assertEqual(s.front_matter('---\nname: "x"\ndescription: 가: 나\n---\n'), {"name": "x", "description": "가: 나"})

    def test_missing_and_wrong_are_counted_apart(self):
        # leave-a는 재무 직원이 부탁했으므로 역할 목록에 없다
        code, out = self.run_main([("pay-a 해 줘", "pay-a", "fin"), ("leave-a 해 줘", "leave-a", "fin"), ("없는것 해 줘", "NONE", "hr")])
        self.assertEqual(code, 0)
        self.assertIn("전부: 정답 2/2, 없음 1/1\n  목록에 없었음 0, 있었는데 틀림 0, 지어낸 이름 0", out)
        self.assertIn("역할: 정답 1/2, 없음 1/1\n  목록에 없었음 1, 있었는데 틀림 0, 지어낸 이름 0", out)

    def test_problems_stop_before_any_call(self):
        client = FakeClient()
        code, out = self.run_main([("뭔가", "no-such-skill", "fin")], client)
        self.assertEqual((code, client.calls), (2, []))
        self.assertIn("no-such-skill", out)

    def test_dry_run_and_budget(self):
        client = FakeClient()
        self.assertEqual(self.run_main([("pay-a", "pay-a", "fin")], client, "--dry-run")[0], 0)
        self.assertEqual(client.calls, [])
        self.assertEqual(self.run_main([("pay-a", "pay-a", "fin")], client, "--max-usd", "0")[0], 3)
        self.assertEqual(client.calls, [])

    def test_failed_call_is_not_a_wrong_answer(self):
        code, out = self.run_main([("pay-a", "pay-a", "fin"), ("pay-b 실패", "pay-b", "fin")], FakeClient("실패"))
        self.assertEqual(code, 3)
        self.assertIn("답 못 받음 1", out)
        self.assertIn("전부: 정답 1/1", out)

    def test_long_prompt_price(self):
        m = "jp.anthropic.claude-haiku-5-5"
        self.assertAlmostEqual(b.cost(m, {"inputTokens": 100_000, "outputTokens": 0}), 0.011)
        self.assertAlmostEqual(b.cost(m, {"inputTokens": 100_001, "outputTokens": 0}), 0.055, places=4)

    def test_pick(self):
        self.assertEqual(b.pick("맞는 것이 없습니다.\n\nNONE", {"pay-a"}), "NONE")
        self.assertEqual(b.pick("`pay-a`", {"pay-a"}), "pay-a")
        self.assertTrue(s.made_up(b.pick("pay-guide", {"pay-a"})))
        self.assertFalse(s.made_up(b.pick("맞는 스킬이 없습니다", {"pay-a"})))
        self.assertFalse(s.made_up("pay-a"))
        self.assertTrue(b.pick("모르겠습니다", {"pay-a"}).startswith("?"))

    def test_published_catalog(self):
        skills, questions = k.load("skills.jsonl"), k.load("questions.jsonl")
        k.check(skills, questions)
        self.assertEqual((len(skills), len(questions)), (1000, 200))
        self.assertEqual(s.problems(skills, s.read_table(DATA / "questions.jsonl")), [])


if __name__ == "__main__":
    unittest.main()
