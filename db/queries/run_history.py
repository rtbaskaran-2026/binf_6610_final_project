from pathlib import Path

from db import connect_db


def list_run_history(
    db_path: str | Path,
    pipeline_name: str | None = None,
    version: str | None = None,
    exit_status: str | None = None,
    search: str | None = None,
) -> list[dict]:
    sql = """
        SELECT
            r.run_id,
            p.name AS pipeline_name,
            p.version AS pipeline_version,
            p.implementation,
            r.platform,
            r.executor,
            r.exit_status,
            r.started_at,
            r.finished_at,
            ROUND((julianday(r.finished_at) - julianday(r.started_at)) * 24 * 60, 1) AS minutes,
            COUNT(rs.sample_id) AS n_samples,
            r.folder
        FROM runs r
        JOIN pipelines p ON p.pipeline_id = r.pipeline_id
        LEFT JOIN run_samples rs ON rs.run_id = r.run_id
        WHERE 1 = 1
    """
    params: list[object] = []

    if pipeline_name:
        sql += " AND p.name = ?"
        params.append(pipeline_name)
    if version:
        sql += " AND p.version = ?"
        params.append(version)
    if exit_status:
        sql += " AND r.exit_status = ?"
        params.append(exit_status)
    if search:
        sql += " AND (r.run_id LIKE ? OR p.name LIKE ? OR r.platform LIKE ?)"
        term = f"%{search}%"
        params.extend([term, term, term])

    sql += """
        GROUP BY r.run_id
        ORDER BY julianday(r.started_at) DESC
    """

    conn = connect_db(db_path)
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_run_summary(db_path: str | Path, run_id: str) -> dict | None:
    conn = connect_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                r.*,
                p.name AS pipeline_name,
                p.version AS pipeline_version,
                p.implementation
            FROM runs r
            JOIN pipelines p ON p.pipeline_id = r.pipeline_id
            WHERE r.run_id = ?
            """,
            (run_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_run_params(db_path: str | Path, run_id: str) -> dict[str, str | None]:
    """The settings one run was started with, e.g. {"genome_size": "1700000", "threads": "2"}."""
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            "SELECT name, value FROM run_params WHERE run_id = ? ORDER BY name",
            (run_id,),
        ).fetchall()
        return {r["name"]: r["value"] for r in rows}
    finally:
        conn.close()
