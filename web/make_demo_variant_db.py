"""Mock variant-call records in the Assignment 10 schema, until the real database is wired in.

    python -m web.make_demo_variant_db            # writes variant_runs.sqlite
"""
import argparse
import random
import sqlite3

SCHEMA = """
CREATE TABLE runs (run_id TEXT PRIMARY KEY, pipeline TEXT, version TEXT, implementation TEXT, created_at TEXT);
CREATE TABLE samples (sample_id TEXT PRIMARY KEY, phenotype TEXT, is_synthetic_phenotype INTEGER);
CREATE TABLE run_samples (run_id TEXT, sample_id TEXT, condition TEXT);
CREATE TABLE variants (run_id TEXT, chrom TEXT, pos INTEGER, ref TEXT, alt TEXT, qual REAL, filter TEXT);
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="variant_runs.sqlite")
    out = ap.parse_args().out
    rng = random.Random(1)
    con = sqlite3.connect(out)
    con.executescript("DROP TABLE IF EXISTS runs; DROP TABLE IF EXISTS samples;"
                      "DROP TABLE IF EXISTS run_samples; DROP TABLE IF EXISTS variants;" + SCHEMA)
    samples = [f"NA{12878 + i}" for i in range(8)]
    con.executemany("INSERT INTO samples VALUES (?, ?, 1)",
                    [(s, rng.choice(["case", "control"])) for s in samples])
    for run_id, impl, day in [("vc-smoke-nf", "nextflow", "2026-11-20"), ("vc-smoke-smk", "snakemake", "2026-11-21")]:
        con.execute("INSERT INTO runs VALUES (?, 'variant-call', '1.0.0', ?, ?)", (run_id, impl, day))
        con.executemany("INSERT INTO run_samples VALUES (?, ?, ?)",
                        [(run_id, s, "case" if i % 2 else "control") for i, s in enumerate(samples)])
        rows = []
        for _ in range(400):
            ref = rng.choice("ACGT")
            kind = rng.random()
            alt = (rng.choice([b for b in "ACGT" if b != ref]) if kind < .8
                   else ref + rng.choice("ACGT") if kind < .95 else "A,T")
            qual = round(rng.uniform(5, 400), 1)
            filt = "PASS" if qual > 30 else rng.choice(["LowQual", "LowDP"])
            rows.append((run_id, f"chr{rng.randint(1, 22)}", rng.randint(1, 5_000_000), ref, alt, qual, filt))
        con.executemany("INSERT INTO variants VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    con.commit()
    print(f"Mock variant-call records written to {out}")


if __name__ == "__main__":
    main()
