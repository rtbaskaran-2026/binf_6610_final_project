"""Run records in SQLite.

Mock tables until the team's schema (SCRUM3-32/33) is merged: pipelines and
pipeline_versions are seeded from the registry to match db/seed.sql. Swap the
SQL here for Fardina's tables and the pages keep working.
"""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

from web.pipelines import PIPELINES

SCHEMA = """
CREATE TABLE IF NOT EXISTS pipelines (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pipeline_versions (
    pipeline TEXT NOT NULL REFERENCES pipelines(name),
    version TEXT NOT NULL, implementation TEXT NOT NULL, released INTEGER NOT NULL,
    job_definition TEXT NOT NULL, PRIMARY KEY (pipeline, version, implementation));
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline TEXT NOT NULL REFERENCES pipelines(name),
    version TEXT,
    run_name TEXT NOT NULL,
    params TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'submitted',
    outdir TEXT,
    created_at TEXT NOT NULL,
    job_id TEXT);
"""


def connect(path=None):
    con = sqlite3.connect(path or os.environ.get("WEB_DB", "web_platform.sqlite"))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    con.executemany("INSERT OR REPLACE INTO pipelines VALUES (?, ?, ?)",
                    [(k, p["label"], p["version"]) for k, p in PIPELINES.items()])
    rows = []
    for k, p in PIPELINES.items():
        for v, spec in p["versions"].items():
            impls = spec["implementation"] if isinstance(spec["implementation"], list) else [spec["implementation"]]
            rows += [(k, v, i, int(spec["released"]), spec["job_definition"]) for i in impls]
    con.executemany("INSERT OR REPLACE INTO pipeline_versions VALUES (?, ?, ?, ?, ?)", rows)
    cols = [r[1] for r in con.execute("PRAGMA table_info(runs)")]
    if "version" not in cols:  # databases made before versions were added
        con.execute("ALTER TABLE runs ADD COLUMN version TEXT")
    if "job_id" not in cols:  # databases made before runs were sent to AWS Batch
        con.execute("ALTER TABLE runs ADD COLUMN job_id TEXT")
    con.commit()
    return con


def list_versions(con, pipeline, released_only=True):
    sql = "SELECT DISTINCT version FROM pipeline_versions WHERE pipeline = ?"
    if released_only:
        sql += " AND released = 1"
    return [r["version"] for r in con.execute(sql + " ORDER BY version", (pipeline,))]


def create_run(con, pipeline, run_name, params, outdir=None, version=None):
    cur = con.execute(
        "INSERT INTO runs (pipeline, version, run_name, params, outdir, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (pipeline, version, run_name, json.dumps(params), outdir,
         datetime.now(timezone.utc).isoformat(timespec="seconds")))
    con.commit()
    return cur.lastrowid


def list_runs(con, pipeline=None):
    sql, args = "SELECT * FROM runs", ()
    if pipeline:
        sql, args = sql + " WHERE pipeline = ?", (pipeline,)
    return [dict(r) for r in con.execute(sql + " ORDER BY run_id DESC", args)]


def get_run(con, run_id):
    row = con.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    return dict(row) if row else None


def update_params(con, run_id, params):
    con.execute("UPDATE runs SET params = ? WHERE run_id = ?", (json.dumps(params), run_id))
    con.commit()


def set_outdir(con, run_id, outdir):
    con.execute("UPDATE runs SET outdir = ? WHERE run_id = ?", (outdir, run_id))
    con.commit()


def set_job(con, run_id, job_id, status):
    """Record the AWS Batch job that runs this run (SCRUM3-31)."""
    con.execute("UPDATE runs SET job_id = ?, status = ? WHERE run_id = ?", (job_id, status, run_id))
    con.commit()


def recent_duplicate(con, pipeline, version, params, seconds=60):
    """The run started in the last `seconds` with the same pipeline, version and settings, or None.

    Stops a double click on Start run from recording (and sending to Batch) the same run twice.
    """
    since = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    # A run Batch refused ("not submitted") can be started again straight away.
    rows = con.execute("SELECT run_id, params FROM runs WHERE pipeline = ? AND version IS ? AND created_at >= ?"
                       " AND (status IS NULL OR status != 'not submitted')"
                       " ORDER BY run_id DESC", (pipeline, version, since))
    for row in rows:
        saved = json.loads(row["params"] or "{}")
        saved.pop("batch_job", None)
        if saved == params:
            return row["run_id"]
    return None


def set_status(con, run_id, status):
    con.execute("UPDATE runs SET status = ? WHERE run_id = ?", (status, run_id))
    con.commit()
