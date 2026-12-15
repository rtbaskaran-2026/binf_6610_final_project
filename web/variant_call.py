"""Variant-call results, carried over from the Assignment 10 dashboard (SCRUM3-35, 38, 51).

The logic below is dashboard/app.py from Mollinak10/binf6610-pipeline (Week 10),
moved into the web platform: the same queries, site types, Ts/Tv classes and
plots. The database path comes from VARIANT_DB instead of the command line.

VARIANT_DB can be the Assignment 10 database or the project database (db/schema.sql,
filled by db.load): in the project database a run's pipeline and version are in the
pipelines table, and its settings, QC metrics and output files in run_params and outputs.
"""
import os
import sqlite3
from pathlib import Path

import pandas as pd

TRANSITIONS = ({"A", "G"}, {"C", "T"})
SITE_COLUMNS = ["chrom", "pos", "ref", "alt", "qual", "filter"]


def db_path():
    return os.environ.get("VARIANT_DB", "variant_runs.sqlite")


def available():
    return Path(db_path()).is_file()


def query(sql, params=()):
    """Run one query in its own connection (Dash runs each callback in its own thread)."""
    con = sqlite3.connect(db_path())
    try:
        return pd.read_sql_query(sql, con, params=params)
    finally:
        con.close()


def site_type(ref, alt):
    """multiallelic if alt holds a comma; SNP if ref and alt are one base each; otherwise indel."""
    if "," in alt:
        return "multiallelic"
    if len(ref) == 1 and len(alt) == 1:
        return "SNP"
    return "indel"


def snp_class(ref, alt):
    """Among SNPs: A<->G and C<->T are transitions, every other change a transversion."""
    return "transition" if {ref.upper(), alt.upper()} in TRANSITIONS else "transversion"


def _columns(table):
    """The column names of a table, or [] if it does not exist."""
    return list(query(f"PRAGMA table_info({table})")["name"])


def project_schema():
    """True for the project database (runs.pipeline_id), False for the Assignment 10 one."""
    return "pipeline_id" in _columns("runs")


def runs():
    if project_schema():
        return query(
            "SELECT r.run_id, p.name AS pipeline, p.version, p.implementation, r.started_at AS created_at,"
            " r.finished_at, r.exit_status, r.platform, r.reference"
            " FROM runs AS r JOIN pipelines AS p ON p.pipeline_id = r.pipeline_id"
            " WHERE p.name = 'variant-call' ORDER BY r.started_at, r.run_id")
    return query("SELECT * FROM runs ORDER BY run_id")


def run_exists(run_id):
    """True for a variant-call run. The project database also holds ChIP-seq runs, which this
    page must not open (their IDs are not in runs())."""
    if project_schema():
        return str(run_id) in set(runs()["run_id"].astype(str))
    return not query("SELECT run_id FROM runs WHERE run_id = ?", params=(run_id,)).empty


def run_settings(run_id):
    """The settings a run used (run_params), without its QC metrics; empty if not recorded."""
    if "name" not in _columns("run_params"):
        return pd.DataFrame(columns=["setting", "value"])
    df = query("SELECT name AS setting, value FROM run_params WHERE run_id = ? AND name NOT LIKE 'qc:%'"
               " ORDER BY name", params=(run_id,))
    return df.fillna("")


def run_qc(run_id):
    """QC metrics of a run (run_params named qc:<sample>:<metric>), one row each."""
    if "name" not in _columns("run_params"):
        return pd.DataFrame(columns=["sample", "metric", "value"])
    df = query("SELECT name, value FROM run_params WHERE run_id = ? AND name LIKE 'qc:%' ORDER BY name",
               params=(run_id,))
    parts = df["name"].str.split(":", n=2, expand=True) if len(df) else pd.DataFrame(columns=[0, 1, 2])
    return pd.DataFrame({"sample": parts[1] if len(df) else [], "metric": parts[2] if len(df) else [],
                         "value": df["value"]})


def run_outputs(run_id):
    """The files a run wrote, with their SHA-256 (outputs table); empty if not recorded."""
    if "path" not in _columns("outputs"):
        return pd.DataFrame(columns=["path", "sha256"])
    return query("SELECT path, sha256 FROM outputs WHERE run_id = ? ORDER BY path", params=(run_id,))


def run_samples(run_id):
    return query(
        "SELECT rs.sample_id, rs.condition, s.phenotype, s.is_synthetic_phenotype"
        " FROM run_samples AS rs LEFT JOIN samples AS s ON s.sample_id = rs.sample_id"
        " WHERE rs.run_id = ? ORDER BY rs.sample_id", params=(run_id,)).fillna("")


def run_sites(run_id):
    """Every site of one run, with its type and, for SNPs, its Ts/Tv class."""
    sites = query("SELECT chrom, pos, ref, alt, qual, filter FROM variants WHERE run_id = ?",
                  params=(run_id,))
    sites["type"] = [site_type(r, a) for r, a in zip(sites["ref"], sites["alt"])]
    sites["titv"] = [snp_class(r, a) if t == "SNP" else None
                     for r, a, t in zip(sites["ref"], sites["alt"], sites["type"])]
    return sites


def narrow(sites, plot, name):
    """The sites of one clicked bar: plot is filter, type or titv."""
    if name is None:
        return sites
    name = str(name)
    if plot == "filter":
        return sites[sites["filter"] == name]
    if plot == "type":
        return sites[sites["type"].str.lower() == name.lower()]
    return sites[sites["titv"].fillna("").str.lower() == name.lower()]
