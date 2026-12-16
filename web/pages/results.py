"""Reusable results page (SCRUM3-38). Sections come from the pipeline registry."""
import base64
import json
import os
import re
from pathlib import Path

import dash
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, State, callback, dash_table, dcc, html

import pandas as pd

from web import db
from web import project_db
from web import releases
from web import results_data as rd
from web import variant_call as vc
from web.pipelines import GR_INDUCED_GENES, NEGATIVE_CONTROL_GENES, PIPELINES
from web.storage import get_storage, results_cache, s3_only
from web.theme import CONDITION_COLORS as COLORS, INK, STATUS_COLORS, TABLE_STYLE, style_figure

dash.register_page(__name__, path="/results", name="Results")

NAMED = GR_INDUCED_GENES + NEGATIVE_CONTROL_GENES


def layout(run=None, vrun=None, **_):
    if vrun:
        return _variant_page(vrun)
    return html.Div([
        html.H1("Results"),
        html.Div(className="row", children=[
            html.Div([html.Label("Run"), dcc.Dropdown(id="results-run", value=int(run) if run else None,
                                                      placeholder="Choose a run")], className="grow"),
            # On AWS the folder box is hidden: results come only from the S3 bucket (SCRUM3-61).
            html.Div([html.Label("Results folder"),
                      dcc.Input(id="results-dir", type="text", debounce=True,
                                placeholder="e.g. /scratch/kaul.mo/shared_smoke")], className="grow",
                     style={"display": "none"} if s3_only() else None),
            html.Button("Show results", id="results-show", className="primary"),
        ]),
        html.Div(id="results-body"),
    ])


@callback(Output("results-run", "options"), Output("results-run", "value"),
          Input("pipeline-select", "value"), State("results-run", "value"))
def run_options(key, current):
    runs = db.list_runs(db.connect(), key)
    options = [{"label": f"{r['run_id']}: {r['run_name']} ({r['created_at'][:10]})", "value": r["run_id"]}
               for r in runs]
    # Re-send the value once the options exist, so a run picked from a link shows up.
    return options, current if current in {r["run_id"] for r in runs} else None


# The result files the page reads; BAMs, bigWigs and FASTQs are left in S3.
RESULT_SUFFIXES = (".tsv", ".bed", ".png", ".html", ".md", ".json", ".txt", ".csv", ".vcf.gz")


def run_outputs(run_id, store=None, cache=None):
    """The local folder with a run's outputs, or None (SCRUM3-46/47).

    A run started from the New run form writes to runs/<id>/outputs/ in the storage. With local
    storage that is a folder on this machine; on S3 the result tables are copied into a cache
    folder, so a run goes from the form to its results page without typing a folder.
    """
    store = store or get_storage()
    prefix = f"runs/{run_id}/outputs/"
    if getattr(store, "backend", "") == "local":
        folder = store.root / prefix
        return str(folder) if folder.is_dir() else None
    files = [o for o in store.list(prefix) if o["key"].lower().endswith(RESULT_SUFFIXES)]
    if not files:
        return None
    target = (Path(cache).resolve() if cache else results_cache()) / f"run_{run_id}"
    for o in files:
        path = target / o["key"][len(prefix):]
        if not path.exists() or path.stat().st_size != o["size"]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(store.download(o["key"]))
    return str(target)


@callback(Output("results-dir", "value"), Input("results-run", "value"), prevent_initial_call=False)
def fill_dir(run_id):
    run = db.get_run(db.connect(), run_id) if run_id else None
    if run and (s3_only() or not run.get("outdir")):
        try:
            return run_outputs(run_id) or dash.no_update
        except Exception:  # no AWS access: the folder can still be typed in
            return dash.no_update
    return (run or {}).get("outdir") or dash.no_update


@callback(Output("results-body", "children"), Input("results-show", "n_clicks"),
          State("results-run", "value"), State("results-dir", "value"), State("pipeline-select", "value"))
def render(_, run_id, folder, key):
    con = db.connect()
    run = db.get_run(con, run_id) if run_id else None
    if s3_only():  # on AWS: only a run's own outputs from the bucket, never a typed folder
        if not run:
            return html.P("Choose a run.", className="empty")
        folder = None
    if run:
        key = run["pipeline"]
        if not folder:  # a run started from the form: its own outputs, from S3 if needed
            try:
                folder = run_outputs(run_id)
            except Exception as exc:
                return html.P(f"Could not read run {run_id}'s outputs from storage: {exc}", className="error")
        if folder and folder != run.get("outdir"):
            db.set_outdir(con, run_id, folder)
    # Item 5: a chip-gr run loaded into the project database is read from there (web/project_db.py).
    dbrun = project_db.chip_run(run_id) if run and key == "chip-gr" else None
    if not folder and not dbrun:
        if s3_only():
            return html.P(f"No outputs for run {run_id} in the S3 bucket yet.", className="empty")
        return html.P("Choose a run and enter the folder its outputs were written to.", className="empty")
    if folder and not Path(folder).is_dir():
        if not dbrun:
            return html.P(f"Folder not found on this machine: {folder}", className="error")
        folder = None

    header = _run_header(run, folder, dbrun) if run else []
    specs = PIPELINES[key]["results"]
    status = {s["title"]: _available(s, folder, dbrun) for s in specs}
    nav = html.Nav(className="toc", children=[html.H3("On this page")] + [
        html.A([html.Span(className="dot " + ("done" if status[s["title"]] else "waiting")), s["title"]],
               href=f"#{_anchor(s['title'])}") for s in specs])
    body = [_section(s, folder, dbrun) for s in specs]
    top = _findings(folder) if key == "chip-gr" and folder else []
    return html.Div(className="results-grid", children=[nav, html.Div(header + top + body)])


SKIP_SETTINGS = {"batch_job", "run_name"}


def _run_header(run, folder=None, dbrun=None):
    """Run ID, pipeline version and the settings it was started with (SCRUM3-38, 69).
    For a run in the project database, the settings and peak count come from there (item 5)."""
    params = json.loads(run.get("params") or "{}")
    settings = [(k, v) for k, v in params.items() if k not in SKIP_SETTINGS and v not in (None, "")]
    stored = project_db.params(dbrun) if dbrun else {}
    if stored:
        settings = [(k, v) for k, v in stored.items() if k not in SKIP_SETTINGS and v not in (None, "")]
    job = params.get("batch_job", {})
    facts = [("Run", f"{run['run_id']}: {run['run_name']}"),
             ("Pipeline", f"{run['pipeline']} {run.get('version') or ''}".strip()),
             ("Status", run["status"]), ("Started", run["created_at"][:16].replace("T", " "))]
    if job:
        facts.append(("Batch job", f"{job.get('jobName')} on {job.get('jobDefinition')}"))
    # The release record of this run's version (SCRUM3-51): exactly which code and image ran.
    record = releases.get_record(run["pipeline"], run.get("version"))
    facts += releases.summary(record) if record else (
        [("Release record", "none found for this version")] if run.get("version") else [])
    if run["pipeline"] == "chip-gr":
        # The 4 December change: the number used, and how many consensus peaks stayed.
        min_ips = stored.get("min_ips") or params.get("min_ips")
        facts.append(("Minimum IPs per peak", str(min_ips or 2) + ("" if min_ips else " (1.0.0 default)")))
        bed = rd.find_file(folder, "consensus_peaks.bed") if folder else None
        kept = project_db.consensus_peaks(dbrun) if dbrun else None
        if kept:
            facts.append(("Peaks that stayed", f"{kept:,} consensus peaks"))
        elif bed:
            with open(bed) as fh:
                n = sum(1 for line in fh if line.strip() and not line.startswith(("#", "track")))
            facts.append(("Peaks that stayed", f"{n:,} consensus peaks"))
    if dbrun:
        facts.append(("Read from", f"the project database (run {dbrun})"))
    return [html.Section(className="run-header", children=[
        html.Dl([x for k, v in facts for x in (html.Dt(k), html.Dd(v))]),
        html.H3("Settings"),
        html.Dl([x for k, v in settings for x in (html.Dt(k), html.Dd(str(v)))]),
    ])]


# --------------------------------------------------------------------------- variant-call (Assignment 10)
def _variant_page(run_id):
    # Hidden stand-ins so the folder-based callbacks on this page still find their components.
    back = html.Div([dcc.Link("← Run history", href="/runs"), html.Div(style={"display": "none"}, children=[
        dcc.Dropdown(id="results-run"), dcc.Input(id="results-dir"), html.Button(id="results-show"),
        html.Div(id="results-body")])])
    if not vc.available():
        return html.Div([back, html.H1("Variant-call results"),
                         html.P(["No variant-call database found. Set VARIANT_DB, or run ",
                                 html.Code("python -m web.make_demo_variant_db"), "."], className="empty")])
    if not vc.run_exists(run_id):
        return html.Div([back, html.H1("No such run"), html.P(f"There is no variant-call run {run_id!r}.")])

    run = vc.runs().set_index("run_id").loc[run_id]
    samples = vc.run_samples(run_id)
    sites = vc.run_sites(run_id)
    snps = sites[sites["type"] == "SNP"]
    facts = [("Run", run_id)] + [(c, str(run[c])) for c in ["pipeline", "version", "implementation", "created_at"]
                                 if c in run.index]
    if "version" in run.index:  # the release record of this version (SCRUM3-51)
        facts += releases.summary(releases.get_record("variant-call", str(run["version"])))
    return html.Div([
        back,
        html.H1(f"Run {run_id}"),
        html.Section(className="run-header", children=[html.Dl([x for k, v in facts for x in (html.Dt(k), html.Dd(v))])]),
        dcc.Store(id="vc-run", data=run_id),
        _variant_settings_and_qc(run_id),
        html.Section([html.H2("Samples"),
                      html.P("The phenotypes in this course are synthetic (made up); is_synthetic_phenotype says so.",
                             className="question"),
                      _table(samples)]),
        html.Section([
            html.H2("Sites"),
            html.P("Click a bar in the filter, type or Ts/Tv plot to show only the sites of that bar.",
                   className="question"),
            html.Div(className="plot-grid", children=[
                _graph("vc-plot-filter", _count_bar(sites["filter"].value_counts(), "filter",
                                                    "How many sites passed, and why did the others fail?")),
                _graph("vc-plot-type", _count_bar(sites["type"].value_counts(), "type",
                                                  "How many SNPs, indels and multiallelic sites?")),
                _graph("vc-plot-titv", _count_bar(snps["titv"].value_counts(), "class",
                                                  "Among SNPs, how many transitions and transversions?")),
                _graph("vc-plot-qual", style_figure(px.histogram(sites, x="qual", nbins=50,
                                                                 title="How confident are the calls?",
                                                                 color_discrete_sequence=[COLORS["dex_15min"]]))),
            ]),
            html.P(id="vc-sites-note", children=f"All {len(sites)} sites."),
            dash_table.DataTable(id="vc-sites", data=sites[vc.SITE_COLUMNS].to_dict("records"),
                                 columns=[{"name": c, "id": c} for c in vc.SITE_COLUMNS],
                                 page_size=20, sort_action="native", **TABLE_STYLE),
        ]),
    ])


def _variant_settings_and_qc(run_id):
    """Settings, QC metrics and QC report of one variant-call run (SCRUM3-51), when recorded."""
    settings, qc, outputs = vc.run_settings(run_id), vc.run_qc(run_id), vc.run_outputs(run_id)
    reports = outputs[outputs["path"].str.endswith(("multiqc_report.html", "qc_metrics.tsv"))]
    parts = [html.H2("Settings and QC")]
    if len(settings):
        parts += [html.H3("Settings"), _table(settings)]
    parts += [html.H3("QC metrics"),
              _table(qc) if len(qc) else html.P("No QC metrics were recorded for this run.", className="empty")]
    if len(reports):
        parts += [html.H3("QC report"), _table(reports)]
    if len(outputs):
        parts += [html.P(f"{len(outputs)} output files recorded with their SHA-256.", className="question")]
    return html.Section(parts) if len(settings) or len(qc) or len(outputs) else html.Div()


def _graph(id_, fig):
    return dcc.Graph(id=id_, figure=fig, config={"displaylogo": False})


def _count_bar(counts, name, title):
    """A bar for each category, with its number of sites (Assignment 10's count_bar)."""
    df = counts.rename_axis(name).reset_index(name="sites")
    fig = px.bar(df, x=name, y="sites", title=title, text="sites",
                 color_discrete_sequence=[COLORS["dex_15min"]])
    fig.update_xaxes(type="category")
    fig.update_traces(textposition="outside", cliponaxis=False)
    return style_figure(fig, 320)


@callback(Output("vc-sites", "data"), Output("vc-sites-note", "children"),
          Input("vc-plot-filter", "clickData"), Input("vc-plot-type", "clickData"),
          Input("vc-plot-titv", "clickData"), State("vc-run", "data"), prevent_initial_call=True)
def narrow_sites(click_filter, click_type, click_titv, run_id):
    """A click on a bar leaves only that bar's sites (Assignment 10's narrow_sites)."""
    sites = vc.run_sites(run_id)
    plot = dash.ctx.triggered_id
    click = {"vc-plot-filter": click_filter, "vc-plot-type": click_type, "vc-plot-titv": click_titv}.get(plot)
    point = (click or {}).get("points", [{}])[0]
    name = point.get("label", point.get("x"))
    kind = {"vc-plot-filter": "filter", "vc-plot-type": "type", "vc-plot-titv": "titv"}.get(plot)
    shown = vc.narrow(sites, kind, name)
    if name is None:
        return shown[vc.SITE_COLUMNS].to_dict("records"), f"All {len(sites)} sites."
    return (shown[vc.SITE_COLUMNS].to_dict("records"),
            f"{len(shown)} of {len(sites)} sites: {name}. Reload the page to show all sites.")


def _anchor(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def _available(spec, root, dbrun=None):
    if dbrun and spec["kind"] in DB_BUILDERS:
        return True
    return spec["kind"] == "files" or bool(root) and all(rd.find_file(root, p) for p in spec["files"])


def _findings(root):
    """The answers in plain sentences, from whichever tables exist."""
    s = rd.summarize(root, NAMED)
    lines = []
    if "peaks" in s:
        p = s["peaks"]
        zero, fifteen = p.get("dex_0min", []), p.get("dex_15min", [])
        lines.append(("Binding", f"{_span(zero)} peaks per IP at 0 min, {_span(fifteen)} at 15 min."))
    if "gained" in s:
        lines.append(("Change", f"{s['gained']} of {s['tested']} tested sites gain GR at 15 min; {s['lost']} lose it."))
    if "pc1_separates" in s:
        verdict = "separates 0 min from 15 min" if s["pc1_separates"] else "does not cleanly separate the conditions"
        lines.append(("Replicates", f"PC1 ({s['pc1_var']:.0f}% of variation) {verdict}."))
    if "genes_hit" in s:
        hit = [g for g in s["genes_hit"] if g not in NEGATIVE_CONTROL_GENES]
        ctrl = [g for g in s["genes_hit"] if g in NEGATIVE_CONTROL_GENES]
        text = f"Gained sites within 50 kb of {', '.join(hit)}." if hit else "No gained site near the named genes."
        text += " GAPDH has one too, which it should not." if ctrl else " None near GAPDH, the control."
        lines.append(("Genes", text))
    if "top_motif" in s:
        lines.append(("Motif", f"{s['top_motif']} ranks first at the strongest sites."))
    if not lines:
        return []
    headline = "GR switched on." if s.get("gained") else "What this run shows"
    return [html.Section(className="findings", children=[
        html.Div([html.H2(headline), html.Dl([item for k, v in lines for item in (html.Dt(k), html.Dd(v))])]),
        html.Img(src=dash.get_asset_url("gr.svg"), alt="Dexamethasone docks into GR, which then binds DNA"),
    ])]


def _span(values):
    if not values:
        return "no"
    return str(values[0]) if values[0] == values[-1] else f"{values[0]}–{values[-1]}"


def _section(spec, root, dbrun=None):
    head = [html.H2(spec["title"]), html.P(spec["question"], className="question")]
    if dbrun and spec["kind"] in DB_BUILDERS:  # item 5: read from the project database
        try:
            body = DB_BUILDERS[spec["kind"]](dbrun)
        except Exception as exc:
            body = [html.P(f"Could not read this section from the project database: {exc}", className="error")]
        if body is not None:  # None: the database has no rows for it, so fall back to the files
            return html.Section(id=_anchor(spec["title"]), children=head + body + [
                html.P(f"From the project database (run {dbrun}).", className="help")])
    files = {pat: rd.find_file(root, pat) if root else None for pat in spec["files"]}
    if spec["kind"] == "files" and not root:
        return html.Section(id=_anchor(spec["title"]), children=head + [
            html.P("The run's files are not on this machine.", className="empty")])
    if spec["kind"] != "files" and not all(files.values()):
        missing = ", ".join(p.split("|")[0] for p, f in files.items() if f is None)
        who = f" (from {spec['source']})" if spec.get("source") else ""
        return html.Section(id=_anchor(spec["title"]), className="waiting",
                            children=head + [html.P(f"Waiting for {missing}{who}.", className="empty")])
    try:
        body = BUILDERS[spec["kind"]](files, root)
    except Exception as exc:  # show a readable error instead of a blank page
        body = [html.P(f"Could not read this section: {exc}", className="error")]
    return html.Section(id=_anchor(spec["title"]), children=head + body)


def _tidy(df):
    """Round long decimals so tables are readable; p-values in scientific notation."""
    df = df.copy()
    for c in df.columns:
        if df[c].dtype.kind == "f":
            if c.lower() in {"pvalue", "padj", "evalue"}:
                df[c] = df[c].map(lambda x: "" if np.isnan(x) else f"{x:.2e}")
            else:
                df[c] = df[c].round(3)
    return df


def _table(df, page_size=12):
    df = _tidy(df)
    return dash_table.DataTable(df.to_dict("records"), [{"name": c, "id": c} for c in df.columns],
                                page_size=page_size, sort_action="native", **TABLE_STYLE)


def _fig(fig, height=360):
    return dcc.Graph(figure=style_figure(fig, height), config={"displaylogo": False})


def qc(files, _):
    return _qc_view(rd.read_table(files["alignment_stats.tsv"]))


def _qc_view(df):
    long = df.melt(id_vars=["sample_id"], value_vars=[c for c in
                   ["input_reads", "aligned_reads", "duplicate_reads", "kept_reads"] if c in df.columns],
                   var_name="stage", value_name="reads")
    return [_fig(px.bar(long, x="sample_id", y="reads", color="stage", barmode="group")), _table(df)]


def peaks(files, _):
    return _peaks_view(rd.read_table(files["peak_counts.tsv"]))


def _peaks_view(df):
    fig = px.bar(df, x="sample_id", y="peak_count", color="condition", color_discrete_map=COLORS,
                 text="peak_count")
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_layout(xaxis_title="", yaxis_title="peaks called (q < 0.01)")
    return [_fig(fig), _table(df)]


def volcano(files, _):
    df = rd.read_table(next(iter(files.values())))
    df["-log10 padj"] = -np.log10(df["padj"].clip(lower=1e-300))
    gene_col, dist_col = rd.gene_columns(df)
    hover = ["peak_id", "chrom", "start", "end"] + ([gene_col] if gene_col else [])
    fig = px.scatter(df.dropna(subset=["padj"]), x="log2FoldChange", y="-log10 padj", color="status",
                     color_discrete_map=STATUS_COLORS, hover_data=hover)
    for x in (np.log2(1.5), -np.log2(1.5)):
        fig.add_vline(x=x, line_dash="dot", line_color="#8FA9B6")
    fig.add_hline(y=-np.log10(0.05), line_dash="dot", line_color="#8FA9B6")
    if gene_col:  # label the named genes on the plot
        named = df[df[gene_col].isin(NAMED) & (df["status"] == "gained")].dropna(subset=["padj"])
        fig.add_trace(go.Scatter(x=named["log2FoldChange"], y=named["-log10 padj"], mode="markers+text",
                                 text=named[gene_col], textposition="top center", showlegend=False,
                                 marker=dict(size=12, color="rgba(0,0,0,0)", line=dict(width=1.5, color=INK)),
                                 hoverinfo="skip"))
    top = df[df["status"] == "gained"].sort_values("log2FoldChange", ascending=False).head(20)
    cols = [c for c in ["peak_id", gene_col, dist_col, "chrom", "start", "end", "log2FoldChange", "padj"] if c]
    return [_table(rd.status_counts(df)), _fig(fig, 420), html.H3("Strongest gains"), _table(top[cols], 10)]


def pca(files, _):
    df = rd.read_table(files["ip_scaling_pca.tsv"])
    var = rd.read_table(files["pca_variance.tsv"]).set_index("component")["percent_variance"]
    return _pca_view(df, var)


def _pca_view(df, var):
    hover = [c for c in ["sample_id", "library_size", "size_factor"] if c in df.columns]
    fig = px.scatter(df, x="PC1", y="PC2", color="condition", color_discrete_map=COLORS,
                     hover_data=hover)
    fig.update_traces(marker=dict(size=15, line=dict(width=1.5, color=INK)))
    fig.update_layout(xaxis_title=f"PC1 ({var.get('PC1', 0):.0f}%)", yaxis_title=f"PC2 ({var.get('PC2', 0):.0f}%)")
    return [_fig(fig), html.P("Hover a point to see which IP it is.", className="help"), _table(df)]


def image(files, _):
    path = next(iter(files.values()))
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return [html.Img(src=f"data:image/png;base64,{data}", className="plot-img", alt="Average signal")]


def genes(files, _):
    path = next(iter(files.values()))
    df = rd.read_table(path)
    if path.name == "named_genes.tsv":  # SCRUM3-49: every gained site near each named gene
        table = rd.named_genes_table(df)
        note = ("Filled: a gained site within 50 kb of the gene. GAPDH is the negative control. "
                "From annotation/named_genes.tsv (SCRUM3-49).")
    else:  # older runs: only sites whose nearest gene is the named gene
        table = rd.genes_near_gained(df, NAMED)
        if table is None:
            return [html.P("de_results_annotated.tsv has no nearest-gene and distance columns the page recognises.",
                           className="empty")]
        note = ("Filled: a gained site within 50 kb whose nearest gene is the named gene. "
                "GAPDH is the negative control.")
    missing = set(table.loc[~table["in_annotation"], "gene"]) if "in_annotation" in table else set()

    def tip(r):
        if r.gene in missing:
            return "not in this run's annotation"
        return f"{r.gained_sites_within_50kb} gained site(s) within 50 kb"

    chips = html.Div(className="chips", children=[
        html.Span(r.gene, className="chip " + ("hit" if r.gained_sites_within_50kb else "miss")
                  + (" control" if r.gene in NEGATIVE_CONTROL_GENES else ""), title=tip(r))
        for r in table.itertuples()])
    if missing:
        note += f" Not in this run's annotation: {', '.join(sorted(missing))}."
    return [chips, html.P(note, className="help"), _table(table.drop(columns=["in_annotation"], errors="ignore"))]


def motifs(files, _):
    return _motifs_view(rd.read_table(next(iter(files.values()))))


def _motifs_view(df):
    return [_table(rd.top_motifs(df), 10),
            html.P("Ranked by SEA's log E-value; close ranks can swap between runs.", className="help")]


def file_list(files, root):
    found = rd.find_files(root, list(files))
    if not found:
        return [html.P("No output files found in this folder.", className="empty")]
    note = ("Files come from this run's outputs in the S3 bucket." if s3_only()
            else "Downloads work once the folder is attached to a run.")
    return [html.P(note, className="help"),
            html.Ul([html.Li(html.A(p.name, href=f"/download?path={p}", target="_blank")) for p in found])]


BUILDERS = {"qc": qc, "peaks": peaks, "volcano": volcano, "pca": pca, "image": image,
            "genes": genes, "motifs": motifs, "files": file_list}


# ------------------------------------------------------------------ from the project database (item 5)
# Each returns the section's contents, or None when the database has no rows for it (the page then
# reads the run's files). The volcano plot, named genes, signal image and downloads stay on files:
# the database does not keep the gained/lost status, the named-gene table or the images.
def qc_db(run_id):
    from db.queries.chip_gr_results import get_chip_gr_qc
    df = project_db.frame(get_chip_gr_qc, run_id)
    if df is None:
        return None
    return _qc_view(df.drop(columns=["peak_count", "library_size", "size_factor"], errors="ignore"))


def peaks_db(run_id):
    from db.queries.chip_gr_results import get_chip_gr_qc
    df = project_db.frame(get_chip_gr_qc, run_id)
    if df is None or "peak_count" not in df:
        return None
    ips = df[(df["assay"] == "ip") & df["peak_count"].notna()][["sample_id", "condition", "peak_count"]]
    return _peaks_view(ips.reset_index(drop=True)) if len(ips) else None


def pca_db(run_id):
    from db.queries.chip_gr_results import get_chip_gr_pca_and_signal, get_chip_gr_qc
    df = project_db.frame(get_chip_gr_pca_and_signal, run_id)
    if df is None:
        return None
    var = {pc: float(df[col].dropna().iloc[0]) if df[col].notna().any() else 0.0
           for pc, col in (("PC1", "pc1_var_explained"), ("PC2", "pc2_var_explained"))}
    df = df.rename(columns={"pc1": "PC1", "pc2": "PC2"})[["sample_id", "condition", "PC1", "PC2"]]
    qc_rows = project_db.frame(get_chip_gr_qc, run_id)
    if qc_rows is not None:
        df = df.merge(qc_rows[["sample_id", "library_size", "size_factor"]], on="sample_id", how="left")
    return _pca_view(df, var)


def motifs_db(run_id):
    from db.queries.chip_gr_results import get_chip_gr_motifs
    df = project_db.frame(get_chip_gr_motifs, run_id, limit=50)
    if df is None:
        return None
    return _motifs_view(df.rename(columns={"alt_name": "motif_alt_id", "evalue": "EVALUE"}))


DB_BUILDERS = {"qc": qc_db, "peaks": peaks_db, "pca": pca_db, "motifs": motifs_db}
