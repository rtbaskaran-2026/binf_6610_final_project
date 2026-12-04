"""Dynamic New run form (SCRUM3-37): pipeline, version, S3 input dataset and settings."""
import json

import dash
from dash import ALL, Input, Output, State, callback, dcc, html

from web import db
from web.pipelines import PIPELINES, build_run_config, check_samplesheet
from web.storage import get_storage

dash.register_page(__name__, path="/new-run", name="New run")

layout = html.Div([
    html.H1("New run"),
    html.Div(className="field", children=[
        html.Label("Version *", htmlFor="run-version"),
        dcc.Dropdown(id="run-version", clearable=False),
        html.Small(id="run-version-help", className="help"),
    ]),
    html.Div(id="run-form"),
    html.Button("Start run", id="run-submit", className="primary"),
    html.Div(id="run-message", role="status"),
])


def _datasets():
    """Samplesheets on S3 (or the local stand-in): every .csv the Files page holds."""
    try:
        return [f["key"] for f in get_storage().list() if f["key"].endswith(".csv")]
    except Exception:
        return []


def _field(f):
    label = html.Label(f["label"] + (" *" if f.get("required") else ""))
    fid = {"type": "run-field", "field": f["id"]}
    if f["type"] == "dataset":
        keys = _datasets()
        control = dcc.Dropdown(id=fid, options=[{"label": k, "value": k} for k in keys],
                               placeholder="Choose a samplesheet" if keys else "No samplesheets yet")
    elif f["type"] == "dropdown":
        control = dcc.Dropdown(id=fid, options=f["options"], value=f.get("default"), clearable=False)
    else:
        control = dcc.Input(id=fid, type="number" if f["type"] == "number" else "text",
                            value=f.get("default"), debounce=True)
    help_text = html.Small(f["help"], className="help") if f.get("help") else None
    return html.Div([label, control, help_text], className="field")


@callback(Output("run-version", "options"), Output("run-version", "value"), Output("run-version-help", "children"),
          Input("pipeline-select", "value"))
def version_options(key):
    con = db.connect()
    released = db.list_versions(con, key)
    pending = [v for v in db.list_versions(con, key, released_only=False) if v not in released]
    note = f"Not released yet: {', '.join(pending)}." if pending else ""
    return released, (released[-1] if released else None), note


@callback(Output("run-form", "children"), Output("run-message", "children", allow_duplicate=True),
          Input("pipeline-select", "value"), Input("run-version", "value"), prevent_initial_call="initial_duplicate")
def build_form(key, version):
    return [_field(f) for f in PIPELINES[key]["fields"]], ""


@callback(Output("run-message", "children"),
          Input("run-submit", "n_clicks"),
          State("pipeline-select", "value"), State("run-version", "value"),
          State({"type": "run-field", "field": ALL}, "value"),
          State({"type": "run-field", "field": ALL}, "id"),
          prevent_initial_call=True)
def submit(_, key, version, values, ids):
    params = {i["field"]: v for i, v in zip(ids, values)}
    fields = PIPELINES[key]["fields"]
    problems = [] if version else ["Choose a version."]
    problems += [f"{f['label']} is required." for f in fields
                 if f.get("required") and params.get(f["id"]) in (None, "")]

    store = get_storage()
    if params.get("samplesheet"):
        try:
            problems += check_samplesheet(key, store.download(params["samplesheet"]))
        except Exception as exc:
            problems.append(f"Could not read {params['samplesheet']}: {exc}")

    if problems:
        return html.Div([html.P("The run was not started. Fix these and try again:"),
                         html.Ul([html.Li(p) for p in problems])], className="error")

    con = db.connect()
    run_id = db.create_run(con, key, params.get("run_name", ""), params, version=version)
    config = build_run_config(key, version, params, run_id, store.uri)
    store.upload(f"runs/{run_id}/run_config.json", json.dumps(config, indent=2).encode())
    db.update_params(con, run_id, {**params, "batch_job": config})
    # Submitting the job to AWS Batch belongs to SCRUM3-27/31; the config is ready for it.
    return html.Div(className="ok", children=[
        html.P(f"Run {run_id} saved: {params.get('run_name')} ({key} {version})."),
        html.P(["Batch job request, also saved as ", html.Code(f"runs/{run_id}/run_config.json"), ":"]),
        html.Pre(json.dumps(config, indent=2), className="config"),
        dcc.Link("Open its results page", href=f"/results?run={run_id}"),
    ])
