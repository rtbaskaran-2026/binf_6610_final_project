#!/usr/bin/env python3
"""SCRUM3-20: generate CPM-normalized coverage tracks, reads extended to 200bp.

    python3 coverage_tracks.py <bam_dir> <outdir>

Reads every {sample_id}.bam in bam_dir (produced by filter_alignments.py)
and writes {sample_id}.bw into outdir.
"""
import argparse
import subprocess
from pathlib import Path


def generate_coverage_track(bam_path, output_bw):
    subprocess.run([
        "bamCoverage",
        "--bam", str(bam_path),
        "--outFileName", str(output_bw),
        "--normalizeUsing", "CPM",
        "--extendReads", "200",
        "--binSize", "10",
    ], check=True)


def main():
    parser = argparse.ArgumentParser(description="Generate coverage tracks.")
    parser.add_argument("bam_dir", type=Path)
    parser.add_argument("outdir", type=Path)
    args = parser.parse_args()

    if not any(args.bam_dir.glob("*.bam")):
        parser.error(f"no .bam files found in {args.bam_dir}")

    args.outdir.mkdir(parents=True, exist_ok=True)

    for bam in sorted(args.bam_dir.glob("*.bam")):
        sample_id = bam.stem
        print(f"Processing {sample_id}", flush=True)
        generate_coverage_track(bam, args.outdir / f"{sample_id}.bw")

    print(f"Coverage tracks completed.")


if __name__ == "__main__":
    main()
