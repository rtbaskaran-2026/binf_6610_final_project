"""Variant-call results from the project SQLite (SCRUM3-51).

A run folder laid out like the AWS Batch variant-call output (variant_calling/aws/batch_run.sh:
manifest.json, cohort.filtered.vcf.gz and its index, multiqc_report.html) is loaded with db.load,
locally and through --from-storage, and read back the way the results page reads it.
"""
import gzip
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from db.load import main as load_main  # noqa: E402
from web import variant_call as vc  # noqa: E402

RUN_ID = "2026-12-11T20:35:00Z-1911144"
VCF = """##fileformat=VCFv4.2
##contig=<ID=smoke_1mb,length=1000001>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tsmoke_01\tsmoke_02\tsmoke_03
smoke_1mb\t1200\t.\tA\tG\t812.5\tPASS\t.\tGT\t0/1\t1/1\t0/0
smoke_1mb\t3400\t.\tC\tT\t95.1\tQD2;FS60\t.\tGT\t0/1\t0/0\t0/1
smoke_1mb\t5600\t.\tAT\tA\t310\tPASS\t.\tGT\t0/0\t0/1\t0/1
smoke_1mb\t7800\t.\tG\tC,T\t.\tPASS\t.\tGT\t1/2\t0/1\t0/0
"""


def manifest(metrics=None):
    """The variant-call pipeline's manifest (variant_calling/lib/write_manifest.sh): no "params"."""
    return {
        "pipeline": {"name": "variant-call", "version": "1.0.0", "implementation": "aws-batch",
                     "git_sha": "191114466adc304bc171b46b7cd845f284d6ab43", "run_id": RUN_ID,
                     "started_at": "2026-12-11T20:35:00Z", "finished_at": "2026-12-11T20:39:40Z",
                     "exit_status": "success"},
        "platform": {"kind": "aws-batch", "region": "smoke_1mb", "host": "ip-10-0-0-1",
                     "slurm_job_id": "none", "slurm_cpus": "none", "container": "none",
                     "batch_job_id": "b97d01d0-2459-4b40-b7fd-793af02ed265",
                     "batch_queue": "chipgr-fargate-queue", "batch_compute_environment": "chipgr-fargate-ce"},
        "reference": {"genome": "/tmp/run.x/data/smoke.fa"},
        "samples": [{"sample_id": "smoke_01", "library_type": "paired", "condition": "unaffected"},
                    {"sample_id": "smoke_02", "library_type": "paired", "condition": "affected"},
                    {"sample_id": "smoke_03", "library_type": "single", "condition": "affected"}],
        "outputs": [{"stage": "analyze", "type": "vcf", "path": "cohort.filtered.vcf.gz", "checksum": "sha256:" + "a" * 64},
                    {"stage": "analyze", "type": "vcf_index", "path": "cohort.filtered.vcf.gz.tbi", "checksum": "sha256:" + "b" * 64},
                    {"stage": "qc_report", "type": "multiqc", "path": "multiqc_report.html", "checksum": "sha256:" + "c" * 64}],
        "metrics": metrics or [],
        "tools": {"bwa": "0.7.19", "gatk": "4.6.2.0", "bcftools": "1.24"},
    }


def write_run(folder, metrics=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(manifest(metrics)))
    with gzip.open(folder / "cohort.filtered.vcf.gz", "wt") as f:
        f.write(VCF)
    (folder / "cohort.filtered.vcf.gz.tbi").write_bytes(b"index")
    (folder / "multiqc_report.html").write_text("<html>report</html>")


def new_db(path):
    con = sqlite3.connect(path)
    con.executescript((ROOT / "db" / "schema.sql").read_text())
    con.executescript((ROOT / "db" / "seed.sql").read_text())
    con.close()


class TestLoadBatchRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.db = str(self.d / "project.db")
        new_db(self.db)
        self.env = mock.patch.dict(os.environ, {"VARIANT_DB": self.db})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_vcf_settings_and_outputs_are_loaded(self):
        write_run(self.d / "run", metrics=[{"sample_id": "smoke_01", "metric": "mapped_reads", "value": 98.5,
                                            "unit": "%", "stage": "qc_report"}])
        load_main([self.db, "", str(self.d / "run")])
        self.assertTrue(vc.project_schema())

        runs = vc.runs()
        self.assertEqual(list(runs["run_id"]), [RUN_ID])
        run = runs.iloc[0]
        self.assertEqual((run["pipeline"], run["version"], run["implementation"]), ("variant-call", "1.0.0", "aws-batch"))
        self.assertEqual(run["reference"], "/tmp/run.x/data/smoke.fa")

        sites = vc.run_sites(RUN_ID)
        self.assertEqual(len(sites), 4)
        self.assertEqual(sorted(sites["filter"]), ["PASS", "PASS", "PASS", "QD2;FS60"])
        self.assertEqual(sorted(sites["type"]), ["SNP", "SNP", "indel", "multiallelic"])
        self.assertTrue(sites.loc[sites["pos"] == 7800, "qual"].isna().all())   # QUAL "." is stored as NULL

        settings = dict(zip(vc.run_settings(RUN_ID)["setting"], vc.run_settings(RUN_ID)["value"]))
        self.assertEqual(settings["genomic_region"], "smoke_1mb")
        self.assertNotIn("region", settings)               # never mistaken for an AWS region
        self.assertEqual(settings["batch_job_id"], "b97d01d0-2459-4b40-b7fd-793af02ed265")
        self.assertEqual(settings["tool:gatk"], "4.6.2.0")
        self.assertNotIn("annotation", settings)          # not in the manifest, so not recorded

        qc = vc.run_qc(RUN_ID)
        self.assertEqual(qc.to_dict("records"), [{"sample": "smoke_01", "metric": "mapped_reads", "value": "98.5 %"}])
        self.assertIn("multiqc_report.html", list(vc.run_outputs(RUN_ID)["path"]))
        self.assertEqual(sorted(vc.run_samples(RUN_ID)["sample_id"]), ["smoke_01", "smoke_02", "smoke_03"])

    def test_chip_gr_run_is_not_a_variant_call_run(self):
        # /results?vrun=<a ChIP-seq run ID> crashed: run_exists() matched any run (Fardina, #42).
        write_run(self.d / "run")
        load_main([self.db, "", str(self.d / "run")])
        con = sqlite3.connect(self.db)
        pid = con.execute("SELECT pipeline_id FROM pipelines WHERE name = 'chip-gr' LIMIT 1").fetchone()[0]
        con.execute("INSERT INTO runs (run_id, pipeline_id, started_at, finished_at, exit_status, platform, folder)"
                    " VALUES ('6', ?, 'x', 'x', 'success', 'aws-batch', 'runs/6/outputs')", (pid,))
        con.commit()
        con.close()
        self.assertTrue(vc.run_exists(RUN_ID))
        self.assertFalse(vc.run_exists("6"))
        self.assertNotIn("6", list(vc.runs()["run_id"]))

    def test_no_metrics_means_empty_qc(self):
        write_run(self.d / "run")
        load_main([self.db, "", str(self.d / "run")])
        self.assertEqual(len(vc.run_qc(RUN_ID)), 0)

    def test_from_storage_takes_the_vcf(self):
        # The Batch run's results sit in runs/variant-call/<job id>/ in the bucket; a local storage
        # folder stands in for S3.
        store = self.d / "storage"
        write_run(store / "runs" / "variant-call" / "b97d01d0")
        with mock.patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(store)}):
            os.environ.pop("S3_BUCKET", None)
            load_main([self.db, "", "runs/variant-call/b97d01d0/", "--from-storage"])
        self.assertEqual(len(vc.run_sites(RUN_ID)), 4)

    def test_loading_twice_is_skipped(self):
        write_run(self.d / "run")
        load_main([self.db, "", str(self.d / "run")])
        load_main([self.db, "", str(self.d / "run")])
        self.assertEqual(len(vc.run_sites(RUN_ID)), 4)


class TestAssignment10DatabaseStillWorks(unittest.TestCase):
    def test_demo_database(self):
        from web.make_demo_variant_db import main as make_demo
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"VARIANT_DB": str(Path(d) / "v.sqlite")}), \
                mock.patch.object(sys, "argv", ["make_demo_variant_db", "--out", str(Path(d) / "v.sqlite")]):
            make_demo()
            self.assertFalse(vc.project_schema())
            self.assertGreater(len(vc.runs()), 0)
            run_id = vc.runs()["run_id"].iloc[0]
            self.assertGreater(len(vc.run_sites(run_id)), 0)
            self.assertEqual(len(vc.run_settings(run_id)), 0)   # the Assignment 10 database has no run_params


if __name__ == "__main__":
    unittest.main()
