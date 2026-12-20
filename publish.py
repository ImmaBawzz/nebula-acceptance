"""Trusted job. Never check out PR code here or run candidate commands."""

import sys, os, base64, json, time, subprocess as sp, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from accept import *

PERMS = dict(contents="read", pull_requests="read", checks="write")


def encode(x):
    return base64.urlsafe_b64encode(x).rstrip(b"=")


def grant(key):
    now = int(time.time())
    data = b".".join(
        encode(json.dumps(x).encode())
        for x in [
            dict(alg="RS256", typ="JWT"),
            dict(iss=str(APP), iat=now - 60, exp=now + 240),
        ]
    )
    with os.fdopen(os.memfd_create("signer"), "wb") as f:
        f.write(key.encode())
        f.flush()
        f.seek(0)
        sig = sp.check_output(
            [
                "/usr/bin/openssl",
                "dgst",
                "-sha256",
                "-sign",
                "/proc/self/fd/" + str(f.fileno()),
            ],
            input=data,
            pass_fds=(f.fileno(),),
            env={},
            stderr=sp.DEVNULL,
            timeout=10,
        )
    jwt = (data + b"." + encode(sig)).decode()
    path = "/app/installations/" + str(INSTALL)
    i = api(path, jwt)
    need(
        i["id"] == INSTALL
        and i["app_id"] == APP
        and i["account"]["id"] == 24782490
        and i["repository_selection"] == "selected"
        and not i.get("suspended_at")
        and i["permissions"] == dict(PERMS, metadata="read"),
        "installation drift",
    )
    g = api(
        path + "/access_tokens", jwt, dict(repository_ids=[REPO], permissions=PERMS)
    )
    need(
        [x["id"] for x in g["repositories"]] == [REPO]
        and g["permissions"] in [PERMS, dict(PERMS, metadata="read")]
        and now + 60
        < datetime.datetime.fromisoformat(g["expires_at"]).timestamp()
        < now + 3800,
        "grant drift",
    )
    return g["token"]


def judge(cases):
    need(
        type(cases) == dict
        and sorted(cases) == sorted(TESTS)
        and len(TESTS) > 0
        and all(type(v) == bool for v in cases.values()),
        "inventory",
    )
    return "success" if all(cases.values()) else "failure"


def publish(record, key):
    b = record["binding"]
    cases = record["cases"]
    outcome = judge(cases)
    need(
        type(b["pr"]) == int
        and b["pr"] > 0
        and b["policy"] == policy()
        and b["publisher"] == APP
        and b["repo"] == REPO,
        "scope",
    )
    token = grant(key)
    need(b == current(b["pr"], token), "stale job")
    if existing(b, token):
        return
    failed = [k for k in TESTS if not cases[k]]
    body = dict(
        name=CONTEXT,
        head_sha=b["merge"],
        status="completed",
        conclusion=outcome,
        external_id=scope(b) + "." + digest(b),
        details_url="https://github.com/ImmaBawzz/nebula-acceptance/actions/runs/"
        + str(b["run"]),
        output=dict(
            title="Acceptance " + outcome,
            summary="Policy "
            + b["policy"]
            + " · PR "
            + str(b["pr"])
            + " · attempt "
            + str(b["attempt"])
            + " · "
            + (
                "Failed " + ", ".join(failed)
                if failed
                else "Passed " + ", ".join(TESTS)
            ),
        ),
    )
    need(current(b["pr"], token) == b, "changed before publication")
    r = api(PREFIX + "/check-runs", token, body)
    need(
        r["app"]["id"] == APP
        and all(
            r[k] == body[k]
            for k in ("name", "head_sha", "status", "conclusion", "external_id")
        ),
        "check mismatch",
    )
    print("Published", r["id"], b["pr"], outcome)


def main():
    key = os.environ.pop("SIGNING_KEY")
    records = json.loads(os.environ.pop("RECORDS"))
    need(
        os.environ["GITHUB_REPOSITORY_ID"] == "1503847992"
        and os.environ["GITHUB_REF"] == "refs/heads/main"
        and os.environ["GITHUB_EVENT_NAME"] in ("workflow_dispatch", "schedule")
        and 0 < len(records) <= 10,
        "unexpected caller",
    )
    errors = 0
    for record in records:
        try:
            publish(record, key)
        except Exception as e:
            errors += 1
            print(
                "Publication refused",
                type(e).__name__,
                str(e) if type(e) == ValueError and len(str(e)) < 60 else "",
            )
    need(errors == 0, "one or more publications refused")


if __name__ == "__main__":
    main()
