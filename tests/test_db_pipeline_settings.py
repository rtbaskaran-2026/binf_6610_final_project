"""chip-gr 1.1.0 is registered with its min_ips setting, and run history shows each run's threshold."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from db import init_db
from db.load import load_run
from db.queries import get_pipeline_settings, list_run_history
from tests.test_db_chip_gr_output import make_pipeline_out, write


def write_run_config(path: Path, run_id: int, version: str, parameters: dict) -> None:
    """A job request as the web app saves it (runs/<run_id>/run_config.json)."""
    write(path, json.dumps({
        "jobName": f"chip-gr-run-{run_id}",
        "jobDefinition": f"chip-gr-{version.replace('.', '-')}",
        "containerOverrides": {"environment": [{"name": "RUN_ID", "value": str(run_id)},
                                               {"name": "PIPELINE", "value": "chip-gr"},
                                               {"name": "PIPELINE_VERSION", "value": version}]},
        "parameters": parameters,
    }))


class PipelineSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "chip_gr.db"
        self.conn = init_db(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def versions(self) -> list[tuple]:
        return [tuple(r) for r in self.conn.execute(
            "SELECT name, version, implementation FROM pipelines WHERE name = 'chip-gr' ORDER BY version")]

    def test_chip_gr_versions_are_registered(self) -> None:
        self.assertEqual(self.versions(), [("chip-gr", "1.0.0", "bash"), ("chip-gr", "1.1.0", "bash"),
                                           ("chip-gr", "1.1.1", "bash")])

    def test_1_1_x_has_min_ips_with_default_and_accepted_values(self) -> None:
        for version in ("1.1.0", "1.1.1"):
            settings = get_pipeline_settings(self.db_path, "chip-gr", version)
            self.assertEqual([s["name"] for s in settings], ["min_ips"], version)
            min_ips = settings[0]
            self.assertEqual(min_ips["default_value"], "2")
            self.assertEqual(min_ips["allowed_values"], ["1", "2", "3"])
            self.assertTrue(min_ips["label"])

    def test_1_0_0_has_no_min_ips_setting(self) -> None:
        self.assertEqual(get_pipeline_settings(self.db_path, "chip-gr", "1.0.0"), [])

    def test_seeding_again_adds_no_duplicates(self) -> None:
        self.conn.close()
        self.conn = init_db(self.db_path)  # schema.sql and seed.sql run again
        self.assertEqual(len(self.versions()), 3)
        count = self.conn.execute("SELECT COUNT(*) FROM pipeline_settings").fetchone()[0]
        self.assertEqual(count, 2)

    def test_setting_needs_a_registered_pipeline_and_a_unique_name(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute(
                    "INSERT INTO pipeline_settings (pipeline_id, name, default_value) VALUES (9999, 'x', '1')")
        pipeline_id = self.conn.execute(
            "SELECT pipeline_id FROM pipelines WHERE name = 'chip-gr' AND version = '1.1.0'").fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute(
                    "INSERT INTO pipeline_settings (pipeline_id, name, default_value) VALUES (?, 'min_ips', '3')",
                    (pipeline_id,))

    def test_run_history_shows_the_threshold_each_run_used(self) -> None:
        # 1.1.0 run started with min_ips 3, 1.1.0 run with no min_ips sent, and a 1.0.0 run.
        for run_id, version, params in ((21, "1.1.0", {"min_ips": "3"}),
                                        (22, "1.1.0", {}),
                                        (23, "1.0.0", {})):
            out = self.root / f"runs/{run_id}/outputs"
            make_pipeline_out(out)
            write_run_config(self.root / f"runs/{run_id}/run_config.json", run_id, version,
                             {"genome_size": "1700000", **params})
            with self.conn:
                self.assertIn("successfully loaded", load_run(self.conn, out))

        history = {r["run_id"]: r for r in list_run_history(self.db_path)}
        self.assertEqual(history["21"]["min_ips"], "3")
        self.assertEqual(history["22"]["min_ips"], "2")  # 1.1.0's registered default
        self.assertEqual(history["23"]["min_ips"], "2")  # 1.0.0 always used 2
        self.assertEqual(history["21"]["pipeline_version"], "1.1.0")
        # The extra joins don't repeat rows: each run is listed once, with its own samples.
        self.assertEqual(len(history), 3)
        self.assertEqual(history["21"]["n_samples"], 6)

    def test_variant_call_runs_have_no_threshold(self) -> None:
        pipeline_id = self.conn.execute(
            "SELECT pipeline_id FROM pipelines WHERE name = 'variant-call' AND implementation = 'nextflow'"
        ).fetchone()[0]
        with self.conn:
            self.conn.execute(
                """INSERT INTO runs (run_id, pipeline_id, started_at, finished_at, exit_status, platform, folder)
                   VALUES ('vc-1', ?, '2026-12-01T00:00:00Z', '2026-12-01T00:05:00Z', 'success', 'local', '/tmp/vc-1')""",
                (pipeline_id,))
        history = {r["run_id"]: r for r in list_run_history(self.db_path)}
        self.assertIsNone(history["vc-1"]["min_ips"])


if __name__ == "__main__":
    unittest.main()
