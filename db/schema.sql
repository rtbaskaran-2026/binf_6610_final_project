PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS pipelines (
    pipeline_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    implementation TEXT NOT NULL,
    UNIQUE (name, version, implementation)
);

-- The settings each pipeline version accepts: the name the job and run_params use,
-- its default, and the values it accepts (comma-separated). Seeded in seed.sql.
CREATE TABLE IF NOT EXISTS pipeline_settings (
    pipeline_id INTEGER NOT NULL REFERENCES pipelines (pipeline_id),
    name TEXT NOT NULL,             -- e.g. min_ips
    label TEXT,                     -- what the New run form shows
    default_value TEXT NOT NULL,
    allowed_values TEXT,            -- e.g. 1,2,3,4,5,6; NULL means any value
    description TEXT,
    PRIMARY KEY (pipeline_id, name)
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    pipeline_id INTEGER NOT NULL REFERENCES pipelines (pipeline_id),
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    exit_status TEXT NOT NULL,
    platform TEXT NOT NULL,
    executor TEXT,
    samplesheet TEXT,
    reference TEXT,
    folder TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS samples (
    sample_id TEXT PRIMARY KEY,
    sex TEXT,
    population TEXT,
    family TEXT,
    father TEXT,
    mother TEXT,
    phenotype TEXT,
    is_synthetic_phenotype INTEGER
);

CREATE TABLE IF NOT EXISTS run_samples (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    sample_id TEXT NOT NULL REFERENCES samples (sample_id),
    condition TEXT NOT NULL,
    library_type TEXT,
    PRIMARY KEY (run_id, sample_id)
);

CREATE TABLE IF NOT EXISTS variants (
    variant_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    chrom TEXT NOT NULL,
    pos INTEGER NOT NULL,
    ref TEXT NOT NULL,
    alt TEXT NOT NULL,
    qual REAL,
    filter TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outputs (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    PRIMARY KEY (run_id, path)
);

-- ChIP-seq GR tables
CREATE TABLE IF NOT EXISTS chip_peaks (
    peak_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    chrom TEXT NOT NULL,
    start INTEGER NOT NULL,
    end INTEGER NOT NULL,
    q_value REAL,
    signal_value REAL,
    is_consensus INTEGER NOT NULL DEFAULT 0,
    sample_count INTEGER,
    PRIMARY KEY (run_id, peak_id)
);

CREATE TABLE IF NOT EXISTS chip_peak_annotations (
    annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    peak_id TEXT NOT NULL,
    feature_id TEXT NOT NULL,
    gene_symbol TEXT NOT NULL,
    tss_distance INTEGER,
    within_50kb_tss INTEGER NOT NULL DEFAULT 0,
    is_gr_target INTEGER NOT NULL DEFAULT 0,
    is_gapdh_control INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (run_id, peak_id) REFERENCES chip_peaks (run_id, peak_id)
);

CREATE TABLE IF NOT EXISTS chip_differential_binding (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    feature_id TEXT NOT NULL,
    gene_symbol TEXT,
    base_mean REAL,
    log2_fold_change REAL,
    fold_change REAL,
    pvalue REAL,
    padj REAL,
    is_significant INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, feature_id)
);

CREATE TABLE IF NOT EXISTS chip_signal_pca (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    sample_id TEXT NOT NULL REFERENCES samples (sample_id),
    condition TEXT,
    pc1 REAL,
    pc2 REAL,
    pc1_var_explained REAL,
    pc2_var_explained REAL,
    mean_gained_peak_signal REAL,
    mean_tss_signal REAL,
    UNIQUE (run_id, sample_id)
);

CREATE TABLE IF NOT EXISTS chip_motifs (
    motif_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    consensus TEXT,
    alt_name TEXT,
    log_evalue REAL,
    evalue REAL,
    rank INTEGER,
    PRIMARY KEY (run_id, motif_id)
);

-- Run settings (one row per setting), e.g. genome_size, threads, min_ips
CREATE TABLE IF NOT EXISTS run_params (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    name TEXT NOT NULL,
    value TEXT,
    PRIMARY KEY (run_id, name)
);

-- Per-sample QC from the pipeline's qc_summary.tsv, plus the IPs' library size and
-- DESeq2 size factor from size_factors.tsv
CREATE TABLE IF NOT EXISTS chip_qc (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    sample_id TEXT NOT NULL REFERENCES samples (sample_id),
    condition TEXT,
    assay TEXT,
    input_reads INTEGER,
    aligned_reads INTEGER,
    duplicate_reads INTEGER,
    kept_reads INTEGER,
    peak_count INTEGER,
    library_size INTEGER,
    size_factor REAL,
    PRIMARY KEY (run_id, sample_id)
);

-- The average signal curve around gained peaks: one row per IP and bin, from
-- signal/gained_signal_profile.tsv (deepTools plotProfile)
CREATE TABLE IF NOT EXISTS chip_signal_profile (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    sample_id TEXT NOT NULL REFERENCES samples (sample_id),
    bin INTEGER NOT NULL,      -- 1 is the leftmost bin
    offset_bp REAL,            -- bin centre, in bp from the peak centre; NULL if the labels can't be read
    bin_label TEXT,            -- plotProfile's tick label (e.g. -2.0Kb, center); NULL for most bins
    value REAL,
    PRIMARY KEY (run_id, sample_id, bin)
);

CREATE INDEX IF NOT EXISTS idx_runs_pipeline_id ON runs (pipeline_id);
CREATE INDEX IF NOT EXISTS idx_run_samples_sample_id ON run_samples (sample_id);
CREATE INDEX IF NOT EXISTS idx_variants_run_id ON variants (run_id);
CREATE INDEX IF NOT EXISTS idx_chip_peaks_run_id ON chip_peaks (run_id);
CREATE INDEX IF NOT EXISTS idx_chip_annotations_run_gene ON chip_peak_annotations (run_id, gene_symbol);
CREATE INDEX IF NOT EXISTS idx_chip_diff_run_padj ON chip_differential_binding (run_id, padj);
CREATE INDEX IF NOT EXISTS idx_chip_motifs_run_rank ON chip_motifs (run_id, rank);
