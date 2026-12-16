"""Run history (SCRUM3-35): runs in the project database (PROJECT_DB, item 5), runs started here,
and variant-call runs from VARIANT_DB (the Assignment 10 or project database)."""
import json

import dash
import pandas as pd
from dash import dash_table, html

from web import batch, db, project_db, variant_call as vc
from web.storage import get_storage
from web.theme import TABLE_STYLE

dash.register_page(__name__, path="/runs", name="Run history")


def _table(df):
    cols = [{"name": c, "id": c, "presentation": "markdown"} if c == "open" else {"name": c, "id": c}
            for c in df.columns]
    return dash_table.DataTable(df.to_dict("records"), cols, page_size=15, sort_action="native",
                                filter_action="native", filter_options={"case": "insensitive"},
                                markdown_options={"link_target": "_self"}, **TABLE_STYLE)


def layout(**_):
    con = db.connect()
    runs = db.list_runs(con)
    note = batch.refresh_statuses(con, runs) if batch.enabled(get_storage()) else ""
    web = html.P("No runs yet. Start one on the New run page.", className="empty")
    if runs:
        rows = []
        for r in runs:
            p = json.loads(r.get("params") or "{}")
            rows.append({"run": r["run_id"], "name": r["run_name"], "pipeline": r["pipeline"],
                         "version": r.get("version") or "", "status": r["status"],
                         "input": p.get("samplesheet", ""),
                         "min_ips": p.get("min_ips", ""),  # 1.1.0 runs only
                         "settings": ", ".join(f"{k}={v}" for k, v in p.items()
                                               if k not in {"batch_job", "run_name", "samplesheet", "min_ips"}
                                               and v not in (None, "")),
                         "batch job": r.get("job_id") or "",
                         "created": r["created_at"][:16].replace("T", " "),
                         "open": f"[Results](/results?run={r['run_id']})"})
        web = html.Div([html.P("Type in the row under a column name to filter, for example chip-gr or "
                               "SUCCEEDED.", className="question"), _table(pd.DataFrame(rows))])

    # Item 5: every run in the project database (db/queries/run_history.list_run_history).
    stored = project_db.history()
    if stored:
        started_here = {str(r["run_id"]) for r in runs}
        rows = []
        for r in stored:
            rid = str(r["run_id"])
            if r["pipeline_name"] == "chip-gr" and rid in started_here:
                link = f"[Results](/results?run={rid})"
            elif r["pipeline_name"] == "variant-call" and vc.db_path() == project_db.path():
                link = f"[Results](/results?vrun={rid})"
            else:
                link = ""
            rows.append({"run": rid, "pipeline": r["pipeline_name"], "version": r["pipeline_version"],
                         "implementation": r.get("implementation") or "", "exit status": r.get("exit_status") or "",
                         "min_ips": r.get("min_ips") or "", "samples": r.get("n_samples") or 0,
                         "platform": r.get("platform") or "", "started": (r.get("started_at") or "")[:16].replace("T", " "),
                         "minutes": r.get("minutes") if r.get("minutes") is not None else "",
                         "open": link})
        project = html.Div([html.P("Runs loaded into the project database (PROJECT_DB), with the version and "
                                   "settings each was made with.", className="question"),
                            _table(pd.DataFrame(rows))])
    else:
        project = None

    if vc.available():
        v = vc.runs()
        v["open"] = [f"[Results](/results?vrun={r})" for r in v["run_id"]]
        variant = _table(v)
    else:
        variant = html.P(["No variant-call database found at ", html.Code(vc.db_path()),
                          ". Set VARIANT_DB to the Assignment 10 runs.db, or run ",
                          html.Code("python -m web.make_demo_variant_db"), " for mock records."], className="empty")

    return html.Div([
        html.H1("Run history"),
        html.Section([html.H2("Project database"), project]) if project else None,
        html.Section([html.H2("Runs started here"),
                      html.P(note, className="error") if note else None, web]),
        html.Section([html.H2("Variant-call runs"), html.P("From the variant-call database (VARIANT_DB).", className="question"),
                      variant]),
    ])
