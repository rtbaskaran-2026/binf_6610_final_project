"""SCRUM3-45: variant-call runs without variants.tsv load their variants from the VCF.

The AWS Batch variant-call job saves only the VCF, manifest.json and the MultiQC
report, so before this the run loaded "successfully" with no variants.
"""
import contextlib
import gzip
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from db import connect_db, init_db
from db.fetch import fetch_run_tables
from db.load import load_run, main

VCF = (
    "##fileformat=VCFv4.2\n"
    "##contig=<ID=smoke_1mb,length=1000000>\n"
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tsmoke_01\n"
    "smoke_1mb\t170\t.\tG\tGC\t206.62\tPASS\tDP=20\tGT\t0/1\n"
    "smoke_1mb\t446\t.\tG\tA,T\t318.44\tPASS\tDP=31\tGT\t1/2\n"
    "smoke_1mb\t900\t.\tC\tT\t12.5\tLowQual\tDP=3\tGT\t0/1\n"
    "smoke_1mb\t1200\t.\tA\tG\t.\t.\tDP=8\tGT\t0/1\n"
)


def manifest(run_id, outputs=("cohort.filtered.vcf.gz", "multiqc_report.html")):
    return {
        "pipeline": {
            "name": "variant-call",
            "version": "1.0.0",
            "implementation": "aws-batch",
            "run_id": run_id,
            "started_at": "2026-12-11T20:34:25Z",
            "finished_at": "2026-12-11T20:39:40Z",
        },
        "samples": [{"sample_id": "smoke_01", "condition": "unaffected", "library_type": "paired"}],
        "outputs": [{"path": p, "checksum": ""} for p in outputs],
    }


def make_vc_run(folder, run_id, vcf=True, variants_tsv=False, outputs=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    args = (run_id,) if outputs is None else (run_id, outputs)
    (folder / "manifest.json").write_text(json.dumps(manifest(*args)), encoding="utf-8")
    if vcf:
        with gzip.open(folder / "cohort.filtered.vcf.gz", "wt", encoding="utf-8") as f:
            f.write(VCF)
    if variants_tsv:
        (folder / "variants.tsv").write_text(
            "chrom\tpos\tref\talt\tqual\tfilter\nsmoke_1mb\t5\tA\tC\t50.0\tPASS\n", encoding="utf-8"
        )
    (folder / "multiqc_report.html").write_text("<html></html>", encoding="utf-8")
    return folder


class VariantsFromVcfTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.conn = init_db(self.root / "runs.db")

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def variants(self, run_id):
        return self.conn.execute(
            "SELECT chrom, pos, ref, alt, qual, filter FROM variants WHERE run_id = ? ORDER BY pos",
            (run_id,),
        ).fetchall()

    def test_reads_vcf_when_no_variants_tsv(self) -> None:
        run = make_vc_run(self.root / "aws", "vc_aws")
        with self.conn:
            msg = load_run(self.conn, run)
        self.assertEqual(msg, "vc_aws: successfully loaded")
        rows = [tuple(r) for r in self.variants("vc_aws")]
        self.assertEqual(
            rows,
            [
                ("smoke_1mb", 170, "G", "GC", 206.62, "PASS"),
                ("smoke_1mb", 446, "G", "A,T", 318.44, "PASS"),  # one row per site
                ("smoke_1mb", 900, "C", "T", 12.5, "LowQual"),
                ("smoke_1mb", 1200, "A", "G", None, "PASS"),  # QUAL "." and FILTER "."
            ],
        )

    def test_variants_tsv_wins_over_vcf(self) -> None:
        run = make_vc_run(self.root / "nf", "vc_nf", vcf=True, variants_tsv=True)
        with self.conn:
            load_run(self.conn, run)
        self.assertEqual([tuple(r) for r in self.variants("vc_nf")],
                         [("smoke_1mb", 5, "A", "C", 50.0, "PASS")])

    def test_vcf_found_without_manifest_listing(self) -> None:
        run = make_vc_run(self.root / "unlisted", "vc_unlisted", outputs=())
        with self.conn:
            load_run(self.conn, run)
        self.assertEqual(len(self.variants("vc_unlisted")), 4)

    def test_warns_when_no_variants_at_all(self) -> None:
        run = make_vc_run(self.root / "empty", "vc_empty", vcf=False)
        with self.conn:
            msg = load_run(self.conn, run)
        self.assertIn("vc_empty: successfully loaded", msg)
        self.assertIn("WARNING: no variants found", msg)
        self.assertEqual(self.variants("vc_empty"), [])


class FromStorageVcfTests(unittest.TestCase):
    """--from-storage with web/storage.py's local backend (no S3_BUCKET)."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = self.root / "web_storage"
        make_vc_run(self.store / "runs/variant-call/job-1", "2026-12-11T20:34:25Z-1911144")
        make_vc_run(self.store / "runs/variant-call/job-2", "vc_nf", variants_tsv=True)
        env = {k: v for k, v in os.environ.items() if k != "S3_BUCKET"}
        env["LOCAL_STORAGE_DIR"] = str(self.store)
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def test_fetch_takes_vcf_only_when_needed(self) -> None:
        from web.storage import get_storage

        copied = fetch_run_tables(get_storage(), "runs/variant-call/job-1/", self.root / "f1")
        self.assertIn("cohort.filtered.vcf.gz", copied)
        self.assertNotIn("multiqc_report.html", copied)
        copied = fetch_run_tables(get_storage(), "runs/variant-call/job-2/", self.root / "f2")
        self.assertIn("variants.tsv", copied)
        self.assertNotIn("cohort.filtered.vcf.gz", copied)

    def test_load_from_storage_into_a_new_database(self) -> None:
        db_path = self.root / "new.db"  # does not exist yet: main() sets it up
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            main([str(db_path), "", "runs/variant-call/job-1/", "--from-storage"])
        self.assertIn("2026-12-11T20:34:25Z-1911144: successfully loaded", printed.getvalue())
        self.assertNotIn("WARNING", printed.getvalue())
        conn = connect_db(db_path)
        try:
            n = conn.execute("SELECT COUNT(*) FROM variants").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(n, 4)


class OlderDatabaseTests(unittest.TestCase):
    def test_main_adds_tables_missing_from_an_older_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "old.db"
            conn = init_db(db_path)
            conn.execute("DROP TABLE pipeline_settings")  # as in a database made before PR #37
            conn.commit()
            conn.close()
            run = make_vc_run(Path(tmp) / "run", "vc_old")
            with contextlib.redirect_stdout(io.StringIO()):
                main([str(db_path), "", str(run)])
            conn = sqlite3.connect(db_path)
            try:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                n_settings = conn.execute("SELECT COUNT(*) FROM pipeline_settings").fetchone()[0]
            finally:
                conn.close()
            self.assertIn("pipeline_settings", tables)
            self.assertEqual(n_settings, 2)  # min_ips for chip-gr 1.1.0 and 1.1.1


if __name__ == "__main__":
    unittest.main()
