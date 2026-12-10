#!/usr/bin/env python3
"""SCRUM3-49: gained GR sites within 50 kb of the genes the research group named.

Request, section 5: "Is there a site that gains GR within 50 kb of a gene that we name?"
The group asks about FKBP5, TSC22D3, PER1, DUSP1, ZBTB16, KLF9, ERRFI1, SGK1 and ANGPTL4
(induced by glucocorticoids), and GAPDH, which should not respond.

Unlike the nearest-gene table (SCRUM3-18), this looks at every gained site near each named
gene, whatever that site's nearest gene is. So a gained site 10 kb from TSC22D3 counts even
if a small RNA gene is 5 kb away.

Inputs
  --de-results  de_results.tsv or de_results_annotated.tsv (SCRUM3-14 / SCRUM3-18)
  --gtf         GENCODE annotation (.gtf or .gtf.gz)

Output (in --outdir)
  named_genes.tsv  one row per named gene: gene, role (induced / control), in_annotation,
                   chrom, gene_start, gene_end, strand, gained_sites_within_window,
                   closest_peak, distance_to_gene, distance_to_tss, closest_log2FoldChange,
                   closest_padj

Distances: distance_to_gene is 0 if the site overlaps the gene, otherwise bases to the gene's
nearest end. distance_to_tss is from the site to the gene's start (TSS), 0 if the TSS is inside
the site. --measure says which of the two the 50 kb window uses (default: gene).
"""
import argparse
import gzip
import re
import sys
from pathlib import Path

import pandas as pd

# The genes named in the request, in one place.
INDUCED_GENES = ["FKBP5", "TSC22D3", "PER1", "DUSP1", "ZBTB16", "KLF9", "ERRFI1", "SGK1", "ANGPTL4"]
CONTROL_GENES = ["GAPDH"]

COLUMNS = ["gene", "role", "in_annotation", "chrom", "gene_start", "gene_end", "strand",
           "gained_sites_within_window", "closest_peak", "distance_to_gene", "distance_to_tss",
           "closest_log2FoldChange", "closest_padj"]


def fail(message):
    sys.exit(f"ERROR: {message}")


def read_genes(gtf_path, names):
    """Gene name -> (chrom, start, end, strand) for the named genes; BED-style coordinates."""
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
            if m and m.group(1) in names and m.group(1) not in genes:
                genes[m.group(1)] = (f[0], int(f[3]) - 1, int(f[4]), f[6])
    return genes


def gap(a_start, a_end, b_start, b_end):
    """Bases between two intervals; 0 if they overlap."""
    return max(0, b_start - a_end, a_start - b_end)


def main():
    parser = argparse.ArgumentParser(description="Gained GR sites near the named genes")
    parser.add_argument("--de-results", required=True)
    parser.add_argument("--gtf", required=True)
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--window", type=int, default=50_000, help="bp around each named gene")
    parser.add_argument("--measure", choices=["gene", "tss"], default="gene",
                        help="measure the window from the whole gene (default) or from its TSS")
    args = parser.parse_args()

    de = pd.read_csv(args.de_results, sep="\t")
    missing = [c for c in ["peak_id", "chrom", "start", "end", "log2FoldChange", "padj", "status"]
               if c not in de.columns]
    if missing:
        fail(f"{args.de_results} has no column(s) {missing}")
    gained = de[de["status"] == "gained"]

    named = INDUCED_GENES + CONTROL_GENES
    genes = read_genes(args.gtf, set(named))

    rows = []
    for gene in named:
        role = "control" if gene in CONTROL_GENES else "induced"
        if gene not in genes:
            rows.append({"gene": gene, "role": role, "in_annotation": False,
                         "gained_sites_within_window": 0})
            continue
        chrom, g_start, g_end, strand = genes[gene]
        tss = g_start if strand == "+" else g_end - 1
        near = gained[gained["chrom"] == chrom].copy()
        near["distance_to_gene"] = [gap(s, e, g_start, g_end) for s, e in zip(near["start"], near["end"])]
        near["distance_to_tss"] = [gap(s, e, tss, tss + 1) for s, e in zip(near["start"], near["end"])]
        key = "distance_to_gene" if args.measure == "gene" else "distance_to_tss"
        hits = near[near[key] <= args.window]
        row = {"gene": gene, "role": role, "in_annotation": True, "chrom": chrom,
               "gene_start": g_start, "gene_end": g_end, "strand": strand,
               "gained_sites_within_window": len(hits)}
        if len(hits):
            best = hits.sort_values([key, "padj"]).iloc[0]
            row.update({"closest_peak": best["peak_id"],
                        "distance_to_gene": int(best["distance_to_gene"]),
                        "distance_to_tss": int(best["distance_to_tss"]),
                        "closest_log2FoldChange": round(float(best["log2FoldChange"]), 3),
                        "closest_padj": best["padj"]})
        rows.append(row)

    table = pd.DataFrame(rows, columns=COLUMNS)
    for c in ["gene_start", "gene_end", "distance_to_gene", "distance_to_tss"]:
        table[c] = table[c].astype("Int64")

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    table.to_csv(outdir / "named_genes.tsv", sep="\t", index=False)

    print(f"{len(gained)} gained sites; window {args.window // 1000} kb measured from the {args.measure}")
    for r in table.itertuples():
        if not r.in_annotation:
            print(f"  {r.gene:8s} not in the annotation")
        else:
            extra = f"  closest {r.closest_peak}, {r.distance_to_gene:,} bp from the gene" \
                if r.gained_sites_within_window else ""
            print(f"  {r.gene:8s} {r.gained_sites_within_window} gained site(s){extra}")
    print(f"Wrote {outdir / 'named_genes.tsv'}")


if __name__ == "__main__":
    main()
