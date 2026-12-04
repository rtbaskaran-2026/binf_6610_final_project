#!/usr/bin/env python3
"""SCRUM3-21: calculate average GR signal around gained peaks.

    python3 average_signal.py --de-results de_results.tsv --bigwig-dir <bw_dir> --outdir <outdir>
"""
import argparse
import subprocess
import sys
from pathlib import Path

import pandas as pd


def main():
    parser = argparse.ArgumentParser(description="Average signal around gained peaks.")
    parser.add_argument("--de-results", required=True, type=Path)
    parser.add_argument("--bigwig-dir", required=True, type=Path)
    parser.add_argument("--outdir", required=True, type=Path)
    parser.add_argument("--flank", type=int, default=2000,
                        help="bp up/downstream of peak center to plot")
    args = parser.parse_args()

    args.outdir.mkdir(parents=True, exist_ok=True)

    de = pd.read_csv(args.de_results, sep="\t")
    gained = de[de["status"] == "gained"]
    print(f"Peaks: {len(de)} tested, {len(gained)} gained")

    if gained.empty:
        print("No gained peaks found: zero gained peaks can be a valid biological "
              "result.")
        return

    gained_bed = args.outdir / "gained_peaks.bed"
    gained[["chrom", "start", "end", "peak_id"]].to_csv(
        gained_bed, sep="\t", header=False, index=False)

    bigwigs = sorted(p for p in args.bigwig_dir.glob("*.bw") if "_ip_" in p.name)
    if not bigwigs:
        sys.exit(f"ERROR: no IP bigwigs (matching '*_ip_*.bw') found in {args.bigwig_dir}")

    matrix = args.outdir / "gained_signal_matrix.gz"

    subprocess.run([
        "computeMatrix", "reference-point",
        "--referencePoint", "center",
        "-R", str(gained_bed),
        "-S", *[str(bw) for bw in bigwigs],
        "-a", str(args.flank), "-b", str(args.flank),
        "-o", str(matrix),
    ], check=True)

    subprocess.run([
        "plotProfile",
        "-m", str(matrix),
        "-o", str(args.outdir / "gained_signal_profile.png"),
        "--outFileNameData", str(args.outdir / "gained_signal_profile.tsv"),
        "--perGroup",
    ], check=True)

    print(f"Wrote {args.outdir / 'gained_signal_profile.tsv'}")


if __name__ == "__main__":
    main()
