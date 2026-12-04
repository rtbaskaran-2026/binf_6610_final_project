"""Variant-call results, carried over from the Assignment 10 dashboard (SCRUM3-35, 38).

The logic below is dashboard/app.py from Mollinak10/binf6610-pipeline (Week 10),
moved into the web platform: the same queries, site types, Ts/Tv classes and
plots. The database path comes from VARIANT_DB instead of the command line.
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


def runs():
    return query("SELECT * FROM runs ORDER BY run_id")


def run_exists(run_id):
    return not query("SELECT run_id FROM runs WHERE run_id = ?", params=(run_id,)).empty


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
