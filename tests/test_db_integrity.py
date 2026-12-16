import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from db import connect_db, init_db
from db.load import load_metadata, load_run
from db.queries import (
    get_chip_gr_differential_binding,
    get_chip_gr_pca_and_signal,
    get_chip_gr_peaks_summary,
    get_variant_call_summary,
    list_run_history,
)


class DatabaseIntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.db_path = self.tmp_path / "test_runs.db"
        self.conn = init_db(self.db_path)

        self.meta_path = self.tmp_path / "cohort.tsv"
        self.meta_path.write_text(
            "# comment header\n"
            "sample_id\tsex\tpopulation\tfamily\tfather\tmother\tphenotype\tis_synthetic_phenotype\n"
            "NA12878\tfemale\tCEU\tFAM1\t0\t0\tunaffected\tfalse\n"
            "A549_0min_1\tfemale\tA549\t.\t0\t0\tcontrol\ttrue\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_foreign_keys_and_unique_constraints(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute(
                    """
                    INSERT INTO runs (
                        run_id, pipeline_id, started_at, finished_at, exit_status,
                        platform, executor, samplesheet, reference, folder
                    ) VALUES ('bad_run', 9999, '2026-12-01T00:00:00Z', '2026-12-01T00:05:00Z',
                              'success', 'aws-batch', 'batch', 's3.tsv', 'hg38', '/tmp/bad')
                    """
                )

        pipe_id = self.conn.execute(
            "SELECT pipeline_id FROM pipelines WHERE name = 'variant-call' LIMIT 1"
        ).fetchone()["pipeline_id"]
        with self.conn:
            load_metadata(self.conn, self.meta_path)
            self.conn.execute(
                """
                INSERT INTO runs (
                    run_id, pipeline_id, started_at, finished_at, exit_status,
                    platform, executor, samplesheet, reference, folder
                ) VALUES ('r1', ?, '2026-12-01T00:00:00Z', '2026-12-01T00:05:00Z',
                          'success', 'local', 'local', 'ss.tsv', 'hg38', '/tmp/r1')
                """,
                (pipe_id,),
            )
            self.conn.execute(
                "INSERT INTO run_samples (run_id, sample_id, condition, library_type) VALUES ('r1', 'NA12878', 'case', 'paired')"
            )

        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute(
                    "INSERT INTO run_samples (run_id, sample_id, condition, library_type) VALUES ('r1', 'NA12878', 'case', 'paired')"
                )

    def test_pipeline_version_registration_idempotent(self) -> None:
        before_rows = self.conn.execute(
            "SELECT name, version, implementation FROM pipelines ORDER BY pipeline_id"
        ).fetchall()
        self.assertGreater(len(before_rows), 0)

        seed_path = Path(__file__).resolve().parent.parent / "db" / "seed.sql"
        if seed_path.exists():
            with self.conn:
                self.conn.executescript(seed_path.read_text(encoding="utf-8"))

        after_rows = self.conn.execute(
            "SELECT name, version, implementation FROM pipelines ORDER BY pipeline_id"
        ).fetchall()
        self.assertEqual([tuple(r) for r in before_rows], [tuple(r) for r in after_rows])

        with self.conn:
            self.conn.execute(
                """
                INSERT INTO pipelines (name, version, implementation)
                VALUES ('chip-gr', '1.2.0', 'nextflow')
                """
            )
        inserted = self.conn.execute(
            "SELECT pipeline_id FROM pipelines WHERE name = 'chip-gr' AND version = '1.2.0' AND implementation = 'nextflow'"
        ).fetchone()
        self.assertIsNotNone(inserted)

    def test_idempotent_run_loading_and_variant_summary(self) -> None:
        run_dir = self.tmp_path / "vc_run_1"
        run_dir.mkdir()
        (run_dir / "variants.tsv").write_text(
            "chrom\tpos\tref\talt\tqual\tfilter\n"
            "chr1\t1000\tA\tG\t50.5\tPASS\n"
            "chr1\t2000\tC\tT\tNA\tLowQual\n",
            encoding="utf-8",
        )
        manifest = {
            "pipeline": {
                "name": "variant-call",
                "version": "1.0.0",
                "implementation": "nextflow",
                "run_id": "vc_run_1",
                "started_at": "2026-12-01T10:00:00Z",
                "finished_at": "2026-12-01T10:15:30Z",
                "exit_status": "success",
            },
            "platform": {"kind": "aws-batch", "executor": "awsbatch"},
            "params": {"samplesheet": "samples.tsv", "ref": "GRCh38.fa"},
            "samples": [{"sample_id": "NA12878", "condition": "unaffected", "library_type": "paired"}],
            "outputs": [{"path": "cohort.filtered.vcf.gz", "checksum": "sha256:" + "a" * 64}],
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        with self.conn:
            load_metadata(self.conn, self.meta_path)
        with self.conn:
            msg1 = load_run(self.conn, run_dir)
        self.assertIn("successfully loaded", msg1)

        with self.conn:
            msg2 = load_run(self.conn, run_dir)
        self.assertIn("skipped", msg2)

        summary = get_variant_call_summary(self.db_path, "vc_run_1")
        self.assertEqual(summary["n_variants"], 2)
        self.assertEqual(summary["n_pass"], 1)

    def test_library_type_from_manifest_when_samples_tsv_lacks_it(self) -> None:
        # The course's PUBLISH step writes samples.tsv with only sample_id and condition.
        run_dir = self.tmp_path / "vc_run_2"
        run_dir.mkdir()
        (run_dir / "variants.tsv").write_text(
            "chrom\tpos\tref\talt\tqual\tfilter\nsmoke_1mb\t170\tG\tGC\t206.62\tPASS\n",
            encoding="utf-8",
        )
        (run_dir / "samples.tsv").write_text(
            "sample_id\tcondition\nsmoke_01\tunaffected\nsmoke_03\taffected\nsmoke_09\taffected\n",
            encoding="utf-8",
        )
        manifest = {
            "pipeline": {
                "name": "variant-call",
                "version": "1.0.0",
                "implementation": "nextflow",
                "run_id": "vc_run_2",
                "started_at": "2026-12-01T10:00:00Z",
                "finished_at": "2026-12-01T10:15:30Z",
            },
            "samples": [
                {"sample_id": "smoke_01", "condition": "unaffected", "library_type": "paired"},
                {"sample_id": "smoke_03", "condition": "affected", "library_type": "single"},
            ],
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        with self.conn:
            self.assertIn("successfully loaded", load_run(self.conn, run_dir))

        rows = dict(
            self.conn.execute(
                "SELECT sample_id, library_type FROM run_samples WHERE run_id = 'vc_run_2'"
            ).fetchall()
        )
        # From the manifest; smoke_09 is not in it, so it keeps the default.
        self.assertEqual(rows, {"smoke_01": "paired", "smoke_03": "single", "smoke_09": "paired"})

    def test_chip_gr_loading_and_null_padj(self) -> None:
        chip_dir = self.tmp_path / "chip_run_1"
        chip_dir.mkdir()

        (chip_dir / "consensus_peaks.bed").write_text(
            "chrom\tstart\tend\tpeak_id\tn_ips\n"
            "chr19\t100000\t100500\tpeak_1\t4\n"
            "chr12\t7000000\t7000400\tpeak_2\t2\n",
            encoding="utf-8",
        )
        (chip_dir / "de_results.tsv").write_text(
            "peak_id\tchrom\tstart\tend\tbaseMean\tlog2FoldChange\tpvalue\tpadj\tstatus\n"
            "peak_1\tchr19\t100000\t100500\t150.0\t2.0\t1e-6\t0.0001\tgained\n"
            "peak_2\tchr12\t7000000\t7000400\t80.0\t0.2\t0.5\t\tno_padj\n",
            encoding="utf-8",
        )
        (chip_dir / "ip_scaling_pca.tsv").write_text(
            "sample_id\tcondition\tlibrary_size\tsize_factor\tPC1\tPC2\n"
            "A549_0min_1\tdex_0min\t1000000\t1.0\t-2.5\t0.4\n",
            encoding="utf-8",
        )
        (chip_dir / "pca_variance.tsv").write_text(
            "component\tpercent_variance\n"
            "PC1\t91.2\n"
            "PC2\t5.1\n",
            encoding="utf-8",
        )
        # Same columns as the pipeline's motifs/motifs.tsv (written by sea_motif_enrichment.py).
        (chip_dir / "motifs.tsv").write_text(
            "rank\tmotif_id\tmotif_alt_id\tconsensus\tlog_evalue\n"
            "1\tMA0113.4\tNR3C1\tGNACANNNTGTNC\t-250.1\n",
            encoding="utf-8",
        )
        manifest = {
            "pipeline": {
                "name": "chip-gr",
                "version": "1.0.0",
                "implementation": "nextflow",
                "run_id": "chip_run_1",
                "started_at": "2026-12-02T12:00:00Z",
                "finished_at": "2026-12-02T12:20:00Z",
                "exit_status": "success",
            },
            "platform": {"kind": "aws-batch", "executor": "awsbatch"},
            "params": {"samplesheet": "a549_dex.tsv", "ref": "hg38"},
            "samples": [{"sample_id": "A549_0min_1", "condition": "dex_0min", "library_type": "ChIP-seq"}],
            "outputs": [{"path": "de_results.tsv", "checksum": "sha256:" + "b" * 64}],
        }
        (chip_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        with self.conn:
            load_metadata(self.conn, self.meta_path)
        with self.conn:
            load_run(self.conn, chip_dir)

        row = self.conn.execute(
            "SELECT padj, is_significant FROM chip_differential_binding WHERE run_id = 'chip_run_1' AND feature_id = 'peak_2'"
        ).fetchone()
        self.assertIsNone(row["padj"])
        self.assertEqual(row["is_significant"], 0)

        peaks_sum = get_chip_gr_peaks_summary(self.db_path, "chip_run_1")
        self.assertEqual(peaks_sum["total_peaks"], 2)
        self.assertEqual(peaks_sum["consensus_peaks"], 2)

        sig_diff = get_chip_gr_differential_binding(self.db_path, "chip_run_1", significant_only=True)
        self.assertEqual([r["feature_id"] for r in sig_diff], ["peak_1"])

        pca = get_chip_gr_pca_and_signal(self.db_path, "chip_run_1")
        self.assertEqual(len(pca), 1)
        self.assertAlmostEqual(pca[0]["pc1"], -2.5)
        self.assertAlmostEqual(pca[0]["pc1_var_explained"], 91.2)

        motif = self.conn.execute(
            "SELECT motif_id, alt_name, log_evalue, evalue, rank FROM chip_motifs WHERE run_id = 'chip_run_1'"
        ).fetchone()
        self.assertEqual(motif["motif_id"], "MA0113.4")
        self.assertEqual(motif["alt_name"], "NR3C1")
        self.assertAlmostEqual(motif["log_evalue"], -250.1)
        self.assertIsNone(motif["evalue"])
        self.assertEqual(motif["rank"], 1)

        history = list_run_history(self.db_path, pipeline_name="chip-gr")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["run_id"], "chip_run_1")

        fresh = connect_db(self.db_path)
        fk_status = fresh.execute("PRAGMA foreign_keys;").fetchone()[0]
        fresh.close()
        self.assertEqual(fk_status, 1)


if __name__ == "__main__":
    unittest.main()
    