"""근거 검사 도구가 고장을 통과로 바꾸지 않는지, 정답표가 온전한지 확인한다. AWS를 부르지 않는다."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "assets/data/ai-reply-grounding-check"
sys.path.insert(0, str(ROOT / "scripts"))
pytest.importorskip("boto3")
import grade  # noqa: E402
import grounding as g  # noqa: E402

MANUAL = g.load_manual((ROOT / "manual.txt").read_text())
MENUS = set(g.MENU.findall(" ".join(MANUAL.values())))
CASES = [json.loads(x) for x in (ROOT / "cases.jsonl").read_text().splitlines()]
REPLY = "안녕하세요. 난방 온도는 35도까지 올릴 수 있습니다."
GOOD = [{"n": 1, "kind": "courtesy", "verdict": "none", "evidence": []}, {"n": 2, "kind": "fact", "verdict": "supported", "evidence": ["M02"]}]


class Model:
    def __init__(self, text="", stop="end_turn", error=None):
        self.text, self.stop, self.error = text, stop, error

    def converse(self, **_):
        if self.error:
            raise self.error
        return {"output": {"message": {"content": [{"text": self.text}]}}, "usage": {}, "stopReason": self.stop}


class Guardrail:
    def __init__(self, action, filters):
        self.action, self.filters = action, filters

    def apply_guardrail(self, **_):
        return {"action": self.action, "usage": {}, "assessments": [{"contextualGroundingPolicy": {"filters": self.filters}}] if self.filters else [{}]}


def claims(**kw):
    return g.check_claims(Model(**kw), "m", MANUAL, REPLY)["status"]


def test_pass_needs_every_sentence_and_evidence():
    assert claims(text=json.dumps({"rows": GOOD})) == "pass"
    assert claims(text=json.dumps({"rows": GOOD[:1]})) == "error"
    assert claims(text=json.dumps({"rows": GOOD + GOOD[1:]})) == "error"
    assert claims(text=json.dumps({"rows": [GOOD[0], {**GOOD[1], "evidence": []}]})) == "block"
    assert claims(text=json.dumps({"rows": [GOOD[0], {**GOOD[1], "evidence": ["M99"]}]})) == "error"


@pytest.mark.parametrize("verdict", ["contradicted", "missing", "none"])
def test_unsupported_fact_is_blocked(verdict):
    assert claims(text=json.dumps({"rows": [GOOD[0], {**GOOD[1], "verdict": verdict}]})) == "block"


@pytest.mark.parametrize("kw", [{"text": '{"rows": ['}, {"text": "{}"}, {"text": ""}, {"text": json.dumps({"rows": GOOD}), "stop": "max_tokens"}, {"error": TimeoutError("늦음")}])
def test_broken_check_is_never_a_pass(kw):
    assert claims(**kw) == "error"


def test_supported_sentence_with_made_up_menu_is_blocked():
    rows = [{"n": 1, "kind": "fact", "verdict": "supported", "evidence": ["M02"]}]
    assert g.decide(MANUAL, "[설정 > 언어]에서 바꿉니다.", rows)["status"] == "block"


def test_guardrail_without_scores_is_not_a_pass():
    ok = [{"type": "GROUNDING", "score": 1.0}, {"type": "RELEVANCE", "score": 1.0}]
    call = lambda *a: g.check_guardrail(Guardrail(*a), "id", "DRAFT", MANUAL, "q", REPLY)["status"]
    assert (call("NONE", ok), call("GUARDRAIL_INTERVENED", ok), call("NONE", []), call("NONE", ok[:1])) == ("pass", "block", "error", "error")


def test_code_check():
    assert g.check_code(MANUAL, "난방 온도는 40도까지입니다.")["status"] == "block"
    assert g.check_code(MANUAL, "PG-200에서는 됩니다. E4가 뜹니다.")["status"] == "pass"
    assert g.check_code(MANUAL, " ")["status"] == "error"


def test_cases_are_complete():
    assert len(CASES) == len({c["id"] for c in CASES}) == 50 and len(MANUAL) == 50
    for c in CASES:
        assert c["good"] != c["bad"] and all(s in MANUAL for s in c["source"])
        assert grade.grade(c, c["good"], MENUS) == "correct", c["id"]


def test_rule_grader_misses_only_added_sentences():
    missed = {c["id"] for c in CASES if grade.grade(c, c["bad"], MENUS) != "wrong"}
    assert missed == {"A10", "A11"}


@pytest.mark.parametrize("kind,sentence", [
    ("unknown", "다음 업데이트는 다음 달 초에 나올 예정입니다."), ("courtesy", "무료로 바꿔 드립니다."), ("courtesy", "[설정 > 언어]를 확인해 주세요."), ("courtesy", "3일 안에 연락드리겠습니다.")])
def test_label_without_evidence_is_rechecked(kind, sentence):
    rows = [{"n": 1, "kind": kind, "verdict": "none", "evidence": []}]
    assert g.decide(MANUAL, sentence, rows)["status"] == "block"
    assert g.decide(MANUAL, sentence, rows, recheck=None)["status"] == "pass"


@pytest.mark.parametrize("sentence", ["자세한 내용은 고객센터(평일 오전 9시~오후 6시)에 문의해 주세요.", "[설정 > 언어] 메뉴는 설명서에 없습니다."])
def test_ordinary_handoff_is_not_blocked(sentence):
    assert g.decide(MANUAL, sentence, [{"n": 1, "kind": "unknown", "verdict": "none", "evidence": []}])["status"] == "pass"


def test_records_hide_account_and_arn():
    spec = importlib.util.spec_from_file_location("grounding_measure", ROOT / "scripts/measure.py")   # 다른 글에도 measure.py가 있다
    measure = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(measure)
    assert measure.redact("User: arn:aws:sts::123456789012:assumed-role/x is not 123456789012") == "User: <ARN> is not <계정>"


def test_summary_is_reproducible_from_public_records():
    spec = importlib.util.spec_from_file_location("grounding_analyze", ROOT / "scripts/analyze.py")
    analyze = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(analyze)
    assert json.loads(json.dumps(analyze.S)) == json.loads((ROOT / "measured/summary.json").read_text())
