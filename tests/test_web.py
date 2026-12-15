"""Tests for the web platform's non-UI parts (SCRUM3-35 to 38)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web import db, results_data as rd  # noqa: E402
from web.make_demo_results import main as make_demo  # noqa: E402
from web import variant_call as vc  # noqa: E402
from web.make_demo_variant_db import main as make_variant_db  # noqa: E402
from web.pipelines import PIPELINES, build_run_config, check_samplesheet, released_versions  # noqa: E402
from web.storage import LocalStorage  # noqa: E402

GOOD_SHEET = b"""sample_id,run,fastq_1,condition,replicate,assay,control_id
ip0,R1,a.fq.gz,dex_0min,1,ip,in0
in0,R2,b.fq.gz,dex_0min,1,input,
ip15,R3,c.fq.gz,dex_15min,1,ip,in15
in15,R4,d.fq.gz,dex_15min,1,input,
"""


class TestRegistry(unittest.TestCase):
    def test_every_pipeline_has_form_and_results(self):
        for key, p in PIPELINES.items():
            self.assertTrue(p["fields"], key)
            self.assertTrue(p["results"], key)
            for f in p["fields"]:
                self.assertIn(f["type"], {"text", "number", "dropdown", "dataset"})

    def test_good_samplesheet_passes(self):
        self.assertEqual(check_samplesheet("chip-gr", GOOD_SHEET), [])

    def test_bad_control_is_caught(self):
        bad = GOOD_SHEET.replace(b"ip,in15", b"ip,in0")
        self.assertTrue(any("different condition" in p for p in check_samplesheet("chip-gr", bad)))

    def test_missing_column_is_caught(self):
        self.assertTrue(check_samplesheet("chip-gr", b"sample_id,run\nx,y\n")[0].startswith("Missing columns"))


class TestResultsData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        sys.argv = ["x", "--outdir", self.tmp.name]
        make_demo()

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_chip_section_finds_its_files(self):
        for s in PIPELINES["chip-gr"]["results"]:
            if s["kind"] in ("image", "files"):
                continue
            for pat in s["files"]:
                self.assertIsNotNone(rd.find_file(self.tmp.name, pat), pat)

    def test_empty_padj_never_counts(self):
        de = rd.read_table(rd.find_file(self.tmp.name, "de_results_annotated.tsv"))
        self.assertFalse(((de["padj"].isna()) & de["status"].isin(["gained", "lost"])).any())
        self.assertEqual(rd.status_counts(de)["peaks"].sum(), len(de))

    def test_gene_table_has_every_gene(self):
        de = rd.read_table(rd.find_file(self.tmp.name, "de_results_annotated.tsv"))
        table = rd.genes_near_gained(de, ["FKBP5", "GAPDH"])
        self.assertEqual(list(table["gene"]), ["FKBP5", "GAPDH"])
        self.assertTrue((table["distance_to_tss"].dropna().abs() <= 50_000).all())

    def test_summary_has_every_headline(self):
        s = rd.summarize(self.tmp.name, ["FKBP5", "GAPDH"])
        self.assertEqual(set(s), {"peaks", "tested", "gained", "lost", "genes_hit", "pc1_separates", "pc1_var", "top_motif"})
        self.assertTrue(s["pc1_separates"])
        self.assertEqual(s["top_motif"], "NR3C1")

    def test_annotated_table_is_preferred(self):
        (Path(self.tmp.name) / "de_results.tsv").write_text("peak_id\tstatus\n")
        hit = rd.find_file(self.tmp.name, "de_results_annotated.tsv|de_results.tsv")
        self.assertEqual(hit.name, "de_results_annotated.tsv")

    def test_motifs_sorted_by_log_evalue(self):
        top = rd.top_motifs(rd.read_table(rd.find_file(self.tmp.name, "sea.tsv")))
        self.assertEqual(top.loc[0, "ALT_ID"], "NR3C1")


class TestRunConfig(unittest.TestCase):
    def test_chip_config_is_batch_ready(self):
        uri = lambda k: "s3://bucket/" + k  # noqa: E731
        cfg = build_run_config("chip-gr", "1.0.0", {"run_name": "t", "samplesheet": "data/samplesheet.csv",
                                                    "dataset": "full", "genome_size": "hs", "threads": 4}, 7, uri)
        self.assertEqual(cfg["jobDefinition"], "chip-gr-1-0-0")
        self.assertEqual(cfg["parameters"]["input"], "s3://bucket/data/")
        self.assertEqual(cfg["parameters"]["output"], "s3://bucket/runs/7/outputs/")
        self.assertEqual(cfg["parameters"]["genome_size"], "hs")
        self.assertNotIn("command", cfg["containerOverrides"])

    def test_variant_config_matches_batch_run_sh(self):
        """The request sets what aws/batch_run.sh reads and leaves the image's command alone."""
        uri = lambda k: "s3://b/" + k  # noqa: E731
        cfg = build_run_config("variant-call", "1.0.0", {"samplesheet": "variant-call/smoke/samplesheet.csv",
                                                         "dataset": "smoke", "threads": 2}, 12, uri)
        self.assertEqual(cfg["jobDefinition"], "variant-call-1-0-0")
        self.assertNotIn("command", cfg["containerOverrides"])
        env = {e["name"]: e["value"] for e in cfg["containerOverrides"]["environment"]}
        self.assertEqual(env["DATA"], "s3://b/variant-call/smoke/")
        self.assertEqual(env["RESULTS"], "s3://b/runs/12/outputs/")
        self.assertEqual(env["REF_NAME"], "smoke.fa")
        self.assertEqual(env["REGION"], "smoke_1mb")
        self.assertEqual(env["THREADS"], "2")
        self.assertEqual(env["RUN_ID"], "12")
        script = (Path(__file__).resolve().parent.parent / "variant_calling/aws/batch_run.sh").read_text()
        for name in ("DATA", "RESULTS", "REF_NAME", "REGION", "THREADS"):
            self.assertIn("${" + name, script)

    def test_variant_config_refuses_bad_inputs(self):
        uri = lambda k: "s3://b/" + k  # noqa: E731
        for params in ({"samplesheet": "s.csv"}, {"samplesheet": "variant-call/smoke/other.csv"},
                       {"samplesheet": "variant-call/smoke/samplesheet.csv", "threads": 4},
                       {"samplesheet": "variant-call/smoke/samplesheet.csv", "dataset": "full"}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                build_run_config("variant-call", "1.0.0", params, 1, uri)

    def test_released_versions(self):
        self.assertEqual(released_versions("chip-gr"), ["1.0.0", "1.1.0", "1.1.1"])

    def test_unreleased_version_is_refused(self):
        import copy
        from unittest import mock
        from web import pipelines
        unreleased = copy.deepcopy(pipelines.PIPELINES)
        unreleased["chip-gr"]["versions"]["1.1.0"]["released"] = False
        with mock.patch.object(pipelines, "PIPELINES", unreleased), self.assertRaises(ValueError):
            pipelines.build_run_config("chip-gr", "1.1.0", {"samplesheet": "smoke/samplesheet.csv"}, 1, str)


class TestNamedGenes(unittest.TestCase):
    """annotation/named_genes.tsv from SCRUM3-49 drives the Named genes section."""

    def test_named_genes_table_is_read(self):
        import pandas as pd
        df = pd.DataFrame({"gene": ["FKBP5", "GAPDH"], "role": ["induced", "control"],
                           "in_annotation": [True, True], "gained_sites_within_window": [7, 0],
                           "closest_peak": ["peak_09047", None], "distance_to_gene": [0, None],
                           "distance_to_tss": [1378, None], "closest_log2FoldChange": [5.1, None],
                           "closest_padj": [1e-9, None]})
        t = rd.named_genes_table(df)
        self.assertEqual(list(t["gained_sites_within_50kb"]), [7, 0])
        with tempfile.TemporaryDirectory() as d:
            df.to_csv(Path(d) / "named_genes.tsv", sep="\t", index=False)
            self.assertEqual(rd.summarize(d, ["FKBP5", "GAPDH"])["genes_hit"], ["FKBP5"])


class TestVariantCall(unittest.TestCase):
    def test_assignment10_logic_on_mock_records(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "v.sqlite")
            sys.argv = ["x", "--out", path]
            make_variant_db()
            old = vc.os.environ.get("VARIANT_DB")
            vc.os.environ["VARIANT_DB"] = path
            try:
                self.assertEqual(list(vc.runs()["run_id"]), ["vc-smoke-nf", "vc-smoke-smk"])
                sites = vc.run_sites("vc-smoke-nf")
                self.assertEqual(len(sites), 400)
                self.assertEqual(set(sites["type"]), {"SNP", "indel", "multiallelic"})
                self.assertTrue(set(vc.narrow(sites, "filter", "PASS")["filter"]) == {"PASS"})
                self.assertEqual(len(vc.run_samples("vc-smoke-nf")), 8)
            finally:
                if old is None:
                    vc.os.environ.pop("VARIANT_DB")
                else:
                    vc.os.environ["VARIANT_DB"] = old

    def test_site_rules(self):
        self.assertEqual(vc.site_type("A", "G"), "SNP")
        self.assertEqual(vc.site_type("A", "AT"), "indel")
        self.assertEqual(vc.site_type("A", "G,T"), "multiallelic")
        self.assertEqual(vc.snp_class("a", "g"), "transition")
        self.assertEqual(vc.snp_class("A", "C"), "transversion")


class TestStorageAndDb(unittest.TestCase):
    def test_local_storage_round_trip_and_no_escape(self):
        with tempfile.TemporaryDirectory() as d:
            s = LocalStorage(d)
            s.upload("runs/1/x.txt", b"hi")
            self.assertEqual(s.download("runs/1/x.txt"), b"hi")
            self.assertEqual([f["key"] for f in s.list("runs/")], ["runs/1/x.txt"])
            s.upload("../../evil.txt", b"no")  # cleaned to evil.txt inside the folder
            self.assertTrue((Path(d) / "evil.txt").exists())
            self.assertTrue(s.uri("runs/1/x.txt").startswith("file://"))
            self.assertTrue(s.uri("").endswith("/"))
            s.delete("runs/1/x.txt")
            self.assertEqual(len(s.list("runs/")), 0)

    def test_runs_table(self):
        with tempfile.TemporaryDirectory() as d:
            con = db.connect(Path(d) / "t.sqlite")
            rid = db.create_run(con, "chip-gr", "smoke test", {"dataset": "smoke"})
            db.set_outdir(con, rid, "/tmp/out")
            self.assertEqual(db.get_run(con, rid)["outdir"], "/tmp/out")
            self.assertEqual(len(db.list_runs(con, "chip-gr")), 1)
            self.assertEqual(db.list_versions(con, "chip-gr"), ["1.0.0", "1.1.0", "1.1.1"])
            self.assertEqual(db.list_versions(con, "chip-gr", released_only=False), ["1.0.0", "1.1.0", "1.1.1"])


if __name__ == "__main__":
    unittest.main()
