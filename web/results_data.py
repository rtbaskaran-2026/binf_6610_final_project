"""Find and summarise a run's output tables (SCRUM3-38). pandas only, no Dash."""
import fnmatch
from pathlib import Path

import pandas as pd


def find_file(root, pattern):
    """First file under root whose name matches pattern, or None.

    "a.tsv|b.tsv" means: a.tsv if present, otherwise b.tsv.
    """
    root = Path(root)
    if not root.is_dir():
        return None
    for alt in pattern.split("|"):
        hits = sorted(p for p in root.rglob("*") if p.is_file() and fnmatch.fnmatch(p.name, alt))
        if hits:
            return hits[0]
    return None


def find_files(root, patterns):
    found = []
    for pattern in patterns:
        root_path = Path(root)
        if root_path.is_dir():
            found += sorted(p for p in root_path.rglob("*")
                            if p.is_file() and fnmatch.fnmatch(p.name, pattern))
    return list(dict.fromkeys(found))


def read_table(path):
    return pd.read_csv(path, sep="\t", keep_default_na=False, na_values=[""])


def status_counts(de):
    order = ["gained", "lost", "unchanged", "no_padj"]
    counts = de["status"].value_counts()
    return pd.DataFrame({"status": order, "peaks": [int(counts.get(s, 0)) for s in order]})


def genes_near_gained(de, genes, window=50_000):
    """For each gene: gained peaks whose nearest TSS is that gene, within window bp.

    Needs the nearest-gene columns from SCRUM3-18. Returns None if they are missing.
    """
    gene_col, dist_col = gene_columns(de)
    if gene_col is None or dist_col is None:
        return None
    gained = de[(de["status"] == "gained") & (pd.to_numeric(de[dist_col], errors="coerce").abs() <= window)]
    rows = []
    for gene in genes:
        hits = gained[gained[gene_col] == gene]
        best = hits.loc[hits["log2FoldChange"].idxmax()] if len(hits) else None
        rows.append({
            "gene": gene,
            "gained_sites_within_50kb": len(hits),
            "best_peak": best["peak_id"] if best is not None else "",
            "best_log2FC": round(float(best["log2FoldChange"]), 2) if best is not None else None,
            "distance_to_tss": int(best[dist_col]) if best is not None else None,
        })
    return pd.DataFrame(rows)


def named_genes_table(df):
    """Dianah's annotation/named_genes.tsv (SCRUM3-49), in the page's column names.

    It counts every gained site within 50 kb of each named gene, whatever the
    site's nearest gene is, so it is preferred over genes_near_gained().
    """
    out = pd.DataFrame({
        "gene": df["gene"],
        "role": df.get("role", ""),
        "gained_sites_within_50kb": pd.to_numeric(df["gained_sites_within_window"], errors="coerce")
        .fillna(0).astype(int),
        "closest_peak": df.get("closest_peak", ""),
        "distance_to_gene": df.get("distance_to_gene"),
        "distance_to_tss": df.get("distance_to_tss"),
        "log2FC": pd.to_numeric(df.get("closest_log2FoldChange"), errors="coerce").round(2),
        "padj": df.get("closest_padj"),
    })
    if "in_annotation" in df.columns:
        out["in_annotation"] = df["in_annotation"].astype(str).str.lower().isin(["true", "1"])
    return out


def top_motifs(sea, n=10):
    """SEA's motifs ranked by log E-value (SEA prints E < 1e-300 as 0)."""
    sea = sea.rename(columns={"motif_id": "ID", "motif_alt_id": "ALT_ID",
                              "consensus": "CONSENSUS", "log_evalue": "LOG_EVALUE"})
    sea = sea[~sea.iloc[:, 0].astype(str).str.startswith("#")]
    key = "LOG_EVALUE" if "LOG_EVALUE" in sea.columns else "EVALUE"
    sea = sea.assign(_k=pd.to_numeric(sea[key], errors="coerce")).sort_values("_k")
    cols = [c for c in ["ID", "ALT_ID", "CONSENSUS", "TP%", "FP%", "ENR_RATIO", "EVALUE", "LOG_EVALUE"]
            if c in sea.columns]
    return sea[cols].head(n).reset_index(drop=True)


def gene_columns(de):
    gene = next((c for c in ["nearest_gene", "gene_name", "gene"] if c in de.columns), None)
    dist = next((c for c in ["distance_to_tss", "distance", "tss_distance"] if c in de.columns), None)
    return gene, dist


def summarize(root, named_genes=()):
    """Headline numbers for the top of the results page. Missing tables are skipped."""
    out = {}
    pc = find_file(root, "peak_counts.tsv")
    if pc:
        df = read_table(pc)
        out["peaks"] = {c: sorted(int(x) for x in g["peak_count"]) for c, g in df.groupby("condition")}
    de_path = find_file(root, "de_results_annotated.tsv|de_results.tsv")
    if de_path:
        de = read_table(de_path)
        counts = status_counts(de).set_index("status")["peaks"]
        out["tested"] = int(len(de))
        out["gained"] = int(counts["gained"])
        out["lost"] = int(counts["lost"])
        table = genes_near_gained(de, list(named_genes))
        if table is not None:
            out["genes_hit"] = list(table.loc[table["gained_sites_within_50kb"] > 0, "gene"])
    ng = find_file(root, "named_genes.tsv")
    if ng:  # SCRUM3-49's table wins: it counts every gained site near each gene
        table = named_genes_table(read_table(ng))
        out["genes_hit"] = list(table.loc[table["gained_sites_within_50kb"] > 0, "gene"])
    pca = find_file(root, "ip_scaling_pca.tsv")
    var = find_file(root, "pca_variance.tsv")
    if pca and var:
        df = read_table(pca)
        groups = [g["PC1"] for _, g in df.groupby("condition")]
        if len(groups) == 2:
            a, b = groups
            out["pc1_separates"] = bool(a.max() < b.min() or b.max() < a.min())
        v = read_table(var).set_index("component")["percent_variance"]
        out["pc1_var"] = float(v.get("PC1", 0))
    sea = find_file(root, "motifs.tsv|sea_results.tsv|sea.tsv")
    if sea:
        top = top_motifs(read_table(sea), 1)
        if len(top):
            out["top_motif"] = str(top.iloc[0].get("ALT_ID") or top.iloc[0].get("ID"))
    return out
