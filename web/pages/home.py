import dash
from dash import Input, Output, callback, html

from web.pipelines import PIPELINES

dash.register_page(__name__, path="/", name="Overview")

layout = html.Div([html.Div(id="home-body")])


@callback(Output("home-body", "children"), Input("pipeline-select", "value"))
def show_pipeline(key):
    p = PIPELINES[key]
    return [
        html.Div(className="hero", children=[
            html.Div([html.H1(p["label"]),
                      html.P(f"Version {p['version']}. Start a run on New run; its tables and plots appear on "
                             "Results, and its files on S3 files.")]),
            html.Img(src=dash.get_asset_url("gr.svg"), alt="Dexamethasone docks into GR, which then binds DNA"),
        ]),
        html.H3("What the results page answers"),
        html.Ul(className="ql", children=[html.Li(s["question"]) for s in p["results"]]),
    ]
