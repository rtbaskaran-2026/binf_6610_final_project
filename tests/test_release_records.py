"""Release records in S3 (SCRUM3-51): what CD writes, that it is never overwritten, and what the pages read."""
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ci"))

import write_release_record as wr  # noqa: E402
from web import releases  # noqa: E402
from web.storage import LocalStorage  # noqa: E402

DIGEST = "sha256:" + "59a2ed4681771886d78f6043b1704fa274ac228264f82a8861a085ee67eaee75"[:64]
COMMIT = "1911144" + "0" * 33
IMAGE = "123456789012.dkr.ecr.us-east-2.amazonaws.com/chip-gr:1.1.1"   # a made-up account ID


def record(**change):
    args = dict(pipeline="chip-gr", version="1.1.1", tag="v1.1.1", commit=COMMIT, image=IMAGE,
                digest=DIGEST, job_definition="chip-gr-1-1-1", revision=1,
                released_at="2026-12-11T20:30:00Z", ci_run="https://github.com/o/r/actions/runs/1")
    args.update(change)
    return wr.build_record(**args)


class TestRecord(unittest.TestCase):
    def test_fields(self):
        r = record()
        self.assertEqual(r["pipeline"], "chip-gr")
        self.assertEqual(r["git"], {"tag": "v1.1.1", "commit": COMMIT})
        self.assertEqual(r["image"], {"repository": "chip-gr", "tag": "1.1.1", "digest": DIGEST})
        self.assertEqual(r["job_definition"], {"name": "chip-gr-1-1-1", "revision": 1})

    def test_no_account_id_in_the_record(self):
        text = json.dumps(record())
        self.assertNotIn("123456789012", text)
        self.assertNotIn("amazonaws.com", text)
        self.assertIsNone(re.search(r"\b\d{12}\b", text))

    def test_malformed_fields_are_refused(self):
        for change in ({"version": "v1.1.1"}, {"digest": "sha256:abc"}, {"commit": "1911144"},
                       {"image": IMAGE.replace(":1.1.1", ":latest")}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                record(**change)

    def test_cd_and_web_use_the_same_key(self):
        self.assertEqual(wr.record_key("variant-call", "1.0.0"), "releases/variant-call/1.0.0.json")
        self.assertEqual(releases.record_key("variant-call", "1.0.0"), wr.record_key("variant-call", "1.0.0"))

    def test_dry_run_prints_and_writes_nothing(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(wr, "upload") as upload:
            wr.main(["--bucket", "b", "--pipeline", "chip-gr", "--version", "1.1.1", "--tag", "v1.1.1",
                     "--commit", COMMIT, "--image", IMAGE, "--digest", DIGEST,
                     "--job-definition", "chip-gr-1-1-1", "--revision", "1", "--dry-run"])
        upload.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["version"], "1.1.1")


class TestNeverOverwritten(unittest.TestCase):
    """upload() with a stand-in `aws` command that answers like S3."""

    def fake_aws(self, d, exit_code, stderr=""):
        aws = Path(d) / "aws"
        aws.write_text(f"#!/bin/sh\necho \"$@\" > {d}/args\necho '{stderr}' >&2\nexit {exit_code}\n")
        aws.chmod(0o755)
        return mock.patch.dict(os.environ, {"PATH": f"{d}{os.pathsep}{os.environ['PATH']}"})

    def test_written_only_if_absent(self):
        with tempfile.TemporaryDirectory() as d, self.fake_aws(d, 0):
            ok, message = wr.upload("bucket", "releases/chip-gr/1.1.1.json", record())
            self.assertTrue(ok, message)
            args = (Path(d) / "args").read_text()
            self.assertIn("--if-none-match *", args)
            self.assertIn("--key releases/chip-gr/1.1.1.json", args)

    def test_existing_record_is_never_replaced(self):
        err = "An error occurred (PreconditionFailed) when calling the PutObject operation"
        with tempfile.TemporaryDirectory() as d, self.fake_aws(d, 254, err):
            ok, message = wr.upload("bucket", "releases/chip-gr/1.1.1.json", record())
            self.assertFalse(ok)
            self.assertIn("never overwritten", message)

    def test_other_errors_are_reported(self):
        with tempfile.TemporaryDirectory() as d, self.fake_aws(d, 254, "AccessDenied"):
            ok, message = wr.upload("bucket", "k", record())
            self.assertFalse(ok)
            self.assertIn("AccessDenied", message)


class TestPagesReadRecords(unittest.TestCase):
    def test_read_and_summarise(self):
        with tempfile.TemporaryDirectory() as d:
            store = LocalStorage(d)
            store.upload("releases/chip-gr/1.1.1.json", json.dumps(record()).encode())
            r = releases.get_record("chip-gr", "1.1.1", store)
            self.assertEqual(r["image"]["digest"], DIGEST)
            rows = dict(releases.summary(r))
            self.assertEqual(rows["Release"], "v1.1.1 at commit 1911144")
            self.assertEqual(rows["Job definition"], "chip-gr-1-1-1 revision 1")
            self.assertTrue(rows["Image"].startswith("chip-gr:1.1.1 (sha256:59a2ed46"))

    def test_missing_or_broken_records_show_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            store = LocalStorage(d)
            self.assertIsNone(releases.get_record("chip-gr", "9.9.9", store))
            store.upload("releases/chip-gr/2.0.0.json", b"not json")
            self.assertIsNone(releases.get_record("chip-gr", "2.0.0", store))
            self.assertIsNone(releases.get_record("chip-gr", None, store))
            self.assertEqual(releases.summary(None), [])


if __name__ == "__main__":
    unittest.main()
