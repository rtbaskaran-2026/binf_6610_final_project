"""Web platform for the group's pipelines (SCRUM3-35).

Run from the repository root:
    pip install -r web/requirements.txt
    python -m web.app
then open http://127.0.0.1:8050
"""
import dash
from dash import Dash, dcc, html

from web.pipelines import pipeline_options

FONTS = "https://fonts.googleapis.com/css2?family=DM+Serif+Display&family=Inter:wght@400;600&display=swap"
app = Dash(__name__, use_pages=True, suppress_callback_exceptions=True,
           title="GR lab pipelines", external_stylesheets=[FONTS])

app.layout = html.Div(className="shell", children=[
    html.Header(className="topbar", children=[
        html.Div("GR lab", className="brand"),
        html.Nav(className="nav", children=[
            dcc.Link("Overview", href="/"),
            dcc.Link("New run", href="/new-run"),
            dcc.Link("Run history", href="/runs"),
            dcc.Link("Results", href="/results"),
            dcc.Link("S3 files", href="/files"),
        ]),
        html.Div(className="picker", children=[
            html.Label("Pipeline", htmlFor="pipeline-select"),
            dcc.Dropdown(id="pipeline-select", options=pipeline_options(), value="chip-gr",
                         clearable=False, persistence=True, persistence_type="session"),
        ]),
    ]),
    html.Main(dash.page_container, className="content"),
])

server = app.server  # for gunicorn / containers


@server.route("/download")
def download_result():
    """Serve a result file, only from a folder registered to a run.

    On AWS (S3_BUCKET set) only files copied from the bucket are served (SCRUM3-61).
    """
    from pathlib import Path
    from flask import abort, request, send_file
    from web import db
    from web.storage import results_cache, s3_only
    path = Path(request.args.get("path", "")).resolve()
    if s3_only():
        allowed = [results_cache()]
    else:
        allowed = [Path(r["outdir"]).resolve() for r in db.list_runs(db.connect()) if r.get("outdir")]
    if not path.is_file() or not any(a == path.parent or a in path.parents for a in allowed):
        abort(404)
    return send_file(path, as_attachment=True)

if __name__ == "__main__":
    app.run(debug=True)
