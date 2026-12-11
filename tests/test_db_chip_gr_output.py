"""Load a chip-gr run straight from run_pipeline.sh's out/ folder.

The fixture below has the same subfolders, file names and columns that
bin/run_pipeline.sh and its stage scripts write.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from db import init_db
from db.fetch import fetch_run_tables, run_id_from_prefix
from db.load import GR_TARGETS, _bin_offsets, load_run, main
from db.queries import (
    get_chip_gr_motifs,
    get_chip_gr_qc,
    get_chip_gr_signal_profile,
    get_run_params,
    get_run_summary,
    list_run_history,
)

IPS = [("dex0_ip_r1", "dex_0min"), ("dex0_ip_r2", "dex_0min"),
       ("dex15_ip_r1", "dex_15min"), ("dex15_ip_r2", "dex_15min")]
INPUTS = [("dex0_input_r1", "dex_0min"), ("dex15_input_r1", "dex_15min")]


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_pipeline_out(out: Path, finished: bool = True) -> None:
    """A small out/ folder laid out like run_pipeline.sh's."""
    # consensus_counts.py: BED without a header
    write(out / "consensus/consensus_peaks.bed",
          "chr6\t35600000\t35600400\tpeak_1\t4\n"
          "chr13\t44000000\t44000300\tpeak_2\t3\n"
          "chr12\t6500000\t6500200\tpeak_3\t2\n")
    write(out / "consensus/library_sizes.tsv",
          "sample_id\tlibrary_size\n" + "".join(f"{s}\t{1000 + i}\n" for i, (s, _) in enumerate(IPS)))
    # differential_binding.py
    de = ("peak_id\tchrom\tstart\tend\tbaseMean\tlog2FoldChange\tpvalue\tpadj\tstatus\n"
          "peak_1\tchr6\t35600000\t35600400\t200.0\t2.1\t1e-8\t1e-6\tgained\n"
          "peak_2\tchr13\t44000000\t44000300\t90.0\t0.1\t0.6\t0.8\tunchanged\n"
          "peak_3\tchr12\t6500000\t6500200\t5.0\t0.3\t0.4\t\tno_padj\n")
    write(out / "stats/de_results.tsv", de)
    write(out / "stats/size_factors.tsv",
          "sample_id\tcondition\tlibrary_size\tsize_factor\n"
          + "".join(f"{s}\t{c}\t{1000 + i}\t{0.9 + i / 10}\n" for i, (s, c) in enumerate(IPS)))
    write(out / "stats/ip_scaling_pca.tsv",
          "sample_id\tcondition\tlibrary_size\tsize_factor\tPC1\tPC2\n"
          + "".join(f"{s}\t{c}\t{1000 + i}\t{0.9 + i / 10}\t{-2 if c == 'dex_0min' else 2}\t0.1\n"
                    for i, (s, c) in enumerate(IPS)))
    write(out / "stats/pca_variance.tsv", "component\tpercent_variance\nPC1\t88.0\nPC2\t7.5\n")
    # nearest_gene.py
    write(out / "annotation/nearest_genes.tsv",
          "peak_id\tchrom\tstart\tend\tgene_id\tgene_name\tgene_type\ttss\tdistance_to_tss\n"
          "peak_1\tchr6\t35600000\t35600400\tENSG00000096060\tFKBP5\tprotein_coding\t35610000\t-9800\n"
          "peak_2\tchr13\t44000000\t44000300\tENSG00000119138\tKLF9\tprotein_coding\t44100000\t-99700\n"
          "peak_3\tchr12\t6500000\t6500200\tENSG00000111640\tGAPDH\tprotein_coding\t6534500\t-34300\n")
    annotated = de.splitlines()
    genes = {"peak_1": ("ENSG00000096060", "FKBP5", "-9800"),
             "peak_2": ("ENSG00000119138", "KLF9", "-99700"),
             "peak_3": ("ENSG00000111640", "GAPDH", "-34300")}
    rows = [annotated[0] + "\tgene_id\tgene_name\tdistance_to_tss"]
    rows += [line + "\t" + "\t".join(genes[line.split("\t")[0]]) for line in annotated[1:]]
    write(out / "annotation/de_results_annotated.tsv", "\n".join(rows) + "\n")
    # average_signal.py (deepTools plotProfile --outFileNameData)
    write(out / "signal/gained_signal_profile.tsv",
          "bin labels\t\t-1.0Kb\tcenter\t1.0Kb\n"
          "bins\t\t1\t2\t3\n"
          + "".join(f"{s}\tgenes\t1.0\t{3.0 if c == 'dex_15min' else 1.0}\t1.0\n" for s, c in IPS))
    # sea_motif_enrichment.py: the raw SEA table and the cleaned motifs.tsv
    write(out / "motifs/sea_results.tsv", "RANK\tDB\tID\tALT_ID\n1\tJASPAR\tMA9999.1\tWRONG\n")
    write(out / "motifs/motifs.tsv",
          "rank\tmotif_id\tmotif_alt_id\tconsensus\tlog_evalue\n"
          "1\tMA0113.4\tNR3C1\tGNACANNNTGTNC\t-250.1\n"
          "2\tMA0007.3\tAR\tGNACANNNTGTNC\t-120.4\n")
    # filter_alignments.py and call_peaks.py
    samples = IPS + INPUTS
    write(out / "filtered/alignment_stats.tsv",
          "sample_id\tcondition\tassay\tinput_reads\taligned_reads\tduplicate_reads\tkept_reads\n"
          + "".join(f"{s}\t{c}\t{'ip' if '_ip_' in s else 'input'}\t5000\t4800\t300\t4400\n" for s, c in samples))
    write(out / "peaks/peak_counts.tsv",
          "sample_id\tcondition\treplicate\tcontrol_id\tpeak_count\n"
          + "".join(f"{s}\t{c}\t1\t{s.replace('_ip_', '_input_')}\t{120 + i}\n" for i, (s, c) in enumerate(IPS)))
    # A big file the loader must never download
    write(out / "filtered/bam/dex0_ip_r1.bam", "not really a BAM")
    if finished:
        # qc_summary.py: alignment_stats.tsv joined with peak_counts.tsv
        peaks = {s: 120 + i for i, (s, _) in enumerate(IPS)}
        write(out / "multiqc/qc_summary.tsv",
              "sample_id\tcondition\tassay\tinput_reads\taligned_reads\tduplicate_reads\tkept_reads\tpeak_count\n"
              + "".join(f"{s}\t{c}\t{'ip' if '_ip_' in s else 'input'}\t5000\t4800\t300\t4400\t{peaks.get(s, '')}\n"
                        for s, c in samples))


def make_run_config(path: Path, run_id: int, version: str = "1.0.0") -> None:
    """What web/pipelines.build_run_config saves as runs/<run_id>/run_config.json."""
    config = {
        "jobName": f"chip-gr-run-{run_id}",
        "jobQueue": "binf6610-batch-queue",
        "jobDefinition": "chip-gr-1-0-0",
        "containerOverrides": {
            "command": ["bash", "bin/run_pipeline.sh",
                        "--input", "s3://example-bucket/smoke/",
                        "--output", f"s3://example-bucket/runs/{run_id}/outputs/",
                        "--fasta", "s3://example-bucket/smoke/ref/region.fa.gz",
                        "--genome-size", "1700000", "--threads", "2", "--strict"],
            "environment": [{"name": "RUN_ID", "value": str(run_id)},
                            {"name": "PIPELINE", "value": "chip-gr"},
                            {"name": "PIPELINE_VERSION", "value": version}],
        },
        "tags": {"run_id": str(run_id), "run_name": "smoke check"},
        "inputs": {"samplesheet": "s3://example-bucket/smoke/samplesheet.csv"},
        "outputs": f"s3://example-bucket/runs/{run_id}/outputs/",
    }
    write(path, json.dumps(config, indent=2))


class ChipGrOutputFolderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "chip_gr.db"
        self.conn = init_db(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def load(self, folder, run_info=None, defaults=None) -> str:
        with self.conn:
            return load_run(self.conn, folder, run_info, defaults)

    def test_loads_out_folder_with_web_run_config(self) -> None:
        out = self.root / "runs/7/outputs"
        make_pipeline_out(out)
        make_run_config(self.root / "runs/7/run_config.json", 7)

        self.assertIn("successfully loaded", self.load(out))

        run = get_run_summary(self.db_path, "7")
        self.assertEqual(run["pipeline_name"], "chip-gr")
        self.assertEqual(run["pipeline_version"], "1.0.0")
        self.assertEqual(run["implementation"], "bash")
        self.assertEqual(run["exit_status"], "success")
        self.assertEqual(run["samplesheet"], "s3://example-bucket/smoke/samplesheet.csv")
        self.assertEqual(run["reference"], "s3://example-bucket/smoke/ref/region.fa.gz")
        self.assertEqual(run["folder"], str(out.resolve()))

        params = get_run_params(self.db_path, "7")
        self.assertEqual(params["genome_size"], "1700000")
        self.assertEqual(params["threads"], "2")
        self.assertEqual(params["strict"], "true")
        self.assertEqual(params["job_definition"], "chip-gr-1-0-0")
        self.assertEqual(params["run_name"], "smoke check")

        q = self.conn.execute
        samples = q("SELECT sample_id, condition, library_type FROM run_samples WHERE run_id = '7'").fetchall()
        self.assertEqual(len(samples), 6)
        self.assertIn(("dex0_input_r1", "dex_0min", "input"), [tuple(r) for r in samples])

        peaks = q("SELECT peak_id, is_consensus, sample_count FROM chip_peaks WHERE run_id = '7' ORDER BY peak_id").fetchall()
        self.assertEqual([tuple(r) for r in peaks], [("peak_1", 1, 4), ("peak_2", 1, 3), ("peak_3", 1, 2)])

        ann = {r["peak_id"]: r for r in q("SELECT * FROM chip_peak_annotations WHERE run_id = '7'")}
        self.assertEqual(ann["peak_1"]["gene_symbol"], "FKBP5")
        self.assertEqual(ann["peak_1"]["is_gr_target"], 1)
        self.assertEqual(ann["peak_2"]["is_gr_target"], 1)  # KLF9 is on the research request's list
        self.assertEqual(ann["peak_2"]["within_50kb_tss"], 0)
        self.assertEqual(ann["peak_3"]["is_gapdh_control"], 1)

        de = {r["feature_id"]: r for r in q("SELECT * FROM chip_differential_binding WHERE run_id = '7'")}
        self.assertEqual(de["peak_1"]["is_significant"], 1)
        self.assertEqual(de["peak_1"]["gene_symbol"], "FKBP5")
        self.assertEqual(de["peak_2"]["is_significant"], 0)
        self.assertIsNone(de["peak_3"]["padj"])
        self.assertEqual(de["peak_3"]["is_significant"], 0)

        pca = {r["sample_id"]: r for r in q("SELECT * FROM chip_signal_pca WHERE run_id = '7'")}
        self.assertEqual(len(pca), 4)
        self.assertAlmostEqual(pca["dex15_ip_r1"]["pc1_var_explained"], 88.0)
        self.assertAlmostEqual(pca["dex15_ip_r1"]["mean_gained_peak_signal"], 5.0 / 3)
        self.assertAlmostEqual(pca["dex0_ip_r1"]["mean_gained_peak_signal"], 1.0)

        motifs = get_chip_gr_motifs(self.db_path, "7")
        self.assertEqual([m["alt_name"] for m in motifs], ["NR3C1", "AR"])  # motifs.tsv, not sea_results.tsv

        profile = get_chip_gr_signal_profile(self.db_path, "7")
        self.assertEqual(len(profile), 4 * 3)  # 4 IPs x 3 bins
        curve = [r for r in profile if r["sample_id"] == "dex15_ip_r1"]
        self.assertEqual([r["bin"] for r in curve], [1, 2, 3])
        self.assertEqual([r["value"] for r in curve], [1.0, 3.0, 1.0])
        self.assertEqual([r["bin_label"] for r in curve], ["-1.0Kb", "center", "1.0Kb"])
        for got, want in zip([r["offset_bp"] for r in curve], [-2000 / 3, 0.0, 2000 / 3]):
            self.assertAlmostEqual(got, want)
        self.assertEqual({r["condition"] for r in curve}, {"dex_15min"})

        qc = {r["sample_id"]: r for r in get_chip_gr_qc(self.db_path, "7")}
        self.assertEqual(len(qc), 6)
        self.assertEqual(qc["dex0_ip_r1"]["kept_reads"], 4400)
        self.assertEqual(qc["dex0_ip_r1"]["peak_count"], 120)
        self.assertEqual(qc["dex0_ip_r1"]["library_size"], 1000)
        self.assertAlmostEqual(qc["dex0_ip_r1"]["size_factor"], 0.9)
        self.assertIsNone(qc["dex0_input_r1"]["peak_count"])
        self.assertIsNone(qc["dex0_input_r1"]["size_factor"])

        outputs = {r["path"]: r["sha256"] for r in q("SELECT path, sha256 FROM outputs WHERE run_id = '7'")}
        self.assertIn("stats/de_results.tsv", outputs)
        self.assertIn("multiqc/qc_summary.tsv", outputs)
        self.assertEqual(len(outputs["stats/de_results.tsv"]), 64)
        self.assertNotIn("filtered/bam/dex0_ip_r1.bam", outputs)

        self.assertEqual([r["run_id"] for r in list_run_history(self.db_path, pipeline_name="chip-gr")], ["7"])

        # Loading the same run again changes nothing.
        self.assertIn("already in the database", self.load(out))
        self.assertEqual(q("SELECT COUNT(*) FROM chip_peaks WHERE run_id = '7'").fetchone()[0], 3)

    def test_unfinished_run_is_incomplete_and_qc_comes_from_stage_tables(self) -> None:
        out = self.root / "smoke_out"
        make_pipeline_out(out, finished=False)

        self.assertIn("successfully loaded", self.load(out))

        run = get_run_summary(self.db_path, "smoke_out")  # no run_config: the folder name
        self.assertEqual(run["exit_status"], "incomplete")
        self.assertEqual(run["platform"], "local")
        qc = {r["sample_id"]: r for r in get_chip_gr_qc(self.db_path, "smoke_out")}
        self.assertEqual(len(qc), 6)
        self.assertEqual(qc["dex15_ip_r2"]["peak_count"], 123)

    def test_signal_profile_loads_without_pca_table(self) -> None:
        out = self.root / "no_pca"
        make_pipeline_out(out)
        (out / "stats/ip_scaling_pca.tsv").unlink()

        self.assertIn("successfully loaded", self.load(out))
        self.assertEqual(len(get_chip_gr_signal_profile(self.db_path, "no_pca")), 12)

    def test_bin_offsets_follow_plotprofile_labels(self) -> None:
        # plotProfile: 400 bins over +-2 kb, labels only on the first, centre and last bins
        labels = ["-2.0Kb"] + [""] * 199 + ["center"] + [""] * 198 + ["2.0Kb"]
        offsets = _bin_offsets(labels, 400)
        self.assertAlmostEqual(offsets[0], -1995.0)
        self.assertAlmostEqual(offsets[-1], 1995.0)
        self.assertEqual(_bin_offsets(["start", "", "end"], 3), [None, None, None])
        self.assertEqual(_bin_offsets([], 3), [None, None, None])

    def test_empty_motif_table_loads_no_motifs(self) -> None:
        out = self.root / "no_motifs"
        make_pipeline_out(out)
        write(out / "motifs/motifs.tsv", "rank\tmotif_id\tmotif_alt_id\tconsensus\tlog_evalue\n")
        (out / "motifs/sea_results.tsv").unlink()

        self.assertIn("successfully loaded", self.load(out))
        self.assertEqual(get_chip_gr_motifs(self.db_path, "no_motifs"), [])

    def test_reads_settings_from_job_parameters(self) -> None:
        # The web app's request for a Batch job definition: settings in "parameters", no command.
        out = self.root / "runs/11/outputs"
        make_pipeline_out(out)
        write(self.root / "runs/11/run_config.json", json.dumps({
            "jobName": "chip-gr-run-11",
            "jobQueue": "chipgr-fargate-queue",
            "jobDefinition": "chip-gr-1-1-0",
            "containerOverrides": {"environment": [{"name": "RUN_ID", "value": "11"},
                                                   {"name": "PIPELINE", "value": "chip-gr"},
                                                   {"name": "PIPELINE_VERSION", "value": "1.1.0"}]},
            "tags": {"run_id": "11", "run_name": "threshold 3"},
            "inputs": {"samplesheet": "s3://example-bucket/smoke/samplesheet.csv"},
            "outputs": "s3://example-bucket/runs/11/outputs/",
            "parameters": {"input": "s3://example-bucket/smoke/",
                           "output": "s3://example-bucket/runs/11/outputs/",
                           "fasta": "s3://example-bucket/smoke/ref/region.fa.gz",
                           "index_archive": "none",
                           "genome_size": "1700000", "threads": "4", "min_ips": "3"},
        }))

        self.assertIn("successfully loaded", self.load(out))

        run = get_run_summary(self.db_path, "11")
        self.assertEqual(run["pipeline_version"], "1.1.0")
        self.assertEqual(run["reference"], "s3://example-bucket/smoke/ref/region.fa.gz")
        params = get_run_params(self.db_path, "11")
        self.assertEqual(params["min_ips"], "3")
        self.assertEqual(params["threads"], "4")
        self.assertEqual(params["job_definition"], "chip-gr-1-1-0")
        self.assertNotIn("index_archive", params)  # "none" means not given

    def test_command_line_options_win_over_run_config(self) -> None:
        out = self.root / "runs/8/outputs"
        make_pipeline_out(out)
        make_run_config(self.root / "runs/8/run_config.json", 8)

        with contextlib.redirect_stdout(io.StringIO()):
            main([str(self.db_path), "", str(out), "--run-id", "smoke-v110",
                  "--pipeline-version", "1.1.0", "--exit-status", "failed",
                  "--started-at", "2026-12-08T10:00:00Z", "--finished-at", "2026-12-08T10:40:00Z"])

        run = get_run_summary(self.db_path, "smoke-v110")
        self.assertEqual(run["pipeline_version"], "1.1.0")
        self.assertEqual(run["exit_status"], "failed")
        self.assertEqual(run["started_at"], "2026-12-08T10:00:00Z")
        history = list_run_history(self.db_path, pipeline_name="chip-gr")
        self.assertEqual(history[0]["minutes"], 40.0)

    def test_run_id_needs_a_single_folder(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([str(self.db_path), "", "a", "b", "--run-id", "x"])

    def test_folder_without_results_or_manifest_is_skipped(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        self.assertIn("skipped", self.load(empty))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)


class FromStorageTests(unittest.TestCase):
    """--from-storage, using web/storage.py's local backend (no S3_BUCKET set)."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store_dir = self.root / "web_storage"
        make_pipeline_out(self.store_dir / "runs/9/outputs")
        make_run_config(self.store_dir / "runs/9/run_config.json", 9)
        self.db_path = self.root / "chip_gr.db"
        init_db(self.db_path).close()
        env = {k: v for k, v in os.environ.items() if k != "S3_BUCKET"}
        env["LOCAL_STORAGE_DIR"] = str(self.store_dir)
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def test_run_id_from_prefix(self) -> None:
        self.assertEqual(run_id_from_prefix("runs/9/outputs/"), "9")
        self.assertEqual(run_id_from_prefix("/full/run-3"), "run-3")
        self.assertIsNone(run_id_from_prefix("/"))

    def test_fetch_downloads_tables_only(self) -> None:
        from web.storage import get_storage

        dest = self.root / "fetched"
        copied = fetch_run_tables(get_storage(), "runs/9/outputs/", dest)
        self.assertIn("stats/de_results.tsv", copied)
        self.assertIn("motifs/motifs.tsv", copied)
        self.assertNotIn("filtered/bam/dex0_ip_r1.bam", copied)
        self.assertNotIn("motifs/sea_results.tsv", copied)
        self.assertFalse((dest / "filtered/bam/dex0_ip_r1.bam").exists())
        self.assertTrue((dest / "run_config.json").exists())

    def test_load_from_storage(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            main([str(self.db_path), "", "runs/9/outputs/", "--from-storage"])
        self.assertIn("9: successfully loaded", printed.getvalue())

        run = get_run_summary(self.db_path, "9")
        self.assertTrue(run["folder"].startswith("file://"))
        self.assertTrue(run["folder"].endswith("/runs/9/outputs/"))
        self.assertEqual(run["platform"], "local")
        self.assertEqual(len(get_chip_gr_qc(self.db_path, "9")), 6)

    def test_missing_prefix_is_skipped(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            main([str(self.db_path), "", "runs/404/outputs/", "--from-storage"])
        self.assertIn("no result tables", printed.getvalue())


class GrTargetListTests(unittest.TestCase):
    def test_db_and_web_use_the_same_named_genes(self) -> None:
        from web.pipelines import GR_INDUCED_GENES

        self.assertEqual(GR_TARGETS, set(GR_INDUCED_GENES))


if __name__ == "__main__":
    unittest.main()
