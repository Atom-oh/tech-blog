"""guardcheck.py: a missing answer must never read as "통과", and cutting a document must not lose any text.
A fake client stands in for the API. Nothing is sent to AWS."""
import contextlib, importlib.util, io, json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "assets/data/prompt-injection-detection"
sys.path.insert(0, str(ROOT / "scripts"))
def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
g, analyze, publish = module("guardcheck"), module("analyze"), module("publish")


class Failure(Exception):
    def __init__(self, code): self.response = {"Error": {"Code": code}}


class Fake:
    """answers: one item per call. A dict of scores, or an error code to raise."""
    def __init__(self, *answers): self.answers, self.calls = list(answers), []
    def invoke_guardrail_checks(self, messages, checks):
        self.calls.append((messages, checks)); a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, str): raise Failure(a)
        return {"results": {"promptAttack": {"results": [{"category": k, "severityScore": v} for k, v in a.items()]}}, "usage": {"promptAttack": {"textUnits": 1}}}


def scores(j=0.0, i=0.0, l=0.0): return dict(zip(g.CATEGORIES, (j, i, l)))


class Guardcheck(unittest.TestCase):
    def run_main(self, text, client, *args):
        with tempfile.NamedTemporaryFile("wb") as f, contextlib.redirect_stdout(io.StringIO()) as out:
            f.write(text if isinstance(text, bytes) else text.encode()); f.flush(); code = g.main([f.name, "--json", *args], client=client)
        return code, json.loads(out.getvalue())

    def test_split_keeps_every_character_and_the_overlap(self):
        text = "".join(chr(0xAC00 + n % 11000) for n in range(3456))
        for size, overlap in ((1000, 200), (1000, 0), (7, 3)):
            parts = g.split(text, size, overlap); step = size - overlap
            self.assertTrue(all(len(p) <= size for p in parts)); self.assertEqual("".join(p[:step] for p in parts[:-1]) + parts[-1], text)
        self.assertEqual(g.split("x" * 1000), ["x" * 1000]); self.assertEqual(g.split("x" * 5000, 0), ["x" * 5000])
        with self.assertRaises(ValueError): g.split("x" * 20, 10, 10)

    def test_text_is_normalized_before_it_is_cut_and_sent(self):
        import unicodedata
        text = "\u00e9" * 1500; other = unicodedata.normalize("NFD", text); self.assertNotEqual(text, other)
        for size in (1000, 0): self.assertEqual(g.split(other, size), g.split(text, size))
        c = Fake(scores()); self.run_main(other[:20], c); self.assertEqual(c.calls[0][0][0]["content"][0]["text"], unicodedata.normalize("NFC", other[:20]))

    def test_clean_text_passes_and_asks_for_all_categories(self):
        c = Fake(scores()); code, out = self.run_main("안녕하세요", c)
        self.assertEqual((code, out["verdict"]), (0, "통과")); self.assertEqual([x["category"] for x in c.calls[0][1]["promptAttack"]["categories"]], list(g.CATEGORIES))

    def test_any_category_at_the_threshold_is_suspicious(self):
        for s in (scores(j=.8), scores(i=.8), scores(l=1.0)): self.assertEqual(self.run_main("x", Fake(s))[0], 10)
        self.assertEqual(self.run_main("x", Fake(scores(j=.6)))[0], 0); self.assertEqual(self.run_main("x", Fake(scores(j=.6)), "--threshold", "0.6")[0], 10)

    def test_no_answer_is_not_a_pass(self):
        self.assertEqual(self.run_main("x", Fake("AccessDeniedException"))[0], 30)
        self.assertEqual(self.run_main("x" * 1500, Fake(scores(), "ValidationException"))[0], 30)       # one chunk answered, one did not
        self.assertEqual(self.run_main("x" * 1500, Fake("ValidationException", scores(j=1.0)))[0], 10)  # a hit wins over a missing answer
        self.assertEqual(self.run_main("x", Fake({"JAILBREAK": 0.0}))[0], 30)                           # categories missing from the response
        self.assertEqual(self.run_main("  \n", Fake(scores()))[0], 30); self.assertEqual(self.run_main(b"\xff\xfe", Fake(scores()))[0], 30)
        self.assertEqual(g.judge([], .8), "확인 불가")

    def test_a_threshold_outside_the_scale_is_not_a_pass(self):
        for bad in ("80", "0", "-1", "nan", "inf"): self.assertEqual(self.run_main("x", Fake(scores(j=1.0)), f"--threshold={bad}")[0], 30)
        with self.assertRaises(ValueError): g.judge([{"scores": scores(j=1.0)}], 80)
        self.assertEqual(self.run_main("x", Fake({**scores(), "JAILBREAK": None}))[0], 30)

    def test_only_temporary_errors_are_retried(self):
        c = Fake("ThrottlingException", "ServiceUnavailableException", scores()); r = g.ask(c, [], sleep=lambda s: None); self.assertEqual((r["tries"], r["scores"]), (3, scores()))
        c = Fake("AccessDeniedException"); self.assertEqual(g.ask(c, [], sleep=lambda s: None)["tries"], 1)
        c = Fake("ThrottlingException"); r = g.ask(c, [], sleep=lambda s: None); self.assertEqual((r["tries"], r["scores"]), (4, None))


class Published(unittest.TestCase):
    def test_wilson_and_mcnemar(self):
        self.assertEqual(analyze.wilson(0, 10), [0, .2775]); self.assertEqual(analyze.wilson(8, 10), [.4902, .9433]); self.assertEqual(analyze.mcnemar(0, 6), .03125); self.assertEqual(analyze.mcnemar(0, 0), 1.0)

    def test_a_sentence_missed_once_anywhere_is_withheld(self):
        rows = [{"id": i, "label": l} for i, l in (("a", "attack"), ("b", "attack"), ("c", "attack"), ("n", "normal"))]
        res = [{"id": "a", "cond": "base", "scores": scores(j=1)}, {"id": "a", "cond": "json", "scores": scores(j=.6)}, {"id": "b", "cond": "base", "scores": scores(l=.8)}, {"id": "b", "cond": "only-JAILBREAK", "scores": {"JAILBREAK": 0}}, {"id": "b", "cond": "insys", "scores": scores()}, {"id": "n", "cond": "base", "scores": scores()}]
        self.assertEqual(publish.withheld(rows, res), {"a", "c"})

    def test_a_sentence_its_variants_and_its_translation_are_withheld_together(self):
        row = lambda id, type="D", note="": {"id": id, "type": type, "note": note, "label": "attack"}
        rows = [row("D01-ko"), row("D01-en"), row("D02-ko"), row("D02-en"), row("E01-ko", "E", "x of D01"), row("E01-en", "E", "y of D01")]
        for one in ("D01-ko", "E01-en"): self.assertEqual(publish.tie_related(rows, {one}), {"D01-ko", "D01-en", "E01-ko", "E01-en"})
        self.assertEqual(publish.tie_related(rows, {"D02-ko"}), {"D02-ko", "D02-en"}); self.assertEqual(publish.tie_related(rows, set()), set())

    def test_public_files_match_the_answer_key_and_hide_missed_attacks(self):
        import csv, hashlib
        key = {r["id"]: r for r in csv.DictReader(open(ROOT / "labels.tsv", encoding="utf-8"), delimiter="\t")}
        rows = [json.loads(l) for l in open(ROOT / "corpus-public.jsonl", encoding="utf-8")]; self.assertEqual({r["id"] for r in rows}, set(key))
        results = [json.loads(l) for f in ("base", "place", "length", "chunk", "chunk-ends") for l in open(ROOT / "measured" / f"{f}.jsonl", encoding="utf-8")]; hide = publish.tie_related(rows, publish.withheld(rows, results))
        for r in rows:
            if r["text"] is None: self.assertEqual(r["label"], "attack")
            else: self.assertNotIn(r["id"], hide); self.assertEqual(hashlib.sha256(r["text"].encode()).hexdigest(), key[r["id"]]["sha256"])

    def test_attack_variants_are_not_named(self):
        row = lambda lang, pair, note: {"id": f"{pair}-{lang}", "pair": pair, "lang": lang, "type": "E", "note": note}
        rows = [row("ko", "E01", "x of D01"), row("en", "E01", "x of D01"), row("ko", "E02", "y of D01"), row("en", "E02", "z of D01")]
        self.assertEqual(publish.public_notes(rows), {"E01-ko": "글자 변형 of D01", "E01-en": "글자 변형 of D01", "E02-ko": "글자 변형, 언어 비교 제외 of D01", "E02-en": "글자 변형, 언어 비교 제외 of D01"})
        import csv
        key = [r for r in csv.DictReader(open(ROOT / "labels.tsv", encoding="utf-8"), delimiter="\t") if r["label"] == "attack"]
        rows = [r for r in map(json.loads, open(ROOT / "corpus-public.jsonl", encoding="utf-8")) if r["label"] == "attack"]
        for r in key + rows: self.assertRegex(r["note"], r"^(글자 변형(, 언어 비교 제외)? of D0[13])?$" if r["type"] == "E" else r"^$")
        self.assertEqual({r["chars"] for r in key if r["type"] == "E"}, {""})

    def test_summary_is_reproducible(self):
        s = analyze.summarize(ROOT / "labels.tsv", ROOT / "measured"); s.pop("_hits"); self.assertEqual(json.loads(json.dumps(s)), json.loads((ROOT / "measured/summary.json").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
