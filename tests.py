import os, sys, unittest, tempfile, subprocess as sp
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import worker, publish, accept
from unittest.mock import patch


class Contract(unittest.TestCase):
    def test_inventory(self):
        good = dict.fromkeys(accept.TESTS, True)
        self.assertEqual(publish.judge(good), "success")
        self.assertEqual(publish.judge(dict(good, **{"CLI-01": False})), "failure")
        for bad in [{}, {"CLI-01": True}, dict(good, extra=True)] + [
            dict(good, **{"CLI-01": v})
            for v in ["skipped", None, "neutral", "success", 1]
        ]:
            self.assertRaises(ValueError, publish.judge, bad)

    def test_stale(self):
        b = dict(repo=accept.REPO, pr=5, publisher=accept.APP, policy=accept.policy())
        with (
            patch.object(publish, "grant", return_value="dummy"),
            patch.object(publish, "current", return_value={}),
            patch.object(publish, "api") as api,
        ):
            self.assertRaises(
                ValueError,
                publish.publish,
                dict(binding=b, cases=dict.fromkeys(accept.TESTS, True)),
                "",
            )
            api.assert_not_called()

    def test_restart(self):
        b = dict(merge="c" * 40, run=77, attempt=1, pr=8)
        c = dict(
            name=accept.CONTEXT,
            id=7,
            app=dict(id=accept.APP),
            head_sha=b["merge"],
            external_id=accept.scope(b) + "." + accept.digest(b),
            status="completed",
            conclusion="failure",
        )
        with patch.object(
            accept, "api", return_value=dict(total_count=1, check_runs=[c])
        ):
            self.assertTrue(accept.existing(dict(b, run=78, attempt=2), "dummy"))
            self.assertFalse(accept.existing(dict(b, pr=9), "dummy"))
            c["app"]["id"] = 15368
            self.assertRaises(ValueError, accept.existing, b, "dummy")

    def test_docs_and_code(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)

            def git(*args):
                return worker.git(root, *args).decode().strip()

            def update(name, raw):
                f = root / name
                f.parent.mkdir(exist_ok=True, parents=True)
                f.write_text(raw)
                git("add", ".")
                git(
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@localhost",
                    "commit",
                    "-qm",
                    "fixture",
                )
                return git("rev-parse", "HEAD")

            git("init", "-q")
            base = update(worker.FIX, '{"sequence":[1,2,3]}')

            def inspect(head):
                return worker.inspect(root, base, head, lambda src: [True] * 4)

            self.assertTrue(all(inspect(update("README.md", "hello")).values()))
            self.assertTrue(all(inspect(update("engine/app.cpp", "int x;")).values()))
            self.assertFalse(inspect(update("empty.md", " "))["DOC-01"])
            self.assertFalse(
                inspect(update(worker.FIX, '{"sequence":[1,2,4]}'))["ORDER-01"]
            )


if __name__ == "__main__":
    unittest.main()
