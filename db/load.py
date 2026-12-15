#!/usr/bin/env python3
import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

from db import connect_db, init_db

# The GR-induced genes named in the research request; same list as
# GR_INDUCED_GENES in web/pipelines.py (a test keeps the two in step).
GR_TARGETS = {
    "FKBP5",
    "TSC22D3",
    "PER1",
    "DUSP1",
    "ZBTB16",
    "KLF9",
    "ERRFI1",
    "SGK1",
    "ANGPTL4",
}

# Tables the chip-gr loader reads. run_pipeline.sh writes them into subfolders of out/
# (consensus/, stats/, annotation/, signal/, motifs/, multiqc/, filtered/, peaks/).
CHIP_GR_TABLES = (
    "consensus_peaks.bed",
    "chip_peaks.tsv",
    "nearest_genes.tsv",
    "de_results_annotated.tsv",
    "de_results.tsv",
    "ip_scaling_pca.tsv",
    "pca_variance.tsv",
    "size_factors.tsv",
    "library_sizes.tsv",
    "gained_signal_profile.tsv",
    "motifs.tsv",
    "qc_summary.tsv",
    "alignment_stats.tsv",
    "peak_counts.tsv",
)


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


def _find(folder: Path, *names: str) -> Path | None:
    """The first of names found in folder, at its top level or in any subfolder.

    Names are tried in order, so the first name wins over later ones. For one name,
    a file nearer the top wins, then the alphabetically first path.
    """
    for name in names:
        direct = folder / name
        if direct.is_file():
            return direct
        hits = sorted(
            (p for p in folder.rglob(name) if p.is_file()),
            key=lambda p: (len(p.relative_to(folder).parts), str(p)),
        )
        if hits:
            return hits[0]
    return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure_samples(conn: sqlite3.Connection, sample_ids) -> None:
    conn.executemany(
        """
        INSERT INTO samples (sample_id) VALUES (?)
        ON CONFLICT (sample_id) DO NOTHING
        """,
        [(sid,) for sid in sample_ids if sid],
    )


def _store_params(conn: sqlite3.Connection, run_id: str, params: dict) -> None:
    rows = []
    for name, value in params.items():
        if value is None or isinstance(value, (dict, list)):
            value = None if value is None else json.dumps(value)
        rows.append((run_id, str(name), None if value is None else str(value)))
    conn.executemany(
        """
        INSERT INTO run_params (run_id, name, value) VALUES (?, ?, ?)
        ON CONFLICT (run_id, name) DO UPDATE SET value = excluded.value
        """,
        rows,
    )


def _read_table(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    sep = "\t" if path.suffix.lower() in {".tsv", ".bed", ".narrowpeak"} else ","
    with open(path, "r", encoding="utf-8") as f:
        lines = [line for line in f if not line.startswith("#")]
    if not lines:
        return []
    return list(csv.DictReader(lines, delimiter=sep))


def _read_bed_rows(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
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


def _read_profile(folder: Path) -> tuple[list[str], dict[str, list[float | None]]]:
    """gained_signal_profile.tsv (plotProfile --outFileNameData): the tick labels, one per
    bin (empty for most), and each sample's value in every bin. A sample listed twice
    (more than one region group) keeps its first row."""
    labels: list[str] = []
    curves: dict[str, list[float | None]] = {}
    candidate = _find(folder, "gained_signal_profile.tsv")
    if candidate is None:
        return labels, curves
    with open(candidate, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            sample_id = parts[0].strip()
            if sample_id.lower() == "bin labels":
                labels = [cell.strip() for cell in parts[2:]]
            elif sample_id and sample_id.lower() != "bins" and sample_id not in curves:
                curves[sample_id] = [_to_float(cell) for cell in parts[2:]]
    return labels, curves


def _read_profile_means(folder: Path) -> dict[str, float]:
    means: dict[str, float] = {}
    for sample_id, values in _read_profile(folder)[1].items():
        vals = [v for v in values if v is not None]
        if vals:
            means[sample_id] = sum(vals) / len(vals)
    return means


def _label_bp(label: str) -> float | None:
    """A plotProfile tick label in bp: '-2.0Kb' -> -2000, '500bp' -> 500, 'center' -> 0."""
    text = label.strip().lower()
    if text in {"center", "centre", "tss", "0"}:
        return 0.0
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(kb|bp)?", text)
    if not m:
        return None
    return float(m.group(1)) * (1000 if m.group(2) == "kb" else 1)


def _bin_offsets(labels: list[str], n_bins: int) -> list[float | None]:
    """Each bin's centre in bp from the peak centre, spread evenly between the first and
    last tick labels (plotProfile puts them on the first and last bins)."""
    if n_bins < 1 or len(labels) < n_bins:
        return [None] * n_bins
    left, right = _label_bp(labels[0]), _label_bp(labels[n_bins - 1])
    if left is None or right is None or right <= left:
        return [None] * n_bins
    width = (right - left) / n_bins
    return [left + (i + 0.5) * width for i in range(n_bins)]


def _load_signal_profile(conn: sqlite3.Connection, run_id: str, folder: Path) -> None:
    labels, curves = _read_profile(folder)
    if not curves:
        return
    _ensure_samples(conn, list(curves))
    rows = []
    for sample_id, values in curves.items():
        offsets = _bin_offsets(labels, len(values))
        for i, value in enumerate(values):
            label = labels[i] if i < len(labels) and labels[i] else None
            rows.append((run_id, sample_id, i + 1, offsets[i], label, value))
    conn.executemany(
        """
        INSERT INTO chip_signal_profile (run_id, sample_id, bin, offset_bp, bin_label, value)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _vcf_rows(path: Path) -> list[tuple]:
    """(chrom, pos, ref, alt, qual, filter) for each record of a VCF or .vcf.gz file.

    The same columns the course's variants.tsv holds: ALT stays as written (a
    multi-allelic site is one row, e.g. "A,T"), QUAL "." is stored as empty, and
    FILTER "." (no filters applied) as PASS, as for a variants.tsv without it.
    """
    opener = gzip.open if path.name.endswith(".gz") else open
    rows = []
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 7:
                raise ValueError(f"{path.name}: a VCF record needs at least 7 columns")
            chrom, pos, _id, ref, alt, qual, filt = cols[:7]
            rows.append(
                (
                    chrom,
                    int(pos),
                    ref,
                    alt,
                    None if qual == "." else _to_float(qual),
                    "PASS" if filt in ("", ".") else filt,
                )
            )
    return rows


def _find_vcf(folder: Path, manifest: dict | None) -> Path | None:
    """The run's VCF: the one listed in the manifest's outputs, else the only *.vcf(.gz) in folder."""
    listed = [
        o.get("path", "") for o in (manifest or {}).get("outputs", [])
        if o.get("path", "").endswith((".vcf", ".vcf.gz"))
    ]
    for rel in listed:
        candidate = folder / rel
        if candidate.is_file():
            return candidate
    found = sorted(folder.glob("*.vcf.gz")) + sorted(folder.glob("*.vcf"))
    return found[0] if len(found) == 1 else None


def _load_variant_call(
    conn: sqlite3.Connection, run_id: str, folder: Path, manifest: dict | None = None
) -> int:
    """Load the run's variants and return how many were stored.

    Reads variants.tsv (or .csv), which the Nextflow and Snakemake versions write.
    When there is none, as for the AWS Batch job, which saves only the VCF, the
    variants come from the run's VCF instead.
    """
    data = []
    for path in (folder / "variants.tsv", folder / "variants.csv"):
        rows = _read_table(path)
        if rows:
            data = [
                (
                    r["chrom"].strip(),
                    int(r["pos"]),
                    r["ref"].strip(),
                    r["alt"].strip(),
                    _to_float(r.get("qual")),
                    (r.get("filter") or "PASS").strip(),
                )
                for r in rows
            ]
            break
    if not data:
        vcf = _find_vcf(folder, manifest)
        if vcf is not None:
            data = _vcf_rows(vcf)
    conn.executemany(
        """
        INSERT INTO variants (run_id, chrom, pos, ref, alt, qual, filter)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [(run_id, *row) for row in data],
    )
    return len(data)


def _manifest_settings(manifest: dict) -> dict:
    """Run settings from a manifest that has no "params" (the variant-call pipeline's manifest):
    reference, region, where it ran, the commit, tool versions (tool:<name>) and QC metrics
    (qc:<sample>:<metric>), for the results page's Settings and QC section. "none" means unset."""
    pipe, plat = manifest.get("pipeline", {}), manifest.get("platform", {})
    reference = manifest.get("reference") or {}
    settings = {
        "reference": reference.get("genome"),
        "annotation": reference.get("annotation"),
        "genomic_region": plat.get("region"),  # the pipeline's REGION (a contig), not an AWS region
        "implementation": pipe.get("implementation"),
        "git_sha": pipe.get("git_sha"),
        "batch_job_id": plat.get("batch_job_id"),
        "batch_queue": plat.get("batch_queue"),
    }
    for tool, version in (manifest.get("tools") or {}).items():
        settings[f"tool:{tool}"] = version
    for m in manifest.get("metrics") or []:
        unit = f" {m['unit']}" if m.get("unit") else ""
        settings[f"qc:{m.get('sample_id') or 'run'}:{m.get('metric')}"] = f"{m.get('value')}{unit}"
    return {k: v for k, v in settings.items() if v not in (None, "", "none")}

def _load_chip_gr(conn: sqlite3.Connection, run_id: str, folder: Path) -> None:
    peaks = []
    bed_path = _find(folder, "consensus_peaks.bed")
    if bed_path is not None:
        rows = _read_bed_rows(bed_path)
        for i, r in enumerate(rows, start=1):
            peak_id = r["peak_id"] or f"peak_{i}"
            n_ips = _to_int(r.get("n_ips"))
            # consensus_counts.py writes only peaks called in >= --min-ips IPs,
            # so every row of consensus_peaks.bed is a consensus peak.
            is_cons = 1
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
        for path in (_find(folder, "chip_peaks.tsv"),):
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
        _find(folder, "nearest_genes.tsv"),
        _find(folder, "de_results_annotated.tsv"),
        _find(folder, "peak_annotations.tsv"),
        _find(folder, "chip_peak_annotations.tsv"),
        _find(folder, "annotated_peaks.tsv"),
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
        _find(folder, "de_results_annotated.tsv"),
        _find(folder, "de_results.tsv"),
        _find(folder, "differential_binding.tsv"),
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

    pca_raw = _read_table(_find(folder, "ip_scaling_pca.tsv"))
    if pca_raw:
        var_raw = _read_table(_find(folder, "pca_variance.tsv"))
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

        _ensure_samples(conn, [(r.get("sample_id") or "").strip() for r in pca_raw])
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

    for path in (_find(folder, "motifs.tsv"), _find(folder, "meme_sea_motifs.tsv")):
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

    _load_signal_profile(conn, run_id, folder)
    _load_chip_qc(conn, run_id, folder)


def _load_chip_qc(conn: sqlite3.Connection, run_id: str, folder: Path) -> None:
    """Per-sample QC (qc_summary.tsv) plus each IP's library size and size factor."""
    qc = _read_table(_find(folder, "qc_summary.tsv"))
    if not qc:
        # qc_summary.py builds qc_summary.tsv from these two tables, so use them if it is missing.
        peaks = {
            (r.get("sample_id") or "").strip(): r.get("peak_count")
            for r in _read_table(_find(folder, "peak_counts.tsv"))
        }
        qc = [
            {**r, "peak_count": peaks.get((r.get("sample_id") or "").strip())}
            for r in _read_table(_find(folder, "alignment_stats.tsv"))
        ]
    factors = {
        (r.get("sample_id") or "").strip(): r
        for r in _read_table(_find(folder, "size_factors.tsv", "library_sizes.tsv"))
    }

    by_sample: dict[str, dict] = {}
    for r in qc:
        sid = (r.get("sample_id") or "").strip()
        if sid:
            by_sample.setdefault(sid, r)
    for sid, f in factors.items():
        if sid:
            # size_factors.tsv and library_sizes.tsv list the IPs only.
            by_sample.setdefault(sid, {"condition": f.get("condition"), "assay": "ip"})
    if not by_sample:
        return

    _ensure_samples(conn, by_sample)
    rows = []
    for sid, r in by_sample.items():
        f = factors.get(sid, {})
        rows.append(
            (
                run_id,
                sid,
                (r.get("condition") or f.get("condition") or "").strip() or None,
                (r.get("assay") or "").strip() or None,
                _to_int(r.get("input_reads")),
                _to_int(r.get("aligned_reads")),
                _to_int(r.get("duplicate_reads")),
                _to_int(r.get("kept_reads")),
                _to_int(r.get("peak_count")),
                _to_int(f.get("library_size")),
                _to_float(f.get("size_factor")),
            )
        )
    conn.executemany(
        """
        INSERT INTO chip_qc (
            run_id, sample_id, condition, assay, input_reads, aligned_reads,
            duplicate_reads, kept_reads, peak_count, library_size, size_factor
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _is_chip_gr_output(folder: Path) -> bool:
    return _find(folder, "consensus_peaks.bed", "de_results.tsv", "qc_summary.tsv") is not None


def _read_run_config(folder: Path) -> dict:
    """The web's Batch job request for this run (build_run_config in web/pipelines.py).

    The web saves it as runs/<run_id>/run_config.json, next to the run's outputs/ folder.
    """
    for candidate in (folder / "run_config.json", folder.parent / "run_config.json"):
        if candidate.is_file():
            with open(candidate, "r", encoding="utf-8") as f:
                return json.load(f)
    return {}


def _command_flags(command: list) -> dict[str, str]:
    """--genome-size 1700000 --threads 2 -> {"genome_size": "1700000", "threads": "2"}."""
    parts = [str(p) for p in command]
    flags: dict[str, str] = {}
    for i, part in enumerate(parts):
        if part.startswith("--") and len(part) > 2:
            nxt = parts[i + 1] if i + 1 < len(parts) else None
            name = part[2:].replace("-", "_")
            flags[name] = nxt if nxt is not None and not nxt.startswith("--") else "true"
    return flags


def load_chip_gr_output(
    conn: sqlite3.Connection,
    folder: str | Path,
    run_info: dict | None = None,
    defaults: dict | None = None,
) -> str:
    """Load one chip-gr run straight from run_pipeline.sh's out/ folder (no manifest.json).

    Each run detail comes from the first of: run_info (the command-line options),
    the web's run_config.json, defaults (from --from-storage), then the folder itself.
    """
    run_folder = Path(folder)
    info = {k: v for k, v in (run_info or {}).items() if v not in (None, "")}
    defaults = defaults or {}
    config = _read_run_config(run_folder)
    overrides = config.get("containerOverrides") or {}
    env = {
        e.get("name"): e.get("value")
        for e in overrides.get("environment", [])
        if isinstance(e, dict)
    }
    flags = _command_flags(overrides.get("command") or [])
    # Job requests for a Batch job definition send the settings as "parameters"
    # instead of a command; Batch parameters can't be empty, so "none" means not given.
    for name, value in (config.get("parameters") or {}).items():
        if value not in (None, "", "none"):
            flags.setdefault(name, str(value))

    resolved = run_folder.resolve()
    folder_name = resolved.parent.name if resolved.name == "outputs" else resolved.name
    run_id = str(info.get("run_id") or env.get("RUN_ID") or defaults.get("run_id") or folder_name)
    if conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone():
        return f"{run_id}: already in the database, skipped"

    version = str(info.get("version") or env.get("PIPELINE_VERSION") or defaults.get("version") or "1.0.0")
    pipeline_id = register_pipeline_version(conn, "chip-gr", version, "bash")

    # MultiQC is the last stage of run_pipeline.sh, so qc_summary.tsv means every stage ran.
    exit_status = info.get("exit_status") or (
        "success" if _find(run_folder, "qc_summary.tsv") is not None else "incomplete"
    )
    loaded_at = _now()
    platform = info.get("platform") or defaults.get("platform") or "local"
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
            info.get("started_at") or loaded_at,
            info.get("finished_at") or loaded_at,
            exit_status,
            platform,
            "awsbatch" if platform == "aws-batch" else None,
            info.get("samplesheet") or (config.get("inputs") or {}).get("samplesheet") or flags.get("input"),
            info.get("reference") or flags.get("fasta") or flags.get("index") or flags.get("index_archive"),
            info.get("folder") or defaults.get("folder") or str(resolved),
        ),
    )

    settings = dict(flags)
    if config.get("jobDefinition"):
        settings["job_definition"] = config["jobDefinition"]
    if (config.get("tags") or {}).get("run_name"):
        settings["run_name"] = config["tags"]["run_name"]
    _store_params(conn, run_id, settings)

    # Samples and their condition: qc_summary.tsv lists every sample (IPs and inputs).
    sample_rows = _read_table(_find(run_folder, "qc_summary.tsv", "alignment_stats.tsv"))
    if not sample_rows:
        sample_rows = _read_table(_find(run_folder, "size_factors.tsv"))
    entries: dict[str, tuple[str, str | None]] = {}
    for r in sample_rows:
        sid = (r.get("sample_id") or "").strip()
        if sid and sid not in entries:
            entries[sid] = (
                (r.get("condition") or "").strip() or "unknown",
                (r.get("assay") or "").strip() or None,
            )
    _ensure_samples(conn, entries)
    conn.executemany(
        """
        INSERT INTO run_samples (run_id, sample_id, condition, library_type)
        VALUES (?, ?, ?, ?)
        """,
        [(run_id, sid, cond, assay) for sid, (cond, assay) in entries.items()],
    )

    _load_chip_gr(conn, run_id, run_folder)

    out_rows = {}
    for name in CHIP_GR_TABLES:
        path = _find(run_folder, name)
        if path is not None:
            out_rows[path.relative_to(run_folder).as_posix()] = _sha256(path)
    conn.executemany(
        "INSERT INTO outputs (run_id, path, sha256) VALUES (?, ?, ?)",
        [(run_id, rel, sha) for rel, sha in out_rows.items()],
    )

    return f"{run_id}: successfully loaded (chip-gr output folder)"


def load_run(
    conn: sqlite3.Connection,
    folder: str | Path,
    run_info: dict | None = None,
    defaults: dict | None = None,
) -> str:
    run_folder = Path(folder)
    manifest_file = run_folder / "manifest.json"
    if not manifest_file.exists():
        if _is_chip_gr_output(run_folder):
            return load_chip_gr_output(conn, run_folder, run_info, defaults)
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
    if not params:  # the variant-call manifest has no params: keep its settings instead (SCRUM3-51)
        params = _manifest_settings(manifest)
    ref = params.get("ref") or params.get("reference")
    abs_folder = (defaults or {}).get("folder") or os.path.abspath(str(run_folder))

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
    _store_params(conn, run_id, params)

    # samples.tsv can leave columns out (the course's PUBLISH step writes only
    # sample_id and condition), so the manifest's sample list fills them in.
    from_manifest = {
        s["sample_id"].strip(): s for s in manifest.get("samples", []) if s.get("sample_id")
    }
    samples_tsv = run_folder / "samples.tsv"
    sample_entries = []
    if samples_tsv.exists():
        with open(samples_tsv, "r", encoding="utf-8") as sf:
            for r in csv.DictReader(sf, delimiter="\t"):
                sid = r["sample_id"].strip()
                listed = from_manifest.get(sid, {})
                sample_entries.append(
                    (
                        sid,
                        (r.get("condition") or listed.get("condition") or "unaffected").strip(),
                        (r.get("library_type") or listed.get("library_type") or "paired").strip(),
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

    n_variants = None
    if p_name == "chip-gr":
        _load_chip_gr(conn, run_id, run_folder)
    else:
        n_variants = _load_variant_call(conn, run_id, run_folder, manifest)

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

    if n_variants == 0:
        return (
            f"{run_id}: successfully loaded, but WARNING: no variants found "
            "(no variants.tsv and no VCF in the run folder)"
        )
    return f"{run_id}: successfully loaded"


def _load_prefix(
    conn: sqlite3.Connection, storage, prefix: str, run_info: dict | None = None
) -> str | None:
    """Load one run folder from storage (e.g. runs/12/outputs/). Returns the loader's
    message, or None when the folder holds no result tables."""
    from db.fetch import fetch_run_tables, run_id_from_prefix

    with tempfile.TemporaryDirectory() as tmp:
        if not fetch_run_tables(storage, prefix, tmp):
            return None
        defaults = {
            "run_id": run_id_from_prefix(prefix),
            "folder": storage.uri(prefix.strip("/") + "/"),
            "platform": "aws-batch" if storage.backend == "s3" else "local",
        }
        with conn:
            return load_run(conn, tmp, run_info or {}, defaults)


def load_from_storage(db_path: str | Path, storage, prefix: str) -> str | None:
    """Load one finished run from storage into the database at db_path, setting the
    database up first if needed. Used by the web app when a run succeeds (web/batch.py).
    Returns the loader's message, or None when the folder holds no result tables."""
    conn = init_db(db_path)
    try:
        return _load_prefix(conn, storage, prefix)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load pipeline runs into SQLite.")
    parser.add_argument("database", help="Path to SQLite database")
    parser.add_argument("metadata", help='Path to sample metadata TSV ("" to skip)')
    parser.add_argument("folders", nargs="*", help="Run directories to load")
    parser.add_argument(
        "--register-version",
        nargs=3,
        metavar=("NAME", "VERSION", "IMPL"),
        action="append",
        default=[],
        help="Register pipeline version before loading runs",
    )
    parser.add_argument(
        "--from-storage",
        action="store_true",
        help="Read each folder from storage, e.g. runs/12/outputs/: the S3 bucket in "
        "S3_BUCKET, else the local LOCAL_STORAGE_DIR folder (web/storage.py)",
    )
    chip = parser.add_argument_group(
        "chip-gr output folders without manifest.json (override run_config.json)"
    )
    chip.add_argument("--run-id", help="Run ID (only with one folder)")
    chip.add_argument("--pipeline-version", help="chip-gr version, e.g. 1.1.0")
    chip.add_argument("--exit-status", help="e.g. success or failed")
    chip.add_argument("--started-at", help="ISO time the run started")
    chip.add_argument("--finished-at", help="ISO time the run finished")
    chip.add_argument("--samplesheet", help="Where the run's samplesheet is")
    chip.add_argument("--reference", help="Genome reference the run used")
    args = parser.parse_args(argv)
    if args.run_id and len(args.folders) > 1:
        parser.error("--run-id can only be used with one folder")

    run_info = {
        "run_id": args.run_id,
        "version": args.pipeline_version,
        "exit_status": args.exit_status,
        "started_at": args.started_at,
        "finished_at": args.finished_at,
        "samplesheet": args.samplesheet,
        "reference": args.reference,
    }

    storage = None
    if args.from_storage:
        from web.storage import get_storage

        storage = get_storage()

    # init_db only adds what is missing (every CREATE is IF NOT EXISTS and the seed
    # is safe to re-run), so a new file is set up and an older one gets new tables.
    conn = init_db(args.database)
    try:
        with conn:
            for name, ver, impl in args.register_version:
                register_pipeline_version(conn, name, ver, impl)
            if args.metadata:
                load_metadata(conn, args.metadata)

        for folder in args.folders:
            try:
                if storage is None:
                    with conn:
                        print(load_run(conn, folder, run_info))
                    continue
                print(
                    _load_prefix(conn, storage, folder, run_info)
                    or f"{folder}: no result tables in storage, skipped"
                )
            except Exception as err:
                print(f"Error loading {folder}: {err}", file=sys.stderr)
                raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
