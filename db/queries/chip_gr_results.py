from pathlib import Path

from db import connect_db


def get_chip_gr_peaks_summary(db_path: str | Path, run_id: str) -> dict:
    conn = connect_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_peaks,
                SUM(CASE WHEN q_value IS NOT NULL AND q_value < 0.01 THEN 1 ELSE 0 END) AS peaks_q_lt_0_01,
                SUM(CASE WHEN is_consensus = 1 THEN 1 ELSE 0 END) AS consensus_peaks
            FROM chip_peaks
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def get_chip_gr_tss_annotations(
    db_path: str | Path,
    run_id: str,
    only_gr_or_gapdh: bool = False,
) -> list[dict]:
    sql = """
        SELECT
            peak_id,
            feature_id,
            gene_symbol,
            tss_distance,
            within_50kb_tss,
            is_gr_target,
            is_gapdh_control
        FROM chip_peak_annotations
        WHERE run_id = ?
    """
    params: list[object] = [run_id]
    if only_gr_or_gapdh:
        sql += " AND (is_gr_target = 1 OR is_gapdh_control = 1)"
    sql += " ORDER BY ABS(COALESCE(tss_distance, 999999999)) ASC, gene_symbol ASC"

    conn = connect_db(db_path)
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_chip_gr_differential_binding(
    db_path: str | Path,
    run_id: str,
    significant_only: bool = False,
) -> list[dict]:
    sql = """
        SELECT
            feature_id,
            gene_symbol,
            base_mean,
            log2_fold_change,
            fold_change,
            pvalue,
            padj,
            is_significant
        FROM chip_differential_binding
        WHERE run_id = ?
    """
    if significant_only:
        sql += (
            " AND padj IS NOT NULL AND padj < 0.05"
            " AND (fold_change > 1.5 OR fold_change < (1.0 / 1.5))"
        )
    sql += " ORDER BY COALESCE(padj, 999999.0) ASC, ABS(COALESCE(log2_fold_change, 0.0)) DESC"

    conn = connect_db(db_path)
    try:
        rows = conn.execute(sql, (run_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_chip_gr_pca_and_signal(db_path: str | Path, run_id: str) -> list[dict]:
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                sample_id,
                condition,
                pc1,
                pc2,
                pc1_var_explained,
                pc2_var_explained,
                mean_gained_peak_signal,
                mean_tss_signal
            FROM chip_signal_pca
            WHERE run_id = ?
            ORDER BY sample_id ASC
            """,
            (run_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_chip_gr_motifs(db_path: str | Path, run_id: str, limit: int = 20) -> list[dict]:
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                motif_id,
                consensus,
                alt_name,
                log_evalue,
                evalue,
                rank
            FROM chip_motifs
            WHERE run_id = ?
            ORDER BY COALESCE(rank, 999999) ASC, COALESCE(log_evalue, 999999.0) ASC
            LIMIT ?
            """,
            (run_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_chip_gr_qc(db_path: str | Path, run_id: str) -> list[dict]:
    """Per-sample QC for one run: read counts, peak count, library size and size factor."""
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                sample_id,
                condition,
                assay,
                input_reads,
                aligned_reads,
                duplicate_reads,
                kept_reads,
                peak_count,
                library_size,
                size_factor
            FROM chip_qc
            WHERE run_id = ?
            ORDER BY condition ASC, assay DESC, sample_id ASC
            """,
            (run_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_chip_gr_signal_profile(db_path: str | Path, run_id: str) -> list[dict]:
    """The average signal curve around gained peaks for one run: one row per IP and bin,
    in plotting order, with the sample's condition."""
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                p.sample_id,
                COALESCE(q.condition, rs.condition) AS condition,
                p.bin,
                p.offset_bp,
                p.bin_label,
                p.value
            FROM chip_signal_profile AS p
            LEFT JOIN chip_qc AS q ON q.run_id = p.run_id AND q.sample_id = p.sample_id
            LEFT JOIN run_samples AS rs ON rs.run_id = p.run_id AND rs.sample_id = p.sample_id
            WHERE p.run_id = ?
            ORDER BY p.sample_id ASC, p.bin ASC
            """,
            (run_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
