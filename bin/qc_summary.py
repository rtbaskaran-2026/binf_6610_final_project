#!/usr/bin/env python3
"""SCRUM3-25: build a sample-level QC table and run MultiQC.
"""

import argparse
import csv
import subprocess
from pathlib import Path


def load_tsv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main():
    parser = argparse.ArgumentParser(
        description="Build a per-sample QC table and run MultiQC."
    )
    parser.add_argument("alignment_stats", type=Path)
    parser.add_argument("peak_counts", type=Path)
    parser.add_argument("logs_dir", type=Path,
                        help="folder MultiQC scans for FastQC/fastp/bowtie2 logs")
    parser.add_argument("outdir", type=Path)
    args = parser.parse_args()

    args.outdir.mkdir(parents=True, exist_ok=True)

    alignment = load_tsv(args.alignment_stats)
    peaks = {row["sample_id"]: row["peak_count"] for row in load_tsv(args.peak_counts)}

    table_path = args.outdir / "qc_summary.tsv"
    fields = ["sample_id", "condition", "assay", "input_reads",
              "aligned_reads", "duplicate_reads", "kept_reads", "peak_count"]

    with table_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter="\t")
        writer.writeheader()
        for row in alignment:
            writer.writerow({
                "sample_id": row["sample_id"],
                "condition": row["condition"],
                "assay": row["assay"],
                "input_reads": row["input_reads"],
                "aligned_reads": row["aligned_reads"],
                "duplicate_reads": row["duplicate_reads"],
                "kept_reads": row["kept_reads"],
                "peak_count": peaks.get(row["sample_id"], ""),
            })

    print(f"Wrote {table_path} ({len(alignment)} samples)")

    print(f"Running MultiQC on {args.logs_dir}", flush=True)
    subprocess.run(
        ["multiqc", str(args.logs_dir), "-o", str(args.outdir), "--force"],
        check=True,
    )
    print(f"Wrote MultiQC report to {args.outdir}")


if __name__ == "__main__":
    main()
