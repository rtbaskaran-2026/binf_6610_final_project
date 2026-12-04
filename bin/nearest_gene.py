#!/usr/bin/env python3
"""SCRUM3-18: annotate each consensus peak with its nearest gene, by the nearest TSS.

Step 9 of the request: find each peak's nearest gene, by the nearest transcription
start site (TSS) in the GENCODE annotation.

Inputs
  --peaks        consensus_peaks.bed from SCRUM3-13 (chrom, start, end, peak_id, n_ips)
  --gtf          GENCODE annotation (.gtf or .gtf.gz), e.g. GENCODE 50 basic
  --de-results   optional: de_results.tsv from SCRUM3-14, to write an annotated copy

Outputs (in --outdir)
  nearest_genes.tsv          peak_id, chrom, start, end, gene_id, gene_name, gene_type,
                             tss, distance_to_tss
  de_results_annotated.tsv   (only with --de-results) de_results.tsv plus gene_id,
                             gene_name and distance_to_tss, joined by peak_id

How the TSS is found: every transcript in the GTF has a TSS, at its start on the +
strand and at its end on the - strand. A gene with several transcripts has several
TSSs; the closest one counts.

How the distance is measured: 0 if the TSS lies inside the peak; otherwise the
number of bases from the nearest edge of the peak to the TSS. The sign follows the
gene's direction: negative = the peak is upstream of the TSS (before the gene starts),
positive = downstream (inside or after the start of the gene). Same as
`bedtools closest -D b`. Ties go to the gene whose name comes first.
"""
import argparse
import gzip
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def fail(message):
    sys.exit(f"ERROR: {message}")


def attribute(text, key):
    m = re.search(rf'{key} "([^"]+)"', text)
    return m.group(1) if m else ""


def read_tss(gtf_path):
    """One row per transcript TSS: chrom, tss (0-based), strand, gene_id, gene_name, gene_type."""
    opener = gzip.open if str(gtf_path).endswith(".gz") else open
    rows = []
    with opener(gtf_path, "rt") as handle:
        for line in handle:
            if line.startswith("#"):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 9 or f[2] != "transcript":
                continue
            start, end, strand = int(f[3]) - 1, int(f[4]), f[6]   # GTF counts from 1
            tss = start if strand == "+" else end - 1
            rows.append((f[0], tss, strand, attribute(f[8], "gene_id"),
                         attribute(f[8], "gene_name"), attribute(f[8], "gene_type")))
    if not rows:
        fail(f"no transcript lines found in {gtf_path}")
    tss = pd.DataFrame(rows, columns=["chrom", "tss", "strand", "gene_id", "gene_name", "gene_type"])
    # Several transcripts can share a TSS; keep one row per gene and position.
    return tss.drop_duplicates(["chrom", "tss", "gene_id"])


def signed_distance(peak_start, peak_end, tss, strand):
    """bedtools closest -D b style distance from a peak (BED interval) to a TSS (one base)."""
    if peak_start <= tss < peak_end:
        return 0
    if peak_end <= tss:            # peak lies to the left of the TSS on the genome
        d = tss - peak_end + 1
        left = True
    else:                          # peak lies to the right
        d = peak_start - tss
        left = False
    upstream = left if strand == "+" else not left
    return -d if upstream else d


def nearest(peaks, tss):
    out = []
    by_chrom = {c: g.sort_values(["tss", "gene_name"]).reset_index(drop=True)
                for c, g in tss.groupby("chrom")}
    for p in peaks.itertuples(index=False):
        g = by_chrom.get(p.chrom)
        if g is None:
            out.append((p.peak_id, "", "", "", np.nan, np.nan))
            continue
        pos = g["tss"].to_numpy()
        # Candidates: TSSs inside the peak, plus the nearest ones on each side.
        lo = np.searchsorted(pos, p.start, side="left")
        hi = np.searchsorted(pos, p.end, side="left")
        idx = set(range(max(lo - 1, 0), min(hi + 1, len(g))))
        if lo > 0:
            left_pos = pos[lo - 1]
            idx |= set(np.flatnonzero(pos == left_pos))
        if hi < len(g):
            right_pos = pos[hi]
            idx |= set(np.flatnonzero(pos == right_pos))
        cand = g.loc[sorted(idx)].copy()
        cand["dist"] = [signed_distance(p.start, p.end, t, s) for t, s in zip(cand["tss"], cand["strand"])]
        cand["absd"] = cand["dist"].abs()
        best = cand.sort_values(["absd", "gene_name", "gene_id"]).iloc[0]
        out.append((p.peak_id, best["gene_id"], best["gene_name"], best["gene_type"],
                    int(best["tss"]), int(best["dist"])))
    res = pd.DataFrame(out, columns=["peak_id", "gene_id", "gene_name", "gene_type", "tss", "distance_to_tss"])
    return peaks[["peak_id", "chrom", "start", "end"]].merge(res, on="peak_id")


def main():
    parser = argparse.ArgumentParser(description="Nearest gene (by TSS) for each consensus peak")
    parser.add_argument("--peaks", required=True, help="consensus_peaks.bed from SCRUM3-13")
    parser.add_argument("--gtf", required=True, help="GENCODE .gtf or .gtf.gz")
    parser.add_argument("--de-results", help="de_results.tsv from SCRUM3-14 (optional)")
    parser.add_argument("--outdir", required=True)
    args = parser.parse_args()

    peaks = pd.read_csv(args.peaks, sep="\t", header=None, usecols=[0, 1, 2, 3],
                        names=["chrom", "start", "end", "peak_id"])
    if peaks["peak_id"].duplicated().any():
        fail("some peak_id values appear more than once in the peaks file")
    tss = read_tss(args.gtf)
    print(f"Read {len(peaks)} peaks and {len(tss)} TSSs from {tss['gene_id'].nunique()} genes")

    table = nearest(peaks, tss)
    if table["tss"].isna().any():
        print(f"WARNING: {int(table['tss'].isna().sum())} peaks are on chromosomes with no genes in the GTF")
    table["tss"] = table["tss"].astype("Int64")
    table["distance_to_tss"] = table["distance_to_tss"].astype("Int64")

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    table.to_csv(outdir / "nearest_genes.tsv", sep="\t", index=False)
    within = (table["distance_to_tss"].abs() <= 1000).sum()
    print(f"Peaks with a TSS within 1 kb: {within} of {len(table)}; "
          f"median distance {int(table['distance_to_tss'].abs().median()):,} bp")
    print(f"Wrote {outdir / 'nearest_genes.tsv'}")

    if args.de_results:
        de = pd.read_csv(args.de_results, sep="\t")
        missing = set(de["peak_id"]) - set(table["peak_id"])
        if missing:
            fail(f"{len(missing)} peak_id values in de_results are not in the peaks file, e.g. {sorted(missing)[:3]}")
        annotated = de.merge(table[["peak_id", "gene_id", "gene_name", "distance_to_tss"]],
                             on="peak_id", how="left")
        annotated.to_csv(outdir / "de_results_annotated.tsv", sep="\t", index=False)
        print(f"Wrote {outdir / 'de_results_annotated.tsv'} ({len(annotated)} tested peaks)")


if __name__ == "__main__":
    main()
