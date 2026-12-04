#!/usr/bin/env python3
"""SCRUM3-23: pool the three 15-minute IPs, call peaks once, extract sequence
around the 500 strongest peak summits.
"""

import argparse
import csv
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="Pool 15-min IPs, call peaks, extract summit sequences."
    )
    parser.add_argument("samplesheet", type=Path)
    parser.add_argument("bam_dir", type=Path)
    parser.add_argument("genome_fasta", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--genome-size", default="hs",
                        help="MACS3 effective genome size (default: hs)")
    parser.add_argument("--top-n", type=int, default=500,
                        help="number of strongest peaks to keep (default: 500)")
    parser.add_argument("--flank", type=int, default=50,
                        help="bp each side of summit to extract (default: 50, giving 100bp)")
    args = parser.parse_args()

    bam_dir = args.bam_dir.resolve()
    outdir = args.outdir.resolve()
    log_dir = outdir / "logs"
    outdir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    with args.samplesheet.open(newline="", encoding="utf-8-sig") as handle:
        samples = list(csv.DictReader(handle))
    sample_map = {row["sample_id"]: row for row in samples}

    ip_15min = [row for row in samples
                if row["assay"] == "ip" and row["condition"] == "dex_15min"]
    if len(ip_15min) != 3:
        raise ValueError(f"expected 3 dex_15min IP samples, found {len(ip_15min)}")

    ip_bams, control_bams = [], []
    for row in ip_15min:
        sample, control = row["sample_id"], row["control_id"]
        if control not in sample_map:
            raise ValueError(f"{sample}: missing matched control {control}")
        for sample_id in [sample, control]:
            bam = bam_dir / f"{sample_id}.bam"
            if not bam.is_file():
                raise FileNotFoundError(bam)
        ip_bams.append(str(bam_dir / f"{sample}.bam"))
        control_bams.append(str(bam_dir / f"{control}.bam"))

    print(f"Pooling {len(ip_bams)} dex_15min IPs vs {len(control_bams)} matched inputs", flush=True)

    peak_file = outdir / "pooled_dex15_peaks.narrowPeak"
    peak_file.unlink(missing_ok=True)

    command = [
        "macs3", "callpeak",
        "-t", *ip_bams,
        "-c", *control_bams,
        "-f", "BAM",
        "-g", args.genome_size,
        "-n", "pooled_dex15",
        "--outdir", str(outdir),
        "-q", "0.01",
        "--nomodel",
        "--extsize", "200",
        "--keep-dup", "all",
    ]

    with (log_dir / "pooled_dex15.macs3.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)

    if not peak_file.is_file():
        raise FileNotFoundError(f"MACS3 did not generate {peak_file}")

    # narrowPeak columns: chrom start end name score strand signalValue pValue qValue summit
    with peak_file.open() as f:
        rows = [line.rstrip("\n").split("\t") for line in f
                if line.strip() and not line.startswith(("#", "track ", "browser "))]

    total_peaks = len(rows)
    rows.sort(key=lambda r: float(r[8]), reverse=True)   # qValue, column index 8
    top_rows = rows[:args.top_n]
    print(f"Peaks: {total_peaks} called, {len(top_rows)} kept (top {args.top_n} by q-value)")

    summit_bed = outdir / "top_peaks_summits.bed"
    with summit_bed.open("w") as f:
        for r in top_rows:
            chrom, start, name = r[0], int(r[1]), r[3]
            summit_offset = int(r[9])
            summit_pos = start + summit_offset
            f.write(f"{chrom}\t{summit_pos - args.flank}\t{summit_pos + args.flank}\t{name}\n")

    sequences_fa = outdir / "top_peaks_sequences.fa"
    subprocess.run([
        "bedtools", "getfasta",
        "-fi", str(args.genome_fasta),
        "-bed", str(summit_bed),
        "-name",
        "-fo", str(sequences_fa),
    ], check=True)

    print(f"Wrote {summit_bed} and {sequences_fa}")


if __name__ == "__main__":
    main()
