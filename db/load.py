#!/usr/bin/env python3
import argparse
import csv
import json
import math
import os
from pathlib import Path
import sqlite3
import sys

from db import connect_db

GR_TARGETS = {
    "FKBP5",
    "TSC22D3",
    "PER1",
    "DUSP1",
    "KLF15",
    "ZBTB16",
    "SGK1",
    "CEBPD",
    "ERRFI1",
}


def _to_float(val) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.upper() in {"NA", "N/A", "NULL", "NONE", "."}:
        return None
    num = float(s)
    return None if (math.isnan(num) or math.isinf(num)) else num


def _to_int(val) -> int | None:
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.upper() in {"NA", "N/A", "NULL", "NONE", "."}:
        return None
    return int(float(s))


def register_pipeline_version(
    conn: sqlite3.Connection,
    name: str,
    version: str,
    implementation: str,
) -> int:
    conn.execute(
        """
        INSERT INTO pipelines (name, version, implementation)
        VALUES (?, ?, ?)
        ON CONFLICT (name, version, implementation) DO NOTHING
        """,
        (name, version, implementation),
    )
    row = conn.execute(
        """
        SELECT pipeline_id
        FROM pipelines
        WHERE name = ? AND version = ? AND implementation = ?
        """,
        (name, version, implementation),
    ).fetchone()
    if row is None:
        raise RuntimeError(f"Could not find pipeline_id for {name} {version} ({implementation})")
    return int(row["pipeline_id"])


def load_metadata(conn: sqlite3.Connection, metadata_file: str | Path) -> int:
    with open(metadata_file, "r", encoding="utf-8") as f:
        lines = [line for line in f if not line.startswith("#")]

    reader = csv.DictReader(lines, delimiter="\t")
    rows = []
    for r in reader:
        sample_id = (r.get("sample_id") or "").strip()
        if not sample_id:
            continue

        sex = (r.get("sex") or "").strip() or None
        pop = (r.get("population") or "").strip() or None
        fam = (r.get("family") or "").strip() or None

        father = (r.get("father") or "").strip() or None
        if father in {"", "0", "NA"}:
            father = None

        mother = (r.get("mother") or "").strip() or None
        if mother in {"", "0", "NA"}:
            mother = None

        pheno = (r.get("phenotype") or "").strip() or None
        synth_raw = (r.get("is_synthetic_phenotype") or "").strip().lower()
        synth = 1 if synth_raw in {"true", "1", "yes"} else 0

        rows.append((sample_id, sex, pop, fam, father, mother, pheno, synth))

    conn.executemany(
        """
        INSERT INTO samples (
            sample_id, sex, population, family, father, mother, phenotype, is_synthetic_phenotype
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (sample_id) DO UPDATE SET
            sex = excluded.sex,
            population = excluded.population,
            family = excluded.family,
            father = excluded.father,
            mother = excluded.mother,
            phenotype = excluded.phenotype,
            is_synthetic_phenotype = excluded.is_synthetic_phenotype
        """,
        rows,
    )
    return len(rows)


def _read_table(path: Path) -> list[dict]:
    if not path.exists():
        return []
    sep = "\t" if path.suffix.lower() in {".tsv", ".bed", ".narrowpeak"} else ","
    with open(path, "r", encoding="utf-8") as f:
        lines = [line for line in f if not line.startswith("#")]
    if not lines:
        return []
    return list(csv.DictReader(lines, delimiter=sep))


def _read_bed_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    checked_header = False
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith(("#", "track ", "browser ")):
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            if not checked_header:
                checked_header = True
                col0 = parts[0].strip().lower()
                col1 = parts[1].strip().lower()
                if col0 in {"chrom", "#chrom", "chr"} or col1 in {"start", "chromstart"}:
                    continue
            rows.append(
                {
                    "chrom": parts[0].strip(),
                    "start": parts[1].strip(),
                    "end": parts[2].strip(),
                    "peak_id": parts[3].strip() if len(parts) > 3 and parts[3].strip() else "",
                    "n_ips": parts[4].strip() if len(parts) > 4 and parts[4].strip() else "",
                }
            )
    return rows


def _read_profile_means(folder: Path) -> dict[str, float]:
    for candidate in (
        folder / "gained_signal_profile.tsv",
        folder / "average_signal_test" / "gained_signal_profile.tsv",
    ):
        if not candidate.exists():
            continue
        means: dict[str, float] = {}
        with open(candidate, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.rstrip("\n")
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                sample_id = parts[0].strip()
                if not sample_id or sample_id.lower() in {"bin labels", "bins"}:
                    continue
                vals: list[float] = []
                for cell in parts[2:]:
                    num = _to_float(cell)
                    if num is not None:
                        vals.append(num)
                if vals:
                    means[sample_id] = sum(vals) / len(vals)
        return means
    return {}


def _load_variant_call(conn: sqlite3.Connection, run_id: str, folder: Path) -> None:
    for path in (folder / "variants.tsv", folder / "variants.csv"):
        rows = _read_table(path)
        if rows:
            data = [
                (
                    run_id,
                    r["chrom"].strip(),
                    int(r["pos"]),
                    r["ref"].strip(),
                    r["alt"].strip(),
                    _to_float(r.get("qual")),
                    (r.get("filter") or "PASS").strip(),
                )
                for r in rows
            ]
            conn.executemany(
                """
                INSERT INTO variants (run_id, chrom, pos, ref, alt, qual, filter)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                data,
            )
            break


def _load_chip_gr(conn: sqlite3.Connection, run_id: str, folder: Path) -> None:
    peaks = []
    bed_path = folder / "consensus_peaks.bed"
    if bed_path.exists():
        rows = _read_bed_rows(bed_path)
        for i, r in enumerate(rows, start=1):
            peak_id = r["peak_id"] or f"peak_{i}"
            n_ips = _to_int(r.get("n_ips"))
            is_cons = 1 if (n_ips is not None and n_ips >= 2) or n_ips is None else 0
            peaks.append(
                (
                    peak_id,
                    run_id,
                    r["chrom"],
                    int(r["start"]),
                    int(r["end"]),
                    None,
                    None,
                    is_cons,
                    n_ips,
                )
            )
    else:
        for path in (folder / "chip_peaks.tsv",):
            rows = _read_table(path)
            if rows:
                for i, r in enumerate(rows, start=1):
                    peak_id = (r.get("peak_id") or r.get("name") or f"peak_{i}").strip()
                    n_ips = _to_int(r.get("n_ips") or r.get("sample_count"))
                    is_cons = _to_int(r.get("is_consensus"))
                    if is_cons is None:
                        is_cons = 1 if (n_ips is not None and n_ips >= 2) else 0
                    peaks.append(
                        (
                            peak_id,
                            run_id,
                            r["chrom"].strip(),
                            int(r["start"]),
                            int(r["end"]),
                            _to_float(r.get("q_value")),
                            _to_float(r.get("signal_value")),
                            is_cons,
                            n_ips,
                        )
                    )
                break

    if peaks:
        conn.executemany(
            """
            INSERT INTO chip_peaks (
                peak_id, run_id, chrom, start, end, q_value, signal_value, is_consensus, sample_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            peaks,
        )

    for path in (
        folder / "nearest_genes.tsv",
        folder / "de_results_annotated.tsv",
        folder / "peak_annotations.tsv",
        folder / "chip_peak_annotations.tsv",
        folder / "annotated_peaks.tsv",
    ):
        rows = _read_table(path)
        if rows:
            ann_rows = []
            for i, r in enumerate(rows, start=1):
                peak_id = (r.get("peak_id") or r.get("name") or f"peak_{i}").strip()
                feature_id = (r.get("feature_id") or r.get("gene_id") or peak_id).strip()
                gene = (r.get("gene_name") or r.get("gene_symbol") or feature_id).strip()
                tss_dist = _to_int(r.get("distance_to_tss") or r.get("tss_distance"))
                within_50kb = _to_int(r.get("within_50kb_tss"))
                if within_50kb is None and tss_dist is not None:
                    within_50kb = 1 if abs(tss_dist) <= 50000 else 0
                g_upper = gene.upper()
                is_gr = 1 if g_upper in GR_TARGETS else 0
                is_gapdh = 1 if g_upper == "GAPDH" else 0
                ann_rows.append(
                    (run_id, peak_id, feature_id, gene, tss_dist, within_50kb or 0, is_gr, is_gapdh)
                )
            conn.executemany(
                """
                INSERT INTO chip_peak_annotations (
                    run_id, peak_id, feature_id, gene_symbol, tss_distance,
                    within_50kb_tss, is_gr_target, is_gapdh_control
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ann_rows,
            )
            break

    for path in (
        folder / "de_results_annotated.tsv",
        folder / "de_results.tsv",
        folder / "differential_binding.tsv",
    ):
        rows = _read_table(path)
        if rows:
            diff_rows = []
            for r in rows:
                feature_id = (r.get("peak_id") or r.get("feature_id") or r.get("gene_id") or "").strip()
                if not feature_id:
                    continue
                gene = (r.get("gene_name") or r.get("gene_symbol") or feature_id).strip()
                base_mean = _to_float(r.get("baseMean") or r.get("base_mean"))
                log2_fc = _to_float(r.get("log2FoldChange") or r.get("log2_fold_change"))
                fc = _to_float(r.get("fold_change"))
                if fc is None and log2_fc is not None:
                    fc = 2.0 ** log2_fc
                pval = _to_float(r.get("pvalue"))
                padj = _to_float(r.get("padj"))
                status = (r.get("status") or "").strip().lower()

                # Never mark a peak significant when padj is missing/NA or status is no_padj.
                if padj is None or status == "no_padj":
                    is_sig = 0
                elif status in {"gained", "lost"}:
                    is_sig = 1 if padj < 0.05 else 0
                else:
                    is_sig = 1 if (padj < 0.05 and fc is not None and (fc > 1.5 or fc < (1.0 / 1.5))) else 0

                diff_rows.append((run_id, feature_id, gene, base_mean, log2_fc, fc, pval, padj, is_sig))
            conn.executemany(
                """
                INSERT INTO chip_differential_binding (
                    run_id, feature_id, gene_symbol, base_mean, log2_fold_change,
                    fold_change, pvalue, padj, is_significant
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                diff_rows,
            )
            break

    pca_raw = _read_table(folder / "ip_scaling_pca.tsv")
    if pca_raw:
        var_raw = _read_table(folder / "pca_variance.tsv")
        pc1_var = None
        pc2_var = None
        for vr in var_raw:
            comp = (vr.get("component") or "").strip().upper()
            pct = _to_float(vr.get("percent_variance"))
            if comp in {"PC1", "1"}:
                pc1_var = pct
            elif comp in {"PC2", "2"}:
                pc2_var = pct

        profile_means = _read_profile_means(folder)

        pca_rows = []
        for r in pca_raw:
            sid = (r.get("sample_id") or "").strip()
            if not sid:
                continue
            pca_rows.append(
                (
                    run_id,
                    sid,
                    (r.get("condition") or "").strip() or None,
                    _to_float(r.get("PC1") or r.get("pc1")),
                    _to_float(r.get("PC2") or r.get("pc2")),
                    pc1_var,
                    pc2_var,
                    profile_means.get(sid),
                    None,
                )
            )
        conn.executemany(
            """
            INSERT INTO chip_signal_pca (
                run_id, sample_id, condition, pc1, pc2,
                pc1_var_explained, pc2_var_explained,
                mean_gained_peak_signal, mean_tss_signal
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            pca_rows,
        )

    for path in (folder / "motifs.tsv", folder / "meme_sea_motifs.tsv"):
        rows = _read_table(path)
        if rows:
            motif_rows = []
            for i, r in enumerate(rows, start=1):
                motif_id = (r.get("motif_id") or r.get("ID") or f"motif_{i}").strip()
                motif_rows.append(
                    (
                        motif_id,
                        run_id,
                        (r.get("consensus") or "").strip() or None,
                        (r.get("motif_alt_id") or r.get("alt_name") or r.get("ALT") or "").strip() or None,
                        _to_float(r.get("log_evalue") or r.get("log_EVALUE")),
                        _to_float(r.get("evalue") or r.get("EVALUE")),
                        _to_int(r.get("rank")) or i,
                    )
                )
            conn.executemany(
                """
                INSERT INTO chip_motifs (
                    motif_id, run_id, consensus, alt_name, log_evalue, evalue, rank
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                motif_rows,
            )
            break


def load_run(conn: sqlite3.Connection, folder: str | Path) -> str:
    run_folder = Path(folder)
    manifest_file = run_folder / "manifest.json"
    if not manifest_file.exists():
        return f"{folder}: skipped (no manifest)"

    with open(manifest_file, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    pipe = manifest["pipeline"]
    run_id = pipe["run_id"]

    if conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone():
        return f"{run_id}: already in the database, skipped"

    p_name = (pipe.get("name") or "variant-call").strip()
    p_ver = (pipe.get("version") or "1.0.0").strip()
    p_impl = (pipe.get("implementation") or "unknown").strip()
    pipeline_id = register_pipeline_version(conn, p_name, p_ver, p_impl)

    params = manifest.get("params", {})
    plat = manifest.get("platform", {})
    ref = params.get("ref") or params.get("reference")
    abs_folder = os.path.abspath(str(run_folder))

    conn.execute(
        """
        INSERT INTO runs (
            run_id, pipeline_id, started_at, finished_at, exit_status,
            platform, executor, samplesheet, reference, folder
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            pipeline_id,
            pipe["started_at"],
            pipe["finished_at"],
            pipe.get("exit_status", "success"),
            plat.get("kind", "unknown"),
            plat.get("executor"),
            params.get("samplesheet"),
            ref,
            abs_folder,
        ),
    )

    samples_tsv = run_folder / "samples.tsv"
    sample_entries = []
    if samples_tsv.exists():
        with open(samples_tsv, "r", encoding="utf-8") as sf:
            for r in csv.DictReader(sf, delimiter="\t"):
                sample_entries.append(
                    (
                        r["sample_id"].strip(),
                        (r.get("condition") or "unaffected").strip(),
                        (r.get("library_type") or "paired").strip(),
                    )
                )
    else:
        for s in manifest.get("samples", []):
            sample_entries.append(
                (
                    s["sample_id"].strip(),
                    (s.get("condition") or "unaffected").strip(),
                    (s.get("library_type") or "paired").strip(),
                )
            )

    for sid, _, _ in sample_entries:
        conn.execute(
            """
            INSERT INTO samples (
                sample_id, sex, population, family, father, mother, phenotype, is_synthetic_phenotype
            )
            VALUES (?, NULL, NULL, NULL, NULL, NULL, NULL, NULL)
            ON CONFLICT (sample_id) DO NOTHING
            """,
            (sid,),
        )

    conn.executemany(
        """
        INSERT INTO run_samples (run_id, sample_id, condition, library_type)
        VALUES (?, ?, ?, ?)
        """,
        [(run_id, sid, cond, lib) for sid, cond, lib in sample_entries],
    )

    if p_name == "chip-gr":
        _load_chip_gr(conn, run_id, run_folder)
    else:
        _load_variant_call(conn, run_id, run_folder)

    out_rows = []
    for out in manifest.get("outputs", []):
        checksum = out.get("checksum", "")
        if checksum.startswith("sha256:"):
            checksum = checksum[7:]
        out_rows.append((run_id, out["path"], checksum))

    conn.executemany(
        """
        INSERT INTO outputs (run_id, path, sha256)
        VALUES (?, ?, ?)
        """,
        out_rows,
    )

    return f"{run_id}: successfully loaded"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load pipeline runs into SQLite.")
    parser.add_argument("database", help="Path to SQLite database")
    parser.add_argument("metadata", help="Path to sample metadata TSV")
    parser.add_argument("folders", nargs="*", help="Run directories to load")
    parser.add_argument(
        "--register-version",
        nargs=3,
        metavar=("NAME", "VERSION", "IMPL"),
        action="append",
        default=[],
        help="Register pipeline version before loading runs",
    )
    args = parser.parse_args(argv)

    conn = connect_db(args.database)
    try:
        with conn:
            for name, ver, impl in args.register_version:
                register_pipeline_version(conn, name, ver, impl)
            if args.metadata:
                load_metadata(conn, args.metadata)

        for folder in args.folders:
            try:
                with conn:
                    print(load_run(conn, folder))
            except Exception as err:
                print(f"Error loading {folder}: {err}", file=sys.stderr)
                raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
    