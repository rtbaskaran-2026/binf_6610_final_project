"""A run that reaches SUCCEEDED is loaded into the project database (PROJECT_DB) by
web/batch.refresh_statuses. Local storage stands in for S3 and a fake client for Batch."""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web import batch, db  # noqa: E402
from tests.test_db_chip_gr_output import make_pipeline_out, make_run_config  # noqa: E402
from tests.test_db_variant_vcf import make_vc_run  # noqa: E402
from tests.test_web_batch import FakeBatch  # noqa: E402


class AutoLoadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = self.root / "web_storage"
        self.project_db = self.root / "project.db"
        env = {k: v for k, v in os.environ.items() if k != "S3_BUCKET"}
        env.update(LOCAL_STORAGE_DIR=str(self.store), PROJECT_DB=str(self.project_db))
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()
        self.con = db.connect(str(self.root / "web.sqlite"))

    def tearDown(self):
        self.con.close()
        self.env.stop()
        self.tmp.cleanup()

    def start(self, pipeline, job_id, version="1.0.0"):
        run_id = db.create_run(self.con, pipeline, "test", {}, version=version)
        db.set_job(self.con, run_id, job_id, "RUNNING")
        return run_id

    def refresh(self, states):
        return batch.refresh_statuses(self.con, db.list_runs(self.con), FakeBatch(states))

    def loaded(self):
        if not self.project_db.exists():
            return []
        with sqlite3.connect(self.project_db) as con:
            return [r[0] for r in con.execute("SELECT run_id FROM runs ORDER BY run_id")]

    def test_chip_gr_run_is_loaded_when_it_succeeds(self):
        run_id = self.start("chip-gr", "job-1")
        make_pipeline_out(self.store / f"runs/{run_id}/outputs")
        make_run_config(self.store / f"runs/{run_id}/run_config.json", run_id)
        self.assertEqual(self.refresh({"job-1": "SUCCEEDED"}), "")
        self.assertEqual(self.loaded(), [str(run_id)])
        self.assertEqual(db.get_run(self.con, run_id)["status"], "SUCCEEDED")

    def test_variant_call_run_is_read_from_its_job_folder(self):
        run_id = self.start("variant-call", "job-2")
        make_vc_run(self.store / f"runs/{run_id}/outputs/job-2", "vc-run-1")
        self.assertEqual(self.refresh({"job-2": "SUCCEEDED"}), "")
        self.assertEqual(self.loaded(), ["vc-run-1"])

    def test_a_run_is_loaded_only_once(self):
        run_id = self.start("chip-gr", "job-1")
        make_pipeline_out(self.store / f"runs/{run_id}/outputs")
        self.refresh({"job-1": "SUCCEEDED"})
        self.refresh({"job-1": "SUCCEEDED"})  # already final: not asked again, not loaded again
        self.assertEqual(self.loaded(), [str(run_id)])

    def test_failed_and_running_runs_are_not_loaded(self):
        self.start("chip-gr", "job-1")
        self.start("chip-gr", "job-2")
        self.refresh({"job-1": "FAILED", "job-2": "RUNNING"})
        self.assertEqual(self.loaded(), [])

    def test_missing_outputs_give_a_note_and_keep_the_status(self):
        run_id = self.start("chip-gr", "job-1")
        note = self.refresh({"job-1": "SUCCEEDED"})
        self.assertIn("no result tables", note)
        self.assertIn("python -m db.load", note)
        self.assertEqual(db.get_run(self.con, run_id)["status"], "SUCCEEDED")

    def test_a_loader_error_gives_a_note_and_keeps_the_status(self):
        run_id = self.start("chip-gr", "job-1")
        with mock.patch("db.load.load_from_storage", side_effect=RuntimeError("disk full")):
            note = self.refresh({"job-1": "SUCCEEDED"})
        self.assertIn("disk full", note)
        self.assertEqual(db.get_run(self.con, run_id)["status"], "SUCCEEDED")

    def test_nothing_is_loaded_without_project_db(self):
        os.environ.pop("PROJECT_DB")
        run_id = self.start("chip-gr", "job-1")
        make_pipeline_out(self.store / f"runs/{run_id}/outputs")
        self.assertEqual(self.refresh({"job-1": "SUCCEEDED"}), "")
        self.assertFalse(self.project_db.exists())


if __name__ == "__main__":
    unittest.main()
