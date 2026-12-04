"""Write fake versions of every results table, to test the Results page locally.

    python -m web.make_demo_results --outdir demo_results
Then enter demo_results as the results folder. The numbers are made up.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from web.pipelines import GR_INDUCED_GENES


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="demo_results")
    out = Path(ap.parse_args().outdir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    samples = [(f"dex{t}_{a}_r{r}", f"dex_{t}min", r, a) for t in (0, 15) for r in (1, 2, 3) for a in ("ip", "input")]

    stats = pd.DataFrame([{"sample_id": s, "condition": c, "assay": a,
                           "input_reads": (n := int(rng.integers(5_500_000, 6_000_000))),
                           "aligned_reads": int(n * .97), "duplicate_reads": int(n * .05),
                           "kept_reads": int(n * .85)} for s, c, r, a in samples])
    stats.to_csv(out / "alignment_stats.tsv", sep="\t", index=False)

    ips = [x for x in samples if x[3] == "ip"]
    pd.DataFrame([{"sample_id": s, "condition": c, "replicate": r, "control_id": s.replace("ip", "input"),
                   "peak_count": int(rng.integers(0, 40) if c == "dex_0min" else rng.integers(3000, 5000))}
                  for s, c, r, a in ips]).to_csv(out / "peak_counts.tsv", sep="\t", index=False)

    n = 300
    lfc = np.concatenate([rng.uniform(1, 4, 270), rng.normal(0, .2, 20), np.zeros(10)])
    padj = np.concatenate([rng.uniform(1e-12, 1e-3, 270), rng.uniform(.2, 1, 20), [np.nan] * 10])
    status = np.where(np.isnan(padj), "no_padj", np.where((padj < .05) & (lfc > np.log2(1.5)), "gained", "unchanged"))
    genes = rng.choice(GR_INDUCED_GENES + ["GAPDH", "ACTB", "MYC", "EGFR"], n)
    pd.DataFrame({"peak_id": [f"peak_{i:04d}" for i in range(1, n + 1)], "chrom": "chr1",
                  "start": np.arange(n) * 1000, "end": np.arange(n) * 1000 + 400,
                  "gene_id": [f"ENSG{i:011d}.1" for i in range(n)], "gene_name": genes, "distance_to_tss": rng.integers(-80_000, 80_000, n),
                  "baseMean": rng.uniform(20, 300, n), "log2FoldChange": lfc, "pvalue": padj / 10,
                  "padj": padj, "status": status}).to_csv(out / "de_results_annotated.tsv", sep="\t", index=False)

    pd.DataFrame([{"sample_id": s, "condition": c, "library_size": 5_000_000, "size_factor": 1.0,
                   "PC1": (-8 if c == "dex_0min" else 8) + rng.normal(), "PC2": rng.normal() * 2}
                  for s, c, r, a in ips]).to_csv(out / "ip_scaling_pca.tsv", sep="\t", index=False)
    pd.DataFrame({"component": ["PC1", "PC2"], "percent_variance": [91.0, 4.0]}).to_csv(
        out / "pca_variance.tsv", sep="\t", index=False)
    pd.DataFrame({"RANK": [1, 2, 3], "ID": ["MA0113.4", "MA0099.4", "MA0727.1"],
                  "ALT_ID": ["NR3C1", "FOS::JUN", "NR3C2"], "CONSENSUS": ["AGAACANNNTGTTCT", "TGAGTCA", "AGAACANNNTGTTCT"],
                  "TP%": [62.0, 40.0, 55.0], "FP%": [8.0, 12.0, 9.0], "ENR_RATIO": [7.7, 3.3, 6.1],
                  "EVALUE": [0, 1e-40, 1e-200], "LOG_EVALUE": [-780.0, -92.1, -460.5]}).to_csv(
        out / "sea.tsv", sep="\t", index=False)
    print(f"Demo tables written to {out}/")


if __name__ == "__main__":
    main()
