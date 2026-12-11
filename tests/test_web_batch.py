"""Sending runs from the New run page to AWS Batch (SCRUM3-31). No AWS needed: a fake client."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web import batch, db  # noqa: E402
from web import pipelines  # noqa: E402
from web.pipelines import build_run_config, form_fields  # noqa: E402

URI = lambda k: "s3://chip-gr-shiksha-2026/" + k  # noqa: E731
SMOKE = {"run_name": "smoke from form", "samplesheet": "smoke/samplesheet.csv", "dataset": "smoke",
         "genome_size": "", "threads": 4}


class FakeBatch:
    def __init__(self, states=None):
        self.submitted, self.described, self.states = [], [], states or {}

    def submit_job(self, **request):
        self.submitted.append(request)
        return {"jobId": "job-1", "jobName": request["jobName"]}

    def describe_jobs(self, jobs):
        self.described.append(list(jobs))
        return {"jobs": [{"jobId": j, "status": self.states[j]} for j in jobs if j in self.states]}


class TestJobRequest(unittest.TestCase):
    def test_smoke_run_fills_every_job_definition_parameter(self):
        cfg = build_run_config("chip-gr", "1.0.0", SMOKE, 12, URI)
        self.assertEqual(cfg["jobQueue"], "chipgr-fargate-queue")
        self.assertEqual(cfg["jobDefinition"], "chip-gr-1-0-0")
        self.assertEqual(cfg["parameters"], {
            "input": "s3://chip-gr-shiksha-2026/smoke/",
            "output": "s3://chip-gr-shiksha-2026/runs/12/outputs/",
            "fasta": "s3://chip-gr-shiksha-2026/smoke/ref/region.fa.gz",
            "index_archive": "none",
            "gtf": "s3://chip-gr-shiksha-2026/smoke/ref/region.gtf.gz",
            "motifs": "s3://chip-gr-shiksha-2026/smoke/ref/motifs.meme",
            "genome_size": "1700000",
            "threads": "4"})
        self.assertTrue(all(isinstance(v, str) for v in cfg["parameters"].values()))

    def test_parameters_match_the_job_definition(self):
        import json
        template = json.loads((Path(__file__).resolve().parent.parent / "batch/jobdef.template.json")
                              .read_text().replace("${", "{"))
        for version, spec in pipelines.PIPELINES["chip-gr"]["versions"].items():
            with self.subTest(version=version):
                self.assertLessEqual(set(spec["parameters"]), set(template["parameters"]))

    def test_full_reference_and_genome_size(self):
        cfg = build_run_config("chip-gr", "1.0.0", {**SMOKE, "samplesheet": "chip-gr-full/samplesheet.csv",
                                                    "dataset": "full"}, 3, URI)
        self.assertEqual(cfg["parameters"]["genome_size"], "hs")
        self.assertTrue(cfg["parameters"]["fasta"].endswith("GRCh38_no_alt_analysis_set.fna.gz"))
        self.assertEqual(cfg["parameters"]["index_archive"], "s3://genome-idx/bt/GRCh38_noalt_as.zip")
        cfg = build_run_config("chip-gr", "1.0.0", {**SMOKE, "genome_size": " 2.7e9 "}, 3, URI)
        self.assertEqual(cfg["parameters"]["genome_size"], "2.7e9")

    def test_reference_must_match_the_samplesheet_folder(self):
        # Run 3 on 11 December: the full samplesheet with the smoke reference aligned the full
        # reads to the 17 smoke windows only. The form must refuse that pairing, both ways.
        with self.assertRaisesRegex(ValueError, "Choose the full reference"):
            build_run_config("chip-gr", "1.0.0", {**SMOKE, "samplesheet": "chip-gr-full/samplesheet.csv",
                                                  "dataset": "smoke"}, 1, URI)
        with self.assertRaisesRegex(ValueError, "Choose the smoke reference"):
            build_run_config("chip-gr", "1.0.0", {**SMOKE, "dataset": "full"}, 1, URI)
        # A subfolder of the right folder, and a new dataset's own folder, are allowed.
        cfg = build_run_config("chip-gr", "1.0.0", {**SMOKE, "samplesheet": "smoke/subset/samplesheet.csv"}, 1, URI)
        self.assertEqual(cfg["parameters"]["input"], "s3://chip-gr-shiksha-2026/smoke/subset/")
        cfg = build_run_config("chip-gr", "1.0.0", {**SMOKE, "samplesheet": "new-lab-data/samplesheet.csv",
                                                    "dataset": "full"}, 1, URI)
        self.assertEqual(cfg["parameters"]["genome_size"], "hs")

    def test_queue_from_environment(self):
        with mock.patch.dict(os.environ, {"BATCH_QUEUE": "other-queue"}):
            self.assertEqual(build_run_config("chip-gr", "1.0.0", SMOKE, 1, URI)["jobQueue"], "other-queue")

    def test_settings_the_job_cannot_use_are_refused(self):
        bad = [{"samplesheet": "smoke/sheet.csv"},            # job reads samplesheet.csv
               {"samplesheet": "samplesheet.csv"},            # top of the bucket: would sync everything
               {"dataset": "mouse"},
               {"genome_size": "human; rm -rf /"},
               {"threads": 0}, {"threads": 5}, {"threads": "two"}, {"threads": 2.5}]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ValueError):
                build_run_config("chip-gr", "1.0.0", {**SMOKE, **change}, 1, URI)

    def test_tags_are_valid_batch_tags(self):
        cfg = build_run_config("chip-gr", "1.0.0", {**SMOKE, "run_name": "GR <test> & \"x\"" + "y" * 300}, 1, URI)
        self.assertRegex(cfg["tags"]["run_name"], r"^[\w .:/=+\-@]{1,256}$")

    def test_min_ips_only_from_1_1_0(self):
        self.assertNotIn("min_ips", [f["id"] for f in form_fields("chip-gr", "1.0.0")])
        self.assertIn("min_ips", [f["id"] for f in form_fields("chip-gr", "1.1.0")])
        self.assertIn("min_ips", [f["id"] for f in form_fields("chip-gr", "1.1.1")])
        cfg = build_run_config("chip-gr", "1.1.1", {**SMOKE, "dataset": "smoke", "min_ips": 2}, 1, URI)
        self.assertEqual((cfg["jobDefinition"], cfg["parameters"]["min_ips"]), ("chip-gr-1-1-1", "2"))
        cfg = build_run_config("chip-gr", "1.1.0", {**SMOKE, "min_ips": 3}, 1, URI)
        self.assertEqual(cfg["parameters"]["min_ips"], "3")
        self.assertEqual(cfg["jobDefinition"], "chip-gr-1-1-0")
        self.assertEqual(build_run_config("chip-gr", "1.1.0", SMOKE, 1, URI)["parameters"]["min_ips"], "2")
        field = [f for f in form_fields("chip-gr", "1.1.0") if f["id"] == "min_ips"][0]
        self.assertEqual(field["options"], [1, 2, 3])
        for bad in (0, 4, 7, "x", 2.5):  # only the values the team agreed to offer
            with self.subTest(min_ips=bad), self.assertRaises(ValueError):
                build_run_config("chip-gr", "1.1.0", {**SMOKE, "min_ips": bad}, 1, URI)
        self.assertNotIn("min_ips", build_run_config("chip-gr", "1.0.0", {**SMOKE, "min_ips": 3}, 1, URI)["parameters"])


class TestSubmit(unittest.TestCase):
    def test_submit_sends_only_batch_fields(self):
        fake = FakeBatch()
        cfg = build_run_config("chip-gr", "1.0.0", SMOKE, 5, URI)
        self.assertEqual(batch.submit(cfg, fake), "job-1")
        sent = fake.submitted[0]
        self.assertEqual(set(sent), {"jobName", "jobQueue", "jobDefinition", "parameters",
                                     "containerOverrides", "tags"})
        self.assertEqual(sent["jobName"], "chip-gr-run-5")

    def test_only_s3_storage_sends_jobs(self):
        class S3: backend = "s3"
        class Local: backend = "local"
        self.assertTrue(batch.enabled(S3()))
        self.assertFalse(batch.enabled(Local()))
        with mock.patch.dict(os.environ, {"BATCH_SUBMIT": "0"}):
            self.assertFalse(batch.enabled(S3()))

    def test_status_in_chunks_of_100(self):
        ids = [f"j{i}" for i in range(250)]
        fake = FakeBatch({j: "RUNNING" for j in ids})
        found = batch.statuses(ids + ["j0", None], fake)
        self.assertEqual(len(found), 250)
        self.assertEqual([len(c) for c in fake.described], [100, 100, 50])

    def test_run_history_updates_unfinished_runs(self):
        refresh_statuses = batch.refresh_statuses
        with tempfile.TemporaryDirectory() as d:
            con = db.connect(Path(d) / "t.sqlite")
            a = db.create_run(con, "chip-gr", "a", {}, version="1.0.0")
            b = db.create_run(con, "chip-gr", "b", {}, version="1.0.0")
            db.set_job(con, a, "job-a", "SUBMITTED")
            db.set_job(con, b, "job-b", "SUCCEEDED")
            fake = FakeBatch({"job-a": "RUNNING", "job-b": "FAILED"})
            runs = db.list_runs(con)
            self.assertEqual(refresh_statuses(con, runs, fake), "")
            self.assertEqual(fake.described, [["job-a"]])   # finished runs are not asked again
            self.assertEqual(db.get_run(con, a)["status"], "RUNNING")
            self.assertEqual(db.get_run(con, b)["status"], "SUCCEEDED")

    def test_run_history_survives_aws_errors(self):
        refresh_statuses = batch.refresh_statuses

        class Broken:
            def describe_jobs(self, jobs):
                raise RuntimeError("no credentials")
        with tempfile.TemporaryDirectory() as d:
            con = db.connect(Path(d) / "t.sqlite")
            a = db.create_run(con, "chip-gr", "a", {})
            db.set_job(con, a, "job-a", "SUBMITTED")
            self.assertIn("no credentials", refresh_statuses(con, db.list_runs(con), Broken()))
            self.assertEqual(db.get_run(con, a)["status"], "SUBMITTED")

    def test_old_database_gains_job_column(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "old.sqlite"
            old = sqlite3.connect(path)
            old.executescript("CREATE TABLE runs (run_id INTEGER PRIMARY KEY AUTOINCREMENT, pipeline TEXT NOT NULL,"
                              " run_name TEXT NOT NULL, params TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'submitted',"
                              " outdir TEXT, created_at TEXT NOT NULL);")
            old.close()
            con = db.connect(path)
            rid = db.create_run(con, "chip-gr", "x", {})
            db.set_job(con, rid, "job-x", "SUBMITTED")
            self.assertEqual(db.get_run(con, rid)["job_id"], "job-x")



class TestStartRunOnce(unittest.TestCase):
    """SCRUM3-47: one run (and at most one Batch job) per request, and an honest status."""

    def _submit(self, d):
        import web.app  # noqa: F401  (registers the pages)
        from web.pages import new_run
        ids = [{"type": "run-field", "field": k} for k in SMOKE]
        with mock.patch.dict(os.environ, {"WEB_DB": str(Path(d) / "w.sqlite"),
                                          "LOCAL_STORAGE_DIR": str(Path(d) / "store")}):
            os.environ.pop("S3_BUCKET", None)
            return new_run.submit(1, "chip-gr", "1.0.0", list(SMOKE.values()), ids)

    def _setup(self, d):
        sheet = Path(__file__).resolve().parent / "smoke" / "samplesheet.csv"
        (Path(d) / "store" / "smoke").mkdir(parents=True)
        (Path(d) / "store" / "smoke" / "samplesheet.csv").write_bytes(sheet.read_bytes())

    def test_local_run_is_not_called_submitted(self):
        with tempfile.TemporaryDirectory() as d:
            self._setup(d)
            self._submit(d)
            runs = db.list_runs(db.connect(Path(d) / "w.sqlite"))
            self.assertEqual([r["status"] for r in runs], ["not sent to Batch"])

    def test_double_click_records_one_run(self):
        with tempfile.TemporaryDirectory() as d:
            self._setup(d)
            self._submit(d)
            second = self._submit(d)
            self.assertEqual(len(db.list_runs(db.connect(Path(d) / "w.sqlite"))), 1)
            self.assertIn("not started again", str(second))

    def test_different_settings_are_a_new_run(self):
        with tempfile.TemporaryDirectory() as d:
            con = db.connect(Path(d) / "w.sqlite")
            run = db.create_run(con, "chip-gr", "a", {"threads": 4}, version="1.0.0")
            self.assertEqual(db.recent_duplicate(con, "chip-gr", "1.0.0", {"threads": 4}), run)
            self.assertIsNone(db.recent_duplicate(con, "chip-gr", "1.0.0", {"threads": 2}))
            self.assertIsNone(db.recent_duplicate(con, "chip-gr", "1.1.0", {"threads": 4}))

    def test_refused_run_can_be_started_again(self):
        with tempfile.TemporaryDirectory() as d:
            con = db.connect(Path(d) / "w.sqlite")
            run = db.create_run(con, "chip-gr", "a", {"threads": 4}, version="1.0.0")
            db.set_status(con, run, "not submitted")
            self.assertIsNone(db.recent_duplicate(con, "chip-gr", "1.0.0", {"threads": 4}))


class TestRunOutputs(unittest.TestCase):
    """A run started from the form opens its own outputs on the Results page (local or S3)."""

    def test_local_storage_uses_the_run_folder(self):
        import web.app  # noqa: F401
        from web.pages.results import run_outputs
        from web.storage import LocalStorage
        with tempfile.TemporaryDirectory() as d:
            store = LocalStorage(d)
            self.assertIsNone(run_outputs(5, store))
            store.upload("runs/5/outputs/peaks/peak_counts.tsv", b"x\n")
            self.assertEqual(run_outputs(5, store), str(Path(d).resolve() / "runs/5/outputs/"))

    def test_s3_copies_only_result_tables(self):
        import web.app  # noqa: F401
        from web.pages.results import run_outputs

        class FakeS3:
            backend = "s3"
            files = {"runs/7/outputs/peaks/peak_counts.tsv": b"a\tb\n",
                     "runs/7/outputs/signal/gained_profile.png": b"png",
                     "runs/7/outputs/filtered/bam/x.bam": b"big"}
            got = []

            def list(self, prefix=""):
                return [{"key": k, "size": len(v)} for k, v in self.files.items() if k.startswith(prefix)]

            def download(self, key):
                self.got.append(key)
                return self.files[key]

        with tempfile.TemporaryDirectory() as d:
            s3 = FakeS3()
            folder = Path(run_outputs(7, s3, cache=d))
            self.assertTrue((folder / "peaks/peak_counts.tsv").is_file())
            self.assertTrue((folder / "signal/gained_profile.png").is_file())
            self.assertFalse((folder / "filtered/bam/x.bam").exists())   # BAMs stay in S3
            run_outputs(7, s3, cache=d)
            self.assertEqual(len(s3.got), 2)                              # cached: not fetched again


class TestS3OnlyResults(unittest.TestCase):
    """SCRUM3-61: on AWS, Results and downloads come only from the S3 bucket."""

    def test_download_serves_only_the_s3_cache(self):
        import web.app as app_module
        with tempfile.TemporaryDirectory() as d:
            cache, other = Path(d) / "cache", Path(d) / "other"
            (cache / "run_3").mkdir(parents=True)
            other.mkdir()
            (cache / "run_3" / "peak_counts.tsv").write_text("a\n")
            (other / "secret.txt").write_text("no\n")
            con_path = Path(d) / "w.sqlite"
            con = db.connect(con_path)
            run = db.create_run(con, "chip-gr", "typed", {}, version="1.1.0")
            db.set_outdir(con, run, str(other))      # a folder someone typed in
            env = {"WEB_DB": str(con_path), "RESULTS_CACHE": str(cache)}

            def status(path):  # call the route directly, without starting the Dash pages
                from werkzeug.exceptions import NotFound
                with app_module.server.test_request_context("/download", query_string={"path": str(path)}):
                    try:
                        app_module.download_result().close()
                        return 200
                    except NotFound:
                        return 404

            with mock.patch.dict(os.environ, {**env, "S3_BUCKET": "chip-gr-shiksha-2026"}):
                self.assertEqual(status(cache / "run_3" / "peak_counts.tsv"), 200)
                self.assertEqual(status(other / "secret.txt"), 404)
            with mock.patch.dict(os.environ, env):
                os.environ.pop("S3_BUCKET", None)
                self.assertEqual(status(other / "secret.txt"), 200)

    def test_folder_box_hidden_and_typed_folder_ignored_on_aws(self):
        import web.app  # noqa: F401
        from web.pages import results
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {"S3_BUCKET": "chip-gr-shiksha-2026",
                                              "WEB_DB": str(Path(d) / "w.sqlite")}):
                box = results.layout().children[1].children[1]
                self.assertEqual(box.style, {"display": "none"})
                self.assertIn("Choose a run", str(results.render(1, None, d, "chip-gr")))
            with mock.patch.dict(os.environ, {"WEB_DB": str(Path(d) / "w.sqlite")}):
                os.environ.pop("S3_BUCKET", None)
                self.assertIsNone(results.layout().children[1].children[1].style)


if __name__ == "__main__":
    unittest.main()
