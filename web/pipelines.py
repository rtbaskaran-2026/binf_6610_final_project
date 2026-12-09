"""Pipeline registry for the web platform (SCRUM3-35, 37, 38).

Each pipeline lists the fields of its New run form and the sections of its
results page. Adding a pipeline means adding one entry here; the pages read
everything from this registry.
"""
import io
import sys
from pathlib import Path

import pandas as pd

# Reuse the column rules from the ChIP-seq samplesheet validator (SCRUM3-8).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
from validate_samplesheet import ASSAYS, CONDITIONS, REQUIRED_COLUMNS  # noqa: E402

GR_INDUCED_GENES = ["FKBP5", "TSC22D3", "PER1", "DUSP1", "ZBTB16",
                    "KLF9", "ERRFI1", "SGK1", "ANGPTL4"]
NEGATIVE_CONTROL_GENES = ["GAPDH"]

PIPELINES = {
    "chip-gr": {
        "label": "ChIP-seq: GR binding",
        "version": "1.0.0",
        # Versions mirror db/seed.sql (SCRUM3-33). 1.1.0 is released after the 4 December change.
        "versions": {
            "1.0.0": {"released": True, "implementation": "bash", "job_definition": "chip-gr-1-0-0",
                      "command": ["bash", "bin/run_pipeline.sh", "{samplesheet}", "{outdir}",
                                  "--genome-size", "{genome_size}", "--threads", "{threads}"]},
            "1.1.0": {"released": False, "implementation": "bash", "job_definition": "chip-gr-1-1-0",
                      "command": ["bash", "bin/run_pipeline.sh", "{samplesheet}", "{outdir}",
                                  "--genome-size", "{genome_size}", "--threads", "{threads}"]},
        },
        "fields": [
            {"id": "run_name", "label": "Run name", "type": "text", "required": True},
            {"id": "samplesheet", "label": "Input samplesheet", "type": "dataset", "required": True,
             "help": "Samplesheets on S3. Upload a new one on the Files page."},
            {"id": "dataset", "label": "Dataset", "type": "dropdown",
             "options": ["smoke", "full"], "default": "smoke"},
            {"id": "genome_size", "label": "MACS3 genome size", "type": "text",
             "default": "1700000", "help": "Use hs for the full GRCh38 run, 1700000 for the smoke set."},
            {"id": "threads", "label": "Threads", "type": "number", "default": 2},
        ],
        "results": [
            {"title": "Read quality per sample",
             "question": "Did each sample give enough good reads?",
             "kind": "qc", "source": "SCRUM3-9", "files": ["alignment_stats.tsv"]},
            {"title": "Peaks per IP",
             "question": "Does GR bind at 0 minutes, and at 15 minutes?",
             "kind": "peaks", "source": "SCRUM3-12", "files": ["peak_counts.tsv"]},
            {"title": "Gained and lost sites",
             "question": "Which sites gain or lose GR at 15 minutes, and by how much?",
             "kind": "volcano", "source": "SCRUM3-14", "files": ["de_results_annotated.tsv|de_results.tsv"]},
            {"title": "Replicate agreement",
             "question": "Do the replicates agree?",
             "kind": "pca", "source": "SCRUM3-17", "files": ["ip_scaling_pca.tsv", "pca_variance.tsv"]},
            {"title": "Signal around gained sites",
             "question": "What does the signal look like around the gained sites, at each time?",
             "kind": "image", "source": "SCRUM3-19", "files": ["gained_profile.png"]},
            {"title": "Named genes",
             "question": "Is there a gained site within 50 kb of these genes?",
             "kind": "genes", "source": "SCRUM3-18", "files": ["de_results_annotated.tsv"]},
            {"title": "Motifs at the strongest sites",
             "question": "Which motif marks the strongest sites?",
             "kind": "motifs", "source": "SCRUM3-22", "files": ["motifs.tsv|sea_results.tsv|sea.tsv"]},
            {"title": "Downloads", "question": "The tables behind this page.",
             "kind": "files",
             "files": ["alignment_stats.tsv", "peak_counts.tsv", "consensus_peaks.bed",
                       "counts.tsv", "de_results_annotated.tsv", "nearest_genes.tsv",
                       "gained_peaks.bed", "library_sizes.tsv", "size_factors.tsv",
                       "ip_scaling_pca.tsv", "motifs.tsv", "sea.tsv", "multiqc_report.html"]},
        ],
    },
    "variant-call": {
        "label": "Variant calling",
        "version": "1.0.0",
        "versions": {
            "1.0.0": {"released": True, "implementation": ["nextflow", "snakemake"],
                      "job_definition": "variant-call-1-0-0",
                      "command": {
                          "nextflow": ["nextflow", "run", "main.nf", "--samplesheet", "{samplesheet}",
                                       "--outdir", "{outdir}", "-process.cpus", "{threads}"],
                          "snakemake": ["snakemake", "--cores", "{threads}", "--config",
                                        "samplesheet={samplesheet}", "outdir={outdir}"]}},
        },
        "fields": [
            {"id": "run_name", "label": "Run name", "type": "text", "required": True},
            {"id": "samplesheet", "label": "Input samplesheet", "type": "dataset", "required": True,
             "help": "Samplesheets on S3. Upload a new one on the Files page."},
            {"id": "implementation", "label": "Workflow engine", "type": "dropdown",
             "options": ["nextflow", "snakemake"], "default": "nextflow",
             "help": "Version 1.0.0 ships both; they give the same calls."},
            {"id": "threads", "label": "Threads", "type": "number", "default": 2},
        ],
        # Results come from the Assignment 10 variant database (web/variant_call.py).
        "results": [
            {"title": "Downloads", "question": "Output files of this run.",
             "kind": "files", "files": ["*.vcf.gz", "*.tsv", "multiqc_report.html"]},
        ],
    },
}


def pipeline_options():
    return [{"label": p["label"], "value": key} for key, p in PIPELINES.items()]


def check_samplesheet(pipeline, csv_bytes):
    """Check an uploaded samplesheet's structure. Returns a list of problems.

    FASTQ paths are not checked here: the files live on Explorer or S3, not on
    the web server. The pipeline's own validator checks them when the run starts.
    """
    try:
        sheet = pd.read_csv(io.BytesIO(csv_bytes), dtype=str, keep_default_na=False,
                            encoding="utf-8-sig")
    except Exception as exc:  # pandas raises several error types
        return [f"Could not read the CSV: {exc}"]

    if pipeline != "chip-gr":
        return [] if len(sheet) else ["The samplesheet has no rows."]

    missing = REQUIRED_COLUMNS - set(sheet.columns)
    if missing:
        return [f"Missing columns: {', '.join(sorted(missing))}"]

    sheet = sheet.apply(lambda col: col.str.strip())
    problems = []
    dup = sheet["sample_id"][sheet["sample_id"].duplicated()]
    problems += [f"Duplicate sample_id: {s}" for s in dup]
    rows = sheet.drop_duplicates("sample_id").set_index("sample_id")

    for sid, row in rows.iterrows():
        if row["condition"] not in CONDITIONS:
            problems.append(f"{sid}: condition must be one of {', '.join(sorted(CONDITIONS))}")
        if row["assay"] not in ASSAYS:
            problems.append(f"{sid}: assay must be ip or input")
        if not row["replicate"].isdigit() or int(row["replicate"]) < 1:
            problems.append(f"{sid}: replicate must be a whole number from 1")
        if row["assay"] == "ip":
            ctl = row["control_id"]
            if ctl not in rows.index:
                problems.append(f"{sid}: control_id {ctl or '(empty)'} is not a sample")
            elif rows.loc[ctl, "assay"] != "input":
                problems.append(f"{sid}: control {ctl} is not an input")
            elif (rows.loc[ctl, "condition"], rows.loc[ctl, "replicate"]) != (row["condition"], row["replicate"]):
                problems.append(f"{sid}: control {ctl} has a different condition or replicate")

    ip_conditions = set(rows.loc[rows["assay"] == "ip", "condition"])
    problems += [f"No IP samples for {c}" for c in sorted(CONDITIONS - ip_conditions)]
    return problems


def released_versions(pipeline):
    return [v for v, spec in PIPELINES[pipeline]["versions"].items() if spec["released"]]


def build_run_config(pipeline, version, params, run_id, uri, queue="binf6610-batch-queue"):
    """The AWS Batch job request for one run (SCRUM3-37).

    uri(key) turns a storage key into its full address (s3://... or file://...).
    Submitting it to Batch belongs to SCRUM3-27/31; this builds what they submit.
    """
    spec = PIPELINES[pipeline]["versions"][version]
    if not spec["released"]:
        raise ValueError(f"{pipeline} {version} is not released yet")
    values = {k: "" if v is None else str(v) for k, v in params.items()}
    values["samplesheet"] = uri(params["samplesheet"])
    values["outdir"] = uri(f"runs/{run_id}/outputs/")
    command = spec["command"]
    if isinstance(command, dict):
        command = command[params.get("implementation") or next(iter(command))]
    return {
        "jobName": f"{pipeline}-run-{run_id}",
        "jobQueue": queue,
        "jobDefinition": spec["job_definition"],
        "containerOverrides": {
            "command": [part.format(**values) for part in command],
            "environment": [{"name": "RUN_ID", "value": str(run_id)},
                            {"name": "PIPELINE", "value": pipeline},
                            {"name": "PIPELINE_VERSION", "value": version}],
        },
        "tags": {"run_id": str(run_id), "run_name": values.get("run_name", "")},
        "inputs": {"samplesheet": values["samplesheet"]},
        "outputs": values["outdir"],
    }
