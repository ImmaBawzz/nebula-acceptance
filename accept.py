"""Owner-controlled acceptance policy and read-only GitHub state."""

import hashlib, http.client, json, os, re, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = 1107652422
APP = 6305596
INSTALL = 195053453
NAME = "ImmaBawzz/NebulaCore"
PREFIX = "/repos/" + NAME
CONTEXT = "Vermanaut Independent / Acceptance"
TESTS = ["ORDER-01", "REGISTRY-01", "REGISTRY-02", "CORE-COMPILE", "CLI-01", "DOC-01"]
FILES = [
    "accept.py",
    "worker.py",
    "registry.cpp",
    "publish.py",
    ".github/workflows/accept.yml",
]


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(x):
    return hashlib.sha256(
        json.dumps(x, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def policy():
    return digest(
        [
            REPO,
            APP,
            TESTS,
            [(p, hashlib.sha256((ROOT / p).read_bytes()).hexdigest()) for p in FILES],
        ]
    )


def api(path, token=None, body=None):
    conn = http.client.HTTPSConnection("api.github.com", timeout=25)
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "nebula-independent",
        "Content-Type": "application/json",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        conn.request(
            "POST" if body else "GET", path, json.dumps(body) if body else None, headers
        )
        r = conn.getresponse()
        need(r.status in (200, 201), "GitHub HTTP " + str(r.status))
        return json.loads(r.read(6000000))
    finally:
        conn.close()


def sha(v):
    need(isinstance(v, str) and re.fullmatch("[a-f0-9]{40}", v), "SHA missing")
    return v


def current(pr, token):
    need(type(pr) == int and pr > 0, "PR number")
    p = api(PREFIX + "/pulls/" + str(pr), token)
    need(
        p["number"] == pr
        and p["base"]["repo"]["id"] == REPO
        and p["base"]["ref"] == "main"
        and p["state"] == "open"
        and not p["draft"]
        and p["mergeable"] is True,
        "not ready",
    )
    base, head, merge = map(
        sha, [p["base"]["sha"], p["head"]["sha"], p["merge_commit_sha"]]
    )
    need(
        [v["sha"] for v in api(PREFIX + "/git/commits/" + merge, token)["parents"]]
        == [base, head],
        "merge parents",
    )
    return dict(
        repo=REPO,
        pr=pr,
        base=base,
        head=head,
        merge=merge,
        policy=policy(),
        tests=TESTS,
        publisher=APP,
        revision=sha(os.environ["GITHUB_SHA"]),
        run=int(os.environ["GITHUB_RUN_ID"]),
        attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]),
    )


def scope(b):
    return digest({k: v for k, v in b.items() if k not in ("run", "attempt")})


def existing(b, token):
    runs = api(
        PREFIX + "/commits/" + b["merge"] + "/check-runs?filter=all&per_page=100", token
    )
    need(runs["total_count"] <= 100, "check pagination needed")
    hits = [c for c in runs["check_runs"] if c["name"] == CONTEXT]
    need(
        all(c["app"]["id"] == APP and c["head_sha"] == b["merge"] for c in hits),
        "unexpected publisher",
    )
    if not hits:
        return False
    last = max(hits, key=lambda c: c["id"])
    return (
        last["status"] == "completed"
        and last["conclusion"] in ("failure", "success")
        and (last.get("external_id") or "").startswith(scope(b) + ".")
    )


def output(name, value):
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(name + "=" + json.dumps(value, separators=(",", ":")) + "\n")


def pending(token):
    r = api(PREFIX, token)
    need(
        r["id"] == REPO and r["default_branch"] == "main" and not r["private"],
        "target changed",
    )
    page = 1
    while True:
        rows = api(
            PREFIX + "/pulls?state=open&base=main&per_page=50&page=" + str(page), token
        )
        for row in rows:
            if not row["draft"]:
                yield row["number"]
        if len(rows) < 50:
            return
        page += 1
