#!/usr/bin/env python3
"""Fail-closed tests for pull_ngs.validate_parquet + manifest integrity.
Run: python test_pull_ngs.py  (exits non-zero on any failure). PAPER / 0u."""
import hashlib, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pandas as pd  # noqa: E402
from pull_ngs import FILES, validate_parquet  # noqa: E402

fails = []

def check(name, fn):
    try:
        fn()
        print(f"PASS {name}")
    except AssertionError as e:
        fails.append(name)
        print(f"FAIL {name}: {e}")

def expect_reject(name, path, cols, needle):
    def _():
        try:
            validate_parquet(path, cols)
        except ValueError as e:
            assert needle in str(e), f"wrong reason: {e}"
            return
        raise AssertionError("was accepted, expected rejection")
    check(name, _)

tmp = HERE / "_test_tmp"; tmp.mkdir(exist_ok=True)
cols = FILES["receiving"][1]

# 1. the real pulled file validates
check("real receiving file validates", lambda: validate_parquet(HERE / "ngs_receiving.parquet", cols))

# 2. truncated file rejected
p = tmp / "trunc.parquet"; p.write_bytes((HERE / "ngs_receiving.parquet").read_bytes()[:5000])
expect_reject("truncated file rejected", p, cols, "small")

# 3. empty file rejected
p = tmp / "empty.parquet"; p.write_bytes(b"")
expect_reject("empty file rejected", p, cols, "small")

# 4. corrupt (right size, garbage) rejected as unreadable
p = tmp / "garbage.parquet"; p.write_bytes(b"x" * 20000)
expect_reject("garbage file rejected", p, cols, "unreadable")

# 5. schema change rejected (drop a required column)
df = pd.read_parquet(HERE / "ngs_receiving.parquet").drop(columns=["avg_separation"])
p = tmp / "schema.parquet"; df.to_parquet(p)
expect_reject("schema change rejected", p, cols, "schema change")

# 6. zero-row file rejected
pd.read_parquet(HERE / "ngs_receiving.parquet").iloc[0:0].to_parquet(p)
expect_reject("zero rows rejected", p, cols, "zero rows")

# 7. manifest hashes match the files on disk
def _manifest():
    entries = [json.loads(l) for l in (HERE / "ngs_manifest.jsonl").read_text().splitlines() if l.strip()]
    assert entries, "manifest empty"
    for e in entries:
        b = (HERE / e["file"]).read_bytes()
        assert hashlib.sha256(b).hexdigest() == e["sha256"], f"hash mismatch {e['file']}"
        assert len(b) == e["bytes"], f"byte mismatch {e['file']}"
check("manifest hashes match files", _manifest)

for f in tmp.iterdir():
    f.unlink()
tmp.rmdir()
print(f"\n{7 - len(fails)}/7 passed" if not fails else f"\nFAILURES: {fails}")
sys.exit(1 if fails else 0)
