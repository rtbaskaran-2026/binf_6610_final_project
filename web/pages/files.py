"""S3 file management page (SCRUM3-36). Falls back to a local folder without AWS."""
import base64

import dash
from dash import Input, Output, State, callback, dash_table, dcc, html

from web.storage import get_storage
from web.theme import TABLE_STYLE

dash.register_page(__name__, path="/files", name="Files")

layout = html.Div([
    html.H1("Files"),
    html.P(id="files-backend", className="help"),
    html.Div(className="row", children=[
        html.Div([html.Label("Folder"), dcc.Input(id="files-prefix", type="text", value="", debounce=True,
                                                   placeholder="e.g. runs/1/")], className="grow"),
        dcc.Upload(id="files-upload", children=html.Div("Upload files"), multiple=True, className="upload small"),
    ]),
    dash_table.DataTable(id="files-table", columns=[{"name": "File", "id": "key"}, {"name": "Location", "id": "uri"},
                                                    {"name": "Size", "id": "size"}],
                         row_selectable="single", page_size=15, sort_action="native", **TABLE_STYLE),
    html.Div(className="row", children=[
        html.Button("Download", id="files-download-btn"),
        html.Button("Delete", id="files-delete-btn", className="danger"),
    ]),
    dcc.ConfirmDialog(id="files-confirm", message="Delete this file? This cannot be undone."),
    html.Div(id="files-message", role="status"),
    dcc.Download(id="files-download"),
])


def _human(n):
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


@callback(Output("files-table", "data"), Output("files-backend", "children"),
          Output("files-message", "children"), Output("files-table", "selected_rows"),
          Input("files-prefix", "value"), Input("files-upload", "contents"),
          Input("files-confirm", "submit_n_clicks"),
          State("files-upload", "filename"), State("files-table", "data"), State("files-table", "selected_rows"))
def refresh(prefix, contents, confirmed, names, rows, selected):
    store = get_storage()
    msg, trigger = "", dash.ctx.triggered_id
    try:
        if trigger == "files-upload" and contents:
            for c, n in zip(contents, names):
                store.upload((prefix or "") + n, base64.b64decode(c.split(",", 1)[1]))
            msg = html.P(f"Uploaded {len(contents)} file(s) to {store.uri(prefix or '')}.", className="ok")
        elif trigger == "files-confirm" and selected:
            key = rows[selected[0]]["key"]
            store.delete(key)
            msg = html.P(f"Deleted {store.uri(key)}.", className="ok")
        data = [{"key": f["key"], "uri": store.uri(f["key"]), "size": _human(f["size"])}
                for f in store.list(prefix or "")]
    except Exception as exc:
        return dash.no_update, dash.no_update, html.P(f"Storage error: {exc}", className="error"), []
    where = f"S3 bucket {store.bucket}" if store.backend == "s3" else f"local folder {store.root} (set S3_BUCKET to use S3)"
    return data, f"Storage: {where}", msg, []


@callback(Output("files-confirm", "displayed"), Input("files-delete-btn", "n_clicks"),
          State("files-table", "selected_rows"), prevent_initial_call=True)
def ask_delete(_, selected):
    return bool(selected)


@callback(Output("files-download", "data"), Input("files-download-btn", "n_clicks"),
          State("files-table", "data"), State("files-table", "selected_rows"), prevent_initial_call=True)
def download(_, rows, selected):
    if not selected:
        return dash.no_update
    key = rows[selected[0]]["key"]
    return dcc.send_bytes(get_storage().download(key), key.rsplit("/", 1)[-1])
