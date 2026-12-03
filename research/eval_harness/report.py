"""Standard report generator: markdown + JSON, with config hash, code hash, git head and provenance. All output is labelled
PAPER / 0u / NON_COUNTED."""
import hashlib, json, os, subprocess, glob
from datetime import datetime
from zoneinfo import ZoneInfo

H = os.path.dirname(os.path.abspath(__file__))
LABEL = "PAPER / 0u / NON_COUNTED - research only; no production change; spent holdouts refused at load."


def config_hash(cfg):
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()


def code_hash(extra_files=()):
    h = hashlib.sha256()
    for f in sorted(glob.glob(os.path.join(H, "*.py")) + glob.glob(os.path.join(H, "adapters", "*.py"))) + list(extra_files):
        h.update(os.path.relpath(f, H).encode()); h.update(open(f, "rb").read())
    return h.hexdigest()


def git_head():
    try:
        return subprocess.run(["git", "-C", H, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        return None


def _flat(d, pre=""):
    for k, v in d.items():
        if isinstance(v, dict): yield from _flat(v, f"{pre}{k}.")
        else: yield f"{pre}{k}", v


def _table(block):
    rows = [(k, v) for k, v in _flat(block) if not isinstance(v, list) or (len(v) == 2 and all(isinstance(x, (int, float)) for x in v))]
    return "\n".join(["| metric | value |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rows])


def write(out_dir, name, config, results, notes=""):
    os.makedirs(out_dir, exist_ok=True)
    meta = dict(name=name, label=LABEL, config=config, config_sha256=config_hash(config), harness_code_sha256=code_hash(),
                git_head=git_head(), generated=datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M %Z"))
    doc = dict(meta=meta, results=results)
    jp = os.path.join(out_dir, f"{name}.json"); mp = os.path.join(out_dir, f"{name}.md")
    json.dump(doc, open(jp, "w"), indent=1, default=str)
    md = [f"# {name}", "", f"**{LABEL}**", "", f"* config sha256 `{meta['config_sha256']}`", f"* harness code sha256 `{meta['harness_code_sha256']}`",
          f"* git head `{meta['git_head']}`", f"* generated {meta['generated']}", ""]
    if notes: md += [notes, ""]
    for sec, block in results.items():
        md += [f"## {sec}", ""]
        if isinstance(block, dict):
            prov = block.get("provenance")
            if prov:
                md += ["provenance:", "", "| book | consensus | close_trust | n | dev-grade |", "|---|---|---|---|---|"]
                md += [f"| {p['book']} | {p['is_consensus']} | {p['close_trust']} | {p['n']} | {p['development_grade']} |" for p in prov] + [""]
            md += [_table({k: v for k, v in block.items() if k != "provenance"}), ""]
        else:
            md += [str(block), ""]
    open(mp, "w").write("\n".join(md))
    return jp, mp, meta
