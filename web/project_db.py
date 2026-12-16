"""The project database (db/schema.sql, PROJECT_DB) as the data source for Run history and
the ChIP-seq results page (required item 5).

Runs reach the project database through db.load, by hand or automatically when they succeed
(web/batch.py). A chip-gr run started from the New run form keeps its run number there
(RUN_ID in its job request), so web run 12 is project run "12". Everything here returns
None or an empty result when PROJECT_DB is not set or the run is not loaded yet; the pages
then read the run's files as before.
"""
import os
from pathlib import Path

import pandas as pd


def path():
    """The project database file, or None when PROJECT_DB is not set or the file is missing."""
    p = os.environ.get("PROJECT_DB")
    return p if p and Path(p).is_file() else None


def history():
    """Every run in the project database (db/queries/run_history.list_run_history), newest first."""
    p = path()
    if not p:
        return []
    try:
        from db.queries.run_history import list_run_history
        return list_run_history(p)
    except Exception:  # an empty or older database file: show the page without it
        return []


def chip_run(run_id):
    """The project-database ID of chip-gr run run_id, or None if it is not loaded."""
    p = path()
    if not p or run_id in (None, ""):
        return None
    try:
        from db.queries.run_history import get_run_summary
        summary = get_run_summary(p, str(run_id))
    except Exception:
        return None
    return str(run_id) if summary and summary.get("pipeline_name") == "chip-gr" else None


def frame(query, run_id, **kwargs):
    """A query from db/queries as a DataFrame, or None when it returns no rows."""
    rows = query(path(), run_id, **kwargs)
    return pd.DataFrame(rows) if rows else None


def params(run_id):
    """The settings the run was loaded with (run_params)."""
    from db.queries.run_history import get_run_params
    return get_run_params(path(), run_id)


def consensus_peaks(run_id):
    """How many consensus peaks the run kept, or None."""
    from db.queries.chip_gr_results import get_chip_gr_peaks_summary
    n = get_chip_gr_peaks_summary(path(), run_id).get("consensus_peaks")
    return int(n) if n else None
