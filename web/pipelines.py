"""Pipeline registry for the web platform (SCRUM3-35, 37, 38).

Each pipeline lists the fields of its New run form and the sections of its
results page. Adding a pipeline means adding one entry here; the pages read
everything from this registry.
"""
import io
import os
import re
import sys
from pathlib import Path, PurePosixPath

import pandas as pd

# Reuse the column rules from the ChIP-seq samplesheet validator (SCRUM3-8).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
from validate_samplesheet import ASSAYS, CONDITIONS, REQUIRED_COLUMNS  # noqa: E402

GR_INDUCED_GENES = ["FKBP5", "TSC22D3", "PER1", "DUSP1", "ZBTB16",
                    "KLF9", "ERRFI1", "SGK1", "ANGPTL4"]
NEGATIVE_CONTROL_GENES = ["GAPDH"]

# The 4 December change (SCRUM3-43): how many of the 6 IPs must call a peak for it to stay in
# the consensus set. 2 is the 1.0.0 behaviour; 1 to 3 are the values the team agreed to offer.
MIN_IPS_DEFAULT = 2
MIN_IPS_ALLOWED = [1, 2, 3]

PIPELINES = {
    "chip-gr": {
        "label": "ChIP-seq: GR binding",
        "version": "1.0.0",
        # Versions mirror db/seed.sql (SCRUM3-33). 1.1.0 is released after the 4 December change.
        # "parameters": the settings this version's Batch job definition takes (batch/jobdef.template.json).
        "versions": {
            "1.0.0": {"released": True, "implementation": "bash", "job_definition": "chip-gr-1-0-0",
                      "parameters": ["input", "output", "fasta", "index_archive", "gtf", "motifs",
                                     "genome_size", "threads"]},
            # 1.1.0 (the 4 December change, --min-ips): released by tag v1.1.0, CD registered chip-gr-1-1-0.
            "1.1.0": {"released": True, "implementation": "bash", "job_definition": "chip-gr-1-1-0",
                      "parameters": ["input", "output", "fasta", "index_archive", "gtf", "motifs",
                                     "genome_size", "threads", "min_ips"]},
            # 1.1.1: fixes the bowtie2 index prefix when the index comes from a zip (the full run on
            # 1.1.0 failed at alignment). Released by tag v1.1.1; CD registers chip-gr-1-1-1.
            "1.1.1": {"released": True, "implementation": "bash", "job_definition": "chip-gr-1-1-1",
                      "parameters": ["input", "output", "fasta", "index_archive", "gtf", "motifs",
                                     "genome_size", "threads", "min_ips"]},
        },
        # Reference files and MACS3 genome size of each dataset: keys in the S3 bucket
        # (docs/README_SCRUM3-31.md), turned into s3:// paths by the storage. index_archive is a
        # full address: "none" builds the bowtie2 index from fasta (the 17 smoke windows); the
        # full run downloads the public GRCh38 index instead of building it.
        "datasets": {
            # "folder": where this reference's samplesheet and FASTQs live. A samplesheet in the other
            # reference's folder is refused (a full samplesheet with the smoke reference aligns the full
            # reads to the 17 smoke windows only); a samplesheet in a new folder is allowed.
            "smoke": {"folder": "smoke", "index_archive": "none",
                      "fasta": "smoke/ref/region.fa.gz", "gtf": "smoke/ref/region.gtf.gz",
                      "motifs": "smoke/ref/motifs.meme", "genome_size": "1700000"},
            "full": {"folder": "chip-gr-full", "index_archive": "s3://genome-idx/bt/GRCh38_noalt_as.zip",
                     "fasta": "chip-gr-full/ref/GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz",
                     "gtf": "chip-gr-full/ref/gencode.v50.primary_assembly.basic.annotation.gtf.gz",
                     "motifs": "chip-gr-full/ref/JASPAR2026_CORE_vertebrates_non-redundant_pfms_meme.txt",
                     "genome_size": "hs"},
        },
        "fields": [
            {"id": "run_name", "label": "Run name", "type": "text", "required": True},
            {"id": "samplesheet", "label": "Input samplesheet", "type": "dataset", "required": True,
             "help": "A samplesheet.csv on S3, in the folder that holds its fastq/ folder "
                     "(smoke/samplesheet.csv or chip-gr-full/samplesheet.csv)."},
            {"id": "dataset", "label": "Reference", "type": "dropdown",
             "options": ["smoke", "full"], "default": "smoke",
             "help": "smoke: the 17 test windows; full: GRCh38, GENCODE 50 and JASPAR 2026."},
            {"id": "genome_size", "label": "MACS3 genome size", "type": "text", "default": "",
             "help": "Leave empty for the reference's own: 1700000 for smoke, hs for full."},
            {"id": "threads", "label": "Threads", "type": "number", "default": 4,
             "help": "1 to 4; each job has 4 vCPUs."},
            {"id": "min_ips", "label": "Minimum IPs per peak", "type": "dropdown",
             "options": MIN_IPS_ALLOWED, "default": MIN_IPS_DEFAULT, "since": "1.1.0",
             "help": "A peak stays in the consensus set when at least this many of the 6 IPs call it. "
                     "2 gives the same peaks as 1.0.0."},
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
             "kind": "genes", "source": "SCRUM3-49", "files": ["named_genes.tsv|de_results_annotated.tsv"]},
            {"title": "Motifs at the strongest sites",
             "question": "Which motif marks the strongest sites?",
             "kind": "motifs", "source": "SCRUM3-22", "files": ["motifs.tsv|sea_results.tsv|sea.tsv"]},
            {"title": "Downloads", "question": "The tables behind this page.",
             "kind": "files",
             "files": ["alignment_stats.tsv", "peak_counts.tsv", "consensus_peaks.bed",
                       "counts.tsv", "de_results_annotated.tsv", "nearest_genes.tsv", "named_genes.tsv",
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


def version_key(version):
    """"1.10.0" -> (1, 10, 0), so versions sort and compare as numbers."""
    return tuple(int(x) for x in str(version).split("."))


def form_fields(pipeline, version):
    """The New run fields of one version: a field with "since" appears from that version on."""
    return [f for f in PIPELINES[pipeline]["fields"]
            if not f.get("since") or (version and version_key(version) >= version_key(f["since"]))]


def _int_setting(params, name, default, low, high, label):
    value = params.get(name)
    value = default if value in (None, "") else value
    try:
        number = int(float(value))
        if number != float(value):
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number from {low} to {high}.")
    if not low <= number <= high:
        raise ValueError(f"{label} must be a whole number from {low} to {high}.")
    return str(number)


def _tag(text):
    """A Batch tag value: letters, digits, spaces and _ . : / = + - @ only, at most 256 characters."""
    return re.sub(r"[^\w .:/=+\-@]", "_", str(text))[:256]


def build_run_config(pipeline, version, params, run_id, uri, queue=None):
    """The AWS Batch job request for one run (SCRUM3-37, sent by SCRUM3-31).

    uri(key) turns a storage key into its full address (s3://... or file://...).
    Versions with "parameters" fill the job definition's parameters, so the job runs the
    image's own command; the others override the command. Raises ValueError with a
    message for the form when a setting cannot be used.
    """
    spec = PIPELINES[pipeline]["versions"][version]
    if not spec["released"]:
        raise ValueError(f"{pipeline} {version} is not released yet")
    queue = queue or os.environ.get("BATCH_QUEUE", "chipgr-fargate-queue")
    values = {k: "" if v is None else str(v) for k, v in params.items()}
    sheet = PurePosixPath(str(params.get("samplesheet") or "").strip("/"))
    values["samplesheet"] = uri(str(sheet))
    values["outdir"] = uri(f"runs/{run_id}/outputs/")
    request = {
        "jobName": f"{pipeline}-run-{run_id}",
        "jobQueue": queue,
        "jobDefinition": spec["job_definition"],
        "containerOverrides": {
            "environment": [{"name": "RUN_ID", "value": str(run_id)},
                            {"name": "PIPELINE", "value": pipeline},
                            {"name": "PIPELINE_VERSION", "value": version}],
        },
        "tags": {"run_id": str(run_id), "run_name": _tag(values.get("run_name", ""))},
        "inputs": {"samplesheet": values["samplesheet"]},
        "outputs": values["outdir"],
    }

    if "parameters" in spec:
        # The job definition reads <input>/samplesheet.csv and its fastq_1 paths relative to it.
        if sheet.name != "samplesheet.csv":
            raise ValueError("The samplesheet must be named samplesheet.csv: the pipeline reads "
                             "samplesheet.csv from the chosen file's folder.")
        if str(sheet.parent) in ("", "."):
            raise ValueError("Choose a samplesheet inside a folder (such as smoke/samplesheet.csv), "
                             "not at the top of the bucket: the job downloads its whole folder.")
        datasets = PIPELINES[pipeline]["datasets"]
        dataset = params.get("dataset") or "smoke"
        if dataset not in datasets:
            raise ValueError(f"Unknown reference {dataset}: choose {' or '.join(datasets)}.")
        ref = datasets[dataset]
        other = [name for name, d in datasets.items()
                 if name != dataset and d.get("folder") and sheet.parent.parts[:1] == (d["folder"],)]
        if other:
            raise ValueError(f"{sheet} belongs to the {other[0]} dataset, but the {dataset} reference is "
                             f"chosen. Choose the {other[0]} reference.")
        genome_size = str(params.get("genome_size") or "").strip() or ref["genome_size"]
        if not re.fullmatch(r"hs|mm|ce|dm|[0-9]+(\.[0-9]+)?([eE][0-9]+)?", genome_size):
            raise ValueError("MACS3 genome size must be hs, mm, ce, dm or a number such as 1700000.")
        settings = {
            "input": uri(f"{sheet.parent}/"),
            "output": values["outdir"],
            "fasta": uri(ref["fasta"]),
            "index_archive": ref["index_archive"],
            "gtf": uri(ref["gtf"]),
            "motifs": uri(ref["motifs"]),
            "genome_size": genome_size,
            "threads": _int_setting(params, "threads", 4, 1, 4, "Threads"),
        }
        if "min_ips" in spec["parameters"]:
            settings["min_ips"] = _int_setting(params, "min_ips", MIN_IPS_DEFAULT, min(MIN_IPS_ALLOWED),
                                               max(MIN_IPS_ALLOWED), "Minimum IPs per peak")
        request["parameters"] = {k: v for k, v in settings.items() if k in spec["parameters"]}
        return request

    command = spec["command"]
    if isinstance(command, dict):
        command = command[params.get("implementation") or next(iter(command))]
    request["containerOverrides"]["command"] = [part.format(**values) for part in command]
    return request
