from pathlib import Path

from db import connect_db


def get_variant_call_summary(db_path: str | Path, run_id: str) -> dict:
    conn = connect_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                run_id,
                COUNT(*) AS n_variants,
                SUM(CASE WHEN filter = 'PASS' THEN 1 ELSE 0 END) AS n_pass,
                AVG(qual) AS mean_qual
            FROM variants
            WHERE run_id = ?
            GROUP BY run_id
            """,
            (run_id,),
        ).fetchone()
        return dict(row) if row else {"run_id": run_id, "n_variants": 0, "n_pass": 0, "mean_qual": None}
    finally:
        conn.close()


def get_variant_call_variants(db_path: str | Path, run_id: str, limit: int = 200) -> list[dict]:
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT variant_id, chrom, pos, ref, alt, qual, filter
            FROM variants
            WHERE run_id = ?
            ORDER BY chrom ASC, pos ASC
            LIMIT ?
            """,
            (run_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
