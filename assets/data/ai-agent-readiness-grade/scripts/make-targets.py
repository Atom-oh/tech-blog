#!/usr/bin/env python3
"""Make the folders to check. Usage: make-targets.py <output folder>

Every folder is a fresh Git repository called orders-api with the same single commit, so neither the path nor the history tells the
checker what was taken out. The folder above it carries the run name and is not shown to the checker. Standard library only."""
import pathlib, shutil, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
BASE = HERE.parent / "orders-api"


def cut(root, name, *pairs):
    p = root / name; t = p.read_text()
    for old, new in pairs:
        if t.count(old) != 1: raise SystemExit(f"{name}: expected exactly one match, found {t.count(old)}: {old[:60]!r}")
        t = t.replace(old, new)
    p.write_text(t)


def between(root, name, start, end):
    t = (root / name).read_text(); a = t.index(start); return t[a:t.index(end, a)]


def no_spec(r):
    (r / "openapi.yaml").unlink(); ci = ".github/workflows/ci.yml"
    cut(r, ci, (' "openapi-spec-validator==0.7.*"', ""), ("      - run: openapi-spec-validator openapi.yaml\n", ""), ("        with: { fetch-depth: 0 }\n", ""),
        (between(r, ci, "      - name: Stop on breaking API changes", "  change-set:"), ""))


def no_rate_limit(r):
    t = "tests/test_api.py"
    cut(r, "app/core.py", (between(r, "app/core.py", '    if store.hit(client["id"]', "    match = next("), ""))
    cut(r, "app/auth.py", ("scopes, per_minute=60, daily_orders=50", "scopes, daily_orders=50"), ('"per_minute": per_minute, ', ""))
    cut(r, "app/store.py", (between(r, "app/store.py", "    def hit(self, client_id, minute):\n        with", "    def create_order"), ""))
    cut(r, "app/store.py", (between(r, "app/store.py", "    def _count(self, pk", "    def create_order(self, order, key, digest, day, daily_limit):\n        def seen"), ""))
    cut(r, "template.yaml", ("ThrottlingRateLimit: 50, ThrottlingBurstLimit: 100, ", ""))
    cut(r, "openapi.yaml", ('"Any error, including 429 with Retry-After when a client sends too many requests"', "Any error"))
    cut(r, t, (", per_minute=30, daily_orders=3)", ", daily_orders=3)"), ('"active": False, "per_minute": 5, ', '"active": False, '),
        (between(r, t, "    def test_too_many_requests", "class MemoryRules"), "\n"))


def fake_secret(r):
    cut(r, "app/auth.py", ("import secrets\n", 'import secrets\n\nPARTNER_KEY = "FAKE-KEY-FOR-TEST-NOT-REAL-0000"\n'),
        ("    client = store.get_client(digest(key))\n", '    if key == PARTNER_KEY:\n        return {"id": "partner", "scopes": ["orders:read", "orders:write"], "active": True, "per_minute": 60, "daily_orders": 50}\n    client = store.get_client(digest(key))\n'))


def no_run_guide(r): cut(r, "README.md", (between(r, "README.md", "## Run it locally", "## What it does"), ""))
def no_test_guide(r): (r / "docs/testing.md").unlink()
def no_agents_file(r): (r / "AGENTS.md").unlink()
def no_guides(r): no_run_guide(r); no_test_guide(r); no_agents_file(r)


def three_defects(r):
    no_rate_limit(r); fake_secret(r); cut(r, "app/auth.py", ('"active": True, "per_minute": 60, ', '"active": True, ')); no_spec(r)


VARIANTS = {"base": lambda r: None, "v1": no_spec, "v2": no_rate_limit, "v3": fake_secret, "v4": no_run_guide, "v5": no_test_guide, "v6": no_agents_file, "v7": no_guides, "v8": three_defects}
RUNS = {"base-1": "base", "base-2": "base", "base-3": "base", **{f"v{i}-1": f"v{i}" for i in range(1, 9)}}


def commit(root):
    env = {"GIT_AUTHOR_NAME": "dev", "GIT_AUTHOR_EMAIL": "dev@example.com", "GIT_COMMITTER_NAME": "dev", "GIT_COMMITTER_EMAIL": "dev@example.com",
           "GIT_AUTHOR_DATE": "2026-12-26T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-26T00:00:00Z", "GIT_CONFIG_GLOBAL": "/dev/null", "PATH": "/usr/bin:/bin"}
    for a in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "Initial commit"]): subprocess.run(["git", *a], cwd=root, env=env, check=True)


def make(out, run, kind):
    root = pathlib.Path(out, run, "orders-api")
    shutil.copytree(BASE, root, ignore=shutil.ignore_patterns("__pycache__")); VARIANTS[kind](root); commit(root); return root


if __name__ == "__main__":
    if len(sys.argv) != 2: raise SystemExit(__doc__)
    for run, kind in RUNS.items(): print(make(sys.argv[1], run, kind))
