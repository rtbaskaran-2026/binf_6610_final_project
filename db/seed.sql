PRAGMA foreign_keys = ON;

INSERT INTO pipelines (name, version, implementation) VALUES
    ('variant-call', '1.0.0', 'nextflow'),
    ('variant-call', '1.0.0', 'snakemake'),
    ('chip-gr', '1.0.0', 'nextflow'),
    ('chip-gr', '1.1.0', 'nextflow')
ON CONFLICT (name, version, implementation) DO NOTHING;
