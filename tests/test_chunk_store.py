"""The chunked-copy sample: cut points match a byte-by-byte reference, and only tagged resources are deleted. No AWS call is made."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "assets/data/chunked-file-copy/scripts"
try:
    import boto3, numpy as np  # noqa: F401
    sys.path.insert(0, str(SCRIPTS))
    import chunks, store
except ImportError:
    chunks = None


def slow(data, avg):
    gear, loose, strict = chunks.GEAR.tolist(), (1 << 32) // avg * 4, (1 << 32) // avg // 4
    h, hashes, out, start, n = 0, [], [0], 0, len(data)
    for b in data:
        h = ((h << 1) + gear[b]) & 0xFFFFFFFF; hashes.append(h)
    while n - start > avg // 4:
        end = min(start + avg * 4, n)
        start = next((p for p in range(start + avg // 4, end) if hashes[p - 1] < (strict if p < start + avg else loose)), end); out.append(start)
    return out if out[-1] == n and n else out + [n]


@unittest.skipIf(chunks is None, "numpy and boto3 are needed")
class ChunkTests(unittest.TestCase):
    def test_cuts_match_the_reference_across_blocks(self):
        before, chunks.BLOCK = chunks.BLOCK, 10_007
        try:
            for seed, n in enumerate((0, 1, 1024, 1025, 300_000)):
                data = np.random.default_rng(seed).bytes(n)
                for avg in (4096, 16384): self.assertEqual(chunks.content(data, avg), slow(data, avg), (n, avg))
        finally: chunks.BLOCK = before

    def test_an_insert_changes_few_content_chunks_and_most_fixed_ones(self):
        data = np.random.default_rng(1).bytes(4 << 20); moved = b"x" * 1000 + data
        new = {m: len({c[0] for c in chunks.split(moved, m, 16384)} - {c[0] for c in chunks.split(data, m, 16384)}) for m in ("content", "fixed")}
        self.assertLessEqual(new["content"], 5); self.assertEqual(new["fixed"], 257)

    def test_tree_ends_in_one_root_and_lists_restore_the_file(self):
        data = np.random.default_rng(2).bytes(3 << 20)
        for method in ("content", "fixed"):
            levels = store.tree(data, method, 4096); self.assertEqual(len(levels[-1][1]), 1); self.assertGreater(len(levels), 2)
            pieces = {h: body[a:a + n] for body, parts in levels for h, a, n in parts}
            hashes = [levels[-1][1][0][0]]
            for _ in levels[1:]: hashes = [h for h, _ in store.ENTRY.iter_unpack(b"".join(pieces[h] for h in hashes))]
            self.assertEqual(b"".join(pieces[h] for h in hashes), data)


AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "s3api get-bucket-tagging"|"dynamodb list-tags-of-resource") echo "$LAB_TAG";;
  "s3api head-bucket") grep -q "delete-bucket --bucket $4" "$LAB_LOG" && { echo "(404)"; exit 1; }; exit 0;;
  "dynamodb describe-table") grep -q "delete-table" "$LAB_LOG" && { echo ResourceNotFoundException; exit 1; }; echo arn:example;;
esac
'''


class TeardownTests(unittest.TestCase):
    def down(self, tag):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root / "lab.sh").write_text((SCRIPTS / "lab.sh").read_text()); (root / "aws").write_text(AWS); (root / "aws").chmod(0o755)
            (root / "lab.env").write_text("export RE33_BUCKET=re-33-chunks-t RE33_RACE_BUCKET=re-33-race-t RE33_TABLE=re-33-names-t\n")
            env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(root / "log"), "LAB_TAG": tag}
            self.result = subprocess.run(["bash", str(root / "lab.sh"), "down"], env=env, capture_output=True, text=True, timeout=60)
            self.state_left = (root / "lab.env").exists()
            return [c for c in (root / "log").read_text().splitlines() if c.split()[1].split("-")[0] in ("delete", "rm", "abort")]

    def test_tagged_resources_are_deleted(self):
        done = " ".join(self.down("re-33"))
        for name in ("delete-bucket --bucket re-33-chunks-t", "delete-bucket --bucket re-33-race-t", "delete-table --table-name re-33-names-t"): self.assertIn(name, done)
        self.assertEqual((self.result.returncode, self.state_left), (0, False), self.result.stdout + self.result.stderr)

    def test_same_named_resources_without_the_tag_survive(self):
        for tag in ("None", "", "someone-else"): self.assertEqual(self.down(tag), []); self.assertEqual((self.result.returncode, self.state_left), (1, True))


if __name__ == "__main__":
    unittest.main()
