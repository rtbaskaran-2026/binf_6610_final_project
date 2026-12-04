#!/usr/bin/env python3
"""SCRUM3-23: pool the three 15-minute IPs, call peaks once, extract sequence
around the 500 strongest peak summits.

    python3 pooled_peak_calling.py <samplesheet> <bam_dir> <genome_fasta> <outdir>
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
                        help="MACS3 effective genome size (default: hs; use "
                             "1700000 for the smoke test, matching SCRUM3-12)")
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
    print(f"Peaks: {total_peaks} called")

    if total_peaks == 0:
        print("MACS3 called zero peaks: skipping sequence extraction and motif "
              "analysis rather than failing.")
        return

    rows.sort(key=lambda r: float(r[8]), reverse=True)   # qValue, column index 8
    top_rows = rows[:args.top_n]
    print(f"Kept {len(top_rows)} (top {args.top_n} by q-value)")

    # Chromosome lengths, to clamp the window at both ends (asmitha-np's
    # "check the chromosome end boundary" comment).
    fai = args.genome_fasta.with_suffix(args.genome_fasta.suffix + ".fai")
    if not fai.is_file():
        # ref/ on Explorer is read-only: index a copy in our own output folder
        # instead of trying to write a .fai next to the original (Mollinak10).
        local_fasta = outdir / args.genome_fasta.name
        if not local_fasta.is_file():
            subprocess.run(["cp", str(args.genome_fasta), str(local_fasta)], check=True)
        subprocess.run(["samtools", "faidx", str(local_fasta)], check=True)
        fasta_for_getfasta = local_fasta
        fai = local_fasta.with_suffix(local_fasta.suffix + ".fai")
    else:
        fasta_for_getfasta = args.genome_fasta

    chrom_lengths = {}
    with fai.open() as f:
        for line in f:
            name, length = line.split("\t")[0], int(line.split("\t")[1])
            chrom_lengths[name] = length

    summit_bed = outdir / "top_peaks_summits.bed"
    skipped_no_summit = 0
    with summit_bed.open("w") as f:
        for r in top_rows:
            chrom, start, name = r[0], int(r[1]), r[3]
            summit_offset = int(r[9])
            if summit_offset < 0:
                # MACS3 reports -1 when it has no confident summit call.
                skipped_no_summit += 1
                continue
            summit_pos = start + summit_offset
            window_start = max(0, summit_pos - args.flank)
            window_end = summit_pos + args.flank
            if chrom in chrom_lengths:
                window_end = min(window_end, chrom_lengths[chrom])
            f.write(f"{chrom}\t{window_start}\t{window_end}\t{name}\n")

    if skipped_no_summit:
        print(f"Skipped {skipped_no_summit} peak(s) with no confident summit (offset -1)")

    sequences_fa = outdir / "top_peaks_sequences.fa"
    subprocess.run([
        "bedtools", "getfasta",
        "-fi", str(fasta_for_getfasta),
        "-bed", str(summit_bed),
        "-name",
        "-fo", str(sequences_fa),
    ], check=True)

    print(f"Wrote {summit_bed} and {sequences_fa}")


if __name__ == "__main__":
    main()
