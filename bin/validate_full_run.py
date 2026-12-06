#!/usr/bin/env python3
"""SCRUM3-42: check the full-data results against what the research group expects.

Each check prints PASS, FAIL, WARN or SKIP (input not given), and the same list is
written to validation_report.md, ready to paste into Confluence as evidence.

The checks come from the request:
  1. Peaks per IP     (section 1)  0-min IPs have almost no peaks; each 15-min IP has thousands.
  2. Gained sites     (sections 1, 6)  nearly every tested peak gains GR at 15 min.
  3. Replicates agree (section 5)  PC1 puts all 0-min IPs on one side and all 15-min IPs on the other.
  4. Named genes      (section 5)  a gained site within 50 kb of the glucocorticoid-induced genes
                                   (FKBP5, TSC22D3, PER1, DUSP1, ZBTB16, KLF9, ERRFI1, SGK1, ANGPTL4);
                                   GAPDH should not respond.
  5. Motif            (section 6)  GR's motif (NR3C1) leads at the 500 strongest summits.

Every input is optional, so the script can run as soon as some results exist.
"""
import argparse
import gzip
import re
from pathlib import Path

import pandas as pd

INDUCED_GENES = ["FKBP5", "TSC22D3", "PER1", "DUSP1", "ZBTB16", "KLF9", "ERRFI1", "SGK1", "ANGPTL4"]
CONTROL_GENE = "GAPDH"
# GR, MR, AR and PR bind the same DNA motif, so JASPAR's NR3C1/NR3C2/AR/PGR motifs are alike.
GR_FAMILY = {"NR3C1", "NR3C2", "AR", "PGR"}


class Report:
    def __init__(self):
        self.rows = []

    def add(self, status, check, detail):
        self.rows.append((status, check, detail))
        print(f"[{status}] {check}: {detail}")

    def write(self, path):
        lines = ["# Full-data validation (SCRUM3-42)", "",
                 "| Result | Check | Detail |", "|---|---|---|"]
        lines += [f"| {s} | {c} | {d} |" for s, c, d in self.rows]
        counts = {s: sum(r[0] == s for r in self.rows) for s in ["PASS", "FAIL", "WARN", "SKIP"]}
        lines += ["", "Summary: " + ", ".join(f"{v} {k}" for k, v in counts.items())]
        Path(path).write_text("\n".join(lines) + "\n")


def check_peaks(report, samplesheet, peaks_dir, min_15, max_ratio):
    sheet = pd.read_csv(samplesheet)
    ips = sheet[sheet["assay"] == "ip"]
    n = {}
    for sample in ips["sample_id"]:
        path = Path(peaks_dir) / f"{sample}_peaks.narrowPeak"
        if not path.exists():
            report.add("FAIL", "Peaks per IP", f"missing {path}")
            return
        n[sample] = sum(1 for line in path.open() if line.strip())
    at0 = {s: n[s] for s in ips.loc[ips["condition"] == "dex_0min", "sample_id"]}
    at15 = {s: n[s] for s in ips.loc[ips["condition"] == "dex_15min", "sample_id"]}
    detail = "0 min: " + ", ".join(f"{s} {v:,}" for s, v in at0.items()) + \
             "; 15 min: " + ", ".join(f"{s} {v:,}" for s, v in at15.items())
    ok15 = min(at15.values()) >= min_15
    ok0 = max(at0.values()) <= max_ratio * min(at15.values())
    report.add("PASS" if ok15 else "FAIL", f"Each 15-min IP has >= {min_15:,} peaks", detail)
    report.add("PASS" if ok0 else "FAIL",
               f"0-min IPs have almost no peaks (<= {max_ratio:.0%} of the smallest 15-min IP)", detail)


def check_gained(report, de, min_fraction):
    tested = len(de)
    gained = int((de["status"] == "gained").sum())
    lost = int((de["status"] == "lost").sum())
    detail = f"{tested:,} tested, {gained:,} gained ({gained / tested:.0%}), {lost:,} lost"
    report.add("PASS" if gained / tested >= min_fraction and gained > lost else "FAIL",
               f"Most tested peaks gain GR (>= {min_fraction:.0%})", detail)


def check_pca(report, pca):
    zero = pca.loc[pca["condition"] == "dex_0min", "PC1"]
    fifteen = pca.loc[pca["condition"] == "dex_15min", "PC1"]
    separated = zero.max() < fifteen.min() or fifteen.max() < zero.min()
    detail = (f"PC1 0 min: {', '.join(f'{v:.1f}' for v in zero)}; "
              f"15 min: {', '.join(f'{v:.1f}' for v in fifteen)}")
    report.add("PASS" if separated else "FAIL", "Replicates agree: PC1 separates 0 min from 15 min", detail)


def read_genes(gtf_path, names):
    """Gene name -> (chrom, start, end, TSS) from a GENCODE GTF, for the named genes only."""
    opener = gzip.open if str(gtf_path).endswith(".gz") else open
    genes = {}
    with opener(gtf_path, "rt") as handle:
        for line in handle:
            if line.startswith("#"):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 9 or f[2] != "gene":
                continue
            m = re.search(r'gene_name "([^"]+)"', f[8])
            if m and m.group(1) in names:
                start, end = int(f[3]) - 1, int(f[4])          # GTF counts from 1 -> BED style
                tss = start if f[6] == "+" else end - 1
                genes[m.group(1)] = (f[0], start, end, tss)
    return genes


def distance(peak_start, peak_end, start, end):
    """Base pairs between a peak and a region; 0 if they overlap."""
    return max(0, start - peak_end, peak_start - end)


def check_genes(report, de, gtf, window, measure):
    genes = read_genes(gtf, set(INDUCED_GENES) | {CONTROL_GENE})
    gained = de[de["status"] == "gained"]
    for gene in INDUCED_GENES + [CONTROL_GENE]:
        if gene not in genes:
            report.add("WARN", f"Gained site near {gene}", "gene not found in the annotation")
            continue
        chrom, start, end, tss = genes[gene]
        target = (tss, tss + 1) if measure == "tss" else (start, end)
        near = gained[gained["chrom"] == chrom]
        d = near.apply(lambda p: distance(p["start"], p["end"], *target), axis=1) if len(near) else pd.Series(dtype=float)
        hits = near[d <= window]
        if gene == CONTROL_GENE:
            status = "PASS" if hits.empty else "WARN"
            detail = "no gained site, as expected" if hits.empty else \
                f"{len(hits)} gained site(s) within {window // 1000} kb; GAPDH should not respond, so look at them"
            report.add(status, f"No gained site near {gene} (control)", detail)
        else:
            if hits.empty:
                report.add("FAIL", f"Gained site within {window // 1000} kb of {gene}", "none found")
            else:
                best = hits.loc[d[hits.index].idxmin()]
                report.add("PASS", f"Gained site within {window // 1000} kb of {gene}",
                           f"{len(hits)} site(s); closest {best['peak_id']} at {int(d[best.name]):,} bp, "
                           f"log2FC {best['log2FoldChange']:.2f}, padj {best['padj']:.2g}")


def check_motif(report, sea_path, top_n):
    sea = pd.read_csv(sea_path, sep="\t", comment="#")
    sea.columns = [c.strip().upper() for c in sea.columns]
    if "LOG_EVALUE" not in sea.columns:
        report.add("WARN", "GR motif leads", f"no LOG_EVALUE column in {sea_path}; columns: {list(sea.columns)}")
        return
    # Sort by log E-value: SEA prints E-values below 1e-300 as 0 (request, section 6).
    sea = sea.sort_values("LOG_EVALUE").reset_index(drop=True)
    # SEA's own table says ALT_ID / ID; the pipeline's motifs.tsv says motif_alt_id / motif_id.
    name_col = next((c for c in ["ALT_ID", "MOTIF_ALT_ID", "ID", "MOTIF_ID"] if c in sea.columns), None)
    if name_col is None:
        report.add("WARN", "GR motif leads", f"no motif name column in {sea_path}; columns: {list(sea.columns)}")
        return
    names = sea[name_col].astype(str).str.upper()
    family = names.apply(lambda n: any(part in GR_FAMILY for part in re.split(r"[:/_ ]", n)))
    top = names.iloc[0]
    gr_rank = next((i + 1 for i, n in enumerate(names) if "NR3C1" in n), None)
    detail = f"top motif {top}; NR3C1 rank {gr_rank if gr_rank else 'not found'} of {len(sea)} (by log E-value)"
    ok = bool(family.iloc[0]) or (gr_rank is not None and gr_rank <= top_n)
    report.add("PASS" if ok else "FAIL", f"GR motif leads (GR family first, or NR3C1 in top {top_n})", detail)


def main():
    p = argparse.ArgumentParser(description="Validate the full-data run against the request's expectations")
    p.add_argument("--outdir", required=True, help="where to write validation_report.md")
    p.add_argument("--samplesheet")
    p.add_argument("--peaks-dir", help="MACS3 peaks, <sample_id>_peaks.narrowPeak")
    p.add_argument("--de-results", help="de_results.tsv from SCRUM3-14")
    p.add_argument("--pca", help="ip_scaling_pca.tsv from SCRUM3-17")
    p.add_argument("--gtf", help="GENCODE annotation (.gtf or .gtf.gz)")
    p.add_argument("--sea", help="SEA --text table of motifs")
    p.add_argument("--min-peaks-15min", type=int, default=1000)
    p.add_argument("--max-ratio-0min", type=float, default=0.10)
    p.add_argument("--min-gained-fraction", type=float, default=0.50)
    p.add_argument("--window", type=int, default=50_000, help="bp around a named gene")
    p.add_argument("--measure", choices=["gene", "tss"], default="gene",
                   help="measure the 50 kb from the whole gene (default) or from its TSS")
    p.add_argument("--motif-top", type=int, default=3)
    a = p.parse_args()

    report = Report()
    if a.samplesheet and a.peaks_dir:
        check_peaks(report, a.samplesheet, a.peaks_dir, a.min_peaks_15min, a.max_ratio_0min)
    else:
        report.add("SKIP", "Peaks per IP", "needs --samplesheet and --peaks-dir")

    de = pd.read_csv(a.de_results, sep="\t") if a.de_results else None
    if de is not None:
        check_gained(report, de, a.min_gained_fraction)
    else:
        report.add("SKIP", "Most tested peaks gain GR", "needs --de-results")

    if a.pca:
        check_pca(report, pd.read_csv(a.pca, sep="\t"))
    else:
        report.add("SKIP", "Replicates agree", "needs --pca")

    if de is not None and a.gtf:
        check_genes(report, de, a.gtf, a.window, a.measure)
    else:
        report.add("SKIP", "Gained sites near named genes", "needs --de-results and --gtf")

    if a.sea:
        check_motif(report, a.sea, a.motif_top)
    else:
        report.add("SKIP", "GR motif leads", "needs --sea")

    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    report.write(out / "validation_report.md")
    print(f"Wrote {out / 'validation_report.md'}")


if __name__ == "__main__":
    main()
