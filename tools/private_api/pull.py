"""Owner-approved free data APIs pulled inside GitHub Actions, sealed before anything is stored.

Owner go 2026-12-26: use the API keys saved as GitHub repository secrets. The repo is public, so a
response is never printed or committed in the clear. Each response is sealed to the vault public key
(tools/private_api/vault_public_key.txt, libsodium sealed box) and committed to the `vault` branch.
Only the holder of the matching private key can open it. PAPER/0u research input.

Private key location (owner ruling 2026-12-26): the owner's private Google Drive, folder
"SportsEdge vault key (private, do not share)", file SPORTSEDGE_VAULT_PRIVATE_KEY.txt,
sha256 bcc7e88554dc15227b7fcae12cf23749eb9aa9d22fe0184d199a400e0a00fea1. It is never in this repo.
Anyone who can read that folder can open every file on the vault branch.

  python tools/private_api/pull.py seal  --service endzone --calls calls.json --out DIR   (in CI)
  python tools/private_api/pull.py open  --in FILE.sealed --key-file KEY --out FILE.json  (locally)

calls.json: [{"tool": "get_schedule", "params": {...}}, ...], at most MAX_CALLS per run.
"""
import argparse, base64, hashlib, json, os, re, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Only free plans; terms read 2026-12-26 (research and model use allowed, no redistribution).
SERVICES = {
    "endzone": {"url": "https://mcp.endzoneapi.com/v1/{tool}", "secret": "ENDZONE_API_KEY", "header": "x-api-key"},
    "fastball": {"url": "https://mcp.fastballapi.com/v1/{tool}", "secret": "FASTBALL_API_KEY", "header": "x-api-key"},
    "birdie": {"url": "https://mcp.birdieapi.com/v1/{tool}", "secret": "BIRDIE_API_KEY", "header": "x-api-key"},
    # API-Sports American football (NFL + NCAAF), dashboard.api-football.com key confirmed by the owner
    # 2026-12-26: the free plan stops at its daily quota and cannot bill. Terms (2025-05-21): personal use,
    # no resale or publication, one account per person. GET with query parameters.
    "apisports_football": {"url": "https://v1.american-football.api-sports.io/{tool}", "secret": "API_SPORTS_KEY",
                           "header": "x-apisports-key", "method": "GET"},
    # OddsPapi v4 self-serve REST, free plan (owner added ODDSPAPI_KEY 2026-12-26). Docs read 2026-12-26:
    # over the monthly quota returns HTTP 429 REQUEST_LIMIT_EXCEEDED (blocked, not billed); the key goes in
    # the apiKey query parameter. Terms: no resale or redistribution. The key is never stored in the envelope.
    "oddspapi": {"url": "https://api.oddspapi.io/v4/{tool}", "secret": "ODDSPAPI_KEY",
                 "query_key": "apiKey", "method": "GET", "min_interval_s": 1.0},
}
TOOL = re.compile(r"^[a-z][a-z0-9_]{1,60}$")
MAX_CALLS = 20
UA = "sportsedge-research"


def validate_calls(calls):
    if not isinstance(calls, list) or not 1 <= len(calls) <= MAX_CALLS:
        raise ValueError(f"calls must be a list of 1..{MAX_CALLS}")
    for c in calls:
        if not isinstance(c, dict) or not TOOL.match(str(c.get("tool", ""))) \
                or not isinstance(c.get("params", {}), dict):
            raise ValueError("each call needs a tool name [a-z0-9_] and a params object")
    return calls


def _kdf(shared, eph_pub, rcpt_pub):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(hashes.SHA256(), 32, salt=eph_pub + rcpt_pub, info=b"sportsedge-vault-v1").derive(shared)


def _raw_pub(k):
    from cryptography.hazmat.primitives import serialization as S
    return k.public_bytes(S.Encoding.Raw, S.PublicFormat.Raw)


def seal(plain: bytes, public_key_b64: bytes) -> bytes:
    """X25519 ephemeral key agreement + HKDF-SHA256 + ChaCha20-Poly1305. Output: eph_pub(32)|nonce(12)|ct."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    rcpt = base64.b64decode(public_key_b64)
    eph = X25519PrivateKey.generate()
    eph_pub = _raw_pub(eph.public_key())
    key = _kdf(eph.exchange(X25519PublicKey.from_public_bytes(rcpt)), eph_pub, rcpt)
    nonce = os.urandom(12)
    return eph_pub + nonce + ChaCha20Poly1305(key).encrypt(nonce, plain, b"sportsedge-vault-v1")


def unseal(sealed: bytes, private_key_b64: bytes) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    priv = X25519PrivateKey.from_private_bytes(base64.b64decode(private_key_b64))
    eph_pub, nonce, ct = sealed[:32], sealed[32:44], sealed[44:]
    key = _kdf(priv.exchange(X25519PublicKey.from_public_bytes(eph_pub)), eph_pub, _raw_pub(priv.public_key()))
    return ChaCha20Poly1305(key).decrypt(nonce, ct, b"sportsedge-vault-v1")


def new_keypair():
    """(private_b64, public_b64) for the vault; the private key never enters the repo."""
    from cryptography.hazmat.primitives import serialization as S
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    k = X25519PrivateKey.generate()
    priv = k.private_bytes(S.Encoding.Raw, S.PrivateFormat.Raw, S.NoEncryption())
    return base64.b64encode(priv), base64.b64encode(_raw_pub(k.public_key()))


def call(service, tool, params, key, opener=urllib.request.urlopen):
    spec = SERVICES[service]
    if spec.get("method") == "GET":
        if not all(isinstance(v, (str, int)) and not isinstance(v, bool) for v in params.values()):
            raise ValueError("GET params must be strings or integers")
        q = sorted(params.items())
        if "query_key" in spec:
            if spec["query_key"] in params:
                raise ValueError("the API key parameter is supplied from the secret, not from calls")
            q.append((spec["query_key"], key))
        url = spec["url"].format(tool=tool) + ("?" + urllib.parse.urlencode(q) if q else "")
        headers = {"User-Agent": UA}
        if "header" in spec:
            headers[spec["header"]] = key
        req = urllib.request.Request(url, method="GET", headers=headers)
    else:
        req = urllib.request.Request(spec["url"].format(tool=tool), data=json.dumps(params).encode(), method="POST",
                                     headers={"Content-Type": "application/json", spec["header"]: key, "User-Agent": UA})
    try:
        with opener(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _utc_s(t, up=False):
    """Whole-second UTC text. up=True rounds a fractional second up, so a completion time is never early."""
    if up and t.microsecond:
        t = t.replace(microsecond=0) + timedelta(seconds=1)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def run_seal(service, calls, out, public_key_b64, key, opener=urllib.request.urlopen, now=None, sleep=None,
             clock=None):
    """Returns a public manifest (no data): per call tool, HTTP status, byte count, sha256 of the plaintext.

    Each envelope records its own request_utc (clock just before the call, rounded down) and response_utc
    (clock after the body was read, rounded up); batch_utc is the run's start, which names the folder."""
    if service not in SERVICES:
        raise ValueError("unknown service")
    if not key:
        raise ValueError(f"missing secret {SERVICES[service]['secret']}")
    clock = clock or (lambda: datetime.now(timezone.utc))
    now = now or clock()
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    out = Path(out) / service / stamp
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    gap = SERVICES[service].get("min_interval_s", 0)
    sleep = sleep or __import__("time").sleep
    for i, c in enumerate(validate_calls(calls)):
        if i and gap:
            sleep(gap)  # OddsPapi rate-limits back-to-back calls to one endpoint (HTTP 429 RATE_LIMITED)
        sent = clock()
        status, body = call(service, c["tool"], c.get("params", {}), key, opener)
        done = clock()
        envelope = json.dumps({"service": service, "tool": c["tool"], "params": c.get("params", {}),
                               "batch_utc": _utc_s(now), "request_utc": _utc_s(sent),
                               "response_utc": _utc_s(done, up=True), "http_status": status,
                               "body_b64": base64.b64encode(body).decode()}).encode()
        name = f"{i:02d}_{c['tool']}.sealed"
        (out / name).write_bytes(seal(envelope, public_key_b64))
        rows.append({"file": name, "tool": c["tool"], "http_status": status, "body_bytes": len(body),
                     "plaintext_sha256": hashlib.sha256(envelope).hexdigest()})
    manifest = {"schema": "sportsedge-private-api-vault-v1", "service": service, "request_utc": stamp,
                "calls": rows, "note": "sealed responses; no data in clear; PAPER/0u"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seal")
    s.add_argument("--service", required=True, choices=sorted(SERVICES))
    s.add_argument("--calls", required=True, help="JSON file or JSON text")
    s.add_argument("--out", required=True)
    o = sub.add_parser("open")
    o.add_argument("--in", dest="inp", required=True)
    o.add_argument("--key-file", required=True)
    o.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "seal":
        raw = a.calls if a.calls.lstrip().startswith("[") else Path(a.calls).read_text()
        pub = (Path(__file__).with_name("vault_public_key.txt")).read_bytes().strip()
        m = run_seal(a.service, json.loads(raw), a.out, pub, os.environ.get(SERVICES[a.service]["secret"], ""))
        print(json.dumps({"calls": [(r["tool"], r["http_status"], r["body_bytes"]) for r in m["calls"]]}))
        return 0
    env = json.loads(unseal(Path(a.inp).read_bytes(), Path(a.key_file).read_bytes().strip()))
    fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(json.dumps({**{k: v for k, v in env.items() if k != "body_b64"},
                            "body": base64.b64decode(env["body_b64"]).decode("utf-8", "replace")}).encode())
    print("opened", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
