#!/usr/bin/env python3
"""SCRUM3-24: run MEME SEA to find enriched motifs at the strongest GR
binding sites, ranked by log E-value.

    python3 sea_motif_enrichment.py <sequences.fa> <motifs.meme> <outdir>
"""
import argparse
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="SEA motif enrichment against JASPAR vertebrate motifs."
    )
    parser.add_argument("sequences", type=Path,
                        help="FASTA of peak-summit sequences (from SCRUM3-23)")
    parser.add_argument("motifs", type=Path,
                        help="JASPAR vertebrate motifs, MEME format")
    parser.add_argument("outdir", type=Path)
    args = parser.parse_args()

    args.outdir.mkdir(parents=True, exist_ok=True)
    print(f"Running SEA: {args.sequences} against {args.motifs}", flush=True)

    # --text: SEA's HTML output is broken on Explorer's conda (request, section 6).
    # SEA shuffles the input sequences itself as the control set by default.
    result_path = args.outdir / "sea_results.tsv"
    log_path = args.outdir / "sea.log"
    with result_path.open("w") as out, log_path.open("w") as log:
        subprocess.run(
            ["sea", "--text", "--p", str(args.sequences), "--m", str(args.motifs)],
            stdout=out, stderr=log, check=True)

    # --text output: one tab-separated header line, then one row per motif
    # that passed SEA's threshold, then a blank line and #-prefixed footer.
    with result_path.open() as f:
        lines = [l.rstrip("\n") for l in f if l.strip()]

    header = lines[0].split("\t")
    rows = [l.split("\t") for l in lines[1:] if not l.startswith("#")]
    col = {name: i for i, name in enumerate(header)}

    rows.sort(key=lambda r: float(r[col["LOG_EVALUE"]]))

    table_path = args.outdir / "motif_enrichment_table.tsv"
    with table_path.open("w") as f:
        f.write("rank\tmotif_id\tmotif_alt_id\tconsensus\tlog_evalue\n")
        for rank, row in enumerate(rows, start=1):
            f.write(f"{rank}\t{row[col['ID']]}\t{row[col['ALT_ID']]}\t"
                    f"{row[col['CONSENSUS']]}\t{row[col['LOG_EVALUE']]}\n")

    print(f"Motifs passing SEA's threshold: {len(rows)}")
    if rows:
        top = rows[0]
        print(f"Top motif: {top[col['ID']]} ({top[col['ALT_ID']]}), "
              f"log E-value {top[col['LOG_EVALUE']]}")
    print(f"Wrote {table_path}")


if __name__ == "__main__":
    main()
