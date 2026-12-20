"""Read exact merge trees without checkout. Execute only inside a disposable container."""

import os, sys, subprocess as sp, tempfile, re, stat, tarfile, io, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from accept import *

FIX = ".github/vqe/fixture.json"
SOURCES = [
    "engine/core/" + n
    for n in ("PluginAPI.cpp", "PluginAPI.h", "Module.h", "Application.h")
] + ["tests/core_tests.cpp", "tools/cli/nebula_tool.cpp"]


def git(repo, *args):
    return sp.check_output(
        ["/usr/bin/git", "--no-replace-objects", "-C", str(repo), *args],
        env={
            "HOME": str(repo),
            "PATH": "/usr/bin:/bin",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
        },
        stderr=sp.DEVNULL,
        timeout=100,
    )


def blob(repo, commit, name):
    item = git(repo, "ls-tree", "-z", commit, "--", name)
    if (
        not item.startswith((b"100644 blob ", b"100755 blob "))
        or item.count(b"\0") != 1
    ):
        return None
    ident = item.split(b" ")[2].split(b"\t")[0].decode()
    if int(git(repo, "cat-file", "-s", ident)) > 1048576:
        return None
    return git(repo, "cat-file", "blob", ident)


def sandbox(src):
    # An empty local image plus the hosted runner's system toolchain. No image pulls.
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        for name in ["bin", "lib", "lib64", "sbin"]:
            t = tarfile.TarInfo(name)
            t.type = tarfile.SYMTYPE
            t.linkname = "usr/" + name
            archive.addfile(t)
    image = (
        sp.check_output(["docker", "import", "-"], input=data.getvalue(), timeout=30)
        .decode()
        .strip()
    )
    need(re.fullmatch("sha256:[a-f0-9]{64}", image), "unexpected local image")
    base = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--memory=1g",
        "--memory-swap=1g",
        "--pids-limit=64",
        "--cpus=2",
        "--ulimit",
        "fsize=33554432:33554432",
        "--ulimit",
        "core=0:0",
        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,mode=1777,size=128m",
        "-v",
        "/usr:/usr:ro",
        "-v",
        str(src) + ":/src:ro",
        "-v",
        str(ROOT / "registry.cpp") + ":/test.cpp:ro",
        "-w",
        "/tmp",
        image,
        "/usr/bin/env",
        "-i",
        "PATH=/usr/bin:/bin",
        "/usr/bin/timeout",
        "40",
        "/bin/sh",
        "-ec",
    ]

    def run(cmd, expected):
        with tempfile.TemporaryFile() as f:
            proc = sp.run(
                base + [cmd], stdin=sp.DEVNULL, stdout=f, stderr=sp.DEVNULL, timeout=55
            )
            need(proc.returncode not in (125, 126, 127), "container unavailable")
            f.seek(0)
            return proc.returncode == 0 and f.read(256) == expected

    # Diagnose runner failures with a trusted source before running any PR code.
    probe = (
        "test -r /src/tools/cli/nebula_tool.cpp || ls -ld /src /tmp; "
        "printf '#include <iostream>\\nint main(){}\\n' > probe.cpp; "
        "g++ -std=c++17 probe.cpp -o probe && ./probe"
    )
    sp.run(base + [probe], stdin=sp.DEVNULL, check=True, timeout=55)
    reg = run(
        "g++ -std=c++17 -I/src/engine/core /src/engine/core/PluginAPI.cpp /test.cpp -o registry && exec ./registry",
        b"REGISTRY-01 REGISTRY-02\n",
    )
    native = run(
        "g++ -std=c++17 -c /src/tests/core_tests.cpp -o smoke.o && test -s smoke.o", b""
    )
    cli = run(
        "g++ -std=c++17 /src/tools/cli/nebula_tool.cpp -o cli && exec ./cli",
        b"NebulaCore CLI Tool\n",
    )
    return [reg, reg, native, cli]


def inspect(repo, base, merge, execute=sandbox):
    changed = (
        git(
            repo,
            "diff",
            "--no-ext-diff",
            "--no-renames",
            "--name-only",
            "-z",
            base,
            merge,
        )
        .decode()
        .split("\0")[:-1]
    )
    fixture = blob(repo, merge, FIX)
    order = bool(
        fixture
        and re.fullmatch(
            rb'\s*\{\s*"sequence"\s*:\s*\[\s*1\s*,\s*2\s*,\s*3\s*\]\s*\}\s*', fixture
        )
    )
    docs = [n for n in changed if n.endswith(".md")]
    docs_ok = len(docs) <= 100
    for n in docs[:100]:
        if not re.fullmatch("[A-Za-z0-9_./ -]+", n):
            docs_ok = False
            continue
        if git(repo, "ls-tree", "-z", merge, "--", n):
            docs_ok &= bool((blob(repo, merge, n) or b"").strip())
    with tempfile.TemporaryDirectory() as td:
        src = Path(td)
        src.chmod(0o755)
        for n in SOURCES:
            raw = blob(repo, merge, n)
            if raw is not None:
                p = src / n
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(raw)
                p.chmod(0o644)
                for d in p.parents:
                    if d == src:
                        break
                    d.chmod(0o755)
        outcomes = [order, *execute(src), docs_ok]
    need(
        len(outcomes) == len(TESTS) and all(type(v) == bool for v in outcomes),
        "incomplete",
    )
    return dict(zip(TESTS, outcomes))


def observe(b):
    with tempfile.TemporaryDirectory() as td:
        git(td, "init", "--bare", "-q")
        git(
            td,
            "-c",
            "fetch.fsckObjects=true",
            "fetch",
            "--no-tags",
            "--depth=2",
            "https://github.com/" + NAME + ".git",
            "refs/pull/%d/merge" % b["pr"],
        )
        need(
            git(td, "rev-list", "--parents", "-1", "FETCH_HEAD").decode().split()
            == [b["merge"], b["base"], b["head"]],
            "merge race",
        )
        return inspect(td, b["base"], b["merge"])


def main():
    token = os.environ.pop("READ_TOKEN", None)
    records = []
    errors = []
    for pr in pending(token):
        try:
            b = current(pr, token)
            if existing(b, token):
                continue
            cases = observe(b)
            need(b == current(pr, token), "stale")
            print("PR", pr, b["merge"], cases, flush=True)
            records.append(dict(binding=b, cases=cases))
            if len(records) >= 10:
                break
        except Exception as e:
            print("Deferred PR", pr, type(e).__name__, str(e) if type(e) == ValueError and len(str(e)) < 60 else "", flush=True)
            errors.append(pr)
    output("records", records)
    output("deferred", errors)


if __name__ == "__main__":
    main()
