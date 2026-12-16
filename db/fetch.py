"""Download one run's result tables from storage for the loader.

storage is web/storage.py's get_storage(): the S3 bucket named in S3_BUCKET, or a
local folder (LOCAL_STORAGE_DIR) when S3_BUCKET is not set. The bucket name is never
written in the code, so moving to a new bucket only means changing S3_BUCKET.

Only the tables the loader reads are downloaded, never the BAMs, bigWigs or FASTQs.
"""
from pathlib import Path, PurePosixPath

from db.load import CHIP_GR_TABLES

# The chip-gr tables, plus what a variant-call run folder holds.
RESULT_FILES = set(CHIP_GR_TABLES) | {"manifest.json", "samples.tsv", "variants.tsv", "variants.csv"}


def run_id_from_prefix(prefix: str) -> str | None:
    """runs/12/outputs/ -> "12"; any other prefix -> its last folder name."""
    parts = PurePosixPath(prefix.strip("/")).parts
    if not parts:
        return None
    if parts[-1] == "outputs" and len(parts) >= 2:
        return parts[-2]
    return parts[-1]


def fetch_run_tables(storage, prefix: str, dest: str | Path) -> list[str]:
    """Copy the run's result tables under prefix into dest, keeping their subfolders.

    Also copies the web's run_config.json, which sits next to the outputs/ folder
    (runs/<run_id>/run_config.json), to dest/run_config.json. Returns the table paths
    copied, relative to dest; an empty list means the prefix held no result tables.
    """
    prefix = prefix.strip("/") + "/"
    dest = Path(dest)
    copied = []
    objects = storage.list(prefix)
    names = {PurePosixPath(o["key"]).name for o in objects}
    # A variant-call run without variants.tsv (the AWS Batch job saves only the VCF):
    # also fetch its VCF, so the loader can read the variants from it.
    want_vcf = "manifest.json" in names and not names & {"variants.tsv", "variants.csv"}
    for obj in objects:
        rel = PurePosixPath(obj["key"][len(prefix):])
        is_vcf = want_vcf and rel.name.endswith((".vcf", ".vcf.gz"))
        if (rel.name not in RESULT_FILES and not is_vcf) or ".." in rel.parts:
            continue
        target = dest.joinpath(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(storage.download(obj["key"]))
        copied.append(rel.as_posix())

    parent = PurePosixPath(prefix.rstrip("/")).parent
    if copied and str(parent) not in ("", "."):
        config_key = f"{parent}/run_config.json"
        if any(o["key"] == config_key for o in storage.list(config_key)):
            (dest / "run_config.json").write_bytes(storage.download(config_key))
    return copied
