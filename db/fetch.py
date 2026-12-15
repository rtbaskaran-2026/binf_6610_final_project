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
    for obj in storage.list(prefix):
        rel = PurePosixPath(obj["key"][len(prefix):])
        # Variant-call runs on AWS Batch write a VCF, not a variants table: take it too.
        wanted = rel.name in RESULT_FILES or rel.name.endswith((".vcf.gz", ".vcf"))
        if not wanted or ".." in rel.parts:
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
