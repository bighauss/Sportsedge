"""Owner-run CBBD/CFBD credential health. No data requests, retries or raw output."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import ssl
from urllib.error import HTTPError, URLError
from urllib.request import (HTTPRedirectHandler, HTTPSHandler, ProxyHandler,
                            Request, build_opener)


PROVIDERS = {
    "CBB": ("https://api.collegebasketballdata.com/info", "CBBD_API_KEY"),
    "CFB": ("https://api.collegefootballdata.com/info", "CFBD_API_KEY"),
}
MAX_BODY = 16_384


class _RedirectBlocked(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise _RedirectBlocked


def _read_info(req):
    opener = build_opener(ProxyHandler({}), _NoRedirect(),
                          HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(req, timeout=10) as response:
        return (response.read(MAX_BODY + 1), response.headers.get_content_type(),
                response.geturl())


def _unique_pairs(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON field")
        result[k] = v
    return result


def _count(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("invalid quota")
    return value


def check(provider, key, *, transport=None):
    if provider not in PROVIDERS:
        raise ValueError("unsupported provider")
    url, _ = PROVIDERS[provider]

    def hold(status):
        return {"provider": provider, "status": status}

    if not key:
        return hold("KEY_NOT_CONFIGURED")
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,4096}", key):
        return hold("INVALID_KEY_FORMAT")
    req = Request(url, headers={"Accept": "application/json",
                                "Authorization": "Bearer " + key}, method="GET")
    try:
        raw, kind, actual = (transport or _read_info)(req)
    except _RedirectBlocked:
        return hold("REDIRECT_BLOCKED")
    except HTTPError as exc:
        code = exc.code
        exc.close()
        if 300 <= code < 400:
            return hold("REDIRECT_BLOCKED")
        statuses = {401: "AUTH_REJECTED", 403: "ACCESS_FORBIDDEN",
                    404: "ENDPOINT_UNAVAILABLE", 429: "RATE_LIMITED"}
        return hold(statuses.get(code, "PROVIDER_UNAVAILABLE" if code >= 500
                                 else "UNEXPECTED_HTTP_STATUS"))
    except (URLError, OSError):
        return hold("NETWORK_UNAVAILABLE")
    if actual != url:
        return hold("REDIRECT_BLOCKED")
    if kind != "application/json" or not 0 < len(raw) <= MAX_BODY or key.encode() in raw:
        return hold("INVALID_RESPONSE")
    try:
        info = json.loads(raw, object_pairs_hook=_unique_pairs)
        if info is None:
            return hold("AUTH_REJECTED")
        tier = info["tierName"]
        if not isinstance(tier, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .+_-]{0,63}", tier):
            raise ValueError("invalid tier")
        limit, left = _count(info["monthlyLimit"]), _count(info["remainingCalls"])
        if (limit is None) != (left is None) or (limit is not None and left > limit):
            raise ValueError("invalid quota balance")
        reset = datetime.fromisoformat(info["resetAt"])
        if reset.utcoffset() is None or type(info["sharedPool"]) is not bool:
            raise ValueError("missing timezone or invalid pool")
        reset_utc = reset.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError, TypeError, KeyError):
        return hold("INVALID_RESPONSE")
    return {
        "provider": provider, "status": "QUOTA_EXHAUSTED" if left == 0 else "VALID",
        "tier": tier, "remaining_calls": left, "monthly_limit": limit,
        "reset_at": reset_utc,
        "shared_pool": info["sharedPool"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=PROVIDERS)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    doc = check(args.provider, os.environ.get(PROVIDERS[args.provider][1]))
    # Restricted values are written to a private staging file, never stdout.
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(doc, out, sort_keys=True)
        out.write("\n")


if __name__ == "__main__":
    main()
