"""Dynamic New run form (SCRUM3-37): pipeline, version, S3 input dataset and settings.

Start run records the run and, when the files are on S3, sends it to AWS Batch (SCRUM3-31).
"""
import json

import dash
from dash import ALL, Input, Output, State, callback, dcc, html

from web import batch, db, releases
from web.pipelines import build_run_config, check_samplesheet, form_fields
from web.storage import get_storage

dash.register_page(__name__, path="/new-run", name="New run")

layout = html.Div([
    html.H1("New run"),
    html.Div(className="field", children=[
        html.Label("Version *", htmlFor="run-version"),
        dcc.Dropdown(id="run-version", clearable=False),
        html.Small(id="run-version-help", className="help"),
        html.Div(id="run-version-release", className="help"),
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


@callback(Output("run-version-release", "children"),
          Input("pipeline-select", "value"), Input("run-version", "value"))
def show_release(key, version):
    """The chosen version's release record (SCRUM3-51), so the user sees what will run."""
    if not version:
        return ""
    rows = releases.summary(releases.get_record(key, version))
    if not rows:
        return html.Small(f"No release record found for {key} {version}.")
    return html.Small(" · ".join(f"{k}: {v}" for k, v in rows))


@callback(Output("run-form", "children"), Output("run-message", "children", allow_duplicate=True),
          Input("pipeline-select", "value"), Input("run-version", "value"), prevent_initial_call="initial_duplicate")
def build_form(key, version):
    return [_field(f) for f in form_fields(key, version)], ""


@callback(Output("run-message", "children"),
          Input("run-submit", "n_clicks"),
          State("pipeline-select", "value"), State("run-version", "value"),
          State({"type": "run-field", "field": ALL}, "value"),
          State({"type": "run-field", "field": ALL}, "id"),
          running=[(Output("run-submit", "disabled"), True, False)],  # no second click while it runs
          prevent_initial_call=True)
def submit(_, key, version, values, ids):
    params = {i["field"]: v for i, v in zip(ids, values)}
    fields = form_fields(key, version)
    problems = [] if version else ["Choose a version."]
    problems += [f"{f['label']} is required." for f in fields
                 if f.get("required") and params.get(f["id"]) in (None, "")]

    store = get_storage()
    if params.get("samplesheet"):
        try:
            problems += check_samplesheet(key, store.download(params["samplesheet"]))
        except Exception as exc:
            problems.append(f"Could not read {params['samplesheet']}: {exc}")
    if not problems:
        try:  # check the settings before recording a run
            build_run_config(key, version, params, 0, store.uri)
        except ValueError as exc:
            problems.append(str(exc))

    if problems:
        return html.Div([html.P("The run was not started. Fix these and try again:"),
                         html.Ul([html.Li(p) for p in problems])], className="error")

    con = db.connect()
    earlier = db.recent_duplicate(con, key, version, params)
    if earlier:  # a double click, or the same run sent twice within a minute (SCRUM3-47)
        return html.Div(className="error", children=[
            html.P(f"Run {earlier} with exactly these settings was started less than a minute ago, "
                   "so it was not started again."),
            dcc.Link("Open its results page", href=f"/results?run={earlier}"),
        ])
    run_id = db.create_run(con, key, params.get("run_name", ""), params, version=version)
    config = build_run_config(key, version, params, run_id, store.uri)
    store.upload(f"runs/{run_id}/run_config.json", json.dumps(config, indent=2).encode())
    db.update_params(con, run_id, {**params, "batch_job": config})

    if not batch.enabled(store):
        db.set_status(con, run_id, "not sent to Batch")  # not "submitted": no job exists
        started = html.P("Not sent to AWS Batch: the files are in local storage, which a Batch job "
                         "cannot read. Set S3_BUCKET to start runs on AWS.")
    else:
        try:
            job_id = batch.submit(config)
        except Exception as exc:  # no credentials, no permission, unknown queue, ...
            db.set_status(con, run_id, "not submitted")
            return html.Div(className="error", children=[
                html.P(f"Run {run_id} was recorded, but AWS Batch refused the job: {exc}"),
                html.P("Check the AWS credentials and the queue name (BATCH_QUEUE), then start it again."),
            ])
        db.set_job(con, run_id, job_id, "SUBMITTED")
        started = html.P(["Sent to AWS Batch: job ", html.Code(job_id), " on queue ",
                          html.Code(config["jobQueue"]), ". Run history shows its status."])

    return html.Div(className="ok", children=[
        html.P(f"Run {run_id} saved: {params.get('run_name')} ({key} {version})."),
        started,
        html.P(["Batch job request, also saved as ", html.Code(f"runs/{run_id}/run_config.json"), ":"]),
        html.Pre(json.dumps(config, indent=2), className="config"),
        dcc.Link("Open its results page", href=f"/results?run={run_id}"),
    ])
