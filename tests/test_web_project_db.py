"""Run history and the ChIP-seq results page read a loaded run from the project database
(PROJECT_DB, required item 5), and fall back to the run's files when it is not loaded."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db import init_db  # noqa: E402
from db.load import load_run  # noqa: E402
from web import db  # noqa: E402
from tests.test_db_chip_gr_output import make_pipeline_out, make_run_config  # noqa: E402


def text(component):
    """All the text in a Dash component tree."""
    if component is None:
        return ""
    if isinstance(component, (str, int, float)):
        return str(component)
    if isinstance(component, (list, tuple)):
        return " ".join(text(c) for c in component)
    out = [text(getattr(component, "children", None))]
    data = getattr(component, "data", None)  # DataTable rows
    if isinstance(data, list):
        out += [" ".join(str(v) for v in row.values()) for row in data]
    return " ".join(out)


class ProjectDbPagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project_db = self.root / "project.db"
        env = {k: v for k, v in os.environ.items() if k not in {"S3_BUCKET", "PROJECT_DB"}}
        env.update(LOCAL_STORAGE_DIR=str(self.root / "web_storage"), WEB_DB=str(self.root / "web.sqlite"),
                   VARIANT_DB=str(self.root / "no_variant.sqlite"), RESULTS_CACHE=str(self.root / "cache"))
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()
        import web.app  # noqa: F401  (registers the pages)
        from web.pages import results, runs
        self.results, self.runs = results, runs
        con = db.connect()
        self.run_id = db.create_run(con, "chip-gr", "smoke check", {"min_ips": "2"}, version="1.0.0")
        con.close()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def load(self):
        """Load web run self.run_id into the project database, as db.load does after a run."""
        out = self.root / "runs" / str(self.run_id) / "outputs"
        make_pipeline_out(out)
        make_run_config(out.parent / "run_config.json", self.run_id)
        conn = init_db(self.project_db)
        with conn:
            message = load_run(conn, out, {}, {"run_id": str(self.run_id)})
        conn.close()
        self.assertNotIn("skipped", message)
        os.environ["PROJECT_DB"] = str(self.project_db)

    def page(self):
        return text(self.results.render(1, self.run_id, None, "chip-gr"))

    def test_loaded_run_is_read_from_the_project_database(self):
        self.load()
        page = self.page()
        self.assertIn(f"the project database (run {self.run_id})", page)
        self.assertIn(f"From the project database (run {self.run_id}).", page)
        self.assertIn("dex15_ip_r1", page)  # a sample from the database's QC table
        self.assertIn("genome_size", page)  # settings from run_params
        self.assertIn("3 consensus peaks", page)  # make_pipeline_out's consensus_peaks.bed
        self.assertEqual(page.count("From the project database (run"), 4)  # QC, peaks, PCA, motifs
        self.assertNotIn("Could not read", page)

    def test_unloaded_run_is_not_read_from_the_database(self):
        os.environ["PROJECT_DB"] = str(self.project_db)
        init_db(self.project_db).close()
        page = self.page()
        self.assertNotIn("From the project database", page)
        self.assertIn("Choose a run and enter the folder", page)

    def test_without_project_db_the_page_is_unchanged(self):
        self.load()
        del os.environ["PROJECT_DB"]
        self.assertNotIn("project database", self.page())

    def test_run_history_lists_the_project_database(self):
        self.load()
        page = text(self.runs.layout())
        self.assertIn("Project database", page)
        self.assertIn(f"/results?run={self.run_id}", page)

    def test_run_history_without_project_db(self):
        page = text(self.runs.layout())
        self.assertNotIn("Project database", page)
        self.assertIn("Runs started here", page)


if __name__ == "__main__":
    unittest.main()
